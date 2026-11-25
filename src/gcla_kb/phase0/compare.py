"""Phase 0 步驟 7：供應商比較測試（對照 SPEC_phase0.md 第 6 節七項驗收樣本）。"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from gcla_kb.phase0.config import (
    DEFAULT_PROJECT_ROOT,
    Phase0Config,
    load_course_config,
    load_phase0_config,
)
from gcla_kb.phase0.pdf_parser import parse_pdf
from gcla_kb.phase0.pipeline import (
    build_slide_record,
    load_transcript_cache,
    select_latest_materials,
    slide_image_filename,
    transcribe_slide_with_cache,
)
from gcla_kb.phase0.providers import create_provider
from gcla_kb.phase0.schemas import SlideRecord


@dataclass(frozen=True)
class BenchmarkCase:
    """SPEC_phase0.md 第 6 節單一驗收樣本定義。"""

    item_no: int
    chapter_no: int
    slide_no: int
    label: str
    must_pass: bool
    check_fn: Callable[[SlideRecord], tuple[bool, str]]


def _check_case_1(rec: SlideRecord) -> tuple[bool, str]:
    if rec.error:
        return False, f"呼叫失敗：{rec.error}"
    vis = rec.visible_markdown.lower()
    ok_role = rec.slide_role == "infographic"
    ok_terms = ("bsi" in vis) and ("mckinsey" in vis)
    ok_flagged = len(rec.flags) > 0
    ok = ok_role and ok_terms and ok_flagged
    detail = f"role={rec.slide_role}, BSI={'bsi' in vis}, McKinsey={'mckinsey' in vis}, flags={rec.flags}"
    return ok, detail


def _check_case_2(rec: SlideRecord) -> tuple[bool, str]:
    if rec.error:
        return False, f"呼叫失敗：{rec.error}"
    ok_blank = rec.has_blank_fields is True
    ok_hidden = any("visibility" in h.lower() for h in rec.hidden_text)
    ok = ok_blank and ok_hidden
    detail = f"has_blank_fields={rec.has_blank_fields}, hidden_text={rec.hidden_text[:4]}"
    return ok, detail


def _check_case_3(rec: SlideRecord) -> tuple[bool, str]:
    if rec.error:
        return False, f"呼叫失敗：{rec.error}"
    ok_blank = rec.has_blank_fields is True
    ok_hidden = any(
        ("returns" in h.lower()) or ("hidden costs" in h.lower())
        for h in rec.hidden_text
    )
    ok = ok_blank and ok_hidden
    detail = f"has_blank_fields={rec.has_blank_fields}, hidden_text={rec.hidden_text[:4]}"
    return ok, detail


def _check_case_4(rec: SlideRecord) -> tuple[bool, str]:
    if rec.error:
        return False, f"呼叫失敗：{rec.error}"
    vis = rec.visible_markdown.lower()
    ok_role = rec.slide_role == "infographic"
    ok_toyota = "toyota" in vis
    ok_flagged = len(rec.flags) > 0
    ok = ok_role and ok_toyota and ok_flagged
    detail = f"role={rec.slide_role}, Toyota={ok_toyota}, flags={rec.flags}"
    return ok, detail


def _check_case_5(rec: SlideRecord) -> tuple[bool, str]:
    if rec.error:
        return False, f"呼叫失敗：{rec.error}"
    has_infographic = "infographic" in rec.flags
    has_visible_only = any(f.startswith("visible_only=") for f in rec.flags)
    ok = has_infographic or has_visible_only
    detail = f"role={rec.slide_role}, visible_only_ratio={rec.visible_only_ratio}, flags={rec.flags}"
    return ok, detail


def _check_case_6(rec: SlideRecord) -> tuple[bool, str]:
    if rec.error:
        return False, f"呼叫失敗：{rec.error}"
    forbidden = {"blank_fields", "hidden_in_layer", "infographic"}
    hit = [f for f in rec.flags if f in forbidden]
    ok = len(hit) == 0
    detail = f"role={rec.slide_role}, flags={rec.flags}"
    return ok, detail


def _check_case_7(rec: SlideRecord) -> tuple[bool, str]:
    if rec.error:
        return False, f"呼叫失敗：{rec.error}"
    vis = rec.visible_markdown.lower()
    has_npv = "npv" in vis
    has_formula_parts = any(
        token in vis for token in ("=", "∑", "\\sum", "cf", "1 +", "1+", "c_0", "c0", "cash")
    )
    # 若文字層出現公式走樣跡象，模型應回報 layer_garbled == True
    ok = has_npv and has_formula_parts
    detail = (
        f"has_npv={has_npv}, formula_readable={has_formula_parts}, "
        f"layer_garbled={rec.layer_garbled}, flags={rec.flags}"
    )
    return ok, detail


BENCHMARK_CASES: list[BenchmarkCase] = [
    BenchmarkCase(1, 6, 4, "Ch6 投影片 4（風險與韌性資訊圖）", False, _check_case_1),
    BenchmarkCase(2, 6, 6, "Ch6 投影片 6（4 空白框隱藏答案）★必過", True, _check_case_2),
    BenchmarkCase(3, 6, 7, "Ch6 投影片 7（6 空白框隱藏答案）★必過", True, _check_case_3),
    BenchmarkCase(4, 5, 3, "Ch5 投影片 3（Toyota 資訊圖）", False, _check_case_4),
    BenchmarkCase(5, 5, 5, "Ch5 投影片 5（網路設計核心決策資訊圖）", False, _check_case_5),
    BenchmarkCase(6, 6, 8, "Ch6 投影片 8（純文字一致投影片）", False, _check_case_6),
    BenchmarkCase(7, 6, 21, "Ch6 投影片 21（NPV 公式）", False, _check_case_7),
]


def _load_target_slides(
    materials_dir: Path, cfg: Phase0Config
) -> dict[tuple[int, int], tuple[Path, dict[str, Any]]]:
    """解析最新教材並索引 (chapter_no, slide_no) -> (pdf_path, slide_dict)。"""
    selected_pdfs, _ = select_latest_materials(materials_dir)
    needed_chapters = {c.chapter_no for c in BENCHMARK_CASES}
    index: dict[tuple[int, int], tuple[Path, dict[str, Any]]] = {}

    for pdf_path in selected_pdfs:
        slides = parse_pdf(pdf_path, dpi=cfg.dpi, max_edge=cfg.max_image_edge)
        pdf_chapter = next(
            (s["chapter_no"] for s in slides if s["chapter_no"] is not None),
            None,
        )
        if pdf_chapter not in needed_chapters:
            continue
        for s in slides:
            if s["slide_no"] is not None:
                index[(int(pdf_chapter), int(s["slide_no"]))] = (pdf_path, s)

    return index


def evaluate_provider_verdict(case_results: list[dict[str, Any]]) -> tuple[bool, int, bool]:
    """依 SPEC 第 6 節判定：通過 >= 6 項且必過項（2、3）皆過才算可用。"""
    passed_count = sum(1 for r in case_results if r["passed"])
    must_pass_ok = all(r["passed"] for r in case_results if r["must_pass"])
    usable = (passed_count >= 6) and must_pass_ok
    return usable, passed_count, must_pass_ok


def compare_providers(
    *,
    course_id: str,
    provider_names: list[str],
    project_root: Path | None = None,
    phase0_config: Phase0Config | None = None,
    show_progress: bool = True,
) -> dict[str, Any]:
    """對指定供應商清單執行 SPEC 第 6 節七項驗收樣本比較，並產出 provider_comparison.md。"""
    root = project_root or DEFAULT_PROJECT_ROOT
    cfg = phase0_config or load_phase0_config(root / "config" / "phase0.yaml")
    course_cfg = load_course_config(course_id, project_root=root)

    course_dir = root / "courses" / course_id
    materials_dir = course_dir / "materials"
    output_dir = course_dir / "index" / "phase0"
    images_dir = output_dir / "images"
    transcripts_dir = output_dir / "transcripts"
    images_dir.mkdir(parents=True, exist_ok=True)
    transcripts_dir.mkdir(parents=True, exist_ok=True)

    slide_index = _load_target_slides(materials_dir, cfg)
    missing = [
        f"Ch{c.chapter_no} s{c.slide_no}"
        for c in BENCHMARK_CASES
        if (c.chapter_no, c.slide_no) not in slide_index
    ]
    if missing:
        raise FileNotFoundError(f"驗收樣本缺少投影片：{', '.join(missing)}")

    summary_by_provider: dict[str, dict[str, Any]] = {}

    for pname in provider_names:
        prov = create_provider(pname, cfg, project_root=root)
        t_start = time.perf_counter()
        api_calls = 0
        cache_hits = 0
        in_tok = 0
        out_tok = 0
        tot_tok = 0
        case_results: list[dict[str, Any]] = []

        # 依來源 PDF 分別載入該供應商快取
        caches: dict[str, tuple[Path, dict[str, Any], threading.Lock]] = {}

        if show_progress:
            print(f"\n[Compare] 開始測試供應商：{prov.name}（model={prov.model}）", flush=True)

        for case in BENCHMARK_CASES:
            pdf_path, slide = slide_index[(case.chapter_no, case.slide_no)]
            img_name = slide_image_filename(pdf_path.stem, slide)
            img_path = images_dir / img_name
            if not img_path.exists():
                slide["image"].save(img_path, format="PNG")
            img_rel = img_path.relative_to(course_dir).as_posix()

            if pdf_path.stem not in caches:
                cpath = transcripts_dir / f"{pdf_path.stem}.{prov.name}.jsonl"
                caches[pdf_path.stem] = (
                    cpath,
                    load_transcript_cache(cpath, expected_model=prov.model),
                    threading.Lock(),
                )
            cpath, cache_dict, cache_lock = caches[pdf_path.stem]

            res, hit = transcribe_slide_with_cache(
                slide=slide,
                provider=prov,
                cache=cache_dict,
                cache_path=cpath,
                cache_lock=cache_lock,
            )
            if hit:
                cache_hits += 1
            else:
                api_calls += 1
                in_tok += res.usage.input_tokens or 0
                out_tok += res.usage.output_tokens or 0
                tot_tok += res.usage.total_tokens or (
                    (res.usage.input_tokens or 0) + (res.usage.output_tokens or 0)
                )

            rec = build_slide_record(
                course_cfg=course_cfg,
                source_file=pdf_path.name,
                slide=slide,
                image_rel_path=img_rel,
                result=res,
                phase0_cfg=cfg,
            )
            passed, detail = case.check_fn(rec)
            case_results.append(
                {
                    "item_no": case.item_no,
                    "label": case.label,
                    "must_pass": case.must_pass,
                    "passed": passed,
                    "detail": detail,
                    "elapsed_sec": res.elapsed_sec,
                    "cache_hit": hit,
                }
            )
            if show_progress:
                mark = "PASS" if passed else "FAIL"
                src = "CACHE" if hit else f"{res.elapsed_sec:.1f}s"
                print(f"  #{case.item_no} {case.label}: {mark} ({src}) | {detail}", flush=True)

        elapsed_total = round(time.perf_counter() - t_start, 3)
        usable, passed_count, must_pass_ok = evaluate_provider_verdict(case_results)
        summary_by_provider[prov.name] = {
            "provider": prov.name,
            "model": prov.model,
            "usable": usable,
            "passed_count": passed_count,
            "total_cases": len(BENCHMARK_CASES),
            "must_pass_ok": must_pass_ok,
            "api_calls": api_calls,
            "cache_hits": cache_hits,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "total_tokens": tot_tok,
            "elapsed_sec": elapsed_total,
            "cases": case_results,
        }

    # 產生建議
    usable_providers = [
        s for s in summary_by_provider.values() if s["usable"]
    ]
    if usable_providers:
        # 先比通過數，再比耗時較短
        usable_providers.sort(key=lambda s: (-s["passed_count"], s["elapsed_sec"]))
        recommended = usable_providers[0]
        recommendation_text = (
            f"建議採用 **`{recommended['provider']}`（`{recommended['model']}`）**："
            f"通過 {recommended['passed_count']}/{recommended['total_cases']} 項，"
            f"且隱藏答案必過項（項目 2、3）全數通過，總耗時 {recommended['elapsed_sec']}s。"
        )
    else:
        recommendation_text = (
            "目前受測供應商皆未達可用標準（需通過 ≥ 6 項且必過項 2、3 全過），"
            "建議檢視未通過細節或向使用者確認是否啟用步驟 9 本機 OCR 保底。"
        )

    # 撰寫 provider_comparison.md
    md_lines: list[str] = [
        "# Phase 0 視覺供應商比較測試報告（provider_comparison.md）",
        "",
        f"- **測試時間**：{datetime.now().isoformat(timespec='seconds')}",
        f"- **課程**：`{course_id}`（{course_cfg.course_name}）",
        f"- **判定標準**：通過 ≥ 6/7 項，且項目 2、3（隱藏答案偵測）皆須通過。",
        "",
        "## 一、七項驗收樣本逐項比較表",
        "",
    ]

    header_cols = ["#", "驗收樣本"] + [
        f"{p} (`{summary_by_provider[p]['model']}`)" for p in provider_names
    ]
    md_lines.append("| " + " | ".join(header_cols) + " |")
    md_lines.append("| " + " | ".join(["---"] * len(header_cols)) + " |")

    for idx, case in enumerate(BENCHMARK_CASES):
        row = [str(case.item_no), case.label]
        for p in provider_names:
            cr = summary_by_provider[p]["cases"][idx]
            mark = "✅ 通過" if cr["passed"] else "❌ 未通過"
            row.append(mark)
        md_lines.append("| " + " | ".join(row) + " |")

    # 總計列
    total_row = ["**總結**", "**通過數 / 可用判定**"]
    for p in provider_names:
        s = summary_by_provider[p]
        verdict = "可用" if s["usable"] else "不可用"
        must_str = "必過項 OK" if s["must_pass_ok"] else "必過項未過"
        total_row.append(f"**{s['passed_count']}/7（{verdict}；{must_str}）**")
    md_lines.append("| " + " | ".join(total_row) + " |")
    md_lines.append("")

    md_lines.extend(
        [
            "## 二、用量與耗時統計",
            "",
            "| 供應商 | 模型 | API 呼叫數 | 快取命中 | Input Tokens | Output Tokens | Total Tokens | 總耗時 (s) |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for p in provider_names:
        s = summary_by_provider[p]
        md_lines.append(
            f"| `{s['provider']}` | `{s['model']}` | {s['api_calls']} | {s['cache_hits']} | "
            f"{s['input_tokens']} | {s['output_tokens']} | {s['total_tokens']} | {s['elapsed_sec']} |"
        )
    md_lines.append("")

    md_lines.extend(
        [
            "## 三、各供應商逐項檢查細節",
            "",
        ]
    )
    for p in provider_names:
        s = summary_by_provider[p]
        md_lines.append(f"### {s['provider']} (`{s['model']}`)")
        md_lines.append("")
        for cr in s["cases"]:
            mark = "✅" if cr["passed"] else "❌"
            md_lines.append(f"- {mark} **#{cr['item_no']} {cr['label']}**：`{cr['detail']}`")
        md_lines.append("")

    md_lines.extend(
        [
            "## 四、建議結論",
            "",
            recommendation_text,
            "",
        ]
    )

    report_path = output_dir / "provider_comparison.md"
    report_path.write_text("\n".join(md_lines), encoding="utf-8")

    return {
        "report_path": str(report_path),
        "providers": summary_by_provider,
        "recommendation": recommendation_text,
    }
