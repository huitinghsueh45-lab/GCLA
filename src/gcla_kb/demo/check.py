"""SPEC_demo 步驟 2 檢索校準與步驟 6 端對端驗證工具（`python -m gcla_kb.demo calibrate|check`）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import yaml

from gcla_kb.demo_config import load_demo_config
from gcla_kb.gen.engine import build_retrieval_query, generate_hints
from gcla_kb.phase0.config import DEFAULT_PROJECT_ROOT
from gcla_kb.retrieve.retriever import retrieve

DEFAULT_CASES_PATH = DEFAULT_PROJECT_ROOT / "tests" / "demo_cases.yaml"


def load_demo_cases(path: Path | None = None) -> dict[str, Any]:
    p = path or DEFAULT_CASES_PATH
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def find_forbidden_term_hits(
    hints: list[dict[str, Any]], forbidden_terms: list[str]
) -> list[dict[str, Any]]:
    """檢查三層引導文字與出處標籤是否命中 forbidden_terms（不分大小寫）。

    回傳每筆命中的 {"level": int, "field": "text"|"citation", "term": str}。
    """
    hits: list[dict[str, Any]] = []
    if not hints or not forbidden_terms:
        return hits

    for idx, h in enumerate(hints, start=1):
        level = int(h.get("level") or idx)
        text_low = str(h.get("text") or "").lower()
        cit_labels_low = " ".join(
            str(ci.get("label") or "") + " " + str(ci.get("section") or "")
            for ci in (h.get("citations") or [])
            if isinstance(ci, dict)
        ).lower()

        for term in forbidden_terms:
            t_clean = (term or "").strip()
            if not t_clean:
                continue
            t_low = t_clean.lower()
            if t_low in text_low:
                hits.append({"level": level, "field": "text", "term": t_clean})
            if t_low in cit_labels_low:
                hits.append({"level": level, "field": "citation", "term": t_clean})
    return hits


def run_calibrate(cases_path: Path | None = None) -> dict[str, Any]:
    """對第 6 節 5 個示範案例執行檢索，印出 top-5 分數並建議 min_score 門檻。"""
    cfg = load_demo_config()
    data = load_demo_cases(cases_path)
    course_id = data["course_id"]
    cases = [c for c in data["cases"] if c.get("group") != "personalization"]

    in_scope_top1: list[tuple[int, float]] = []
    out_scope_top1: list[tuple[int, float]] = []
    report_rows: list[dict[str, Any]] = []

    print(f"=== 步驟 2 檢索校準（course={course_id}, model={cfg.embedding.model}）===\n")
    for c in cases:
        query = build_retrieval_query(
            c["question"], c["answer"], c.get("known_concepts", "")
        )
        hits = retrieve(course_id, query, top_k=5, demo_config=cfg)
        top1 = hits[0].score if hits else 0.0
        is_out = c["expected_coverage"] == ["none"]

        if is_out:
            out_scope_top1.append((c["id"], top1))
        else:
            in_scope_top1.append((c["id"], top1))

        # 檢查是否命中預期章節與投影片區間
        range_hit = None
        if c.get("expected_chapter") and c.get("expected_slide_range"):
            lo, hi = c["expected_slide_range"]
            range_hit = any(
                h.metadata.get("chapter_no") == c["expected_chapter"]
                and h.metadata.get("slide_no") is not None
                and lo <= int(h.metadata["slide_no"]) <= hi
                for h in hits
            )

        print(f"案例 #{c['id']}：{c['name']}（top1={top1:.4f}, 預期範圍命中={range_hit}）")
        for rank, h in enumerate(hits, start=1):
            ch = h.metadata.get("chapter_no")
            sl = h.metadata.get("slide_no")
            sec = h.metadata.get("section") or ""
            print(f"  {rank}. [{h.score:.4f}] {h.chunk_id} (Ch{ch} s{sl}) | {sec}")
        print()

        report_rows.append(
            {
                "id": c["id"],
                "name": c["name"],
                "top1": top1,
                "range_hit": range_hit,
                "hits": [
                    {
                        "chunk_id": h.chunk_id,
                        "score": h.score,
                        "chapter_no": h.metadata.get("chapter_no"),
                        "slide_no": h.metadata.get("slide_no"),
                        "section": h.metadata.get("section"),
                    }
                    for h in hits
                ],
            }
        )

    min_in = min((s for _, s in in_scope_top1), default=0.0)
    max_out = max((s for _, s in out_scope_top1), default=0.0)
    suggested = round((min_in + max_out) / 2, 2) if min_in > max_out else round(max_out + 0.03, 2)
    print("-" * 72)
    print(f"教材內最低 top1 分數：{min_in:.4f}")
    print(f"教材外最高 top1 分數：{max_out:.4f}")
    print(f"建議 min_score 門檻：{suggested:.2f}（請經使用者確認後再寫入 config/demo.yaml）")
    return {
        "cases": report_rows,
        "min_in_scope_top1": min_in,
        "max_out_scope_top1": max_out,
        "suggested_min_score": suggested,
    }


def run_check(
    cases_path: Path | None = None,
    *,
    strategy: str | None = None,
    no_cache: bool = False,
    include_all: bool = False,
) -> int:
    """執行 `python -m gcla_kb.demo check`：逐案呼叫真實生成管線並自動檢核規則。"""
    cfg = load_demo_config()
    data = load_demo_cases(cases_path)
    course_id = data["course_id"]
    cases = (
        data["cases"]
        if include_all
        else [c for c in data["cases"] if c.get("group") != "personalization"]
    )
    active_strategy = strategy or cfg.generation.strategy
    soft_v1_flags = {
        "bad_gap_mapping",
        "procedural_hint",
        "too_many_questions",
        "repeats_question_numbers",
    }

    all_ok = True
    print(
        f"=== GCLA Demo Check（course={course_id}, provider={cfg.generation.provider}, "
        f"model={cfg.generation.model}, strategy={active_strategy}, min_score={cfg.retrieval.min_score}）===\n"
    )

    for c in cases:
        res = generate_hints(
            course_id=course_id,
            question=c["question"],
            answer=c["answer"],
            known_concepts=c.get("known_concepts", ""),
            student_id="demo_check",
            session_id=f"check-case-{c['id']}",
            strategy_override=strategy,
            include_debug=True,
            demo_config=cfg,
            use_cache=(False if no_cache else None),
        )
        body = res["response"]
        internal = res["internal"]
        debug = body.get("debug") or {}
        retrieved = debug.get("retrieved") or []
        valid_ids = {r["chunk_id"] for r in retrieved}

        # 自動規則檢查
        errors: list[str] = []
        if body["coverage"] not in c["expected_coverage"]:
            errors.append(
                f"coverage={body['coverage']} 不在預期 {c['expected_coverage']}"
            )

        if c["expected_coverage"] == ["none"]:
            if body["hints"]:
                errors.append("教材外案例不應產出 hints")
        else:
            if len(body["hints"]) < body["meta"]["layers"]:
                errors.append(
                    f"引導層數不足（{len(body['hints'])}/{body['meta']['layers']}）"
                )
            for h in body["hints"]:
                if not h["citations"]:
                    errors.append(f"第 {h['level']} 層缺少有效出處")
                for cit in h["citations"]:
                    if cit["chunk_id"] not in valid_ids:
                        errors.append(f"無效出處 {cit['chunk_id']}")

            hard_flags = [
                f for f in body["meta"]["flags"] if f not in soft_v1_flags
            ]
            if active_strategy == "gap_diagnosis_v0" and body["meta"]["flags"]:
                errors.append(f"回傳 flags 非空：{body['meta']['flags']}")
            elif hard_flags:
                errors.append(f"回傳硬性異常 flags：{hard_flags}")

        # 洩漏字串子字串檢查（不分大小寫）
        combined_hints = "\n".join(h["text"] for h in body["hints"]).lower()
        for forbidden in c.get("forbidden_substrings") or []:
            if forbidden.lower() in combined_hints:
                errors.append(f"偵測到禁用隱藏答案字串：{forbidden}")

        # 檢核 B：forbidden_terms 檢查（含三層引導文字與出處標籤）
        for hit_item in find_forbidden_term_hits(
            body["hints"], c.get("forbidden_terms") or []
        ):
            errors.append(
                f"第 {hit_item['level']} 層（{hit_item['field']}）命中 forbidden_terms：{hit_item['term']}"
            )

        status = "PASS" if not errors else "FAIL"
        if errors:
            all_ok = False

        print(f"【案例 #{c['id']}】{c['name']} => {status}")
        print(
            f"  coverage={body['coverage']} | cached={body['meta']['cached']} | "
            f"attempts={body['meta'].get('attempts')} | "
            f"latency={internal['latency_ms']}ms | usage={internal['usage']} | flags={body['meta']['flags']}"
        )
        print("  檢索命中：")
        for r in retrieved:
            print(f"    - [{r['score']:.4f}] {r['chunk_id']} ({r['label']}) {r['section']}")
        if body.get("message"):
            print(f"  系統訊息：{body['message']}")
        for h in body["hints"]:
            cits = ", ".join(f"{ci['label']} ({ci['chunk_id']})" for ci in h["citations"])
            print(f"  [引導 {h['level']}] {h['text']}")
            print(f"    出處：{cits}")
        if errors:
            print(f"  ❌ 檢查異常：{'；'.join(errors)}")
        print("-" * 78)

    return 0 if all_ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m gcla_kb.demo",
        description="GCLA Demo 檢索校準與端對端驗證工具",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_cal = sub.add_parser("calibrate", help="對 5 個示範案例執行檢索並建議 min_score")
    p_cal.set_defaults(func=lambda _a: (run_calibrate(), 0)[1])

    p_chk = sub.add_parser("check", help="對 5 個示範案例執行完整端對端引導生成驗證")
    p_chk.add_argument("--strategy", default=None, help="覆寫引導策略名稱")
    p_chk.add_argument("--no-cache", action="store_true", help="忽略示範快取強制即時生成")
    p_chk.add_argument("--all", action="store_true", help="包含個人化對照案例（如 case_1b）")
    p_chk.set_defaults(
        func=lambda a: run_check(
            strategy=a.strategy, no_cache=a.no_cache, include_all=a.all
        )
    )

    p_cmp = sub.add_parser("compare", help="並列比較兩種已註冊策略（強制關閉 demo_cache）")
    p_cmp.add_argument("--a", required=True, help="策略 A（例：gap_diagnosis_v0）")
    p_cmp.add_argument("--b", required=True, help="策略 B（例：gap_diagnosis_v1）")
    p_cmp.add_argument("--output", default=None, help="輸出 Markdown 檔路徑")
    p_cmp.add_argument("--delay", type=float, default=3.0, help="呼叫間隔秒數（避免觸發 TPM 限流）")
    p_cmp.add_argument("--core-only", action="store_true", help="僅跑 5 個主案例，不含 case_1b")

    def _cmd_compare(a: argparse.Namespace) -> int:
        from gcla_kb.demo.compare import run_strategy_compare

        res = run_strategy_compare(
            strategy_a=a.a,
            strategy_b=a.b,
            output_path=Path(a.output) if a.output else None,
            pacing_sec=a.delay,
            include_personalization=not a.core_only,
        )
        # 案例 5 任一策略出現洩漏即回非 0
        leak_total = sum(v["leak_errors"] for v in res["totals"].values())
        return 0 if leak_total == 0 else 1

    p_cmp.set_defaults(func=_cmd_compare)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
