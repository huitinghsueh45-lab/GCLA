"""Groq 視覺轉寫供應商（使用現行 groq 官方 Python SDK）。"""

from __future__ import annotations

import base64
from typing import Any

from groq import Groq

from gcla_kb.phase0.prompts import build_transcription_prompt
from gcla_kb.phase0.providers.base import (
    AdaptiveRateController,
    UsageAccumulator,
    run_with_retries,
)
from gcla_kb.phase0.schemas import ModelInfo, TokenUsage, TranscribeResult


def list_groq_vision_models(api_key: str) -> list[ModelInfo]:
    """透過現行 groq SDK 列出目前啟用且支援圖片輸入的模型。"""
    client = Groq(api_key=api_key)
    results: list[ModelInfo] = []

    for m in client.models.list().data:
        raw: dict[str, Any] = m.model_dump()
        if not raw.get("active", True):
            continue

        input_modalities = raw.get("input_modalities") or []
        output_modalities = raw.get("output_modalities") or []
        if "image" not in input_modalities:
            continue
        if output_modalities and "text" not in output_modalities:
            continue

        supported_features = raw.get("supported_features") or []
        supports_json = (
            "json_mode" in supported_features
            or "structured_outputs" in supported_features
        )
        notes_parts: list[str] = []
        if raw.get("context_window"):
            notes_parts.append(f"context={raw['context_window']}")
        if supported_features:
            notes_parts.append(f"features={','.join(supported_features)}")

        results.append(
            ModelInfo(
                id=raw["id"],
                display_name=raw.get("name") or raw["id"],
                provider="groq",
                input_modalities=list(input_modalities),
                supports_json=supports_json,
                notes="; ".join(notes_parts),
            )
        )

    return results


class GroqVisionProvider:
    """使用官方 groq SDK 的 Groq 視覺轉寫供應商。"""

    name = "groq"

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
                "config/phase0.yaml 的 providers.groq.model 尚未設定。"
                "請先執行 `python -m gcla_kb.phase0 list-models --provider groq` 挑選模型。"
            )
        self.model = model.strip()
        self.workers = workers
        self.min_interval_sec = min_interval_sec
        self._client = Groq(api_key=api_key, timeout=45.0)
        self.rate_controller = AdaptiveRateController(
            workers=workers, min_interval_sec=min_interval_sec
        )
        self.usage_accumulator = UsageAccumulator()

    def transcribe(self, image_png: bytes, layer_text: str) -> TranscribeResult:
        """透過 Chat Completions 送出單張 base64 PNG 與文字層，啟用 JSON 模式。"""
        prompt = build_transcription_prompt(layer_text)
        data_uri = "data:image/png;base64," + base64.b64encode(image_png).decode("ascii")

        def _invoke_once() -> tuple[str, TokenUsage]:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {"url": data_uri},
                            },
                        ],
                    }
                ],
                response_format={"type": "json_object"},
                temperature=0.0,
            )
            raw_text = (resp.choices[0].message.content or "") if resp.choices else ""
            usage_obj = getattr(resp, "usage", None)
            usage = TokenUsage(
                input_tokens=getattr(usage_obj, "prompt_tokens", None) if usage_obj else None,
                output_tokens=getattr(usage_obj, "completion_tokens", None) if usage_obj else None,
                total_tokens=getattr(usage_obj, "total_tokens", None) if usage_obj else None,
            )
            return raw_text, usage

        return run_with_retries(
            provider_name=self.name,
            model_name=self.model,
            rate_controller=self.rate_controller,
            usage_accumulator=self.usage_accumulator,
            invoke_once=_invoke_once,
        )
