"""向量嵌入模型載入與推論封裝（BAAI/bge-m3，快取置於本機非雲端目錄）。"""

from __future__ import annotations

import threading
import time
from typing import Protocol

import numpy as np

from gcla_kb.demo_config import EmbeddingConfig, configure_hf_cache_env


class TextEmbedder(Protocol):
    """文字向量化抽象介面，方便單元測試注入替身。"""

    model_name: str

    def encode(self, texts: list[str]) -> np.ndarray:
        """回傳 shape=(len(texts), dim) 的 float32 向量陣列。"""
        ...


class SentenceTransformerEmbedder:
    """以 sentence-transformers 載入 BAAI/bge-m3 並支援正規化嵌入。"""

    def __init__(self, cfg: EmbeddingConfig) -> None:
        self.cfg = cfg
        self.model_name = cfg.model
        self.load_elapsed_sec: float = 0.0
        self.resolved_device: str = cfg.device

        cache_path = configure_hf_cache_env(cfg.cache_dir)

        import torch
        from sentence_transformers import SentenceTransformer

        if cfg.device == "auto":
            self.resolved_device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self.resolved_device = cfg.device

        t0 = time.perf_counter()
        self._model = SentenceTransformer(
            cfg.model,
            device=self.resolved_device,
            cache_folder=str(cache_path / "sentence_transformers"),
        )
        self.load_elapsed_sec = round(time.perf_counter() - t0, 2)

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        vecs = self._model.encode(
            texts,
            batch_size=self.cfg.batch_size,
            normalize_embeddings=self.cfg.normalize,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        arr = np.asarray(vecs, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        return arr


_EMBEDDER_LOCK = threading.Lock()
_EMBEDDER_CACHE: dict[tuple[str, str, str], SentenceTransformerEmbedder] = {}


def get_shared_embedder(cfg: EmbeddingConfig) -> SentenceTransformerEmbedder:
    """取得行程內共享的向量模型實例，避免重複載入耗時。"""
    key = (cfg.model, cfg.device, cfg.cache_dir)
    with _EMBEDDER_LOCK:
        if key not in _EMBEDDER_CACHE:
            _EMBEDDER_CACHE[key] = SentenceTransformerEmbedder(cfg)
        return _EMBEDDER_CACHE[key]
