"""Phase 0 步驟 3：視覺供應商抽象介面、速率控制與重試機制。"""

from __future__ import annotations

import json
import random
import threading
import time
from collections.abc import Callable
from typing import Protocol

from pydantic import ValidationError

from gcla_kb.phase0.prompts import clean_json_response
from gcla_kb.phase0.schemas import TokenUsage, TranscribeResult, VisionTranscriptPayload


class VisionProvider(Protocol):
    """視覺轉寫供應商統一介面（對應 SPEC_phase0.md 步驟 3）。"""

    name: str
    model: str
    workers: int
    min_interval_sec: float

    def transcribe(self, image_png: bytes, layer_text: str) -> TranscribeResult:
        """傳送單張 PNG 圖片與 PDF 文字層，回傳驗證後的轉寫結果。"""
        ...


class AdaptiveRateController:
    """執行緒安全的最小間隔速率控制與 429 自適應降載控制器。"""

    def __init__(self, workers: int = 2, min_interval_sec: float = 1.0) -> None:
        self._lock = threading.Lock()
        self._base_workers = max(1, workers)
        self._effective_workers = max(1, workers)
        self._min_interval_sec = max(0.0, min_interval_sec)
        self._last_request_ts = 0.0
        self._in_flight_cond = threading.Condition(self._lock)
        self._in_flight = 0
        self.rate_limit_hits = 0

    @property
    def effective_workers(self) -> int:
        with self._lock:
            return self._effective_workers

    def acquire_slot(self) -> None:
        """取得並發名額並遵守 min_interval_sec 間隔。"""
        with self._in_flight_cond:
            while self._in_flight >= self._effective_workers:
                self._in_flight_cond.wait()
            now = time.monotonic()
            wait = self._min_interval_sec - (now - self._last_request_ts)
            if wait > 0:
                time.sleep(wait)
            self._last_request_ts = time.monotonic()
            self._in_flight += 1

    def release_slot(self) -> None:
        """釋放並發名額。"""
        with self._in_flight_cond:
            self._in_flight = max(0, self._in_flight - 1)
            self._in_flight_cond.notify_all()

    def notify_rate_limit(self) -> None:
        """遭遇 429 限流時降低有效並行數並略微拉長請求間隔。"""
        with self._in_flight_cond:
            self.rate_limit_hits += 1
            if self._effective_workers > 1:
                self._effective_workers -= 1
            self._min_interval_sec = min(10.0, max(self._min_interval_sec * 1.5, 1.5))


class UsageAccumulator:
    """執行緒安全的 token 與呼叫次數累計器。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.api_calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.total_tokens = 0
        self.has_usage_data = False

    def add(self, usage: TokenUsage) -> None:
        with self._lock:
            self.api_calls += 1
            if usage.input_tokens is not None:
                self.input_tokens += usage.input_tokens
                self.has_usage_data = True
            if usage.output_tokens is not None:
                self.output_tokens += usage.output_tokens
                self.has_usage_data = True
            if usage.total_tokens is not None:
                self.total_tokens += usage.total_tokens
                self.has_usage_data = True
            elif usage.input_tokens is not None or usage.output_tokens is not None:
                self.total_tokens += (usage.input_tokens or 0) + (usage.output_tokens or 0)

    def snapshot(self) -> dict[str, int | bool]:
        with self._lock:
            return {
                "api_calls": self.api_calls,
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "total_tokens": self.total_tokens,
                "has_usage_data": self.has_usage_data,
            }


def is_rate_limit_error(exc: Exception) -> bool:
    """判斷例外是否為 HTTP 429 / 限流錯誤。"""
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status == 429:
        return True
    msg = str(exc).lower()
    return "429" in msg or "rate limit" in msg or "resource_exhausted" in msg or "too many requests" in msg


def is_transient_error(exc: Exception) -> bool:
    """判斷例外是否為可重試的暫時性錯誤（429、5xx、逾時、連線錯誤）。"""
    if is_rate_limit_error(exc):
        return True
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if isinstance(status, int) and status in {408, 409, 500, 502, 503, 504}:
        return True
    msg = str(exc).lower()
    transient_keywords = (
        "timeout",
        "timed out",
        "temporarily unavailable",
        "service unavailable",
        "internal server error",
        "bad gateway",
        "gateway timeout",
        "connection reset",
        "connection aborted",
        "overloaded",
    )
    return any(k in msg for k in transient_keywords)


def parse_and_validate_payload(raw_text: str) -> VisionTranscriptPayload:
    """清理並以 Pydantic 嚴格驗證模型回傳的 JSON 文字。"""
    cleaned = clean_json_response(raw_text)
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("模型回應必須為 JSON 物件（dict）")
    return VisionTranscriptPayload.model_validate(data)


def run_with_retries(
    *,
    provider_name: str,
    model_name: str,
    rate_controller: AdaptiveRateController,
    usage_accumulator: UsageAccumulator,
    invoke_once: Callable[[], tuple[str, TokenUsage]],
    max_api_retries: int = 5,
    max_parse_attempts: int = 2,
) -> TranscribeResult:
    """統一執行：速率控制 + 429/暫時性錯誤指數退避（最多 5 次）+ 解析失敗最多 2 次。"""
    started = time.perf_counter()
    last_raw = ""
    accumulated_input = 0
    accumulated_output = 0
    accumulated_total = 0
    saw_usage = False
    last_error = "未知錯誤"

    for parse_attempt in range(1, max_parse_attempts + 1):
        api_raw: str | None = None
        for api_attempt in range(1, max_api_retries + 1):
            backoff_to_sleep: float | None = None
            rate_controller.acquire_slot()
            try:
                raw_text, usage = invoke_once()
                usage_accumulator.add(usage)
                if usage.input_tokens is not None:
                    accumulated_input += usage.input_tokens
                    saw_usage = True
                if usage.output_tokens is not None:
                    accumulated_output += usage.output_tokens
                    saw_usage = True
                if usage.total_tokens is not None:
                    accumulated_total += usage.total_tokens
                    saw_usage = True
                api_raw = raw_text
                last_raw = raw_text
                break
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                if is_rate_limit_error(exc):
                    rate_controller.notify_rate_limit()
                if is_transient_error(exc) and api_attempt < max_api_retries:
                    backoff_to_sleep = (2 ** (api_attempt - 1)) * 1.5 + random.uniform(0.0, 0.5)
                else:
                    return TranscribeResult(
                        payload=None,
                        raw_text=last_raw,
                        provider=provider_name,
                        model=model_name,
                        usage=TokenUsage(
                            input_tokens=accumulated_input if saw_usage else None,
                            output_tokens=accumulated_output if saw_usage else None,
                            total_tokens=accumulated_total if saw_usage else None,
                        ),
                        elapsed_sec=round(time.perf_counter() - started, 3),
                        error=f"API 呼叫失敗（第 {api_attempt} 次）：{last_error}",
                    )
            finally:
                rate_controller.release_slot()

            if backoff_to_sleep is not None:
                print(
                    f"  [{provider_name}] 暫時錯誤/限流（第 {api_attempt}/{max_api_retries} 次），"
                    f"effective_workers={rate_controller.effective_workers}，等待 {backoff_to_sleep:.1f}s 重試...",
                    flush=True,
                )
                time.sleep(backoff_to_sleep)
                continue

        if api_raw is None:
            break

        try:
            payload = parse_and_validate_payload(api_raw)
            return TranscribeResult(
                payload=payload,
                raw_text=api_raw,
                provider=provider_name,
                model=model_name,
                usage=TokenUsage(
                    input_tokens=accumulated_input if saw_usage else None,
                    output_tokens=accumulated_output if saw_usage else None,
                    total_tokens=accumulated_total if saw_usage else None,
                ),
                elapsed_sec=round(time.perf_counter() - started, 3),
                error=None,
            )
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            last_error = f"JSON 解析或格式驗證失敗（第 {parse_attempt}/{max_parse_attempts} 次）：{exc}"
            if parse_attempt >= max_parse_attempts:
                break

    return TranscribeResult(
        payload=None,
        raw_text=last_raw,
        provider=provider_name,
        model=model_name,
        usage=TokenUsage(
            input_tokens=accumulated_input if saw_usage else None,
            output_tokens=accumulated_output if saw_usage else None,
            total_tokens=accumulated_total if saw_usage else None,
        ),
        elapsed_sec=round(time.perf_counter() - started, 3),
        error=last_error,
    )
