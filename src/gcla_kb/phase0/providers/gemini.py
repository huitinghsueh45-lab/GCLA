"""Gemini 視覺轉寫供應商（使用現行 google-genai SDK 與 Interactions API）。"""

from __future__ import annotations

import base64
import threading
from typing import Any

from google import genai

from gcla_kb.phase0.prompts import build_transcription_prompt
from gcla_kb.phase0.providers.base import (
    AdaptiveRateController,
    UsageAccumulator,
    run_with_retries,
)
from gcla_kb.phase0.schemas import (
    ModelInfo,
    TokenUsage,
    TranscribeResult,
    VisionTranscriptPayload,
)

# 排除非影像轉文字理解用途之模型關鍵字（生圖、生影片、語音、代理、嵌入）
_EXCLUDED_NAME_PATTERNS = (
    "-image",
    "nano-banana",
    "embedding",
    "-tts",
    "transcribe",
    "lyria",
    "veo",
    "omni",
    "antigravity-",
    "deep-research-",
)


def list_gemini_vision_models(api_key: str) -> list[ModelInfo]:
    """透過現行 google-genai SDK 列出支援圖片輸入與文字輸出的 Gemini 模型。"""
    client = genai.Client(api_key=api_key)
    results: list[ModelInfo] = []

    for m in client.models.list():
        raw_name = (getattr(m, "name", None) or "").strip()
        model_id = raw_name.removeprefix("models/")
        if not model_id:
            continue

        actions = list(getattr(m, "supported_actions", None) or [])
        if "generateContent" not in actions:
            continue

        lower_id = model_id.lower()
        if any(pat in lower_id for pat in _EXCLUDED_NAME_PATTERNS):
            continue

        # 僅保留多模態 Gemini / Gemma 4 對話理解模型
        if not (lower_id.startswith("gemini-") or lower_id.startswith("gemma-4")):
            continue

        notes_parts: list[str] = []
        if lower_id.startswith("gemini-2.5-") or lower_id.startswith("gemini-2.0-"):
            notes_parts.append("舊版（官方建議改用 3.x / 4.x）")
        display_name = getattr(m, "display_name", None) or model_id

        results.append(
            ModelInfo(
                id=model_id,
                display_name=display_name,
                provider="gemini",
                input_modalities=["text", "image"],
                supports_json=True,
                notes="; ".join(notes_parts),
            )
        )

    return results


def _extract_gemini_usage(interaction: Any) -> TokenUsage:
    """從 Interactions API 回應萃取 token 用量。"""
    usage = getattr(interaction, "usage", None)
    if usage is None:
        return TokenUsage()
    input_tokens = getattr(usage, "total_input_tokens", None)
    output_tokens = getattr(usage, "total_output_tokens", None)
    total_tokens = getattr(usage, "total_tokens", None)
    return TokenUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
    )


class GeminiVisionProvider:
    """使用 google-genai SDK 的 Gemini 視覺轉寫供應商。"""

    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        workers: int = 2,
        min_interval_sec: float = 1.0,
    ) -> None:
        if not model.strip():
            raise ValueError(
                "config/phase0.yaml 的 providers.gemini.model 尚未設定。"
                "請先執行 `python -m gcla_kb.phase0 list-models --provider gemini` 挑選模型。"
            )
        self.model = model.strip()
        self.workers = workers
        self.min_interval_sec = min_interval_sec
        self._api_key = api_key
        self._thread_local = threading.local()
        self.rate_controller = AdaptiveRateController(
            workers=workers, min_interval_sec=min_interval_sec
        )
        self.usage_accumulator = UsageAccumulator()
        self._response_schema = VisionTranscriptPayload.model_json_schema()

    def _get_client(self) -> genai.Client:
        client = getattr(self._thread_local, "client", None)
        if client is None:
            client = genai.Client(
                api_key=self._api_key,
                http_options={
                    "timeout": 45000,
                    "retry_options": {"attempts": 1},
                },
            )
            self._thread_local.client = client
        return client

    def transcribe(self, image_png: bytes, layer_text: str) -> TranscribeResult:
        """透過 Interactions API 送出單張 PNG 投影片與文字層，要求嚴格 JSON Schema 輸出。"""
        prompt = build_transcription_prompt(layer_text)
        b64_png = base64.b64encode(image_png).decode("ascii")

        def _invoke_once() -> tuple[str, TokenUsage]:
            interaction = self._get_client().interactions.create(
                model=self.model,
                input=[
                    {"type": "text", "text": prompt},
                    {
                        "type": "image",
                        "data": b64_png,
                        "mime_type": "image/png",
                    },
                ],
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": self._response_schema,
                },
                store=False,
                timeout=45.0,
            )
            raw_text = interaction.output_text or ""
            usage = _extract_gemini_usage(interaction)
            return raw_text, usage

        return run_with_retries(
            provider_name=self.name,
            model_name=self.model,
            rate_controller=self.rate_controller,
            usage_accumulator=self.usage_accumulator,
            invoke_once=_invoke_once,
        )
