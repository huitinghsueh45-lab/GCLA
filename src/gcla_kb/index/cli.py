"""索引建置命令列介面：`python -m gcla_kb.index build --course scm-2026f`。"""

from __future__ import annotations

import argparse
import json
import sys

from gcla_kb.index.builder import build_course_index


def _cmd_build(args: argparse.Namespace) -> int:
    meta = build_course_index(course_id=args.course)
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m gcla_kb.index",
        description="GCLA 教材向量索引建置工具（bge-m3 + FAISS）",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_build = sub.add_parser("build", help="為指定課程建置 FAISS 向量索引")
    p_build.add_argument("--course", required=True, help="課程代碼（例：scm-2026f）")
    p_build.set_defaults(func=_cmd_build)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
