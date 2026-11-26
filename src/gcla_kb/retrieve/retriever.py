"""SPEC_demo 步驟 2：課程隔離向量檢索模組。

安全底線：
- 檢索流程只載入 faiss.index 與 chunks.jsonl（學生可見內容）。
- teacher_only.jsonl 絕不進入檢索索引，僅另由 load_teacher_only_map() 供後端生成／洩漏檢核內部使用。
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import faiss
import numpy as np
from pydantic import BaseModel, Field

from gcla_kb.demo_config import DemoConfig, load_demo_config
from gcla_kb.index.embedder import TextEmbedder, get_shared_embedder
from gcla_kb.phase0.config import DEFAULT_PROJECT_ROOT, load_course_config


class Hit(BaseModel):
    """單筆檢索命中結果。"""

    chunk_id: str
    score: float
    text: str
    metadata: dict[str, Any] = Field(default_factory=dict)


@dataclass
class _LoadedCourseIndex:
    course_id: str
    embedding_model: str
    index: faiss.Index
    chunks: list[dict[str, Any]]


_CACHE_LOCK = threading.Lock()
_INDEX_CACHE: dict[tuple[str, str], _LoadedCourseIndex] = {}


def clear_index_cache() -> None:
    """清除記憶體內已快取的 FAISS 索引（供重建或測試用）。"""
    with _CACHE_LOCK:
        _INDEX_CACHE.clear()


def _load_course_index(course_id: str, project_root: Path) -> _LoadedCourseIndex:
    """驗證課程存在且為 active，載入並快取該課程專屬 FAISS 索引與 chunks。"""
    course_cfg = load_course_config(course_id, project_root=project_root)
    if course_cfg.status != "active":
        raise ValueError(f"課程 {course_id} 目前狀態為 {course_cfg.status}，不可檢索。")

    cache_key = (str(project_root.resolve()), course_id)
    with _CACHE_LOCK:
        if cache_key in _INDEX_CACHE:
            return _INDEX_CACHE[cache_key]

    vector_dir = project_root / "courses" / course_id / "index" / "vector"
    faiss_path = vector_dir / "faiss.index"
    chunks_path = vector_dir / "chunks.jsonl"
    meta_path = vector_dir / "index_meta.json"

    if not (faiss_path.exists() and chunks_path.exists() and meta_path.exists()):
        raise FileNotFoundError(
            f"課程 {course_id} 尚未建立向量索引（缺少 {vector_dir} 檔案）。"
        )

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    # 使用 Python 原生讀檔 + deserialize_index，完整支援 Windows 中文路徑
    raw_bytes = np.frombuffer(faiss_path.read_bytes(), dtype=np.uint8)
    index = faiss.deserialize_index(raw_bytes)
    chunks: list[dict[str, Any]] = []
    with chunks_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                chunks.append(json.loads(line))

    loaded = _LoadedCourseIndex(
        course_id=course_id,
        embedding_model=meta.get("embedding_model") or course_cfg.embedding_model,
        index=index,
        chunks=chunks,
    )
    with _CACHE_LOCK:
        _INDEX_CACHE[cache_key] = loaded
    return loaded


def retrieve(
    course_id: str,
    query: str,
    top_k: int = 5,
    *,
    neighbor_window: int = 0,
    project_root: Path | None = None,
    demo_config: DemoConfig | None = None,
    embedder: TextEmbedder | None = None,
) -> list[Hit]:
    """在指定課程的學生可見向量索引中檢索 top_k 筆投影片。

    當 neighbor_window > 0 時，為每個 top-k 命中投影片額外帶出同章前後
    ±neighbor_window 張投影片（去重，絕不載入 teacher_only.jsonl）。
    """
    root = project_root or DEFAULT_PROJECT_ROOT
    cfg = demo_config or load_demo_config(root / "config" / "demo.yaml")
    loaded = _load_course_index(course_id, root)

    if not query.strip() or not loaded.chunks:
        return []

    embed_cfg = cfg.embedding.model_copy(update={"model": loaded.embedding_model})
    active_embedder = embedder or get_shared_embedder(embed_cfg)

    q_vec = active_embedder.encode([query])
    q_vec = np.ascontiguousarray(q_vec, dtype=np.float32)
    if embed_cfg.normalize:
        norm = float(np.linalg.norm(q_vec))
        if norm > 0:
            q_vec = q_vec / norm

    k = min(max(1, top_k), len(loaded.chunks))
    scores, indices = loaded.index.search(q_vec, k)

    hits: list[Hit] = []
    seen_ids: set[str] = set()
    primary_hits: list[tuple[int, int]] = []

    for score, idx in zip(scores[0], indices[0]):
        if idx < 0 or idx >= len(loaded.chunks):
            continue
        chunk = loaded.chunks[int(idx)]
        seen_ids.add(chunk["chunk_id"])
        ch = chunk.get("chapter_no")
        sl = chunk.get("slide_no")
        if ch is not None and sl is not None:
            primary_hits.append((int(ch), int(sl)))
        metadata = {
            k_name: v
            for k_name, v in chunk.items()
            if k_name not in {"chunk_id", "text"}
        }
        hits.append(
            Hit(
                chunk_id=chunk["chunk_id"],
                score=round(float(score), 4),
                text=chunk["text"],
                metadata=metadata,
            )
        )

    if neighbor_window > 0 and primary_hits:
        by_ch_slide: dict[tuple[int, int], tuple[int, dict[str, Any]]] = {}
        for c_idx, chunk in enumerate(loaded.chunks):
            ch = chunk.get("chapter_no")
            sl = chunk.get("slide_no")
            if ch is not None and sl is not None:
                by_ch_slide[(int(ch), int(sl))] = (c_idx, chunk)

        q_flat = q_vec[0]
        for ch, sl in primary_hits:
            for delta in range(-neighbor_window, neighbor_window + 1):
                if delta == 0:
                    continue
                target = by_ch_slide.get((ch, sl + delta))
                if target is None:
                    continue
                c_idx, chunk = target
                cid = chunk["chunk_id"]
                if cid in seen_ids:
                    continue
                seen_ids.add(cid)
                # 計算真實向量相似度分數
                vec = loaded.index.reconstruct(int(c_idx))
                sim = float(np.dot(q_flat, vec))
                metadata = {
                    k_name: v
                    for k_name, v in chunk.items()
                    if k_name not in {"chunk_id", "text"}
                }
                metadata["is_neighbor"] = True
                hits.append(
                    Hit(
                        chunk_id=cid,
                        score=round(sim, 4),
                        text=chunk["text"],
                        metadata=metadata,
                    )
                )

    return hits


def load_teacher_only_map(
    course_id: str, *, project_root: Path | None = None
) -> dict[str, list[str]]:
    """內部專用：讀取課程的 teacher_only.jsonl（chunk_id -> hidden_text[]）。

    此函式僅供引導生成判斷對錯與伺服器端洩漏偵測使用，
    絕不得將回傳內容注入任何面向學生的輸出或出處。
    """
    root = project_root or DEFAULT_PROJECT_ROOT
    path = root / "courses" / course_id / "index" / "vector" / "teacher_only.jsonl"
    result: dict[str, list[str]] = {}
    if not path.exists():
        return result
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            cid = rec.get("chunk_id")
            hidden = rec.get("hidden_text") or []
            if cid and hidden:
                result[cid] = list(hidden)
    return result
