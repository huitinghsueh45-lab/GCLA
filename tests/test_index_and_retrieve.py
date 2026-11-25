"""SPEC_demo 步驟 1 與步驟 2 單元測試：索引建置規則、teacher_only 隔離、課程隔離檢索。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from gcla_kb.demo_config import DemoConfig, EmbeddingConfig
from gcla_kb.index.builder import build_course_index
from gcla_kb.retrieve.retriever import (
    clear_index_cache,
    load_teacher_only_map,
    retrieve,
)


class KeywordFakeEmbedder:
    """用簡單詞袋向量模擬嵌入模型，讓單元測試不需載入大型模型。"""

    model_name = "fake-bge-m3"
    load_elapsed_sec = 0.01
    resolved_device = "cpu"
    VOCAB = ["decision", "tree", "決策樹", "facility", "location", "offshoring", "tesla", "npv"]

    def encode(self, texts: list[str]) -> np.ndarray:
        vecs = np.zeros((len(texts), len(self.VOCAB) + 1), dtype=np.float32)
        for i, t in enumerate(texts):
            low = t.lower()
            for j, kw in enumerate(self.VOCAB):
                if kw in low:
                    vecs[i, j] = 1.0
            vecs[i, -1] = 0.05  # 避免全零向量
        return vecs


def _setup_course_with_phase0(tmp_path: Path, course_id: str = "scm-2026f") -> Path:
    course_dir = tmp_path / "courses" / course_id
    phase0_dir = course_dir / "index" / "phase0"
    phase0_dir.mkdir(parents=True)

    (course_dir / "course.yaml").write_text(
        f"course_id: {course_id}\n"
        "course_name: 供應鏈管理\n"
        "term: 2026 秋\n"
        "teachers: []\n"
        "language: zh-en\n"
        "status: active\n"
        "embedding_model: fake-bge-m3\n",
        encoding="utf-8",
    )

    slides = [
        # 1. title -> 應跳過
        {
            "course_id": course_id,
            "subject": "供應鏈管理",
            "source_file": "ch6.pdf",
            "file_date": "2026-11-20",
            "chapter_no": 6,
            "chapter_title": "Global Networks",
            "section": "Global Networks",
            "slide_no": 1,
            "pdf_page": 1,
            "slide_role": "title",
            "visible_markdown": "Chapter 6 Title",
            "layer_text": "Chapter 6 Title",
            "hidden_text": [],
            "has_blank_fields": False,
            "layer_garbled": False,
            "topic_tags": ["標題"],
            "notes": "",
            "layer_only_ratio": 0.0,
            "visible_only_ratio": 0.0,
            "flags": [],
            "image_path": "img1.png",
            "provider": "gemini",
            "model": "m",
            "error": None,
        },
        # 2. 資訊圖覆蓋舊文字（has_blank_fields=False）-> hidden_text 應忽略不進 teacher_only
        {
            "course_id": course_id,
            "subject": "供應鏈管理",
            "source_file": "ch5.pdf",
            "file_date": "2026-11-15",
            "chapter_no": 5,
            "chapter_title": "Network Design",
            "section": "5.2 Facility location",
            "slide_no": 5,
            "pdf_page": 3,
            "slide_role": "infographic",
            "visible_markdown": "Facility location decisions in supply chain",
            "layer_text": "OLD OVERWRITTEN TEXT SHOULD NEVER APPEAR",
            "hidden_text": ["OLD OVERWRITTEN TEXT"],
            "has_blank_fields": False,
            "layer_garbled": False,
            "topic_tags": ["設施選址"],
            "notes": "",
            "layer_only_ratio": 0.9,
            "visible_only_ratio": 0.9,
            "flags": ["infographic", "hidden_in_layer"],
            "image_path": "img2.png",
            "provider": "gemini",
            "model": "m",
            "error": None,
        },
        # 3. 空白填空題（has_blank_fields=True）-> hidden_text 進 teacher_only，絕不進 chunks.jsonl
        {
            "course_id": course_id,
            "subject": "供應鏈管理",
            "source_file": "ch6.pdf",
            "file_date": "2026-11-20",
            "chapter_no": 6,
            "chapter_title": "Global Networks",
            "section": "6.2 Offshoring",
            "slide_no": 7,
            "pdf_page": 4,
            "slide_role": "exercise",
            "visible_markdown": "Offshoring table with blank answer boxes",
            "layer_text": "Increased returns likely | Higher hidden costs",
            "hidden_text": ["Increased returns likely", "Higher hidden costs"],
            "has_blank_fields": True,
            "layer_garbled": False,
            "topic_tags": ["離岸生產"],
            "notes": "",
            "layer_only_ratio": 0.5,
            "visible_only_ratio": 0.1,
            "flags": ["blank_fields", "hidden_in_layer"],
            "image_path": "img3.png",
            "provider": "gemini",
            "model": "m",
            "error": None,
        },
        # 4. 正常概念投影片（決策樹）
        {
            "course_id": course_id,
            "subject": "供應鏈管理",
            "source_file": "ch6.pdf",
            "file_date": "2026-11-20",
            "chapter_no": 6,
            "chapter_title": "Global Networks",
            "section": "6.5 Decision trees",
            "slide_no": 23,
            "pdf_page": 12,
            "slide_role": "worked_example",
            "visible_markdown": "Decision tree 決策樹 evaluation with NPV",
            "layer_text": "Decision tree evaluation",
            "hidden_text": [],
            "has_blank_fields": False,
            "layer_garbled": False,
            "topic_tags": ["決策樹", "NPV"],
            "notes": "",
            "layer_only_ratio": 0.0,
            "visible_only_ratio": 0.0,
            "flags": [],
            "image_path": "img4.png",
            "provider": "gemini",
            "model": "m",
            "error": None,
        },
        # 5. reviewer_visibility == exclude -> 應跳過
        {
            "course_id": course_id,
            "subject": "供應鏈管理",
            "source_file": "ch6.pdf",
            "file_date": "2026-11-20",
            "chapter_no": 6,
            "chapter_title": "Global Networks",
            "section": "6.9 Excluded",
            "slide_no": 99,
            "pdf_page": 50,
            "slide_role": "concept",
            "visible_markdown": "Should be excluded by reviewer",
            "layer_text": "Should be excluded",
            "hidden_text": [],
            "has_blank_fields": False,
            "layer_garbled": False,
            "topic_tags": [],
            "notes": "",
            "layer_only_ratio": 0.0,
            "visible_only_ratio": 0.0,
            "flags": [],
            "image_path": "img5.png",
            "provider": "gemini",
            "model": "m",
            "error": None,
        },
        # 6. error 非空 -> 應跳過
        {
            "course_id": course_id,
            "subject": "供應鏈管理",
            "source_file": "ch6.pdf",
            "file_date": "2026-11-20",
            "chapter_no": 6,
            "chapter_title": "Global Networks",
            "section": "6.9 Error",
            "slide_no": 98,
            "pdf_page": 49,
            "slide_role": "other",
            "visible_markdown": "",
            "layer_text": "Something",
            "hidden_text": [],
            "has_blank_fields": False,
            "layer_garbled": False,
            "topic_tags": [],
            "notes": "",
            "layer_only_ratio": 0.0,
            "visible_only_ratio": 0.0,
            "flags": ["api_error"],
            "image_path": "img6.png",
            "provider": "gemini",
            "model": "m",
            "error": "timeout",
        },
    ]

    with (phase0_dir / "slides_transcribed.jsonl").open("w", encoding="utf-8") as f:
        for s in slides:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")

    with (phase0_dir / "slides_review.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["chapter_no", "slide_no", "reviewer_visibility", "reviewer_note"],
        )
        writer.writeheader()
        writer.writerow(
            {
                "chapter_no": "6",
                "slide_no": "99",
                "reviewer_visibility": "exclude",
                "reviewer_note": "排除",
            }
        )

    return course_dir


def test_build_index_rules_and_teacher_only_isolation(tmp_path: Path) -> None:
    clear_index_cache()
    course_dir = _setup_course_with_phase0(tmp_path)
    cfg = DemoConfig(embedding=EmbeddingConfig(model="fake-bge-m3", normalize=True))
    emb = KeywordFakeEmbedder()

    meta = build_course_index(
        course_id="scm-2026f",
        project_root=tmp_path,
        demo_config=cfg,
        embedder=emb,
    )

    # 6 張中：1 張 title、1 張 exclude、1 張 error 跳過 -> 剩 3 張入庫
    assert meta["n_chunks"] == 3
    assert meta["skipped"]["title_slide"] == 1
    assert meta["skipped"]["reviewer_exclude"] == 1
    assert meta["skipped"]["empty_or_error"] == 1
    assert meta["n_chunks"] + sum(meta["skipped"].values()) == 6

    vector_dir = course_dir / "index" / "vector"
    chunks_raw = (vector_dir / "chunks.jsonl").read_text(encoding="utf-8")
    # 嚴格確認 chunks.jsonl 不含任何 layer_text 或隱藏答案
    assert "Increased returns likely" not in chunks_raw
    assert "Higher hidden costs" not in chunks_raw
    assert "OLD OVERWRITTEN TEXT" not in chunks_raw

    # teacher_only.jsonl 應只收錄 Ch6 s7（空白題），不收錄 Ch5 s5（資訊圖覆蓋舊文）
    t_map = load_teacher_only_map("scm-2026f", project_root=tmp_path)
    assert list(t_map.keys()) == ["scm-2026f:c06:s007"]
    assert "Increased returns likely" in t_map["scm-2026f:c06:s007"]

    # 檢索驗證
    hits_dt = retrieve("scm-2026f", "決策樹", top_k=3, project_root=tmp_path, demo_config=cfg, embedder=emb)
    assert hits_dt[0].chunk_id == "scm-2026f:c06:s023"

    hits_fl = retrieve("scm-2026f", "Facility location", top_k=3, project_root=tmp_path, demo_config=cfg, embedder=emb)
    assert hits_fl[0].chunk_id == "scm-2026f:c05:s005"


def test_inactive_course_rejected(tmp_path: Path) -> None:
    clear_index_cache()
    course_dir = _setup_course_with_phase0(tmp_path, course_id="old-2025f")
    cfg = DemoConfig(embedding=EmbeddingConfig(model="fake-bge-m3"))
    emb = KeywordFakeEmbedder()
    build_course_index(course_id="old-2025f", project_root=tmp_path, demo_config=cfg, embedder=emb)

    # 將課程改為 inactive 後，檢索應拒絕
    yaml_path = course_dir / "course.yaml"
    yaml_path.write_text(
        yaml_path.read_text(encoding="utf-8").replace("status: active", "status: inactive"),
        encoding="utf-8",
    )
    clear_index_cache()
    with pytest.raises(ValueError, match="inactive"):
        retrieve("old-2025f", "決策樹", top_k=3, project_root=tmp_path, demo_config=cfg, embedder=emb)
