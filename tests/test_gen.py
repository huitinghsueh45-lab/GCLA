"""SPEC_demo 步驟 3 單元測試：策略註冊、出處白名單、洩漏偵測與重試、示範快取。"""

from __future__ import annotations

import json
from pathlib import Path

from gcla_kb.demo_config import DemoConfig, EmbeddingConfig, GenerationConfig, RetrievalConfig
from gcla_kb.gen.engine import generate_hints
from gcla_kb.gen.postprocess import detect_teacher_only_leak, filter_and_enrich_citations
from gcla_kb.gen.providers import GenResult
from gcla_kb.gen.strategies import build_strategy_prompt, list_strategies
from gcla_kb.index.builder import build_course_index
from gcla_kb.phase0.schemas import TokenUsage
from gcla_kb.retrieve.retriever import Hit, clear_index_cache
from tests.test_index_and_retrieve import KeywordFakeEmbedder, _setup_course_with_phase0


class ScriptedLLMProvider:
    """依腳本回傳 JSON 的測試用 LLM 替身。"""

    name = "groq"
    model = "fake-llm-1"

    def __init__(self, responses: list[dict]) -> None:
        self._responses = responses
        self.calls: list[tuple[str, str]] = []

    def generate_json(self, system: str, user: str) -> GenResult:
        idx = min(len(self.calls), len(self._responses) - 1)
        self.calls.append((system, user))
        raw = json.dumps(self._responses[idx], ensure_ascii=False)
        return GenResult(
            raw_text=raw,
            cleaned_json_text=raw,
            provider=self.name,
            model=self.model,
            usage=TokenUsage(input_tokens=300, output_tokens=150, total_tokens=450),
            elapsed_sec=0.05,
        )


def test_strategies_registry_includes_both_versions() -> None:
    assert "gap_diagnosis_v0" in list_strategies()
    assert "topic_generic_v0" in list_strategies()

    hit = Hit(
        chunk_id="scm-2026f:c06:s023",
        score=0.72,
        text="Decision tree slide",
        metadata={"chapter_no": 6, "slide_no": 23, "section": "6.5 Decision trees"},
    )
    b_gap = build_strategy_prompt(
        "gap_diagnosis_v0",
        course_name="供應鏈管理",
        question="怎麼比較？",
        known_concepts="",
        answer="我的初探答案",
        hits=[hit],
        teacher_only_snippets=[],
        layers=3,
    )
    assert "我的初探答案" in b_gap.user

    b_gen = build_strategy_prompt(
        "topic_generic_v0",
        course_name="供應鏈管理",
        question="怎麼比較？",
        known_concepts="",
        answer="我的初探答案",
        hits=[hit],
        teacher_only_snippets=[],
        layers=3,
    )
    assert "我的初探答案" not in b_gen.user


def test_citation_whitelist_and_leak_detector() -> None:
    hit = Hit(
        chunk_id="scm-2026f:c06:s007",
        score=0.65,
        text="Offshoring blank table",
        metadata={"chapter_no": 6, "slide_no": 7, "section": "6.2 Offshoring"},
    )
    filtered = filter_and_enrich_citations(
        ["scm-2026f:c06:s007", "scm-2026f:c99:s999", "scm-2026f:c06:s007"],
        {"scm-2026f:c06:s007": hit},
    )
    assert len(filtered) == 1
    assert filtered[0]["label"] == "第 6 章，投影片 7"
    assert filtered[0]["chunk_id"] == "scm-2026f:c06:s007"

    leaked, matched = detect_teacher_only_leak(
        ["離岸生產通常會導致 Increased returns likely，請再想想。"],
        ["Increased returns likely", "Higher hidden costs"],
    )
    assert leaked is True
    assert "Increased returns likely" in matched

    clean, _ = detect_teacher_only_leak(
        ["試著從前置時間變長的角度，思考退貨與庫存管理會面臨哪些挑戰？"],
        ["Increased returns likely", "Higher hidden costs"],
    )
    assert clean is False


def test_leak_retry_and_demo_cache(tmp_path: Path) -> None:
    clear_index_cache()
    _setup_course_with_phase0(tmp_path)
    emb = KeywordFakeEmbedder()
    cfg = DemoConfig(
        embedding=EmbeddingConfig(model="fake-bge-m3"),
        retrieval=RetrievalConfig(top_k=3, min_score=0.2),
        generation=GenerationConfig(
            provider="groq",
            model="fake-llm-1",
            retry_on_leak=1,
            demo_cache=True,
        ),
    )
    build_course_index(course_id="scm-2026f", project_root=tmp_path, demo_config=cfg, embedder=emb)

    # 第一次回覆故意洩漏隱藏答案，第二次重試修正為安全引導
    llm = ScriptedLLMProvider(
        [
            {
                "coverage": "full",
                "diagnosis": {"understood": [], "gaps": ["未考慮離岸影響"]},
                "hints": [
                    {"level": 1, "text": "想想 Increased returns likely 會怎樣", "citations": ["scm-2026f:c06:s007"]},
                    {"level": 2, "text": "第二步思考", "citations": ["scm-2026f:c06:s007"]},
                    {"level": 3, "text": "第三步思考", "citations": ["scm-2026f:c06:s007"]},
                ],
            },
            {
                "coverage": "full",
                "diagnosis": {"understood": [], "gaps": ["未考慮離岸影響"]},
                "hints": [
                    {"level": 1, "text": "從供應鏈變長的角度，哪些營運環節可能受影響？", "citations": ["scm-2026f:c06:s007", "fake:c99:s999"]},
                    {"level": 2, "text": "試著比較採購批量與庫存之間的連動關係。", "citations": ["scm-2026f:c06:s007"]},
                    {"level": 3, "text": "請列出三個構面並逐一推論其變化方向。", "citations": ["scm-2026f:c06:s007"]},
                ],
            },
        ]
    )

    res1 = generate_hints(
        course_id="scm-2026f",
        question="offshoring 有什麼影響？",
        answer="我不太確定，可能都會有影響喔。",
        include_debug=True,
        project_root=tmp_path,
        demo_config=cfg,
        embedder=emb,
        llm_provider=llm,
    )
    assert len(llm.calls) == 2  # 因第一次洩漏而自動重試一次
    body1 = res1["response"]
    assert body1["meta"]["flags"] == []
    assert body1["meta"]["cached"] is False
    # 偽造的 fake:c99:s999 必須被伺服器端白名單丟棄
    assert len(body1["hints"][0]["citations"]) == 1
    assert body1["hints"][0]["citations"][0]["chunk_id"] == "scm-2026f:c06:s007"

    # 第二次相同輸入應直接命中示範快取，不呼叫 LLM
    res2 = generate_hints(
        course_id="scm-2026f",
        question="offshoring 有什麼影響？",
        answer="我不太確定，可能都會有影響喔。",
        project_root=tmp_path,
        demo_config=cfg,
        embedder=emb,
        llm_provider=llm,
    )
    assert len(llm.calls) == 2
    assert res2["response"]["meta"]["cached"] is True
