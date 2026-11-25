"""Phase 0 步驟 5 單元測試：比對比例與旗標產生。"""

from __future__ import annotations

import pytest

from gcla_kb.phase0.config import ThresholdsConfig
from gcla_kb.phase0.diff_flags import (
    compute_diff_ratios,
    compute_flags,
    strip_boilerplate,
    tokenize,
)


def test_strip_boilerplate_handles_multiline_footer() -> None:
    raw = (
        "Chapter 6: Designing global supply chain networks\n"
        "Supply chain risk mitigation\n"
        "Adapted from Chopra & Meindl (2019)\n"
        "6\nSCM\nJY Lai/NCHU"
    )
    cleaned = strip_boilerplate(raw)
    assert "Chapter 6" not in cleaned
    assert "Chopra" not in cleaned
    assert "JY Lai/NCHU" not in cleaned
    assert "Supply chain risk mitigation" in cleaned


def test_tokenize_english_numbers_and_chinese_bigrams() -> None:
    tokens = tokenize("AI in Supply Chain 2026 供應鏈網路 5,471")
    # 英文須 >= 3 字母小寫（排除 AI, in）
    assert "ai" not in tokens
    assert "in" not in tokens
    assert {"supply", "chain"}.issubset(tokens)
    # 數字（含去千分位逗號）
    assert {"2026", "5471"}.issubset(tokens)
    # 中文相鄰兩字組合
    assert {"供應", "應鏈", "鏈網", "網路"}.issubset(tokens)


def test_compute_diff_ratios_exact_values() -> None:
    # L = {"alpha", "beta", "gamma", "delta"} (4 tokens)
    # V = {"alpha", "beta", "epsilon", "zeta"} (4 tokens)
    # |L - V| / |L| = 2/4 = 0.50; |V - L| / |V| = 2/4 = 0.50
    layer = "Chapter 5: Title\nalpha beta gamma delta\n12\nSCM\nJY Lai/NCHU"
    visible = "alpha beta epsilon zeta"
    l_ratio, v_ratio = compute_diff_ratios(layer, visible)
    assert l_ratio == pytest.approx(0.5)
    assert v_ratio == pytest.approx(0.5)


def test_compute_flags_all_conditions() -> None:
    thresholds = ThresholdsConfig(layer_only=0.35, visible_only=0.50)

    flags = compute_flags(
        error=None,
        has_blank_fields=True,
        hidden_text=["visibility"],
        layer_garbled=True,
        slide_role="infographic",
        layer_only_ratio=0.42,
        visible_only_ratio=0.61,
        slide_no_inferred=True,
        thresholds=thresholds,
    )
    assert flags == [
        "blank_fields",
        "hidden_in_layer",
        "layer_garbled",
        "infographic",
        "layer_only=0.42",
        "visible_only=0.61",
        "slide_no_inferred",
    ]


def test_compute_flags_clean_slide_and_api_error() -> None:
    thresholds = ThresholdsConfig(layer_only=0.35, visible_only=0.50)

    clean_flags = compute_flags(
        error=None,
        has_blank_fields=False,
        hidden_text=[],
        layer_garbled=False,
        slide_role="concept",
        layer_only_ratio=0.10,
        visible_only_ratio=0.12,
        slide_no_inferred=False,
        thresholds=thresholds,
    )
    assert clean_flags == []

    err_flags = compute_flags(
        error="timeout",
        has_blank_fields=False,
        hidden_text=[],
        layer_garbled=False,
        slide_role="other",
        layer_only_ratio=1.0,
        visible_only_ratio=0.0,
        slide_no_inferred=True,
        thresholds=thresholds,
    )
    assert err_flags == ["api_error", "slide_no_inferred"]
