"""文字生成模型查詢 CLI：`python -m gcla_kb.gen list-models --provider groq|gemini`。"""

from __future__ import annotations

import argparse
import sys

from gcla_kb.gen.providers import list_text_models


def _cmd_list_models(args: argparse.Namespace) -> int:
    models = list_text_models(args.provider)
    if not models:
        print(f"[{args.provider}] 未查到可用之文字生成模型。")
        return 1
    print(f"[{args.provider}] 可用文字生成模型（共 {len(models)} 個）：")
    print("-" * 80)
    for idx, m in enumerate(models, start=1):
        json_str = "JSON:yes" if m.supports_json else "JSON:unknown"
        note_str = f" | {m.notes}" if m.notes else ""
        print(f"{idx:2d}. {m.id} ({m.display_name}) [{json_str}]{note_str}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m gcla_kb.gen",
        description="GCLA 引導生成模組工具",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_list = sub.add_parser("list-models", help="列出現行可用文字生成模型")
    p_list.add_argument("--provider", required=True, choices=["groq", "gemini"])
    p_list.set_defaults(func=_cmd_list_models)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
