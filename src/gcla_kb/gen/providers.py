"""LLM 文字生成供應商抽象層（Groq 與 Gemini）與 list-models 查詢。"""

from __future__ import annotations

import random
import time
from pathlib import Path
from typing import Any, Protocol

from google import genai
from groq import Groq
from pydantic import BaseModel, Field

from gcla_kb.demo_config import GenerationConfig
from gcla_kb.phase0.config import get_api_key
from gcla_kb.phase0.prompts import clean_json_response
from gcla_kb.phase0.providers.base import is_rate_limit_error, is_transient_error
from gcla_kb.phase0.schemas import ModelInfo, TokenUsage

# Gemini 排除非文字生成對話用途模型
_GEMINI_TEXT_EXCLUDED = (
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

# Groq 標註安全審核類小模型（不適合作為引導助教）
_GROQ_GUARD_PATTERNS = ("prompt-guard", "safeguard")


class GenResult(BaseModel):
    """LLMProvider.generate_json 的統一回傳物件。"""

    raw_text: str
    cleaned_json_text: str
    provider: str
    model: str
    usage: TokenUsage = Field(default_factory=TokenUsage)
    elapsed_sec: float = 0.0


class LLMProvider(Protocol):
    """引導生成 LLM 供應商統一介面（SPEC_demo 步驟 3.1）。"""

    name: str
    model: str

    def generate_json(self, system: str, user: str) -> GenResult:
        """傳送 system + user 提示詞，回傳 JSON 文字與 token 用量。"""
        ...


def list_text_models(
    provider_name: str, project_root: Path | None = None
) -> list[ModelInfo]:
    """查詢指定供應商現行可用的文字生成模型（不得憑記憶硬寫模型 ID）。"""
    name = provider_name.lower().strip()
    api_key = get_api_key(name, project_root=project_root)

    if name == "groq":
        client = Groq(api_key=api_key, timeout=30.0)
        models: list[ModelInfo] = []
        for m in client.models.list().data:
            raw: dict[str, Any] = m.model_dump()
            if not raw.get("active", True):
                continue
            in_mod = raw.get("input_modalities") or []
            out_mod = raw.get("output_modalities") or []
            if "text" not in in_mod or "text" not in out_mod:
                continue
            mid = raw["id"]
            if any(pat in mid.lower() for pat in _GROQ_GUARD_PATTERNS):
                continue
            feats = raw.get("supported_features") or []
            notes_parts: list[str] = []
            if raw.get("context_window"):
                notes_parts.append(f"context={raw['context_window']}")
            if feats:
                notes_parts.append(f"features={','.join(feats)}")
            models.append(
                ModelInfo(
                    id=mid,
                    display_name=raw.get("name") or mid,
                    provider="groq",
                    input_modalities=list(in_mod),
                    supports_json=("json_mode" in feats or "structured_outputs" in feats),
                    notes="; ".join(notes_parts),
                )
            )
        return models

    if name == "gemini":
        client = genai.Client(api_key=api_key, http_options={"timeout": 30000})
        models = []
        for m in client.models.list():
            raw_name = (getattr(m, "name", None) or "").strip()
            mid = raw_name.removeprefix("models/")
            if not mid:
                continue
            actions = list(getattr(m, "supported_actions", None) or [])
            if "generateContent" not in actions:
                continue
            low = mid.lower()
            if any(pat in low for pat in _GEMINI_TEXT_EXCLUDED):
                continue
            if not (low.startswith("gemini-") or low.startswith("gemma-")):
                continue
            note = "舊版（官方建議改用 3.x / 4.x）" if low.startswith(("gemini-2.5-", "gemini-2.0-")) else ""
            models.append(
                ModelInfo(
                    id=mid,
                    display_name=getattr(m, "display_name", None) or mid,
                    provider="gemini",
                    input_modalities=["text"],
                    supports_json=True,
                    notes=note,
                )
            )
        return models

    raise ValueError(f"不支援的文字生成供應商：{provider_name}（支援 groq | gemini）")


def _retry_api_call(fn, max_retries: int = 5):
    """對 429 限流與暫時性錯誤進行指數退避重試。"""
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if (is_rate_limit_error(exc) or is_transient_error(exc)) and attempt < max_retries:
                backoff = (2 ** (attempt - 1)) * 1.5 + random.uniform(0.0, 0.5)
                time.sleep(backoff)
                continue
            raise
    assert last_exc is not None
    raise last_exc


class GroqLLMProvider:
    """使用官方 groq SDK 的文字 JSON 生成供應商。"""

    name = "groq"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        temperature: float = 0.6,
        max_output_tokens: int = 1500,
        reasoning_effort: str | None = None,
    ) -> None:
        if not model.strip():
            raise ValueError(
                "config/demo.yaml 的 generation.model 尚未設定。"
                "請先執行 `python -m gcla_kb.gen list-models --provider groq` 挑選模型。"
            )
        self.model = model.strip()
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.reasoning_effort = (reasoning_effort or "").strip() or None
        self._client = Groq(api_key=api_key, timeout=45.0)

    def generate_json(self, system: str, user: str) -> GenResult:
        t0 = time.perf_counter()

        def _call():
            kwargs: dict[str, Any] = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "response_format": {"type": "json_object"},
                "temperature": self.temperature,
                "max_tokens": self.max_output_tokens,
            }
            if self.reasoning_effort is not None:
                kwargs["reasoning_effort"] = self.reasoning_effort
            return self._client.chat.completions.create(**kwargs)

        resp = _retry_api_call(_call)
        raw_text = (resp.choices[0].message.content or "") if resp.choices else ""
        usage_obj = getattr(resp, "usage", None)
        usage = TokenUsage(
            input_tokens=getattr(usage_obj, "prompt_tokens", None) if usage_obj else None,
            output_tokens=getattr(usage_obj, "completion_tokens", None) if usage_obj else None,
            total_tokens=getattr(usage_obj, "total_tokens", None) if usage_obj else None,
        )
        return GenResult(
            raw_text=raw_text,
            cleaned_json_text=clean_json_response(raw_text),
            provider=self.name,
            model=self.model,
            usage=usage,
            elapsed_sec=round(time.perf_counter() - t0, 3),
        )


class GeminiLLMProvider:
    """使用現行 google-genai SDK Interactions API 的文字 JSON 生成供應商。"""

    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        temperature: float = 0.6,
        max_output_tokens: int = 1500,
    ) -> None:
        if not model.strip():
            raise ValueError(
                "config/demo.yaml 的 generation.model 尚未設定。"
                "請先執行 `python -m gcla_kb.gen list-models --provider gemini` 挑選模型。"
            )
        self.model = model.strip()
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self._client = genai.Client(api_key=api_key, http_options={"timeout": 45000})

    def generate_json(self, system: str, user: str) -> GenResult:
        t0 = time.perf_counter()

        def _call():
            return self._client.interactions.create(
                model=self.model,
                system_instruction=system,
                input=user,
                generation_config={
                    "temperature": self.temperature,
                    "max_output_tokens": self.max_output_tokens,
                },
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                },
                store=False,
                timeout=45.0,
            )

        inter = _retry_api_call(_call)
        raw_text = inter.output_text or ""
        usage_obj = getattr(inter, "usage", None)
        usage = TokenUsage(
            input_tokens=getattr(usage_obj, "total_input_tokens", None) if usage_obj else None,
            output_tokens=getattr(usage_obj, "total_output_tokens", None) if usage_obj else None,
            total_tokens=getattr(usage_obj, "total_tokens", None) if usage_obj else None,
        )
        return GenResult(
            raw_text=raw_text,
            cleaned_json_text=clean_json_response(raw_text),
            provider=self.name,
            model=self.model,
            usage=usage,
            elapsed_sec=round(time.perf_counter() - t0, 3),
        )


def create_llm_provider(
    gen_cfg: GenerationConfig,
    *,
    provider_override: str | None = None,
    temperature_override: float | None = None,
    max_output_tokens_override: int | None = None,
    reasoning_effort_override: str | None = None,
    project_root: Path | None = None,
) -> LLMProvider:
    """依設定建立可替換的 LLMProvider 實例。"""
    name = (provider_override or gen_cfg.provider).lower().strip()
    temp = gen_cfg.temperature if temperature_override is None else temperature_override
    max_tokens = (
        gen_cfg.max_output_tokens
        if max_output_tokens_override is None
        else max_output_tokens_override
    )
    api_key = get_api_key(name, project_root=project_root)

    if name == "groq":
        return GroqLLMProvider(
            api_key=api_key,
            model=gen_cfg.model,
            temperature=temp,
            max_output_tokens=max_tokens,
            reasoning_effort=reasoning_effort_override,
        )
    if name == "gemini":
        return GeminiLLMProvider(
            api_key=api_key,
            model=gen_cfg.model,
            temperature=temp,
            max_output_tokens=max_tokens,
        )
    raise ValueError(f"不支援的文字生成供應商：{name}")
