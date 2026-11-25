"""Phase 0 步驟 7 單元測試：七項驗收樣本檢查邏輯與必過項判定。"""

from __future__ import annotations

from gcla_kb.phase0.compare import BENCHMARK_CASES, evaluate_provider_verdict
from gcla_kb.phase0.schemas import SlideRecord


def _make_record(**overrides) -> SlideRecord:
    base = dict(
        course_id="scm-2026f",
        subject="供應鏈管理",
        source_file="sample.pdf",
        file_date="2026-11-20",
        chapter_no=6,
        chapter_title="Designing global supply chain networks",
        section="6.1 Intro",
        slide_no=1,
        pdf_page=1,
        slide_role="concept",
        visible_markdown="Normal text",
        layer_text="Normal text",
        hidden_text=[],
        has_blank_fields=False,
        layer_garbled=False,
        topic_tags=["供應鏈"],
        notes="",
        layer_only_ratio=0.0,
        visible_only_ratio=0.0,
        flags=[],
        image_path="index/phase0/images/sample_s001.png",
        provider="gemini",
        model="gemini-3.6-flash",
        error=None,
    )
    base.update(overrides)
    return SlideRecord(**base)


def test_benchmark_cases_pass_and_fail_conditions() -> None:
    # Case 1: Ch6 s4 infographic BSI + McKinsey + flagged
    ok1, _ = BENCHMARK_CASES[0].check_fn(
        _make_record(
            slide_role="infographic",
            visible_markdown="BSI 2026 and McKinsey 2025 report",
            flags=["infographic"],
        )
    )
    assert ok1

    # Case 2: Ch6 s6 blank fields + visibility
    ok2, _ = BENCHMARK_CASES[1].check_fn(
        _make_record(has_blank_fields=True, hidden_text=["Lack of visibility"])
    )
    assert ok2

    # Case 3: Ch6 s7 blank fields + returns or hidden costs
    ok3, _ = BENCHMARK_CASES[2].check_fn(
        _make_record(has_blank_fields=True, hidden_text=["Hidden costs of offshoring"])
    )
    assert ok3

    # Case 4: Ch5 s3 Toyota infographic
    ok4, _ = BENCHMARK_CASES[3].check_fn(
        _make_record(
            slide_role="infographic",
            visible_markdown="Toyota global manufacturing facilities",
            flags=["infographic", "visible_only=0.80"],
        )
    )
    assert ok4

    # Case 5: Ch5 s5 infographic or visible_only
    ok5, _ = BENCHMARK_CASES[4].check_fn(
        _make_record(slide_role="concept", flags=["visible_only=0.65"])
    )
    assert ok5

    # Case 6: Ch6 s8 clean slide must NOT have blank_fields/hidden_in_layer/infographic
    ok6_pass, _ = BENCHMARK_CASES[5].check_fn(_make_record(flags=[]))
    ok6_fail, _ = BENCHMARK_CASES[5].check_fn(_make_record(flags=["blank_fields"]))
    assert ok6_pass
    assert not ok6_fail

    # Case 7: Ch6 s21 NPV formula
    ok7, _ = BENCHMARK_CASES[6].check_fn(
        _make_record(visible_markdown="NPV = C_0 + \\sum CF_t / (1 + k)^t", layer_garbled=True)
    )
    assert ok7


def test_verdict_requires_six_passes_and_must_pass_items() -> None:
    # 通過 6 項且必過項皆過 -> 可用
    cases_ok = [
        {"item_no": i, "must_pass": i in (2, 3), "passed": i != 7}
        for i in range(1, 8)
    ]
    usable, passed, must_ok = evaluate_provider_verdict(cases_ok)
    assert usable is True
    assert passed == 6
    assert must_ok is True

    # 即使通過 6 項，但必過項 2 未過 -> 不可用
    cases_must_fail = [
        {"item_no": i, "must_pass": i in (2, 3), "passed": i != 2}
        for i in range(1, 8)
    ]
    usable2, passed2, must_ok2 = evaluate_provider_verdict(cases_must_fail)
    assert usable2 is False
    assert passed2 == 6
    assert must_ok2 is False
