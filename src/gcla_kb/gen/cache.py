"""SPEC_demo 步驟 3.5：示範用快取（置於 logs/，不入版控）。"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

_SPACE_RE = re.compile(r"\s+")


def _norm_text(text: str) -> str:
    return _SPACE_RE.sub(" ", (text or "").strip().lower())


def make_demo_cache_key(
    *,
    course_id: str,
    strategy_version: str,
    provider: str,
    model: str,
    question: str,
    answer: str,
    known_concepts: str,
) -> str:
    """以 (course_id, strategy_version, provider, model, 正規化問題+作答+已知概念) 計算雜湊鍵。"""
    raw = "||".join(
        [
            course_id.strip(),
            strategy_version.strip(),
            provider.strip(),
            model.strip(),
            _norm_text(question),
            _norm_text(answer),
            _norm_text(known_concepts),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class DemoResponseCache:
    """JSONL 型示範快取：相同輸入重播同一引導結果並標記 meta.cached = true。"""

    def __init__(self, cache_path: Path) -> None:
        self.cache_path = cache_path
        self._lock = threading.Lock()
        self._entries: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        if not self.cache_path.exists():
            return
        with self.cache_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    key = rec.get("cache_key")
                    val = rec.get("response")
                    if key and isinstance(val, dict):
                        self._entries[key] = val
                except json.JSONDecodeError:
                    continue

    def get(self, cache_key: str) -> dict[str, Any] | None:
        with self._lock:
            val = self._entries.get(cache_key)
            return json.loads(json.dumps(val, ensure_ascii=False)) if val is not None else None

    def put(self, cache_key: str, response_payload: dict[str, Any]) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "cache_key": cache_key,
            "cached_at": datetime.now().isoformat(timespec="seconds"),
            "response": response_payload,
        }
        line = json.dumps(record, ensure_ascii=False)
        with self._lock:
            self._entries[cache_key] = json.loads(
                json.dumps(response_payload, ensure_ascii=False)
            )
            with self.cache_path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
                f.flush()
