"""Phase 0 命令列介面（CLI）：支援 list-models、compare、run。"""

from __future__ import annotations

import argparse
import sys

from gcla_kb.phase0.compare import compare_providers
from gcla_kb.phase0.pipeline import run_phase0
from gcla_kb.phase0.providers import list_vision_models


def _cmd_list_models(args: argparse.Namespace) -> int:
    models = list_vision_models(args.provider)
    if not models:
        print(f"[{args.provider}] 未查到支援圖片輸入的可用模型。")
        return 1

    print(f"[{args.provider}] 支援圖片輸入的可用模型（共 {len(models)} 個）：")
    print("-" * 80)
    for idx, m in enumerate(models, start=1):
        json_flag = "JSON:yes" if m.supports_json else "JSON:unknown"
        note_str = f" | {m.notes}" if m.notes else ""
        print(f"{idx:2d}. {m.id} ({m.display_name}) [{json_flag}]{note_str}")
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    provider_names = [p.strip() for p in args.providers.split(",") if p.strip()]
    if not provider_names:
        print("請至少指定一個供應商（例：--providers gemini,groq）", file=sys.stderr)
        return 2

    result = compare_providers(
        course_id=args.course,
        provider_names=provider_names,
    )
    print("\n" + "=" * 80)
    print(f"比較報告已寫入：{result['report_path']}")
    print(result["recommendation"])
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    manifest = run_phase0(
        course_id=args.course,
        provider_override=args.provider,
        limit_override=args.limit,
    )
    totals = manifest["totals"]
    usage = manifest["usage"]

    print("\n" + "=" * 80)
    print(f"Phase 0 執行完成｜課程：{manifest['course_id']}（{manifest['subject']}）")
    print(f"供應商 / 模型：{manifest['provider']} / {manifest['model']}")
    print(
        f"處理投影片：{totals['processed_slides']} / {totals['total_slides_in_pdfs']} 張"
        f"（被標記：{totals['flagged_slides']} 張，失敗：{totals['error_slides']} 張）"
    )
    if totals["flag_counts"]:
        flags_str = ", ".join(f"{k}={v}" for k, v in sorted(totals["flag_counts"].items()))
        print(f"各旗標次數：{flags_str}")
    print(
        f"本次用量：API 呼叫 {usage['api_calls']} 次、快取命中 {usage['cache_hits']} 次、"
        f"Input {usage['input_tokens']} / Output {usage['output_tokens']} / Total {usage['total_tokens']} tokens、"
        f"耗時 {usage['elapsed_sec']}s"
    )

    # 若有設定 test_limit 且尚未全量處理，印出全量推估供使用者評估
    if totals["processed_slides"] < totals["total_slides_in_pdfs"] and usage["api_calls"] > 0:
        scale = totals["total_slides_in_pdfs"] / max(1, usage["api_calls"])
        est_tokens = int(usage["total_tokens"] * scale)
        est_sec = round(usage["elapsed_sec"] * scale, 1)
        print(
            f"全量推估（共 {totals['total_slides_in_pdfs']} 張）：約需 API 呼叫 "
            f"{totals['total_slides_in_pdfs']} 次、約 {est_tokens:,} tokens、約 {est_sec}s"
            "（請確認後再以 --limit 0 執行全量）"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m gcla_kb.phase0",
        description="GCLA Phase 0：教材投影片轉寫與品質檢查工具",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser(
        "list-models",
        help="查詢供應商目前可用且支援圖片輸入的模型清單",
    )
    p_list.add_argument(
        "--provider",
        required=True,
        choices=["gemini", "groq"],
        help="目標視覺模型供應商",
    )
    p_list.set_defaults(func=_cmd_list_models)

    p_cmp = sub.add_parser(
        "compare",
        help="針對 SPEC 第 6 節七項驗收樣本比較各視覺供應商表現",
    )
    p_cmp.add_argument(
        "--providers",
        required=True,
        help="以逗號分隔之供應商名稱（例：gemini,groq）",
    )
    p_cmp.add_argument(
        "--course",
        default="scm-2026f",
        help="課程代碼（預設：scm-2026f）",
    )
    p_cmp.set_defaults(func=_cmd_compare)

    p_run = sub.add_parser(
        "run",
        help="執行 Phase 0 教材投影片轉寫與品質檢查",
    )
    p_run.add_argument(
        "--course",
        required=True,
        help="課程代碼（例：scm-2026f）",
    )
    p_run.add_argument(
        "--provider",
        default=None,
        choices=["gemini", "groq"],
        help="覆寫設定檔中的 vision_provider",
    )
    p_run.add_argument(
        "--limit",
        type=int,
        default=None,
        help="每份 PDF 最多處理前 N 張；省略則沿用 config/phase0.yaml 的 test_limit；傳 0 表示全部處理",
    )
    p_run.set_defaults(func=_cmd_run)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
