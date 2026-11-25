"""SPEC_demo 步驟 4：FastAPI 後端服務（同時提供 API 與靜態前端 web/index.html）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator

from gcla_kb.api.logging_store import log_event, log_learning_entry
from gcla_kb.demo_config import (
    DemoConfig,
    list_active_indexed_courses,
    load_demo_config,
)
from gcla_kb.gen.engine import generate_hints
from gcla_kb.gen.providers import LLMProvider
from gcla_kb.index.embedder import TextEmbedder
from gcla_kb.phase0.config import DEFAULT_PROJECT_ROOT, load_course_config


class HintsRequest(BaseModel):
    course_id: str = Field(..., min_length=1, max_length=64)
    question: str = Field(..., max_length=2000)
    known_concepts: str = Field(default="", max_length=2000)
    answer: str = Field(..., max_length=4000)
    student_id: str | None = Field(default=None, max_length=128)
    session_id: str | None = Field(default=None, max_length=128)
    strategy: str | None = Field(default=None, max_length=64)
    include_debug: bool = False

    @field_validator("question")
    @classmethod
    def _validate_question(cls, v: str) -> str:
        s = v.strip()
        if len(s) < 5:
            raise ValueError("問題內容至少須 5 個字")
        return s

    @field_validator("answer")
    @classmethod
    def _validate_answer(cls, v: str) -> str:
        s = v.strip()
        if len(s) < 10:
            raise ValueError("初探作答至少須 10 個字")
        return s


class ReflectionPayload(BaseModel):
    wrong: str = Field(default="", max_length=4000)
    learned: str = Field(default="", max_length=4000)
    next: str = Field(default="", max_length=4000)


class LearningLogRequest(BaseModel):
    course_id: str = Field(..., min_length=1, max_length=64)
    course_name: str = Field(default="", max_length=200)
    student_id: str | None = Field(default=None, max_length=128)
    session_id: str | None = Field(default=None, max_length=128)
    request_id: str | None = Field(default=None, max_length=128)
    question: str = Field(..., max_length=2000)
    initial_answer: str = Field(default="", max_length=4000)
    revised_answer: str = Field(default="", max_length=4000)
    hints_used: int = Field(default=0, ge=0)
    hints: list[dict[str, Any]] = Field(default_factory=list)
    reflection: ReflectionPayload = Field(default_factory=ReflectionPayload)
    strategy_version: str | None = Field(default=None, max_length=64)


def create_app(
    *,
    project_root: Path | None = None,
    demo_config: DemoConfig | None = None,
    embedder: TextEmbedder | None = None,
    llm_provider: LLMProvider | None = None,
) -> FastAPI:
    """建立 FastAPI 應用程式實例（支援測試注入假模型與暫存目錄）。"""
    root = project_root or DEFAULT_PROJECT_ROOT

    application = FastAPI(
        title="GCLA 學習引導系統示範 API",
        version="0.1.0",
        docs_url="/api/docs",
        redoc_url=None,
    )

    def _get_cfg() -> DemoConfig:
        return demo_config or load_demo_config(root / "config" / "demo.yaml")

    @application.exception_handler(RequestValidationError)
    async def _validation_exc_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        msgs = [err.get("msg", "欄位格式不符") for err in exc.errors()]
        return JSONResponse(
            status_code=422,
            content={"error": "validation_error", "detail": "；".join(msgs)},
        )

    @application.exception_handler(HTTPException)
    async def _http_exc_handler(
        _request: Request, exc: HTTPException
    ) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "請求處理失敗"
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": f"http_{exc.status_code}", "detail": detail},
        )

    @application.exception_handler(Exception)
    async def _generic_exc_handler(
        _request: Request, _exc: Exception
    ) -> JSONResponse:
        # 絕不回傳堆疊、本機路徑或金鑰資訊
        return JSONResponse(
            status_code=500,
            content={
                "error": "internal_error",
                "detail": "伺服器產生引導時發生暫時性錯誤，請稍後重試。",
            },
        )

    @application.get("/", include_in_schema=False)
    def serve_frontend() -> FileResponse:
        index_html = root / "web" / "index.html"
        if not index_html.exists():
            raise HTTPException(status_code=404, detail="找不到前端頁面 web/index.html")
        return FileResponse(index_html, media_type="text/html; charset=utf-8")

    @application.get("/api/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @application.get("/api/courses")
    def get_courses() -> list[dict[str, Any]]:
        return list_active_indexed_courses(project_root=root)

    @application.post("/api/hints")
    def post_hints(req: HintsRequest) -> dict[str, Any]:
        cfg = _get_cfg()

        # 驗證課程存在、狀態為 active 且已有索引
        try:
            course_cfg = load_course_config(req.course_id, project_root=root)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail=f"找不到有效課程：{req.course_id}")

        if course_cfg.status != "active":
            raise HTTPException(status_code=422, detail=f"課程 {req.course_id} 目前未開放")

        faiss_path = root / "courses" / req.course_id / "index" / "vector" / "faiss.index"
        if not faiss_path.exists():
            raise HTTPException(status_code=404, detail=f"課程 {req.course_id} 尚未建置向量索引")

        try:
            result = generate_hints(
                course_id=req.course_id,
                question=req.question,
                answer=req.answer,
                known_concepts=req.known_concepts,
                student_id=req.student_id,
                session_id=req.session_id,
                strategy_override=req.strategy,
                include_debug=req.include_debug,
                project_root=root,
                demo_config=cfg,
                embedder=embedder,
                llm_provider=llm_provider,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        resp_body = result["response"]
        internal = result["internal"]
        meta = resp_body["meta"]

        # 寫入 logs/events.jsonl（不寫入 API 金鑰）
        logs_dir = root / cfg.paths.logs_dir
        log_event(
            logs_dir,
            {
                "event": "hints_generated",
                "request_id": resp_body["request_id"],
                "course_id": req.course_id,
                "student_id": req.student_id,
                "session_id": resp_body["session_id"],
                "strategy_version": meta["strategy_version"],
                "provider": meta["provider"],
                "model": meta["model"],
                "temperature": meta["temperature"],
                "retrieved": internal["retrieved"],
                "coverage": resp_body["coverage"],
                "hints": resp_body["hints"],
                "diagnosis": internal["diagnosis"],
                "latency_ms": internal["latency_ms"],
                "usage": internal["usage"],
                "cached": internal["cached"],
                "flags": meta["flags"],
            },
        )
        return resp_body

    @application.post("/api/log")
    def post_log(req: LearningLogRequest) -> dict[str, Any]:
        cfg = _get_cfg()
        logs_dir = root / cfg.paths.logs_dir
        saved = log_learning_entry(
            logs_dir,
            {
                "course_id": req.course_id,
                "course_name": req.course_name,
                "student_id": req.student_id,
                "session_id": req.session_id,
                "request_id": req.request_id,
                "question": req.question,
                "initial_answer": req.initial_answer,
                "revised_answer": req.revised_answer,
                "hints_used": req.hints_used,
                "hints": req.hints,
                "reflection": req.reflection.model_dump(),
                "strategy_version": req.strategy_version,
            },
        )
        return {"ok": True, "ts": saved["ts"]}

    return application


app = create_app()
