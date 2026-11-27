"""SPEC_demo 步驟 3：引導生成核心管線（檢索 -> 門檻判斷 -> LLM 生成 -> 後處理 -> 快取）。"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from gcla_kb.demo_config import DemoConfig, load_demo_config
from gcla_kb.gen.cache import DemoResponseCache, make_demo_cache_key
from gcla_kb.gen.postprocess import (
    DEFAULT_LEAK_OVERLAP_THRESHOLD,
    OUT_OF_SCOPE_MESSAGE,
    RawLLMHintResponse,
    detect_teacher_only_leak,
    evaluate_v1_soft_flags,
    filter_and_enrich_citations,
    format_citation_label,
)
from gcla_kb.gen.providers import LLMProvider, create_llm_provider
from gcla_kb.gen.strategies import build_strategy_prompt
from gcla_kb.index.embedder import TextEmbedder
from gcla_kb.phase0.config import DEFAULT_PROJECT_ROOT, load_course_config
from gcla_kb.phase0.schemas import TokenUsage
from gcla_kb.retrieve.retriever import Hit, load_teacher_only_map, retrieve


def build_retrieval_query(
    question: str, answer: str, known_concepts: str = ""
) -> str:
    """組合檢索查詢字串：問題 + 作答 + 已知概念（SPEC_demo 第 2 節）。"""
    parts = [p.strip() for p in (question, answer, known_concepts) if p and p.strip()]
    return "\n".join(parts)


def generate_hints(
    *,
    course_id: str,
    question: str,
    answer: str,
    known_concepts: str = "",
    student_id: str | None = None,
    session_id: str | None = None,
    strategy_override: str | None = None,
    include_debug: bool = False,
    project_root: Path | None = None,
    demo_config: DemoConfig | None = None,
    embedder: TextEmbedder | None = None,
    llm_provider: LLMProvider | None = None,
    use_cache: bool | None = None,
    neighbor_window_override: int | None = None,
) -> dict[str, Any]:
    """執行完整引導生成流程，回傳符合 POST /api/hints 契約與事件日誌所需的結果字典。"""
    t0 = time.perf_counter()
    root = project_root or DEFAULT_PROJECT_ROOT
    cfg = demo_config or load_demo_config(root / "config" / "demo.yaml")
    course_cfg = load_course_config(course_id, project_root=root)

    request_id = str(uuid.uuid4())
    resolved_session_id = session_id or str(uuid.uuid4())
    layers = int(course_cfg.hint_config.layers or 3)
    strategy_version = (strategy_override or cfg.generation.strategy).strip()
    temperature = (
        course_cfg.hint_config.temperature
        if course_cfg.hint_config.temperature is not None
        else cfg.generation.temperature
    )
    provider_name = (
        llm_provider.name
        if llm_provider is not None
        else (course_cfg.hint_config.llm_provider or cfg.generation.provider)
    )
    model_name = llm_provider.model if llm_provider is not None else cfg.generation.model
    cache_enabled = cfg.generation.demo_cache if use_cache is None else use_cache

    logs_dir = root / cfg.paths.logs_dir
    demo_cache = DemoResponseCache(logs_dir / "demo_cache.jsonl") if cache_enabled else None

    cache_key = make_demo_cache_key(
        course_id=course_id,
        strategy_version=strategy_version,
        provider=provider_name,
        model=model_name,
        question=question,
        answer=answer,
        known_concepts=known_concepts,
    )

    # 1. 檢查示範快取
    if demo_cache is not None:
        cached = demo_cache.get(cache_key)
        if cached is not None:
            cached["request_id"] = request_id
            cached["session_id"] = resolved_session_id
            cached["meta"]["cached"] = True
            if not include_debug:
                cached["debug"] = None
            return {
                "response": cached,
                "internal": {
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "usage": TokenUsage().model_dump(),
                    "retrieved": cached.get("_retrieved_log", []),
                    "diagnosis": cached.get("_diagnosis_log", {"understood": [], "gaps": []}),
                    "cached": True,
                },
            }

    # 2. 向量檢索（只檢索學生可見索引）
    query_text = build_retrieval_query(question, answer, known_concepts)
    effective_neighbor_window = (
        cfg.retrieval.neighbor_window
        if neighbor_window_override is None
        else neighbor_window_override
    )
    hits: list[Hit] = retrieve(
        course_id=course_id,
        query=query_text,
        top_k=cfg.retrieval.top_k,
        neighbor_window=effective_neighbor_window,
        project_root=root,
        demo_config=cfg,
        embedder=embedder,
    )
    hit_map = {h.chunk_id: h for h in hits}
    retrieved_summary = [
        {
            "chunk_id": h.chunk_id,
            "label": format_citation_label(
                h.metadata.get("chapter_no"), h.metadata.get("slide_no")
            ),
            "section": h.metadata.get("section") or h.metadata.get("chapter_title") or "",
            "score": h.score,
        }
        for h in hits
    ]

    # 3. 教材外門檻檢查（分數低於 min_score -> 不呼叫 LLM！）
    min_score = cfg.retrieval.min_score
    if not hits or (min_score is not None and hits[0].score < min_score):
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        debug_payload = (
            {
                "diagnosis": {"understood": [], "gaps": []},
                "retrieved": retrieved_summary,
            }
            if include_debug
            else None
        )
        resp_body: dict[str, Any] = {
            "request_id": request_id,
            "session_id": resolved_session_id,
            "coverage": "none",
            "message": OUT_OF_SCOPE_MESSAGE,
            "hints": [],
            "meta": {
                "strategy_version": strategy_version,
                "provider": provider_name,
                "model": model_name,
                "temperature": temperature,
                "layers": layers,
                "attempts": 0,
                "cached": False,
                "flags": [],
            },
            "debug": debug_payload,
        }
        return {
            "response": resp_body,
            "internal": {
                "latency_ms": latency_ms,
                "usage": TokenUsage().model_dump(),
                "retrieved": [{"chunk_id": h.chunk_id, "score": h.score} for h in hits],
                "diagnosis": {"understood": [], "gaps": []},
                "cached": False,
            },
        }

    # 4. 載入命中投影片對應之 teacher_only 片段（僅供 LLM 判斷對錯與洩漏檢查，絕不出現在學生端）
    teacher_only_map = load_teacher_only_map(course_id, project_root=root)
    teacher_only_snippets: list[str] = []
    for h in hits:
        teacher_only_snippets.extend(teacher_only_map.get(h.chunk_id, []))

    strat_opt = cfg.generation.strategy_configs.get(strategy_version)
    active_llm = llm_provider or create_llm_provider(
        cfg.generation,
        provider_override=provider_name,
        temperature_override=temperature,
        max_output_tokens_override=(
            strat_opt.max_output_tokens if strat_opt is not None else None
        ),
        reasoning_effort_override=(
            strat_opt.reasoning_effort if strat_opt is not None else None
        ),
        project_root=root,
    )

    total_in = 0
    total_out = 0
    total_tok = 0
    saw_usage = False
    flags: list[str] = []

    parsed: RawLLMHintResponse | None = None
    final_hints: list[dict[str, Any]] = []
    final_diagnosis: dict[str, list[str]] = {"understood": [], "gaps": []}
    final_coverage = "partial"

    max_attempts = 1 + max(cfg.generation.retry_on_leak, 1)
    strict_retry = False
    leak_retries_used = 0
    layer_retries_used = 0
    attempts = 0

    for _attempt in range(max_attempts):
        attempts += 1
        bundle = build_strategy_prompt(
            strategy_version,
            course_name=course_cfg.course_name,
            question=question,
            known_concepts=known_concepts,
            answer=answer,
            hits=hits,
            teacher_only_snippets=teacher_only_snippets,
            layers=layers,
            strict_no_leak_retry=strict_retry,
        )
        gen_res = active_llm.generate_json(bundle.system, bundle.user)
        if gen_res.usage.input_tokens is not None:
            total_in += gen_res.usage.input_tokens
            saw_usage = True
        if gen_res.usage.output_tokens is not None:
            total_out += gen_res.usage.output_tokens
            saw_usage = True
        if gen_res.usage.total_tokens is not None:
            total_tok += gen_res.usage.total_tokens
            saw_usage = True

        try:
            data = json.loads(gen_res.cleaned_json_text)
            parsed = RawLLMHintResponse.model_validate(data)
        except Exception:
            if layer_retries_used < 1:
                layer_retries_used += 1
                continue
            raise RuntimeError("模型回應格式無法解析為有效引導 JSON，請稍後再試。")

        # 層數檢查（若 coverage != "none" 且不足 layers 層，重試一次）
        if parsed.coverage != "none" and len(parsed.hints) < layers:
            if layer_retries_used < 1:
                layer_retries_used += 1
                continue
            flags.append("insufficient_layers")

        # 整理並過濾出處白名單
        processed_hints: list[dict[str, Any]] = []
        for idx, h_item in enumerate(parsed.hints[:layers], start=1):
            valid_cits = filter_and_enrich_citations(h_item.citations, hit_map)
            hint_dict: dict[str, Any] = {
                "level": idx,
                "text": h_item.text.strip(),
                "citations": valid_cits,
            }
            if (
                strategy_version in {"gap_diagnosis_v1", "gap_diagnosis_v1_1"}
                or h_item.addresses_gap is not None
            ):
                hint_dict["addresses_gap"] = h_item.addresses_gap
            processed_hints.append(hint_dict)

        # 伺服器端 teacher_only 洩漏檢查
        leaked, _matched = detect_teacher_only_leak(
            [h["text"] for h in processed_hints],
            teacher_only_snippets,
            overlap_threshold=DEFAULT_LEAK_OVERLAP_THRESHOLD,
        )
        if leaked:
            if leak_retries_used < cfg.generation.retry_on_leak:
                leak_retries_used += 1
                strict_retry = True
                continue
            flags.append("leak_suspected")

        final_hints = processed_hints
        final_diagnosis = parsed.diagnosis.model_dump()
        final_coverage = parsed.coverage
        break

    if parsed is None:
        raise RuntimeError("無法產生有效引導結果。")

    # 若 LLM 自行判斷教材完全無關（coverage == "none"）
    message: str | None = None
    if final_coverage == "none":
        final_hints = []
        message = OUT_OF_SCOPE_MESSAGE

    # 僅 v1 / v1_1 啟用軟性品質標記（只記錄至 meta.flags，不重試，不更動 v0 路徑）
    if strategy_version in {"gap_diagnosis_v1", "gap_diagnosis_v1_1"}:
        soft_flags = evaluate_v1_soft_flags(
            coverage=final_coverage,
            question=question,
            gaps=final_diagnosis.get("gaps", []),
            hints=final_hints,
        )
        flags.extend(soft_flags)

    # 去重旗標
    flags = list(dict.fromkeys(flags))

    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    usage_dict = TokenUsage(
        input_tokens=total_in if saw_usage else None,
        output_tokens=total_out if saw_usage else None,
        total_tokens=total_tok if saw_usage else None,
    ).model_dump()

    debug_full = {
        "diagnosis": final_diagnosis,
        "retrieved": retrieved_summary,
    }
    response_body: dict[str, Any] = {
        "request_id": request_id,
        "session_id": resolved_session_id,
        "coverage": final_coverage,
        "message": message,
        "hints": final_hints,
        "meta": {
            "strategy_version": strategy_version,
            "provider": active_llm.name,
            "model": active_llm.model,
            "temperature": temperature,
            "layers": layers,
            "attempts": attempts,
            "cached": False,
            "flags": flags,
        },
        "debug": debug_full if include_debug else None,
    }

    # 僅在無異常旗標、非教材外、完整層數且每層具合法出處時寫入示範快取
    if (
        demo_cache is not None
        and not flags
        and final_coverage != "none"
        and len(final_hints) == layers
        and all(h.get("citations") for h in final_hints)
    ):
        to_cache = dict(response_body)
        to_cache["debug"] = debug_full
        to_cache["_retrieved_log"] = [
            {"chunk_id": h.chunk_id, "score": h.score} for h in hits
        ]
        to_cache["_diagnosis_log"] = final_diagnosis
        demo_cache.put(cache_key, to_cache)

    return {
        "response": response_body,
        "internal": {
            "latency_ms": latency_ms,
            "usage": usage_dict,
            "retrieved": [{"chunk_id": h.chunk_id, "score": h.score} for h in hits],
            "diagnosis": final_diagnosis,
            "cached": False,
        },
    }
