"""Phase 0 步驟 5：文字層與畫面轉寫比對與旗標產生模組。"""

from __future__ import annotations

import re

from gcla_kb.phase0.config import ThresholdsConfig

# 固定頁首頁尾移除樣式（跨行頁尾支援 \s+）
_CHAPTER_HEADER_RE = re.compile(r"Chapter\s+\d{1,2}\s*:[^\n]*", re.I)
_FOOTER_RE = re.compile(r"(?:^|\s)\d{1,3}\s+SCM\s+JY\s+Lai/NCHU[^\n]*", re.I)
_ADAPTED_RE = re.compile(r"Adapted\s+from\s+Chopra\s*&\s*Meindl[^\n]*", re.I)

_DIGIT_COMMA_RE = re.compile(r"(?<=\d),(?=\d)")
_EN_WORD_RE = re.compile(r"[A-Za-z]{3,}")
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")


def strip_boilerplate(text: str) -> str:
    """清除文字層（或轉寫文）中的固定頁首與頁尾。"""
    cleaned = text or ""
    cleaned = _CHAPTER_HEADER_RE.sub(" ", cleaned)
    cleaned = _FOOTER_RE.sub(" ", cleaned)
    cleaned = _ADAPTED_RE.sub(" ", cleaned)
    return cleaned.strip()


def tokenize(text: str) -> set[str]:
    """萃取比對用 tokens：英文單字（≥3 字母小寫）、數字、中文相鄰兩字組合。"""
    normalized = _DIGIT_COMMA_RE.sub("", text or "")
    tokens: set[str] = set()

    for w in _EN_WORD_RE.findall(normalized):
        tokens.add(w.lower())

    for num in _NUMBER_RE.findall(normalized):
        tokens.add(num)

    for run in _CJK_RUN_RE.findall(normalized):
        if len(run) >= 2:
            for i in range(len(run) - 1):
                tokens.add(run[i : i + 2])

    return tokens


def compute_diff_ratios(layer_text: str, visible_markdown: str) -> tuple[float, float]:
    """計算 layer_only_ratio 與 visible_only_ratio。

    - layer_only_ratio = |L - V| / |L|
    - visible_only_ratio = |V - L| / |V|
    """
    layer_clean = strip_boilerplate(layer_text)
    visible_clean = strip_boilerplate(visible_markdown)

    layer_tokens = tokenize(layer_clean)
    visible_tokens = tokenize(visible_clean)

    layer_only = (
        len(layer_tokens - visible_tokens) / len(layer_tokens)
        if layer_tokens
        else 0.0
    )
    visible_only = (
        len(visible_tokens - layer_tokens) / len(visible_tokens)
        if visible_tokens
        else 0.0
    )
    return round(layer_only, 4), round(visible_only, 4)


def compute_flags(
    *,
    error: str | None,
    has_blank_fields: bool,
    hidden_text: list[str],
    layer_garbled: bool,
    slide_role: str,
    layer_only_ratio: float,
    visible_only_ratio: float,
    slide_no_inferred: bool,
    thresholds: ThresholdsConfig,
) -> list[str]:
    """依 SPEC_phase0.md 步驟 5 規則產生旗標清單。"""
    flags: list[str] = []

    if error:
        flags.append("api_error")
    else:
        if has_blank_fields:
            flags.append("blank_fields")
        if any(item.strip() for item in hidden_text):
            flags.append("hidden_in_layer")
        if layer_garbled:
            flags.append("layer_garbled")
        if slide_role == "infographic":
            flags.append("infographic")
        if layer_only_ratio > thresholds.layer_only:
            flags.append(f"layer_only={layer_only_ratio:.2f}")
        if visible_only_ratio > thresholds.visible_only:
            flags.append(f"visible_only={visible_only_ratio:.2f}")

    if slide_no_inferred:
        flags.append("slide_no_inferred")

    return flags
