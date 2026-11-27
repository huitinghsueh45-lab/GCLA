"""SPEC_demo 全域設定與課程掃描工具。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from gcla_kb.phase0.config import (
    DEFAULT_PROJECT_ROOT,
    CourseConfig,
    load_course_config,
)

DEFAULT_DEMO_CONFIG_PATH = DEFAULT_PROJECT_ROOT / "config" / "demo.yaml"


class EmbeddingConfig(BaseModel):
    model: str = "BAAI/bge-m3"
    normalize: bool = True
    batch_size: int = Field(default=8, ge=1)
    device: str = "cpu"
    cache_dir: str = "C:/hf-cache"


class RetrievalConfig(BaseModel):
    top_k: int = Field(default=5, ge=1)
    min_score: float | None = None
    neighbor_window: int = Field(default=0, ge=0)
    second_pass: bool = False  # 預留二次檢索開關（SPEC_gap_v1 步驟 5，尚未實作）


class StrategyOptions(BaseModel):
    """策略層級獨立設定（僅套用於指定策略，不影響其他策略）。"""

    reasoning_effort: str | None = None
    max_output_tokens: int | None = Field(default=None, ge=100)


class GenerationConfig(BaseModel):
    provider: str = "groq"
    model: str = ""
    temperature: float = Field(default=0.6, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=1500, ge=100)
    strategy: str = "gap_diagnosis_v0"
    retry_on_leak: int = Field(default=1, ge=0)
    demo_cache: bool = True
    strategy_configs: dict[str, StrategyOptions] = Field(default_factory=dict)


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000


class PathsConfig(BaseModel):
    logs_dir: str = "logs"


class DemoConfig(BaseModel):
    """config/demo.yaml 完整設定結構。"""

    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    generation: GenerationConfig = Field(default_factory=GenerationConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    paths: PathsConfig = Field(default_factory=PathsConfig)


def load_demo_config(config_path: Path | None = None) -> DemoConfig:
    """讀取並驗證 config/demo.yaml。"""
    path = config_path or DEFAULT_DEMO_CONFIG_PATH
    if not path.exists():
        raise FileNotFoundError(f"找不到 Demo 設定檔：{path}")
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return DemoConfig.model_validate(data)


def configure_hf_cache_env(cache_dir: str) -> Path:
    """設定本機 Hugging Face 模型快取位置，確保模型不會下載進 Google Drive。"""
    target = Path(cache_dir)
    target.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(target))
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(target / "hub"))
    os.environ.setdefault("SENTENCE_TRANSFORMERS_HOME", str(target / "sentence_transformers"))
    return target


def list_active_indexed_courses(project_root: Path | None = None) -> list[dict[str, Any]]:
    """掃描 courses/*/course.yaml，回傳 status=active 且已完成向量索引建置的課程清單。"""
    import json

    root = project_root or DEFAULT_PROJECT_ROOT
    courses_dir = root / "courses"
    if not courses_dir.exists():
        return []

    items: list[dict[str, Any]] = []
    for course_dir in sorted(courses_dir.iterdir()):
        if not course_dir.is_dir():
            continue
        yaml_path = course_dir / "course.yaml"
        meta_path = course_dir / "index" / "vector" / "index_meta.json"
        faiss_path = course_dir / "index" / "vector" / "faiss.index"
        if not (yaml_path.exists() and meta_path.exists() and faiss_path.exists()):
            continue
        try:
            cfg: CourseConfig = load_course_config(course_dir.name, project_root=root)
        except Exception:
            continue
        if cfg.status != "active":
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        items.append(
            {
                "course_id": cfg.course_id,
                "course_name": cfg.course_name,
                "term": cfg.term,
                "n_chunks": int(meta.get("n_chunks", 0)),
            }
        )
    return items
