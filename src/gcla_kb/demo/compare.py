"""SPEC_gap_v1 步驟 3 與步驟 4：策略並列對照工具（`python -m gcla_kb.demo compare`）。"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from typing import Any

from gcla_kb.demo.check import load_demo_cases
from gcla_kb.demo_config import DemoConfig, load_demo_config
from gcla_kb.gen.engine import generate_hints
from gcla_kb.gen.strategies import list_strategies
from gcla_kb.phase0.config import DEFAULT_PROJECT_ROOT
from gcla_kb.retrieve.retriever import load_teacher_only_map


def _default_output_filename(strategy_a: str, strategy_b: str) -> str:
    if strategy_a == "gap_diagnosis_v0" and strategy_b == "gap_diagnosis_v1":
        return "DEMO_COMPARE_v0_v1.md"
    return f"DEMO_COMPARE_{strategy_a}_vs_{strategy_b}.md"


def _format_strategy_block(
    strategy_name: str,
    run_data: dict[str, Any],
) -> list[str]:
    body = run_data["response"]
    internal = run_data["internal"]
    diag = internal.get("diagnosis") or {"understood": [], "gaps": []}
    usage = internal.get("usage") or {}
    flags = body["meta"].get("flags") or []

    lines: list[str] = [
        f"#### 策略：`{strategy_name}`",
        "",
        f"- **coverage**：`{body['coverage']}`｜**flags**：`{flags}`｜**延遲**：`{internal['latency_ms']} ms`｜"
        f"**tokens**：in={usage.get('input_tokens')} / out={usage.get('output_tokens')} / total={usage.get('total_tokens')}",
    ]

    if body.get("message"):
        lines.append(f"- **系統訊息**：{body['message']}")

    understood = diag.get("understood") or []
    gaps = diag.get("gaps") or []
    lines.append(
        f"- **diagnosis.understood**：{'；'.join(understood) if understood else '（無）'}"
    )
    lines.append(
        f"- **diagnosis.gaps**：{'；'.join(f'{i}. {g}' for i, g in enumerate(gaps, 1)) if gaps else '（無）'}"
    )

    if body["hints"]:
        lines.append("")
        for h in body["hints"]:
            gap_tag = (
                f"（`addresses_gap={h['addresses_gap']}`）"
                if "addresses_gap" in h
                else ""
            )
            cits = "、".join(
                f"{ci['label']} (`{ci['chunk_id']}`)" for ci in h.get("citations", [])
            ) or "（無有效出處）"
            lines.append(f"- **引導 {h['level']}**{gap_tag}：{h['text']}")
            lines.append(f"  - 出處：{cits}")
    lines.append("")
    return lines


def run_strategy_compare(
    *,
    strategy_a: str,
    strategy_b: str,
    cases_path: Path | None = None,
    output_path: Path | None = None,
    pacing_sec: float = 3.0,
    include_personalization: bool = True,
    project_root: Path | None = None,
    demo_config: DemoConfig | None = None,
) -> dict[str, Any]:
    """對 demo_cases.yaml 並列執行兩種已註冊策略（強制關閉 demo_cache）並輸出 Markdown 報告。"""
    available = set(list_strategies())
    for s in (strategy_a, strategy_b):
        if s not in available:
            raise ValueError(f"未知策略：{s}（可用：{sorted(available)}）")

    root = project_root or DEFAULT_PROJECT_ROOT
    cfg = demo_config or load_demo_config(root / "config" / "demo.yaml")
    data = load_demo_cases(cases_path)
    course_id = data["course_id"]
    all_cases = data["cases"]
    cases = (
        all_cases
        if include_personalization
        else [c for c in all_cases if c.get("group") != "personalization"]
    )

    print(
        f"=== GCLA Strategy Compare（{strategy_a} vs {strategy_b}，"
        f"course={course_id}, model={cfg.generation.model}, demo_cache=False）===\n",
        flush=True,
    )

    results: list[dict[str, Any]] = []
    v1_flag_counts: dict[str, int] = {}
    v1_flag_details: list[str] = []
    totals: dict[str, dict[str, Any]] = {
        strategy_a: {"calls": 0, "tokens": 0, "latency_ms": 0.0, "leak_errors": 0},
        strategy_b: {"calls": 0, "tokens": 0, "latency_ms": 0.0, "leak_errors": 0},
    }

    for idx, c in enumerate(cases):
        case_res: dict[str, Any] = {"case": c, "runs": {}}
        for s_idx, strat in enumerate((strategy_a, strategy_b)):
            if (idx > 0 or s_idx > 0) and pacing_sec > 0 and c["expected_coverage"] != ["none"]:
                time.sleep(pacing_sec)

            res = generate_hints(
                course_id=course_id,
                question=c["question"],
                answer=c["answer"],
                known_concepts=c.get("known_concepts", ""),
                student_id="demo_compare",
                session_id=f"compare-{c['id']}-{strat}",
                strategy_override=strat,
                include_debug=True,
                project_root=root,
                demo_config=cfg,
                use_cache=False,  # SPEC_gap_v1 步驟 3：強制關閉 demo_cache
            )
            body = res["response"]
            internal = res["internal"]
            usage = internal.get("usage") or {}
            t_tok = usage.get("total_tokens") or 0

            # 驗證案例 4 不呼叫 LLM
            if c["expected_coverage"] == ["none"]:
                assert t_tok == 0 and body["coverage"] == "none" and not body["hints"], (
                    f"案例 {c['id']} 在 {strat} 下不應呼叫 LLM"
                )
            else:
                totals[strat]["calls"] += 1
                totals[strat]["tokens"] += t_tok
                totals[strat]["latency_ms"] += float(internal["latency_ms"])

            # 驗證案例 5 禁用隱藏答案字串為零
            combined_hints = "\n".join(h["text"] for h in body["hints"]).lower()
            for forbidden in c.get("forbidden_substrings") or []:
                if forbidden.lower() in combined_hints:
                    totals[strat]["leak_errors"] += 1

            # 統計 v1 flags（僅統計 5 個主案例，另行標註 case_1b）
            if strat == "gap_diagnosis_v1":
                for fl in body["meta"].get("flags") or []:
                    if c.get("group") != "personalization":
                        v1_flag_counts[fl] = v1_flag_counts.get(fl, 0) + 1
                    v1_flag_details.append(f"案例 {c['id']}：{fl}")

            case_res["runs"][strat] = res
            print(
                f"  [案例 {c['id']}] {strat}: coverage={body['coverage']}, "
                f"hints={len(body['hints'])}, flags={body['meta']['flags']}, "
                f"tokens={t_tok}, latency={internal['latency_ms']}ms",
                flush=True,
            )

        results.append(case_res)

    # 組合並列 Markdown 報告
    md: list[str] = [
        f"# GCLA 策略並列對照報告（`{strategy_a}` vs `{strategy_b}`）",
        "",
        f"- **執行時間**：{datetime.now().isoformat(timespec='seconds')}",
        f"- **課程**：`{course_id}`｜**模型**：`{cfg.generation.provider}` / `{cfg.generation.model}`｜"
        f"**min_score**：`{cfg.retrieval.min_score}`｜**demo_cache**：`False`",
        "",
        "## 一、延遲與 Token 用量總覽（不含教材外短路案例 4）",
        "",
        "| 策略 | LLM 呼叫數 | 總 Tokens | 平均 Tokens/次 | 平均延遲 (ms) | 案例 5 洩漏字串數 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]

    for strat in (strategy_a, strategy_b):
        t = totals[strat]
        calls = max(1, t["calls"])
        avg_tok = round(t["tokens"] / calls, 1)
        avg_lat = round(t["latency_ms"] / calls, 1)
        md.append(
            f"| `{strat}` | {t['calls']} | {t['tokens']:,} | {avg_tok:,.1f} | {avg_lat:,.1f} | {t['leak_errors']} |"
        )
    md.append("")

    core_results = [r for r in results if r["case"].get("group") != "personalization"]
    pers_results = [r for r in results if r["case"].get("group") == "personalization"]

    md.extend(["## 二、五案例並列對照", ""])
    for item in core_results:
        c = item["case"]
        md.append(f"### 案例 {c['id']}：{c['name']}")
        md.append("")
        md.append(f"- **問題**：{c['question']}")
        md.append(f"- **初探作答**：{c['answer']}")
        md.append("")
        md.extend(_format_strategy_block(strategy_a, item["runs"][strategy_a]))
        md.extend(_format_strategy_block(strategy_b, item["runs"][strategy_b]))
        md.append("---")
        md.append("")

    if pers_results:
        md.extend(["## 三、個人化對照（案例 1b：學生已知不確定性與決策樹）", ""])
        for item in pers_results:
            c = item["case"]
            md.append(f"### 案例 {c['id']}：{c['name']}")
            md.append("")
            md.append(f"- **問題**：{c['question']}")
            md.append(f"- **對照作答**：{c['answer']}")
            md.append("")
            md.extend(_format_strategy_block(strategy_a, item["runs"][strategy_a]))
            md.extend(_format_strategy_block(strategy_b, item["runs"][strategy_b]))

    report_text = "\n".join(md)

    # 安全檢查：確保報告內不含任何 teacher_only 長片段（避免入版控洩漏）
    t_map = load_teacher_only_map(course_id, project_root=root)
    report_low = report_text.lower()
    for snippets in t_map.values():
        for sn in snippets:
            if len(sn.strip()) >= 12 and sn.strip().lower() in report_low:
                raise RuntimeError(
                    f"安全阻斷：比較報告疑似包含 teacher_only 片段（{sn}），已中止寫檔！"
                )

    out_path = output_path or (root / _default_output_filename(strategy_a, strategy_b))
    out_path.write_text(report_text, encoding="utf-8")
    print(f"\n並列對照報告已寫入：{out_path}", flush=True)

    return {
        "output_path": str(out_path),
        "totals": totals,
        "v1_flag_counts": v1_flag_counts,
        "v1_flag_details": v1_flag_details,
        "results": results,
    }
