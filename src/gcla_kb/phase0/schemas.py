"""Phase 0 資料契約與 Pydantic 驗證模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr

SlideRole = Literal[
    "title",
    "outline",
    "concept",
    "definition",
    "worked_example",
    "exercise",
    "infographic",
    "summary",
    "other",
]


class VisionTranscriptPayload(BaseModel):
    """視覺模型回傳 JSON 的嚴格驗證格式（對應 SPEC_phase0.md 附錄 B）。"""

    model_config = ConfigDict(extra="ignore")

    visible_markdown: StrictStr = Field(
        description="圖片上肉眼可見的完整內容，中英文照原樣。"
    )
    slide_role: SlideRole = Field(
        description="投影片角色分類（title/outline/concept/definition/worked_example/exercise/infographic/summary/other）。"
    )
    has_blank_fields: StrictBool = Field(
        description="圖片上是否有空白填答框或刻意留白待填的欄位。"
    )
    hidden_in_layer: list[StrictStr] = Field(
        description="文字層有、但圖片上看不到（被遮住、或對應空白框答案）的文字片段。"
    )
    layer_garbled: StrictBool = Field(
        description="文字層中的公式或表格是否已走樣、無法直接閱讀。"
    )
    topic_tags: list[StrictStr] = Field(
        description="2 到 4 個主題關鍵詞，中文為主。"
    )
    notes: StrictStr = Field(
        description="一句話補充，沒有就給空字串。"
    )


class TokenUsage(BaseModel):
    """單次或累計 token 用量。"""

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class TranscribeResult(BaseModel):
    """VisionProvider.transcribe 的統一回傳物件。"""

    payload: VisionTranscriptPayload | None = None
    raw_text: str = ""
    provider: str
    model: str
    usage: TokenUsage = Field(default_factory=TokenUsage)
    elapsed_sec: float = 0.0
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.payload is not None


class ModelInfo(BaseModel):
    """list-models 指令回傳的模型摘要資訊。"""

    id: str
    display_name: str
    provider: str
    input_modalities: list[str] = Field(default_factory=list)
    supports_json: bool | None = None
    notes: str = ""


class SlideRecord(BaseModel):
    """slides_transcribed.jsonl 的單筆紀錄（SPEC_phase0.md 第 5 節 Phase 1 輸入契約）。

    欄位名稱屬於 Phase 1 輸入契約，不得更動。
    """

    course_id: str
    subject: str
    source_file: str
    file_date: str | None
    chapter_no: int | None
    chapter_title: str | None
    section: str
    slide_no: int | None
    pdf_page: int
    slide_role: str
    visible_markdown: str
    layer_text: str
    hidden_text: list[str]
    has_blank_fields: bool
    layer_garbled: bool
    topic_tags: list[str]
    notes: str
    layer_only_ratio: float
    visible_only_ratio: float
    flags: list[str]
    image_path: str
    provider: str
    model: str
    error: str | None
