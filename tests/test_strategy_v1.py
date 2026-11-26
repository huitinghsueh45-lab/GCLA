"""SPEC_gap_v1 步驟 1 單元測試：v0 prompt 雜湊鎖定、v1 策略註冊、快取隔離與 API 支援。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient

from gcla_kb.api.app import create_app
from gcla_kb.demo_config import DemoConfig, EmbeddingConfig, GenerationConfig, RetrievalConfig
from gcla_kb.gen.engine import generate_hints
from gcla_kb.gen.strategies import build_strategy_prompt, list_strategies
from gcla_kb.index.builder import build_course_index
from gcla_kb.retrieve.retriever import Hit, clear_index_cache
from tests.test_gen import ScriptedLLMProvider
from tests.test_index_and_retrieve import KeywordFakeEmbedder, _setup_course_with_phase0

# 改動前記錄之 gap_diagnosis_v0 system 與 user 提示詞精確 SHA-256，確保 v0 一字未改
EXPECTED_V0_SYSTEM_SHA256 = "abc666fc452d122bf7dbde4d71bbc3e3d9599c0325d4adaf5a0b9790f14bc691"
EXPECTED_V0_USER_SHA256 = "841bae5be978cf27cdc0c616c5190dd040aa3a9a26809e85a7da76a91f466885"


def test_v0_prompt_hash_unchanged_and_v1_uses_identical_user_template() -> None:
    assert "gap_diagnosis_v1" in list_strategies()
    hit = Hit(
        chunk_id="c",
        score=0.7,
        text="t",
        metadata={"chapter_no": 6, "slide_no": 1, "section": "s"},
    )
    b0 = build_strategy_prompt(
        "gap_diagnosis_v0",
        course_name="供應鏈管理",
        question="Q",
        known_concepts="",
        answer="A",
        hits=[hit],
        teacher_only_snippets=[],
        layers=3,
    )
    assert hashlib.sha256(b0.system.encode("utf-8")).hexdigest() == EXPECTED_V0_SYSTEM_SHA256
    assert hashlib.sha256(b0.user.encode("utf-8")).hexdigest() == EXPECTED_V0_USER_SHA256

    b1 = build_strategy_prompt(
        "gap_diagnosis_v1",
        course_name="供應鏈管理",
        question="Q",
        known_concepts="",
        answer="A",
        hits=[hit],
        teacher_only_snippets=[],
        layers=3,
    )
    # v1 user 模板必須與 v0 逐字一致，system 則為附錄 A' 新版
    assert b1.user == b0.user
    assert "addresses_gap" in b1.system
    assert b1.system != b0.system


def test_v0_and_v1_cache_isolation_and_api_addresses_gap(tmp_path: Path) -> None:
    clear_index_cache()
    _setup_course_with_phase0(tmp_path)
    emb = KeywordFakeEmbedder()
    cfg = DemoConfig(
        embedding=EmbeddingConfig(model="fake-bge-m3"),
        retrieval=RetrievalConfig(top_k=3, min_score=0.2),
        generation=GenerationConfig(
            provider="groq",
            model="fake-llm-1",
            strategy="gap_diagnosis_v0",
            demo_cache=True,
        ),
    )
    build_course_index(course_id="scm-2026f", project_root=tmp_path, demo_config=cfg, embedder=emb)

    llm = ScriptedLLMProvider(
        [
            # 第一次呼叫（v0）：沒有 addresses_gap
            {
                "coverage": "full",
                "diagnosis": {"understood": ["知道固定成本"], "gaps": ["忽略不確定性"]},
                "hints": [
                    {"level": 1, "text": "v0 引導 1", "citations": ["scm-2026f:c06:s023"]},
                    {"level": 2, "text": "v0 引導 2", "citations": ["scm-2026f:c06:s023"]},
                    {"level": 3, "text": "v0 引導 3：1. 首先算 NPV", "citations": ["scm-2026f:c06:s023"]},
                ],
            },
            # 第二次呼叫（v1）：含 addresses_gap
            {
                "coverage": "full",
                "diagnosis": {"understood": ["知道固定成本"], "gaps": ["忽略需求不確定性"]},
                "hints": [
                    {"level": 1, "addresses_gap": 1, "text": "除了單價，市場變化會帶來什麼風險？", "citations": ["scm-2026f:c06:s023"]},
                    {"level": 2, "addresses_gap": 1, "text": "需求上下波動時，固定租約與現貨哪個有彈性？", "citations": ["scm-2026f:c06:s023"]},
                    {"level": 3, "addresses_gap": 1, "text": "如果未來需求不如預期，哪種合約能降低閒置風險？", "citations": ["scm-2026f:c06:s023"]},
                ],
            },
        ]
    )

    # 同一輸入先以 v0 跑一次
    r_v0 = generate_hints(
        course_id="scm-2026f",
        question="decision tree 怎麼比較？",
        answer="我覺得簽長約比較划算喔。",
        strategy_override="gap_diagnosis_v0",
        project_root=tmp_path,
        demo_config=cfg,
        embedder=emb,
        llm_provider=llm,
    )
    assert len(llm.calls) == 1
    assert r_v0["response"]["meta"]["strategy_version"] == "gap_diagnosis_v0"
    assert r_v0["response"]["meta"]["cached"] is False
    # v0 即使第 3 層含「1. 首先」，也絕對不得觸發 v1 專屬的 procedural_hint
    assert r_v0["response"]["meta"]["flags"] == []
    assert "addresses_gap" not in r_v0["response"]["hints"][0]

    # 同一輸入再以 v1 跑一次 -> 快取不得命中 v0，必須呼叫 LLM 第 2 次！
    r_v1 = generate_hints(
        course_id="scm-2026f",
        question="decision tree 怎麼比較？",
        answer="我覺得簽長約比較划算喔。",
        strategy_override="gap_diagnosis_v1",
        project_root=tmp_path,
        demo_config=cfg,
        embedder=emb,
        llm_provider=llm,
    )
    assert len(llm.calls) == 2
    assert r_v1["response"]["meta"]["strategy_version"] == "gap_diagnosis_v1"
    assert r_v1["response"]["meta"]["cached"] is False
    assert r_v1["response"]["hints"][0]["addresses_gap"] == 1
    assert r_v1["response"]["meta"]["flags"] == []

    # 透過 FastAPI POST /api/hints 指定 strategy=gap_diagnosis_v1，命中 v1 快取並寫入 events.jsonl
    app = create_app(project_root=tmp_path, demo_config=cfg, embedder=emb, llm_provider=llm)
    client = TestClient(app)
    resp = client.post(
        "/api/hints",
        json={
            "course_id": "scm-2026f",
            "question": "decision tree 怎麼比較？",
            "answer": "我覺得簽長約比較划算喔。",
            "strategy": "gap_diagnosis_v1",
            "include_debug": True,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["meta"]["strategy_version"] == "gap_diagnosis_v1"
    assert body["meta"]["cached"] is True
    assert body["hints"][0]["addresses_gap"] == 1
    events_row = json.loads((tmp_path / "logs" / "events.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert events_row["strategy_version"] == "gap_diagnosis_v1"
    assert events_row["hints"][0]["addresses_gap"] == 1
