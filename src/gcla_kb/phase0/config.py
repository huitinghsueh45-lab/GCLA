"""Phase 0 設定載入與驗證模組。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

DEFAULT_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PHASE0_CONFIG_PATH = DEFAULT_PROJECT_ROOT / "config" / "phase0.yaml"


class ProviderConfig(BaseModel):
    """單一視覺模型供應商設定。模型名稱不得寫死，必須由設定檔提供。"""

    model: str = ""
    workers: int = Field(default=2, ge=1)
    min_interval_sec: float = Field(default=1.0, ge=0.0)


class ThresholdsConfig(BaseModel):
    """文字層與畫面轉寫比對標記門檻。"""

    layer_only: float = Field(default=0.35, ge=0.0, le=1.0)
    visible_only: float = Field(default=0.50, ge=0.0, le=1.0)


class Phase0Config(BaseModel):
    """config/phase0.yaml 完整設定結構。"""

    vision_provider: str = "gemini"
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)
    dpi: int = Field(default=150, ge=72)
    max_image_edge: int = Field(default=1568, ge=256)
    test_limit: int | None = 8
    thresholds: ThresholdsConfig = Field(default_factory=ThresholdsConfig)


class HintConfig(BaseModel):
    """引導生成預留設定（供後續階段使用）。"""

    layers: int = 3
    strategy: str = "socratic"
    temperature: float = 0.6
    llm_provider: str = "groq"


class CourseConfig(BaseModel):
    """courses/{course_id}/course.yaml 課程設定結構。"""

    course_id: str
    course_name: str
    term: str
    teachers: list[str] = Field(default_factory=list)
    language: str = "zh-en"
    status: str = "active"
    embedding_model: str = "BAAI/bge-m3"
    hint_config: HintConfig = Field(default_factory=HintConfig)


def load_env(project_root: Path | None = None) -> None:
    """從專案根目錄的 .env 載入環境變數（不覆蓋已存在之系統環境變數）。"""
    root = project_root or DEFAULT_PROJECT_ROOT
    env_path = root / ".env"
    if env_path.exists():
        load_dotenv(dotenv_path=env_path, override=False)
    else:
        load_dotenv(override=False)


def get_api_key(provider_name: str, project_root: Path | None = None) -> str:
    """依供應商名稱讀取對應 API 金鑰，僅讀環境變數且絕不記錄金鑰值。"""
    load_env(project_root)
    env_var_map = {
        "gemini": "GEMINI_API_KEY",
        "groq": "GROQ_API_KEY",
    }
    env_var = env_var_map.get(provider_name.lower())
    if not env_var:
        raise ValueError(f"不支援的供應商名稱：{provider_name}")
    key = os.getenv(env_var, "").strip()
    if not key:
        raise RuntimeError(
            f"找不到環境變數 {env_var}。請於專案根目錄的 .env 填入後再執行。"
        )
    return key


def load_phase0_config(config_path: Path | None = None) -> Phase0Config:
    """讀取並驗證 config/phase0.yaml。"""
    path = config_path or DEFAULT_PHASE0_CONFIG_PATH
    if not path.exists():
        raise FileNotFoundError(f"找不到 Phase 0 設定檔：{path}")
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Phase0Config.model_validate(data)


def load_course_config(course_id: str, project_root: Path | None = None) -> CourseConfig:
    """讀取並驗證 courses/{course_id}/course.yaml。"""
    root = project_root or DEFAULT_PROJECT_ROOT
    course_yaml = root / "courses" / course_id / "course.yaml"
    if not course_yaml.exists():
        raise FileNotFoundError(f"找不到課程設定檔：{course_yaml}")
    data: dict[str, Any] = yaml.safe_load(course_yaml.read_text(encoding="utf-8")) or {}
    cfg = CourseConfig.model_validate(data)
    if cfg.course_id != course_id:
        raise ValueError(
            f"course.yaml 內的 course_id ({cfg.course_id}) 與資料夾名稱 ({course_id}) 不一致"
        )
    return cfg
