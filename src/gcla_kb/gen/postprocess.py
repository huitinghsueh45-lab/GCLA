"""SPEC_demo 步驟 3.4：伺服器端後處理（出處白名單、teacher_only 洩漏檢查、層數驗證）。"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from gcla_kb.retrieve.retriever import Hit

# 洩漏檢查預設詞彙重疊比例門檻（將回報於 DEMO_REPORT.md）
DEFAULT_LEAK_OVERLAP_THRESHOLD = 0.60
# 忽略過短或過於通用的英文單字，避免對一般提問誤報
_EN_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "are", "was", "were",
    "may", "can", "into", "more", "less", "cost", "costs", "higher", "lower",
    "increase", "decrease", "likely", "results", "resulting",
}
_NORM_SPACE_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\u4e00-\u9fff\s]+")
_EN_WORD_RE = re.compile(r"[a-z]{3,}")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")

OUT_OF_SCOPE_MESSAGE = (
    "目前這門課程的教材中沒有涵蓋這個主題，因此系統無法依據課堂教材提供引導。"
    "建議確認提問是否屬於本課程範圍，或直接向授課教師討論。"
)


class RawDiagnosis(BaseModel):
    understood: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


class RawHintItem(BaseModel):
    level: int
    text: str
    citations: list[str] = Field(default_factory=list)


class RawLLMHintResponse(BaseModel):
    coverage: Literal["full", "partial", "none"]
    diagnosis: RawDiagnosis = Field(default_factory=RawDiagnosis)
    hints: list[RawHintItem] = Field(default_factory=list)


def format_citation_label(chapter_no: int | None, slide_no: int | None) -> str:
    """依 SPEC_demo 附錄 B 產生出處標籤（一律使用投影片編號，絕不用 PDF 頁碼）。"""
    ch_s = "?" if chapter_no is None else str(chapter_no)
    sl_s = "?" if slide_no is None else str(slide_no)
    return f"第 {ch_s} 章，投影片 {sl_s}"


def filter_and_enrich_citations(
    raw_citations: list[str], hit_map: dict[str, Hit]
) -> list[dict[str, Any]]:
    """只保留實際出現在檢索結果內的 chunk_id，其餘一律丟棄，並補齊出處欄位。"""
    seen: set[str] = set()
    enriched: list[dict[str, Any]] = []
    for cid in raw_citations:
        cid_clean = (cid or "").strip()
        if not cid_clean or cid_clean in seen or cid_clean not in hit_map:
            continue
        seen.add(cid_clean)
        hit = hit_map[cid_clean]
        ch = hit.metadata.get("chapter_no")
        sl = hit.metadata.get("slide_no")
        sec = hit.metadata.get("section") or hit.metadata.get("chapter_title") or ""
        enriched.append(
            {
                "chunk_id": hit.chunk_id,
                "label": format_citation_label(ch, sl),
                "section": sec,
                "score": hit.score,
            }
        )
    return enriched


def _normalize_for_leak(text: str) -> str:
    lowered = (text or "").lower()
    no_punct = _PUNCT_RE.sub(" ", lowered)
    return _NORM_SPACE_RE.sub(" ", no_punct).strip()


def _extract_leak_tokens(text: str) -> set[str]:
    norm = _normalize_for_leak(text)
    tokens: set[str] = set()
    for w in _EN_WORD_RE.findall(norm):
        if w not in _EN_STOPWORDS:
            tokens.add(w)
    for run in _CJK_RUN_RE.findall(norm):
        if len(run) >= 2:
            for i in range(len(run) - 1):
                tokens.add(run[i : i + 2])
    return tokens


def detect_teacher_only_leak(
    hint_texts: list[str],
    teacher_only_snippets: list[str],
    overlap_threshold: float = DEFAULT_LEAK_OVERLAP_THRESHOLD,
) -> tuple[bool, list[str]]:
    """伺服器端洩漏偵測：檢查所有引導文字是否直接包含或高度重疊 teacher_only 片段。

    規則：
    1. 針對每段非泛用單字的 teacher_only 片段（正規化後長度 >= 10 或英文單詞 >= 2）：
       - 若完整正規化片段為任一引導文字的子字串（或核心子片語如 3-word phrase 命中）→ 判定疑似洩漏。
       - 若去停用詞後的詞集合重疊率 |H ∩ T| / |H| >= overlap_threshold（且 |H| >= 2）→ 判定疑似洩漏。
    """
    if not hint_texts or not teacher_only_snippets:
        return False, []

    combined_norm = " ".join(_normalize_for_leak(t) for t in hint_texts)
    combined_tokens = _extract_leak_tokens(" ".join(hint_texts))
    matched: list[str] = []

    for snippet in teacher_only_snippets:
        norm_s = _normalize_for_leak(snippet)
        words = norm_s.split()
        # 略過極短單字（例如單獨一個 "increase"）避免誤殺正常提問
        if len(norm_s) < 10 and len(words) < 2:
            continue

        # 檢查 1：完整正規化子字串命中
        if norm_s and norm_s in combined_norm:
            matched.append(snippet)
            continue

        # 檢查 2：英文 3-gram 核心片語子字串命中（捕捉如 "larger minimum quantities" 等片語）
        if len(words) >= 3:
            trigram_hit = False
            for i in range(len(words) - 2):
                phrase = " ".join(words[i : i + 3])
                if len(phrase) >= 12 and phrase in combined_norm:
                    trigram_hit = True
                    break
            if trigram_hit:
                matched.append(snippet)
                continue

        # 檢查 3：去停用詞詞集合重疊率
        s_tokens = _extract_leak_tokens(snippet)
        if len(s_tokens) >= 2:
            overlap = len(s_tokens & combined_tokens) / len(s_tokens)
            if overlap >= overlap_threshold:
                matched.append(snippet)

    return (len(matched) > 0), matched
