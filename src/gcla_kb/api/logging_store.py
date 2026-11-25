"""SPEC_demo 步驟 4.2 與 4.3：事件日誌與學習反思日誌儲存（logs/*.jsonl，不入版控）。"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

_LOG_LOCK = threading.Lock()


def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False)
    with _LOG_LOCK:
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()


def log_event(logs_dir: Path, payload: dict[str, Any]) -> None:
    """每次 /api/hints 寫入一行至 logs/events.jsonl。"""
    record = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        **payload,
    }
    _append_jsonl(logs_dir / "events.jsonl", record)


def log_learning_entry(logs_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """每次 /api/log 附加一行至 logs/learning_log.jsonl。"""
    ts = datetime.now().isoformat(timespec="seconds")
    record = {
        "ts": ts,
        **payload,
    }
    _append_jsonl(logs_dir / "learning_log.jsonl", record)
    return record
