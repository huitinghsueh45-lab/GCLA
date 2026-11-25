"""供應商工廠與模型查詢匯出介面。"""

from __future__ import annotations

from pathlib import Path

from gcla_kb.phase0.config import Phase0Config, ProviderConfig, get_api_key
from gcla_kb.phase0.providers.base import VisionProvider
from gcla_kb.phase0.providers.gemini import GeminiVisionProvider, list_gemini_vision_models
from gcla_kb.phase0.providers.groq import GroqVisionProvider, list_groq_vision_models
from gcla_kb.phase0.schemas import ModelInfo


def list_vision_models(
    provider_name: str, project_root: Path | None = None
) -> list[ModelInfo]:
    """查詢指定供應商目前可用且支援圖片輸入的模型清單。"""
    key = get_api_key(provider_name, project_root=project_root)
    name = provider_name.lower().strip()
    if name == "gemini":
        return list_gemini_vision_models(key)
    if name == "groq":
        return list_groq_vision_models(key)
    raise ValueError(f"不支援的供應商：{provider_name}（支援 gemini | groq）")


def create_provider(
    provider_name: str,
    phase0_config: Phase0Config,
    project_root: Path | None = None,
) -> VisionProvider:
    """依設定檔建立對應的視覺轉寫供應商實例。"""
    name = provider_name.lower().strip()
    provider_cfg: ProviderConfig = phase0_config.providers.get(name, ProviderConfig())
    api_key = get_api_key(name, project_root=project_root)

    if name == "gemini":
        return GeminiVisionProvider(
            api_key=api_key,
            model=provider_cfg.model,
            workers=provider_cfg.workers,
            min_interval_sec=provider_cfg.min_interval_sec,
        )
    if name == "groq":
        return GroqVisionProvider(
            api_key=api_key,
            model=provider_cfg.model,
            workers=provider_cfg.workers,
            min_interval_sec=provider_cfg.min_interval_sec,
        )
    raise ValueError(f"不支援的視覺供應商：{provider_name}")
