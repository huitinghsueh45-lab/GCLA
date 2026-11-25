"""Phase 0 步驟 2：PDF 轉投影片解析模組。

直接採用 SPEC_phase0.md 附錄 A 已驗證之切頁與解析邏輯，
僅補充跨平台檔名取得與資源關閉處理，不改動既有解析規則。
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image, ImageStat

# 投影片頁尾編號：允許空白跨越換行（文字層常把頁尾拆成多行）
SLIDE_NO_RE = re.compile(r"^\s*(\d{1,3})\s+SCM\s+JY\s+Lai/NCHU", re.M)
CHAPTER_RE = re.compile(r"Chapter\s+(\d{1,2})\s*:\s*(.+)")
SECTION_RE = re.compile(r"^\s*(\d+\.\d+\.?\s+[^\n]{3,90})", re.M)
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def split_halves(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """將一頁直式 A4 PDF 依高度切分為上下兩張投影片區域。"""
    r = page.rect
    mid = r.height / 2
    return [
        pymupdf.Rect(r.x0, r.y0, r.x1, mid),
        pymupdf.Rect(r.x0, mid, r.x1, r.y1),
    ]


def render(
    page: pymupdf.Page,
    clip: pymupdf.Rect,
    dpi: int = 150,
    max_edge: int = 1568,
) -> Image.Image:
    """將指定裁切區域算繪為 RGB 圖片，長邊超過 max_edge 時等比縮小。"""
    pix = page.get_pixmap(clip=clip, dpi=dpi)
    img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    if max(img.size) > max_edge:
        s = max_edge / max(img.size)
        img = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
    return img


def is_blank(img: Image.Image) -> bool:
    """判斷圖片是否近乎全白（用於跳過最後一頁空白下半）。"""
    return ImageStat.Stat(img.convert("L")).mean[0] > 252


def extract_file_date(path: str | Path) -> str | None:
    """自檔案名稱中擷取 YYYY-MM-DD 日期字串。"""
    filename = Path(path).name
    m = DATE_RE.search(filename)
    return m.group(1) if m else None


def parse_pdf(
    path: str | Path,
    dpi: int = 150,
    max_edge: int = 1568,
) -> list[dict[str, Any]]:
    """回傳每張投影片的 dict（含 PIL Image）。一頁 PDF = 上下兩張投影片。"""
    pdf_path = Path(path)
    file_date = extract_file_date(pdf_path)
    slides: list[dict[str, Any]] = []
    last_section: str | None = None
    inferred_counter = 0

    with pymupdf.open(pdf_path) as doc:
        for pi, page in enumerate(doc):
            for half, clip in enumerate(split_halves(page)):
                text = page.get_text("text", clip=clip).strip()
                img = render(page, clip, dpi=dpi, max_edge=max_edge)
                n = SLIDE_NO_RE.search(text)
                if not n and len(text) < 20 and is_blank(img):
                    continue  # 最後一頁的空白下半
                inferred_counter += 1
                slide_no = int(n.group(1)) if n else None
                ch = CHAPTER_RE.search(text)
                # 小節：優先抓 "N.N ..." 開頭的行
                sec = None
                for line in text.splitlines():
                    mm = re.match(r"^\s*(\d+\.\d+\.?\s+.{3,90})$", line)
                    if mm:
                        sec = mm.group(1).strip()
                        break
                if sec:
                    last_section = sec
                slides.append(
                    dict(
                        pdf_page=pi + 1,
                        half=half,
                        slide_no=slide_no,
                        slide_no_inferred=(slide_no is None),
                        inferred_no=inferred_counter,
                        chapter_no=int(ch.group(1)) if ch else None,
                        chapter_title=ch.group(2).strip() if ch else None,
                        section=sec or last_section,
                        layer_text=text,
                        image=img,
                        file_date=file_date,
                    )
                )

    return slides
