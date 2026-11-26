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
    addresses_gap: Any = None  # v1 選用欄位（1 起算對應 diagnosis.gaps）；v0 允許缺漏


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


# ── SPEC_gap_v1 步驟 2.2：僅 v1 啟用之軟性後處理檢查（只標記 meta.flags，不重試）──

_PROCEDURAL_SEQUENCE_WORDS = ("首先", "接著", "然後", "最後", "第一步", "步驟")
_PROCEDURAL_NUMBERED_LINE_RE = re.compile(r"(?:^|\n)\s*\d+\s*[\.、\)）]")
_PROCEDURAL_NUMBERED_INLINE_RE = re.compile(r"(?:^|\s)[1-9]\.\s*\S")
_PROCEDURAL_CIRCLED_RE = re.compile(r"[①②③④⑤⑥⑦⑧⑨⑩]")
_PROCEDURAL_BULLET_LINE_RE = re.compile(r"(?:^|\n)\s*[-•](?:\s|$)")

_FULLWIDTH_TRANS = str.maketrans("０１２３４５６７８９．，", "0123456789.,")
_DIGIT_COMMA_RE = re.compile(r"(?<=\d),(?=\d)")
_NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?(?![A-Za-z0-9])")


def _is_valid_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def check_bad_gap_mapping(hints: list[dict[str, Any]], gaps: list[str]) -> bool:
    """檢查 v1 的 addresses_gap 映射是否合規。

    觸發條件（SPEC_gap_v1 步驟 2.2）：
    - gaps 為空卻有任何 hint 填入 addresses_gap
    - gaps 非空時，任一 hint 的 addresses_gap 不是 1..len(gaps) 內的整數
    - 第 1 層的 addresses_gap 不是 1
    """
    if not hints:
        return False

    n_gaps = len(gaps)
    if n_gaps == 0:
        return any(h.get("addresses_gap") is not None for h in hints)

    for idx, h in enumerate(hints):
        val = h.get("addresses_gap")
        if not _is_valid_strict_int(val) or val < 1 or val > n_gaps:
            return True
        if (h.get("level") == 1 or idx == 0) and val != 1:
            return True
    return False


def _get_layer3_text(hints: list[dict[str, Any]]) -> str:
    for h in hints:
        if h.get("level") == 3:
            return str(h.get("text") or "")
    return ""


def check_procedural_hint(hints: list[dict[str, Any]]) -> bool:
    """檢查第 3 層是否出現順序詞或編號／項目符號格式。"""
    text = _get_layer3_text(hints)
    if not text:
        return False
    if any(word in text for word in _PROCEDURAL_SEQUENCE_WORDS):
        return True
    if _PROCEDURAL_NUMBERED_LINE_RE.search(text):
        return True
    if _PROCEDURAL_NUMBERED_INLINE_RE.search(text):
        return True
    if _PROCEDURAL_CIRCLED_RE.search(text):
        return True
    if _PROCEDURAL_BULLET_LINE_RE.search(text):
        return True
    return False


def check_too_many_questions(hints: list[dict[str, Any]]) -> bool:
    """檢查第 3 層問號（全形 ？ 與半形 ?）總數是否 > 3。"""
    text = _get_layer3_text(hints)
    if not text:
        return False
    return (text.count("？") + text.count("?")) > 3


def extract_normalized_numbers(text: str) -> set[str]:
    """正規化全半形與千分位逗號後，擷取所有數字（含小數）之標準值字串集合。"""
    if not text:
        return set()
    normalized = text.translate(_FULLWIDTH_TRANS)
    normalized = _DIGIT_COMMA_RE.sub("", normalized)
    numbers: set[str] = set()
    for raw in _NUMBER_TOKEN_RE.findall(normalized):
        if "." in raw:
            # 去除小數末尾無意義的 0（例如 10.0 -> 10, 0.10 -> 0.1）
            canon = raw.rstrip("0").rstrip(".")
            numbers.add(canon or "0")
        else:
            numbers.add(str(int(raw)))
    return numbers


def check_repeats_question_numbers(
    question: str, hints: list[dict[str, Any]]
) -> bool:
    """檢查任一層引導文字是否包含與學生 question 相同的數字。"""
    q_nums = extract_normalized_numbers(question)
    if not q_nums or not hints:
        return False
    for h in hints:
        h_nums = extract_normalized_numbers(str(h.get("text") or ""))
        if q_nums & h_nums:
            return True
    return False


def evaluate_v1_soft_flags(
    *,
    coverage: str,
    question: str,
    gaps: list[str],
    hints: list[dict[str, Any]],
) -> list[str]:
    """執行 gap_diagnosis_v1 專屬的 4 項軟性品質標記（只標記，不觸發重試）。"""
    if coverage == "none" or not hints:
        return []
    flags: list[str] = []
    if check_bad_gap_mapping(hints, gaps):
        flags.append("bad_gap_mapping")
    if check_procedural_hint(hints):
        flags.append("procedural_hint")
    if check_too_many_questions(hints):
        flags.append("too_many_questions")
    if check_repeats_question_numbers(question, hints):
        flags.append("repeats_question_numbers")
    return flags
