"""Phase 0 步驟 2 單元測試與教材驗收測試。"""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from gcla_kb.phase0.pdf_parser import parse_pdf


def test_slide_no_inferred_when_footer_missing(tmp_path: Path) -> None:
    """抓不到頁尾編號時，slide_no 應為 None 且 slide_no_inferred 為 True。"""
    pdf_path = tmp_path / "sample-chap_09-2026-11-25.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4 直式

    # 上半投影片：沒有頁尾編號，但有足夠文字（非空白）
    page.insert_text(
        (50, 100),
        "Chapter 9: Test Chapter\n9.1 Intro Section\nThis slide has no footer number.",
        fontsize=14,
    )
    # 下半投影片：留白，應被判定為空白下半並跳過
    doc.save(pdf_path)
    doc.close()

    slides = parse_pdf(pdf_path, dpi=72)
    assert len(slides) == 1
    slide = slides[0]
    assert slide["slide_no"] is None
    assert slide["slide_no_inferred"] is True
    assert slide["inferred_no"] == 1
    assert slide["chapter_no"] == 9
    assert slide["chapter_title"] == "Test Chapter"
    assert slide["section"] == "9.1 Intro Section"
    assert slide["file_date"] == "2026-11-25"


def test_multiline_slide_footer_matching(tmp_path: Path) -> None:
    """頁尾被拆成多行時（例如編號、SCM、JY Lai/NCHU 分行），仍須正確抓出編號。"""
    pdf_path = tmp_path / "multiline-2026-11-25.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)

    page.insert_text(
        (50, 80),
        "Chapter 6: Global Networks\n6.2 Risk Management\n6\nSCM\nJY Lai/NCHU",
        fontsize=12,
    )
    page.insert_text(
        (50, 500),
        "Chapter 6: Global Networks\nAnother slide inheriting section\n7\nSCM\nJY Lai/NCHU",
        fontsize=12,
    )
    doc.save(pdf_path)
    doc.close()

    slides = parse_pdf(pdf_path, dpi=72)
    assert len(slides) == 2
    assert slides[0]["slide_no"] == 6
    assert slides[0]["slide_no_inferred"] is False
    assert slides[0]["section"] == "6.2 Risk Management"
    assert slides[1]["slide_no"] == 7
    assert slides[1]["slide_no_inferred"] is False
    assert slides[1]["section"] == "6.2 Risk Management"


MATERIALS_DIR = Path(__file__).resolve().parents[1] / "courses" / "scm-2026f" / "materials"


@pytest.mark.skipif(not MATERIALS_DIR.exists(), reason="未放入範例教材目錄")
def test_real_scm_materials_acceptance() -> None:
    """SPEC 步驟 2 驗收：Ch5 應為 47 張、Ch6 應為 70 張，編號連續且日期正確。"""
    pdfs = sorted(MATERIALS_DIR.glob("*.pdf"))
    if len(pdfs) < 2:
        pytest.skip("範例教材 PDF 尚未齊全")

    ch5_files = [p for p in pdfs if "chap 05" in p.name.lower() or "chap_05" in p.name.lower()]
    ch6_files = [p for p in pdfs if "chap 06" in p.name.lower() or "chap_06" in p.name.lower()]
    assert len(ch5_files) == 1
    assert len(ch6_files) == 1

    ch5_slides = parse_pdf(ch5_files[0])
    assert len(ch5_slides) == 47
    assert [s["slide_no"] for s in ch5_slides] == list(range(1, 48))
    assert all(not s["slide_no_inferred"] for s in ch5_slides)
    assert any(s["chapter_no"] == 5 for s in ch5_slides)
    assert all(s["file_date"] == "2026-11-15" for s in ch5_slides)

    ch6_slides = parse_pdf(ch6_files[0])
    assert len(ch6_slides) == 70
    assert [s["slide_no"] for s in ch6_slides] == list(range(1, 71))
    assert all(not s["slide_no_inferred"] for s in ch6_slides)
    assert any(s["chapter_no"] == 6 for s in ch6_slides)
    assert all(s["file_date"] == "2026-11-20" for s in ch6_slides)
