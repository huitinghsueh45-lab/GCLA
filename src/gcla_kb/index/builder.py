"""SPEC_demo 步驟 1：自 Phase 0 轉寫檔建立課程專屬 FAISS 向量索引。"""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import faiss
import numpy as np

from gcla_kb.demo_config import DemoConfig, load_demo_config
from gcla_kb.index.embedder import TextEmbedder, get_shared_embedder
from gcla_kb.phase0.config import DEFAULT_PROJECT_ROOT, load_course_config


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_review_visibility_map(csv_path: Path) -> dict[tuple[int, int], str]:
    """讀取 slides_review.csv 中的 reviewer_visibility（若存在）。"""
    vis_map: dict[tuple[int, int], str] = {}
    if not csv_path.exists():
        return vis_map
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            ch_s = (row.get("chapter_no") or "").strip()
            sl_s = (row.get("slide_no") or "").strip()
            vis = (row.get("reviewer_visibility") or "").strip().lower()
            if ch_s.isdigit() and sl_s.isdigit() and vis:
                vis_map[(int(ch_s), int(sl_s))] = vis
    return vis_map


def make_chunk_id(course_id: str, chapter_no: int, slide_no: int) -> str:
    """依 SPEC_demo 步驟 1 產生 chunk_id：{course_id}:c{chapter_no:02d}:s{slide_no:03d}。"""
    return f"{course_id}:c{int(chapter_no):02d}:s{int(slide_no):03d}"


def build_embed_text(
    chapter_title: str | None, section: str | None, visible_markdown: str
) -> str:
    """組合嵌入文字：{chapter_title} / {section}\\n{visible_markdown}（絕不含 layer_text）。"""
    header_parts = [p.strip() for p in (chapter_title or "", section or "") if p and p.strip()]
    header = " / ".join(header_parts)
    body = (visible_markdown or "").strip()
    if header:
        return f"{header}\n{body}"
    return body


def build_course_index(
    *,
    course_id: str,
    project_root: Path | None = None,
    demo_config: DemoConfig | None = None,
    embedder: TextEmbedder | None = None,
) -> dict[str, Any]:
    """為單一課程建立 FAISS 內積索引、chunks.jsonl、teacher_only.jsonl 與 index_meta.json。"""
    root = project_root or DEFAULT_PROJECT_ROOT
    cfg = demo_config or load_demo_config(root / "config" / "demo.yaml")
    course_cfg = load_course_config(course_id, project_root=root)

    course_dir = root / "courses" / course_id
    phase0_dir = course_dir / "index" / "phase0"
    slides_path = phase0_dir / "slides_transcribed.jsonl"
    review_csv_path = phase0_dir / "slides_review.csv"

    if not slides_path.exists():
        raise FileNotFoundError(
            f"找不到 Phase 0 轉寫輸出：{slides_path}，請先完成 Phase 0 轉寫。"
        )

    # 確保建庫使用與 course.yaml 一致的向量模型
    embedding_model_name = course_cfg.embedding_model or cfg.embedding.model
    if embedding_model_name != cfg.embedding.model:
        embed_cfg = cfg.embedding.model_copy(update={"model": embedding_model_name})
    else:
        embed_cfg = cfg.embedding

    phase0_sha256 = _sha256_file(slides_path)
    review_vis_map = _load_review_visibility_map(review_csv_path)

    skipped: dict[str, int] = {
        "reviewer_exclude": 0,
        "title_slide": 0,
        "empty_or_error": 0,
        "missing_slide_no": 0,
        "missing_chapter_no": 0,
    }

    chunks: list[dict[str, Any]] = []
    teacher_only_records: list[dict[str, Any]] = []
    total_input_rows = 0

    with slides_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            total_input_rows += 1
            rec = json.loads(line)

            ch_no = rec.get("chapter_no")
            sl_no = rec.get("slide_no")
            rev_vis = ""
            if ch_no is not None and sl_no is not None:
                rev_vis = review_vis_map.get((int(ch_no), int(sl_no)), "")

            # 入庫規則（依序判斷）
            if rev_vis == "exclude":
                skipped["reviewer_exclude"] += 1
                continue

            if (rec.get("slide_role") or "").strip().lower() == "title":
                skipped["title_slide"] += 1
                continue

            visible_md = (rec.get("visible_markdown") or "").strip()
            if (not visible_md) or (rec.get("error") is not None):
                skipped["empty_or_error"] += 1
                continue

            if sl_no is None:
                skipped["missing_slide_no"] += 1
                continue

            if ch_no is None:
                skipped["missing_chapter_no"] += 1
                continue

            chunk_id = make_chunk_id(course_id, int(ch_no), int(sl_no))
            embed_text = build_embed_text(
                rec.get("chapter_title"),
                rec.get("section"),
                visible_md,
            )

            chunks.append(
                {
                    "chunk_id": chunk_id,
                    "course_id": course_id,
                    "chapter_no": int(ch_no),
                    "chapter_title": rec.get("chapter_title") or "",
                    "section": rec.get("section") or "",
                    "slide_no": int(sl_no),
                    "source_file": rec.get("source_file") or "",
                    "file_date": rec.get("file_date"),
                    "slide_role": rec.get("slide_role") or "other",
                    "topic_tags": list(rec.get("topic_tags") or []),
                    "text": embed_text,
                }
            )

            # teacher_only 片段（僅限空白填答框或人工標記 teacher_only；人工覆寫為 student_visible 或資訊圖覆蓋舊文一律忽略）
            has_blank = bool(rec.get("has_blank_fields"))
            hidden_items = [
                h.strip()
                for h in (rec.get("hidden_text") or [])
                if isinstance(h, str) and h.strip()
            ]
            if (
                rev_vis != "student_visible"
                and (has_blank or rev_vis == "teacher_only")
                and hidden_items
            ):
                teacher_only_records.append(
                    {
                        "chunk_id": chunk_id,
                        "hidden_text": hidden_items,
                    }
                )

    if not chunks:
        raise RuntimeError(f"課程 {course_id} 沒有任何符合入庫規則的投影片 chunk。")

    # 向量化（只嵌入學生可見 text，絕不含 layer_text 或 teacher_only）
    active_embedder = embedder or get_shared_embedder(embed_cfg)
    texts = [c["text"] for c in chunks]
    vectors = active_embedder.encode(texts)
    vectors = np.ascontiguousarray(vectors, dtype=np.float32)

    if embed_cfg.normalize:
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        vectors = vectors / norms

    dim = int(vectors.shape[1])
    index = faiss.IndexFlatIP(dim)
    index.add(vectors)

    # 輸出至 courses/{course_id}/index/vector/
    vector_dir = course_dir / "index" / "vector"
    vector_dir.mkdir(parents=True, exist_ok=True)

    # 使用 serialize_index + Python 原生寫檔，避免 Windows 中文路徑下 FAISS C++ fopen 失敗
    (vector_dir / "faiss.index").write_bytes(faiss.serialize_index(index).tobytes())

    with (vector_dir / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    with (vector_dir / "teacher_only.jsonl").open("w", encoding="utf-8") as f:
        for t in teacher_only_records:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")

    meta: dict[str, Any] = {
        "course_id": course_id,
        "embedding_model": active_embedder.model_name,
        "dim": dim,
        "n_chunks": len(chunks),
        "n_teacher_only": len(teacher_only_records),
        "total_input_slides": total_input_rows,
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "phase0_file_sha256": phase0_sha256,
        "skipped": skipped,
        "load_elapsed_sec": getattr(active_embedder, "load_elapsed_sec", None),
        "device": getattr(active_embedder, "resolved_device", embed_cfg.device),
    }

    (vector_dir / "index_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return meta
