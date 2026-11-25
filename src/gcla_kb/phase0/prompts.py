"""Phase 0 步驟 4：轉寫提示詞與回應 JSON 清理工具（SPEC_phase0.md 附錄 B）。"""

from __future__ import annotations

import re

LAYER_TEXT_MAX_CHARS = 6000

TRANSCRIPTION_PROMPT_TEMPLATE = """你是教材數位化助手。下面是一張課程投影片的圖片，以及從 PDF 抽出的「文字層」。
請只根據【圖片】判斷學生實際看得到的內容，並與文字層比對。

只輸出一個 JSON 物件，不要任何其他文字，欄位如下：
{
 "visible_markdown": "圖片上肉眼可見的完整內容，中英文照原樣。表格用 markdown 表格；公式寫成純文字或 LaTeX；圖形或流程圖用文字描述節點與箭頭關係。不要加入圖片上沒有的內容。",
 "slide_role": "title|outline|concept|definition|worked_example|exercise|infographic|summary|other 擇一",
 "has_blank_fields": 圖片上是否有空白的填答框或刻意留白待填的欄位 (true/false),
 "hidden_in_layer": ["文字層有、但圖片上看不到（被遮住、或對應空白框的答案）的文字片段；沒有就給空陣列"],
 "layer_garbled": 文字層中的公式或表格是否已走樣、無法直接閱讀 (true/false),
 "topic_tags": ["2 到 4 個主題關鍵詞，中文為主"],
 "notes": "一句話補充，沒有就給空字串"
}

【PDF 文字層】
<<LAYER>>"""

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.S | re.I)


def build_transcription_prompt(layer_text: str) -> str:
    """組裝附錄 B 轉寫提示詞；文字層超過 6000 字元時截斷。"""
    truncated = (layer_text or "")[:LAYER_TEXT_MAX_CHARS]
    return TRANSCRIPTION_PROMPT_TEMPLATE.replace("<<LAYER>>", truncated)


def clean_json_response(raw_text: str) -> str:
    """容錯移除思考區塊、Markdown 程式碼圍欄與前後雜訊，抽出純 JSON 物件字串。"""
    text = (raw_text or "").strip()
    # 若推理模型輸出 <think>...</think>，先移除
    text = _THINK_BLOCK_RE.sub("", text).strip()

    # 若以 ```json ... ``` 包裹則拆開
    m = _FENCE_RE.match(text)
    if m:
        text = m.group(1).strip()

    # 若前後仍有非 JSON 說明文字，擷取最外層 { ... }
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]

    return text
