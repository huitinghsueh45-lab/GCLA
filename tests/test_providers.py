"""Phase 0 步驟 3 與步驟 4 單元測試：JSON 清理、Pydantic 驗證、重試與限流降載。"""

from __future__ import annotations

import json

import pytest

from gcla_kb.phase0.prompts import LAYER_TEXT_MAX_CHARS, build_transcription_prompt, clean_json_response
from gcla_kb.phase0.providers.base import (
    AdaptiveRateController,
    UsageAccumulator,
    parse_and_validate_payload,
    run_with_retries,
)
from gcla_kb.phase0.schemas import TokenUsage


def test_prompt_truncates_layer_text_at_6000() -> None:
    long_text = "A" * 8000
    prompt = build_transcription_prompt(long_text)
    assert "A" * LAYER_TEXT_MAX_CHARS in prompt
    assert "A" * (LAYER_TEXT_MAX_CHARS + 1) not in prompt


def test_clean_json_response_strips_think_and_fences() -> None:
    raw = '<think>reasoning...</think>\n```json\n{"a": 1}\n```'
    assert clean_json_response(raw) == '{"a": 1}'


def test_pydantic_rejects_missing_field_or_wrong_type() -> None:
    valid_json = json.dumps(
        {
            "visible_markdown": "Hello",
            "slide_role": "concept",
            "has_blank_fields": False,
            "hidden_in_layer": [],
            "layer_garbled": False,
            "topic_tags": ["供應鏈", "網路設計"],
            "notes": "",
        }
    )
    payload = parse_and_validate_payload(valid_json)
    assert payload.slide_role == "concept"

    # 型別不符（has_blank_fields 給字串而非 bool）應失敗
    bad_type = json.dumps(
        {
            "visible_markdown": "Hello",
            "slide_role": "concept",
            "has_blank_fields": "false",
            "hidden_in_layer": [],
            "layer_garbled": False,
            "topic_tags": ["供應鏈"],
            "notes": "",
        }
    )
    with pytest.raises(Exception):
        parse_and_validate_payload(bad_type)

    # 缺少欄位應失敗
    missing_field = json.dumps({"visible_markdown": "Hello"})
    with pytest.raises(Exception):
        parse_and_validate_payload(missing_field)


def test_retry_on_429_reduces_effective_workers_and_succeeds() -> None:
    controller = AdaptiveRateController(workers=2, min_interval_sec=0.0)
    acc = UsageAccumulator()
    calls = {"n": 0}

    valid_json = json.dumps(
        {
            "visible_markdown": "Slide OK",
            "slide_role": "concept",
            "has_blank_fields": False,
            "hidden_in_layer": [],
            "layer_garbled": False,
            "topic_tags": ["測試"],
            "notes": "",
        }
    )

    class FakeRateLimitError(RuntimeError):
        status_code = 429

    def invoke() -> tuple[str, TokenUsage]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise FakeRateLimitError("HTTP 429 rate limit exceeded")
        return valid_json, TokenUsage(input_tokens=100, output_tokens=50, total_tokens=150)

    res = run_with_retries(
        provider_name="gemini",
        model_name="test-model",
        rate_controller=controller,
        usage_accumulator=acc,
        invoke_once=invoke,
    )
    assert res.ok
    assert calls["n"] == 2
    assert controller.effective_workers == 1
    assert controller.rate_limit_hits == 1
    assert res.usage.total_tokens == 150


def test_two_parse_failures_returns_error() -> None:
    controller = AdaptiveRateController(workers=1, min_interval_sec=0.0)
    acc = UsageAccumulator()
    calls = {"n": 0}

    def invoke() -> tuple[str, TokenUsage]:
        calls["n"] += 1
        return "not valid json", TokenUsage(input_tokens=10, output_tokens=5, total_tokens=15)

    res = run_with_retries(
        provider_name="groq",
        model_name="test-model",
        rate_controller=controller,
        usage_accumulator=acc,
        invoke_once=invoke,
    )
    assert not res.ok
    assert res.error is not None
    assert calls["n"] == 2
