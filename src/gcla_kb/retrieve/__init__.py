"""課程隔離向量檢索模組。"""

from gcla_kb.retrieve.retriever import (
    Hit,
    clear_index_cache,
    load_teacher_only_map,
    retrieve,
)

__all__ = ["Hit", "retrieve", "load_teacher_only_map", "clear_index_cache"]
