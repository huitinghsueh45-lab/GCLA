"""Phase 0 步驟 6 單元測試：快取命中（0 API 呼叫）、CSV 審核保留、多版本去重、失敗不寫入快取。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pymupdf

from gcla_kb.phase0.config import Phase0Config, ProviderConfig, ThresholdsConfig
from gcla_kb.phase0.pipeline import run_phase0
from gcla_kb.phase0.schemas import TokenUsage, TranscribeResult, VisionTranscriptPayload


class CountingFakeProvider:
    """可計數且可控失敗的測試用視覺供應商。"""

    def __init__(self, *, name: str = "gemini", model: str = "fake-vision-1", fail_slides: set[int] | None = None) -> None:
        self.name = name
        self.model = model
        self.workers = 1
        self.min_interval_sec = 0.0
        self.call_count = 0
        self.fail_slides = fail_slides or set()

    def transcribe(self, image_png: bytes, layer_text: str) -> TranscribeResult:
        self.call_count += 1
        for num in self.fail_slides:
            if f"{num}\nSCM" in layer_text or f"{num} SCM" in layer_text:
                return TranscribeResult(
                    payload=None,
                    raw_text="",
                    provider=self.name,
                    model=self.model,
                    usage=TokenUsage(),
                    elapsed_sec=0.01,
                    error="simulated parse failure",
                )
        payload = VisionTranscriptPayload(
            visible_markdown=f"Visible content for: {layer_text[:40]}",
            slide_role="concept",
            has_blank_fields=False,
            hidden_in_layer=[],
            layer_garbled=False,
            topic_tags=["供應鏈", "測試"],
            notes="",
        )
        return TranscribeResult(
            payload=payload,
            raw_text=json.dumps(payload.model_dump(), ensure_ascii=False),
            provider=self.name,
            model=self.model,
            usage=TokenUsage(input_tokens=100, output_tokens=40, total_tokens=140),
            elapsed_sec=0.01,
            error=None,
        )


def _make_sample_pdf(path: Path, chapter_no: int, slide_count: int = 2) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    if slide_count >= 1:
        page.insert_text(
            (50, 80),
            f"Chapter {chapter_no}: Sample Title\n{chapter_no}.1 First Topic\nSlide one content\n1\nSCM\nJY Lai/NCHU",
            fontsize=12,
        )
    if slide_count >= 2:
        page.insert_text(
            (50, 500),
            f"Chapter {chapter_no}: Sample Title\nSlide two content\n2\nSCM\nJY Lai/NCHU",
            fontsize=12,
        )
    doc.save(path)
    doc.close()


def _setup_fake_course(tmp_path: Path) -> Path:
    course_dir = tmp_path / "courses" / "test-course"
    (course_dir / "materials").mkdir(parents=True)
    (course_dir / "course.yaml").write_text(
        "course_id: test-course\n"
        "course_name: 測試課程\n"
        "term: 2026 秋\n"
        "teachers: []\n"
        "language: zh-en\n"
        "status: active\n"
        "embedding_model: BAAI/bge-m3\n",
        encoding="utf-8",
    )
    return course_dir


def test_cache_hit_csv_preserve_and_version_dedup(tmp_path: Path) -> None:
    course_dir = _setup_fake_course(tmp_path)
    materials = course_dir / "materials"

    # 同章兩個版本：應只處理較新的 2026-11-20，舊版 2026-11-10 列入 superseded_files
    _make_sample_pdf(materials / "SCM-chap 06 old-2026-11-10.pdf", chapter_no=6)
    _make_sample_pdf(materials / "SCM-chap 06 new-2026-11-20.pdf", chapter_no=6)

    cfg = Phase0Config(
        vision_provider="gemini",
        providers={"gemini": ProviderConfig(model="fake-vision-1", workers=1, min_interval_sec=0.0)},
        dpi=72,
        test_limit=8,
        thresholds=ThresholdsConfig(layer_only=0.35, visible_only=0.50),
    )

    # 第一次執行：呼叫 2 次 API
    prov1 = CountingFakeProvider(name="gemini", model="fake-vision-1")
    manifest1 = run_phase0(
        course_id="test-course",
        project_root=tmp_path,
        phase0_config=cfg,
        provider_instance=prov1,
        show_progress=False,
    )
    assert prov1.call_count == 2
    assert manifest1["usage"]["api_calls"] == 2
    assert manifest1["usage"]["cache_hits"] == 0
    assert len(manifest1["files_processed"]) == 1
    assert manifest1["files_processed"][0]["source_file"] == "SCM-chap 06 new-2026-11-20.pdf"
    assert len(manifest1["superseded_files"]) == 1
    assert manifest1["superseded_files"][0]["source_file"] == "SCM-chap 06 old-2026-11-10.pdf"

    # 檢查必要輸出檔案皆存在
    out_dir = course_dir / "index" / "phase0"
    assert (out_dir / "slides_transcribed.jsonl").exists()
    assert (out_dir / "slides_review.csv").exists()
    assert (out_dir / "phase0_manifest.json").exists()
    assert (out_dir / "data_quality_notes.md").exists()
    assert (out_dir / "transcripts" / "SCM-chap 06 new-2026-11-20.gemini.jsonl").exists()

    # 手動填入 slides_review.csv 審核欄位
    csv_path = out_dir / "slides_review.csv"
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    rows[0]["reviewer_visibility"] = "student_visible"
    rows[0]["reviewer_note"] = "確認無誤"
    rows[1]["reviewer_visibility"] = "teacher_only"
    rows[1]["reviewer_note"] = "隱藏答案已核對"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    # 第二次執行：應全部命中快取（0 API 呼叫），且手動審核欄位保留
    prov2 = CountingFakeProvider(name="gemini", model="fake-vision-1")
    manifest2 = run_phase0(
        course_id="test-course",
        project_root=tmp_path,
        phase0_config=cfg,
        provider_instance=prov2,
        show_progress=False,
    )
    assert prov2.call_count == 0
    assert manifest2["usage"]["api_calls"] == 0
    assert manifest2["usage"]["cache_hits"] == 2

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows_after = list(csv.DictReader(f))
    assert rows_after[0]["reviewer_visibility"] == "student_visible"
    assert rows_after[0]["reviewer_note"] == "確認無誤"
    assert rows_after[1]["reviewer_visibility"] == "teacher_only"
    assert rows_after[1]["reviewer_note"] == "隱藏答案已核對"


def test_failed_slide_not_cached_and_retried_next_run(tmp_path: Path) -> None:
    course_dir = _setup_fake_course(tmp_path)
    _make_sample_pdf(course_dir / "materials" / "SCM-chap 05-2026-11-15.pdf", chapter_no=5)

    cfg = Phase0Config(
        vision_provider="gemini",
        providers={"gemini": ProviderConfig(model="fake-vision-1", workers=1, min_interval_sec=0.0)},
        dpi=72,
        test_limit=8,
    )

    # 第一次執行：第 2 張失敗
    prov1 = CountingFakeProvider(fail_slides={2})
    m1 = run_phase0(
        course_id="test-course",
        project_root=tmp_path,
        phase0_config=cfg,
        provider_instance=prov1,
        show_progress=False,
    )
    assert prov1.call_count == 2
    assert m1["totals"]["error_slides"] == 1

    # 第二次執行：第 1 張命中快取，第 2 張重新呼叫並成功
    prov2 = CountingFakeProvider(fail_slides=set())
    m2 = run_phase0(
        course_id="test-course",
        project_root=tmp_path,
        phase0_config=cfg,
        provider_instance=prov2,
        show_progress=False,
    )
    assert prov2.call_count == 1
    assert m2["usage"]["cache_hits"] == 1
    assert m2["totals"]["error_slides"] == 0
