"""SPEC_demo 步驟 4 FastAPI 驗收測試（以模擬替身取代 LLM 與向量模型）。"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from gcla_kb.api.app import create_app
from gcla_kb.demo_config import DemoConfig, EmbeddingConfig, GenerationConfig, RetrievalConfig
from gcla_kb.index.builder import build_course_index
from gcla_kb.retrieve.retriever import clear_index_cache
from tests.test_gen import ScriptedLLMProvider
from tests.test_index_and_retrieve import KeywordFakeEmbedder, _setup_course_with_phase0


def _build_test_client(tmp_path: Path, llm: ScriptedLLMProvider) -> TestClient:
    clear_index_cache()
    _setup_course_with_phase0(tmp_path)
    (tmp_path / "web").mkdir(exist_ok=True)
    (tmp_path / "web" / "index.html").write_text("<html><body>GCLA OK</body></html>", encoding="utf-8")

    emb = KeywordFakeEmbedder()
    cfg = DemoConfig(
        embedding=EmbeddingConfig(model="fake-bge-m3"),
        retrieval=RetrievalConfig(top_k=3, min_score=0.5),
        generation=GenerationConfig(provider="groq", model="fake-llm-1", demo_cache=False),
    )
    build_course_index(course_id="scm-2026f", project_root=tmp_path, demo_config=cfg, embedder=emb)

    app = create_app(
        project_root=tmp_path,
        demo_config=cfg,
        embedder=emb,
        llm_provider=llm,
    )
    return TestClient(app)


def test_api_endpoints_validation_out_of_scope_and_logging(
    tmp_path: Path, monkeypatch
) -> None:
    fake_secret = "gsk_SUPER_SECRET_TEST_KEY_9999"
    monkeypatch.setenv("GROQ_API_KEY", fake_secret)

    llm = ScriptedLLMProvider(
        [
            {
                "coverage": "full",
                "diagnosis": {"understood": ["知道租約差異"], "gaps": ["未考量不確定性"]},
                "hints": [
                    {"level": 1, "text": "思考需求變動時會發生什麼？", "citations": ["scm-2026f:c06:s023"]},
                    {"level": 2, "text": "試著畫出不同情境的分支。", "citations": ["scm-2026f:c06:s023"]},
                    {"level": 3, "text": "將各情境折現為 NPV 比較看看。", "citations": ["scm-2026f:c06:s023"]},
                ],
            }
        ]
    )
    client = _build_test_client(tmp_path, llm)

    # 1. health 與 courses
    assert client.get("/api/health").json() == {"ok": True}
    courses = client.get("/api/courses").json()
    assert len(courses) == 1
    assert courses[0]["course_id"] == "scm-2026f"
    assert courses[0]["course_name"] == "供應鏈管理"

    # 2. 無效 course_id -> 404
    r_bad_course = client.post(
        "/api/hints",
        json={
            "course_id": "non-existent",
            "question": "決策樹怎麼用來評估？",
            "answer": "我覺得可以用來畫圖比較各個方案。",
        },
    )
    assert r_bad_course.status_code in (404, 422)

    # 3. answer 太短 (< 10 字) -> 422
    r_short = client.post(
        "/api/hints",
        json={
            "course_id": "scm-2026f",
            "question": "決策樹怎麼用來評估？",
            "answer": "太短了",
        },
    )
    assert r_short.status_code == 422

    # 4. 教材外問題 -> coverage="none"、hints 空、且 LLM 替身未被呼叫！
    r_oos = client.post(
        "/api/hints",
        json={
            "course_id": "scm-2026f",
            "question": "火星氣候與大氣組成是什麼？",
            "answer": "我覺得火星大氣主要是二氧化碳組成的。",
        },
    )
    assert r_oos.status_code == 200
    oos_body = r_oos.json()
    assert oos_body["coverage"] == "none"
    assert oos_body["hints"] == []
    assert len(llm.calls) == 0

    # 5. 正常案例 -> 3 層引導、有效出處、events.jsonl 寫入並含 strategy_version
    r_ok = client.post(
        "/api/hints",
        json={
            "course_id": "scm-2026f",
            "question": "決策樹 decision tree 如何搭配 NPV？",
            "answer": "我想應該是用決策樹把不同情況列出來比較。",
            "student_id": "s11234567",
            "session_id": "sess-1",
            "include_debug": True,
        },
    )
    assert r_ok.status_code == 200
    ok_body = r_ok.json()
    assert len(ok_body["hints"]) == 3
    assert ok_body["hints"][0]["citations"][0]["label"] == "第 6 章，投影片 23"
    assert ok_body["meta"]["strategy_version"] == "gap_diagnosis_v0"
    assert ok_body["debug"] is not None
    assert len(llm.calls) == 1

    # 6. POST /api/log -> 寫入 learning_log.jsonl
    r_log = client.post(
        "/api/log",
        json={
            "course_id": "scm-2026f",
            "course_name": "供應鏈管理",
            "student_id": "s11234567",
            "session_id": "sess-1",
            "request_id": ok_body["request_id"],
            "question": "決策樹 decision tree 如何搭配 NPV？",
            "initial_answer": "我想應該是用決策樹把不同情況列出來比較。",
            "revised_answer": "加上折現率與機率期望值。",
            "hints_used": 3,
            "hints": ok_body["hints"],
            "reflection": {"wrong": "漏了折現", "learned": "期望值與彈性", "next": ""},
            "strategy_version": "gap_diagnosis_v0",
        },
    )
    assert r_log.status_code == 200

    # 7. 驗證 events.jsonl、learning_log.jsonl 並確保回應與日誌均無金鑰
    events_text = (tmp_path / "logs" / "events.jsonl").read_text(encoding="utf-8")
    learning_text = (tmp_path / "logs" / "learning_log.jsonl").read_text(encoding="utf-8")
    events_rows = [json.loads(x) for x in events_text.splitlines() if x.strip()]
    assert len(events_rows) == 2
    assert events_rows[-1]["strategy_version"] == "gap_diagnosis_v0"

    assert fake_secret not in r_ok.text
    assert fake_secret not in events_text
    assert fake_secret not in learning_text
