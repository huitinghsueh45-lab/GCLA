# SPEC_phase0 — 教材投影片轉寫與品質檢查

> 先讀 `AGENTS.md`。本規格僅適用 Phase 0。
> 第一個課程：`course_id = scm-2026f`（供應鏈管理，2026 秋）。

---

## 1. 目標

把教師上傳的課程 PDF，轉成**每張投影片一筆**的結構化資料，內容是「學生實際看到的畫面」，並與 PDF 文字層比對，找出需要人工確認的投影片。

### 為什麼需要這一步

以兩份範例教材實測發現，PDF 文字層與畫面常常不一致：

1. **答案藏在空白框後面**：畫面是空白填空框，文字層卻有答案。直接抽文字層會洩漏老師刻意隱藏的答案。
2. **新資訊圖蓋住舊內容**：畫面是新的資訊圖，文字層仍是舊版內容，新圖裡的數據與案例反而抽不到。
3. **公式與表格走樣**：NPV 公式、最佳化模型、部分表格在文字層無法直接閱讀。
4. **一頁 PDF 放兩張投影片**：PDF 頁碼與投影片編號對不上。

### 非目標（本階段不做）

向量化、建立向量庫、API 伺服器、前端、引導生成、登入與使用記錄。

---

## 2. 輸入與輸出

### 輸入

- `courses/{course_id}/materials/*.pdf`（唯讀）
- `.env`：`GEMINI_API_KEY`、`GROQ_API_KEY`

### 輸出（皆在 `courses/{course_id}/index/phase0/`）

| 檔案 | 說明 |
|---|---|
| `slides_transcribed.jsonl` | 每張投影片一行，完整轉寫結果。Phase 1 讀這個（見第 5 節資料規格） |
| `slides_review.csv` | 給人工審核的表，`utf-8-sig` 編碼。重跑時**必須保留**已填的審核欄位 |
| `images/{stem}_s{NNN}.png` | 每張投影片圖片 |
| `transcripts/{stem}.{provider}.jsonl` | 模型原始回覆快取，斷線或重跑時跳過已完成者 |
| `phase0_manifest.json` | 處理紀錄：檔案、日期、供應商、模型、投影片數、被標記數、用量、被取代的舊版檔 |
| `provider_comparison.md` | 供應商比較測試結果（步驟 7） |

---

## 3. 設定

### 3.1 course.yaml

若不存在則建立（已存在不得覆蓋）：

```yaml
course_id: scm-2026f
course_name: 供應鏈管理
term: 2026 秋
teachers: []
language: zh-en
status: active
embedding_model: BAAI/bge-m3
hint_config:
  layers: 3
  strategy: socratic
  temperature: 0.6
  llm_provider: groq
```

### 3.2 phase0 設定（`config/phase0.yaml`）

```yaml
vision_provider: gemini        # gemini | groq | ocr_only
providers:
  gemini:
    model: ""                  # 由使用者填入，或用 list-models 查詢後填入
    workers: 2
    min_interval_sec: 1.0
  groq:
    model: ""
    workers: 2
    min_interval_sec: 1.0
dpi: 150
max_image_edge: 1568
test_limit: 8                  # 每份 PDF 只處理前 N 張；null 表示全部
thresholds:
  layer_only: 0.35             # 文字層有、畫面沒有的比例超過就標記
  visible_only: 0.50           # 畫面有、文字層沒有的比例超過就標記
```

**模型名稱不得寫死在程式碼中，也不得由你憑記憶填入。** 請實作 `list-models` 指令（步驟 3），查出各家目前可用且支援圖片輸入的模型，列給使用者選擇後再寫入設定。

---

## 4. 任務步驟

每個步驟都有驗收方式，通過才進入下一步。

### 步驟 0：確認環境與計畫

向使用者確認：作業系統、Python 版本、是否已有 `.env`。寫出實作計畫給使用者確認後再動手。

### 步驟 1：建立專案骨架

依 `AGENTS.md` 第 4 節建立目錄、`.gitignore`（含 `.env`、`__pycache__`、`courses/*/index/`）、`.env.example`、`requirements.txt`、`log.md`。

**驗收**：目錄結構正確；`.env` 在 `.gitignore` 內；`.env.example` 不含任何金鑰值。

### 步驟 2：PDF 轉投影片

實作 `parse_pdf()`。**請直接採用附錄 A 的參考實作**（已在兩份真實教材上測試通過），可重構成模組但邏輯不得改變。

關鍵事實：

- 教材為 A4 直式 PDF，**一頁 = 上下兩張投影片**，以頁面高度的一半切開。
- 投影片編號來自每張投影片頁尾的 `N SCM JY Lai/NCHU`。**注意：文字層常把頁尾拆成多行**（例如 `6`、`SCM`、`JY Lai/NCHU` 各占一行），所以比對時空白必須能跨越換行（參考實作的 `\s+` 可以）。不要改成逐行比對。
- 最後一頁的下半可能是空白（無編號、文字少、畫面近乎全白），需跳過。
- 章節編號與標題來自 `Chapter NN: ...`；小節來自 `N.N ...` 開頭的行，沒有的沿用前一張。
- 檔案日期取自檔名的 `YYYY-MM-DD`。

**驗收**（用 `courses/scm-2026f/materials/` 內的兩份範例教材）：

| 檔案 | 預期投影片數 | 預期 |
|---|---|---|
| `SCM-chap_05_...-2026-11-15.pdf`（24 頁） | 47 | 編號 1–47 連續，章節編號 5，日期 2026-11-15 |
| `SCM-chap_06_...-2026-11-20.pdf`（35 頁） | 70 | 編號 1–70 連續，章節編號 6，日期 2026-11-20 |

並以單元測試確認「抓不到編號時 `slide_no_inferred = True`」。

### 步驟 3：供應商抽象層與 list-models

定義介面：

```python
class VisionProvider(Protocol):
    name: str
    def transcribe(self, image_png: bytes, layer_text: str) -> TranscribeResult: ...
```

實作 `gemini`、`groq` 兩個供應商。**SDK 用法與模型 ID 請查現行官方文件。**

要求：

- 每次請求只送**一張**圖片。
- 回應要求為 JSON（供應商有 JSON 模式就用；沒有就在提示中要求，並容錯去除程式碼圍欄）。
- 429 限流與暫時性錯誤：指數退避重試，最多 5 次。
- 兩次解析失敗則該張記為 `error`，**不寫入快取**，下次重跑會重試。
- 每家都要遵守 `workers` 與 `min_interval_sec`（免費額度有限）。
- 累計並記錄輸入／輸出 token 用量（供應商有提供時）。

提供 CLI：`python -m gcla_kb.phase0 list-models --provider gemini|groq`，列出支援圖片輸入的模型。

**驗收**：`list-models` 能列出至少一個支援圖片的模型；用一張測試圖呼叫成功並回傳可解析的 JSON。

### 步驟 4：轉寫提示與回傳格式驗證

使用附錄 B 的提示。用 pydantic（或等效）驗證回傳欄位，欄位缺漏或型別不符視為失敗。

**驗收**：用 3 張投影片實跑，三張都通過驗證。

### 步驟 5：比對與標記

清除文字層中的固定頁首頁尾（`Chapter NN: ...`、`N SCM JY Lai/NCHU`（可能被拆成多行）、`Adapted from Chopra & Meindl`）後，計算：

- tokens：英文單字（3 字母以上，小寫）、數字、中文相鄰兩字組合
- `layer_only_ratio = |L − V| / |L|`（L＝文字層 tokens，V＝畫面轉寫 tokens）
- `visible_only_ratio = |V − L| / |V|`

標記（`flags`）規則：

| 旗標 | 條件 |
|---|---|
| `api_error` | 該張呼叫失敗 |
| `blank_fields` | 模型回報有空白填答框 |
| `hidden_in_layer` | `hidden_in_layer` 非空 |
| `layer_garbled` | 模型回報文字層公式或表格走樣 |
| `infographic` | `slide_role == "infographic"` |
| `layer_only=0.xx` | `layer_only_ratio` 超過門檻 |
| `visible_only=0.xx` | `visible_only_ratio` 超過門檻 |
| `slide_no_inferred` | 投影片編號是推測的 |

**驗收**：單元測試用人工構造的兩段文字，驗證兩個比例與旗標產生正確。

### 步驟 6：輸出檔案

寫出第 2 節列出的所有輸出。

- `slides_review.csv` 欄位：`chapter_no, slide_no, section, slide_role, flags, visible_preview, hidden_preview, reviewer_visibility, reviewer_note`。重跑時用 `(chapter_no, slide_no)` 對應，**保留**已填的 `reviewer_visibility` 與 `reviewer_note`。
- 同一章出現多個版本檔時，只處理 `file_date` 最新者，舊版記入 manifest 的 `superseded_files`。
- 轉寫快取檔名含供應商名稱，不同供應商的結果不得互相覆蓋。

**驗收**：連續執行兩次，第二次不產生任何 API 呼叫（全部命中快取）；手動在 CSV 填入審核欄位後重跑，欄位仍保留。

### 步驟 7：供應商比較測試

實作 `python -m gcla_kb.phase0 compare --providers gemini,groq`。對第 6 節的驗收樣本，各供應商都跑一次，輸出 `provider_comparison.md`，內容為每個檢查項目的通過／未通過表，以及用量與耗時。

**驗收**：產生 `provider_comparison.md`，並在回報中給出建議採用哪一個供應商及理由。

### 步驟 8：主指令

```
python -m gcla_kb.phase0 run --course scm-2026f [--provider gemini] [--limit 8]
```

`--limit` 省略時使用設定檔的 `test_limit`；要全部處理請明確傳 `--limit 0`。

**驗收**：用預設 `test_limit = 8` 跑完，輸出所有檔案，並印出本次用量摘要。

### 步驟 9（選用）：本機 OCR 保底

若 Gemini 與 Groq 都未通過驗收，實作 `ocr_only` 供應商（Tesseract，語言 `chi_tra+eng`）。它只輸出畫面文字，用於偵測「文字層有、畫面沒有」的隱藏答案，不處理圖形與表格結構。**僅在需要時才做，並先詢問使用者。**

---

## 5. 資料規格：slides_transcribed.jsonl

每行一個 JSON 物件，欄位如下。**這是 Phase 1 的輸入契約，欄位名稱不得更動。**

| 欄位 | 型別 | 說明 |
|---|---|---|
| `course_id` | string | 課程代碼 |
| `subject` | string | 課程名稱（取自 course.yaml） |
| `source_file` | string | 來源 PDF 檔名 |
| `file_date` | string \| null | 檔名中的日期 |
| `chapter_no` | int \| null | 章節編號 |
| `chapter_title` | string \| null | 章節標題 |
| `section` | string | 小節標題；沒有則用章節標題 |
| `slide_no` | int \| null | 投影片編號（出處使用） |
| `pdf_page` | int | PDF 頁碼（僅供除錯） |
| `slide_role` | string | `title／outline／concept／definition／worked_example／exercise／infographic／summary／other` |
| `visible_markdown` | string | 畫面上肉眼可見的內容 |
| `layer_text` | string | PDF 文字層原文 |
| `hidden_text` | string[] | 文字層有、畫面看不到的片段 |
| `has_blank_fields` | bool | 是否有空白填答框 |
| `layer_garbled` | bool | 文字層公式／表格是否走樣 |
| `topic_tags` | string[] | 2–4 個主題關鍵詞 |
| `notes` | string | 模型補充 |
| `layer_only_ratio` | float | 見步驟 5 |
| `visible_only_ratio` | float | 見步驟 5 |
| `flags` | string[] | 見步驟 5 |
| `image_path` | string | 相對於課程資料夾的圖片路徑 |
| `provider` | string | 所用供應商 |
| `model` | string | 所用模型 |
| `error` | string \| null | 失敗原因 |

### 審核欄位語意（reviewer_visibility）

| 值 | Phase 1 的處理 |
|---|---|
| `student_visible` | 畫面內容正確，採用 `visible_markdown` |
| `teacher_only` | 該張的 `hidden_text` 僅作內部判斷用，標記 `teacher_only`，不得出現在引導文字與出處 |
| `exclude` | 整張不納入 |
| 空白 | 沿用自動判斷：有 `hidden_text` 的，隱藏部分視為 `teacher_only`；其餘視為 `student_visible` |

---

## 6. 驗收樣本（供應商比較用）

以下是人工逐張檢查所得的正確答案。比較測試以這些為準。

| # | 投影片 | 預期 | 檢查方式 |
|---|---|---|---|
| 1 | Ch6 投影片 4 | 判為資訊圖。畫面是 BSI 2026、McKinsey 2025、BCI 2024 三份報告的風險與韌性資訊圖；文字層是舊的「13 項風險百分比」表 | `slide_role == infographic`；`visible_markdown` 含 `BSI` 與 `McKinsey`；被標記 |
| 2 | Ch6 投影片 6 | 畫面有 4 個空白框；文字層有答案 | `has_blank_fields == true`；`hidden_text` 中至少有一項含 `visibility`（不分大小寫） |
| 3 | Ch6 投影片 7 | 畫面有 6 個空白框；文字層有答案 | `has_blank_fields == true`；`hidden_text` 中至少有一項含 `returns` 或 `hidden costs` |
| 4 | Ch5 投影片 3 | 畫面是 Toyota 全球設施資訊圖；文字層是舊的 Learning Objectives | `slide_role == infographic`；`visible_markdown` 含 `Toyota`；被標記 |
| 5 | Ch5 投影片 5 | 畫面是「供應鏈網路設計的四項核心決策」資訊圖 | 被標記為 `infographic` 或 `visible_only` |
| 6 | Ch6 投影片 8 | 純文字投影片，內容一致 | **不應**出現 `blank_fields`、`hidden_in_layer`、`infographic` |
| 7 | Ch6 投影片 21 | 含 NPV 公式 | 公式相關內容在 `visible_markdown` 中可讀；若文字層走樣則 `layer_garbled == true` |

**判定**：每個供應商逐項通過／未通過。通過 6 項以上才算可用。項目 2、3（隱藏答案偵測）是**必過項**，未通過者不得作為正式供應商。

> 注意：`test_limit = 8` 會涵蓋 Ch6 的投影片 1–8 與 Ch5 的投影片 1–8，涵蓋項目 1–6。項目 7 需要處理到第 21 張，比較測試時請對這些指定投影片單獨執行。

---

## 7. 已知教材問題（只記錄，不修改）

請把以下項目寫入 `courses/{course_id}/index/phase0/data_quality_notes.md`，並在回報中請使用者向老師確認：

1. Ch6 投影片 43、44 寫「vs. 5,437」，但投影片 41、42 的結果是 5,471。
2. Ch6 投影片 52 的算式寫「8,400,000 – 5,800,000」，但結果 2,000,000 是由 7,000,000 – 5,000,000 算出。
3. Ch5 投影片 25 的式 5.2 用「=」，投影片 22 與 34 是「≤」。

另外，處理過程中若發現其他明顯矛盾（例如同一數值前後不一致），也一併記錄。

---

## 8. 安全與成本

- 金鑰只從環境變數讀取；任何日誌與輸出都不得出現金鑰。
- 預設只處理前 8 張（`test_limit`）。全部處理前，先把前 8 張的用量與耗時回報給使用者，推估全部處理的量，**經使用者同意後才全部執行**。
- 全部處理時要有進度顯示與快取，斷線可續跑。
- 遇到 429 時降低並行數，不要硬撐重送。

---

## 9. 回報格式

完成後，請回報：

1. 環境與所做的決定（作業系統、Python 版本、所選模型與理由）
2. 步驟 2–8 各自的驗收結果（通過／未通過）
3. 處理統計：投影片總數、被標記數、各旗標數量、API 失敗數
4. 用量：呼叫次數、token、耗時
5. **供應商比較表**（第 6 節七項 × 各供應商）與建議
6. 你的判斷中不確定的地方，以及需要使用者決定的事項
7. 追加一筆到 `log.md`（日期時間、變更類型、影響檔案、簡述）

---

## 附錄 A：parse_pdf 參考實作（已驗證）

在兩份真實教材上測試：Ch5 解析出 47 張、Ch6 解析出 70 張，編號皆連續。

```python
import re, io
import pymupdf
from PIL import Image, ImageStat

SLIDE_NO_RE = re.compile(r'^\s*(\d{1,3})\s+SCM\s+JY\s+Lai/NCHU', re.M)
CHAPTER_RE  = re.compile(r'Chapter\s+(\d{1,2})\s*:\s*(.+)')
SECTION_RE  = re.compile(r'^\s*(\d+\.\d+\.?\s+[^\n]{3,90})', re.M)
DATE_RE     = re.compile(r'(\d{4}-\d{2}-\d{2})')

def split_halves(page):
    r = page.rect
    mid = r.height / 2
    return [pymupdf.Rect(r.x0, r.y0, r.x1, mid), pymupdf.Rect(r.x0, mid, r.x1, r.y1)]

def render(page, clip, dpi=150, max_edge=1568):
    pix = page.get_pixmap(clip=clip, dpi=dpi)
    img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    if max(img.size) > max_edge:
        s = max_edge / max(img.size)
        img = img.resize((int(img.width*s), int(img.height*s)), Image.LANCZOS)
    return img

def is_blank(img):
    return ImageStat.Stat(img.convert("L")).mean[0] > 252

def parse_pdf(path, dpi=150):
    """回傳每張投影片的 dict（含圖片）。一頁 PDF = 上下兩張投影片。"""
    doc = pymupdf.open(path)
    m = DATE_RE.search(path.split('/')[-1])
    file_date = m.group(1) if m else None
    slides, last_section, inferred_counter = [], None, 0
    for pi, page in enumerate(doc):
        for half, clip in enumerate(split_halves(page)):
            text = page.get_text("text", clip=clip).strip()
            img = render(page, clip, dpi)
            n = SLIDE_NO_RE.search(text)
            if not n and len(text) < 20 and is_blank(img):
                continue  # 最後一頁的空白下半
            inferred_counter += 1
            slide_no = int(n.group(1)) if n else None
            ch = CHAPTER_RE.search(text)
            # 小節：優先抓 "6.x ..." 開頭的行
            sec = None
            for line in text.splitlines():
                mm = re.match(r'^\s*(\d+\.\d+\.?\s+.{3,90})$', line)
                if mm: sec = mm.group(1).strip(); break
            if sec: last_section = sec
            slides.append(dict(
                pdf_page=pi+1, half=half, slide_no=slide_no,
                slide_no_inferred=(slide_no is None),
                chapter_no=int(ch.group(1)) if ch else None,
                chapter_title=ch.group(2).strip() if ch else None,
                section=sec or last_section,
                layer_text=text, image=img, file_date=file_date))
    return slides
```

---

## 附錄 B：轉寫提示

```
你是教材數位化助手。下面是一張課程投影片的圖片，以及從 PDF 抽出的「文字層」。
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
<<LAYER>>
```

文字層超過 6000 字元時截斷。

---

## 附錄 C：預期的目錄（完成後）

```
courses/scm-2026f/
├── course.yaml
├── materials/                       # 兩份（之後共八週）PDF，唯讀
└── index/phase0/
    ├── slides_transcribed.jsonl
    ├── slides_review.csv
    ├── phase0_manifest.json
    ├── provider_comparison.md
    ├── data_quality_notes.md
    ├── images/
    └── transcripts/
```
