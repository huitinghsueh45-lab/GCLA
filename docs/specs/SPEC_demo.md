# SPEC_demo — GCLA 示範版（教材向量庫 + 引導生成 + 前端對接）

> 先讀 `AGENTS.md`，並回顧 `docs/specs/SPEC_phase0.md`（已完成）。
> 本規格把原本的 Phase 1（建向量庫）、Phase 2（引導生成）、Phase 3（後端 API 與前端）**合併為一份**，目標是做出一個**能讓教授有感的示範**。
> 第一個課程：`course_id = scm-2026f`（供應鏈管理）。

---

## 0. 定位：示範版，不是正式版

目的：讓教授看到 GCLA 在做什麼——學生先作答、系統依教材與作答缺漏產生階梯式引導、每層都標示教材出處、老師查得到依據。

**因此：**

- 追求「流程完整、結果可信、現場不出錯」，**不追求**嚴格的檢索命中率量測、全量人工審核、效能調校。
- 但**資料結構與介面要預留彈性**，日後正式製作時只擴充、不重寫（多課程、供應商可換、策略可切換、日誌欄位預留）。
- 一條底線不放寬：**學生可見的內容只能來自 `visible_markdown`，絕不使用 `layer_text`，也不得揭露 `teacher_only` 內容。**

### 非目標

登入驗證與權限、資料庫（用 JSONL 檔代替）、教師管理介面、使用統計、PDF 上傳介面、正式佈署、多人併發調校。

---

## 1. 前置條件

| 項目 | 狀態 |
|---|---|
| Phase 0 輸出 | `courses/scm-2026f/index/phase0/slides_transcribed.jsonl` 已存在 |
| Phase 0 範圍 | 目前只轉寫 16～17 / 117 張。**建議先全量執行**（`--limit 0`，約 100 張、約 13 分鐘）。這是 API 用量操作，**必須先取得使用者同意** |
| 原始前端 | 使用者提供 `gcla_learning_aid.html`，請放在 `web/gcla_learning_aid.original.html`，**保持原檔不動** |
| 金鑰 | `.env` 內有 `GROQ_API_KEY`（引導生成用）；`GEMINI_API_KEY` 可選 |

若 Phase 0 尚未全量執行，示範時許多問題會檢索不到教材。請在步驟 0 向使用者確認。

---

## 2. 整體資料流

```
【離線，建置一次】
slides_transcribed.jsonl ──篩選──▶ 學生可見 chunks ──bge-m3──▶ FAISS 索引（每課程一個）
                         └─ teacher_only 片段（不嵌入、不被檢索）

【線上】
前端：選課程 → 提問 → 初探作答（鎖定機制不變）
   │  POST /api/hints
   ▼
後端：query = 問題 + 作答 + 已知概念
   → 在該課程索引檢索 top-k 投影片
   → 分數過低 → 直接回覆「教材未涵蓋」（不呼叫 LLM）
   → 否則：LLM 依策略產生 3 層引導 + 診斷，每層附出處
   → 洩漏檢查（teacher_only）→ 寫入事件日誌
   ▼
前端：逐層顯示引導卡片，每張附教材出處標籤
```

---

## 3. 設定

### 3.1 `config/demo.yaml`

```yaml
embedding:
  model: BAAI/bge-m3
  normalize: true
  batch_size: 8
  device: auto                 # auto | cpu | cuda
retrieval:
  top_k: 5
  min_score: null              # 由步驟 3 校準後填入，不得憑空設定
  neighbor_window: 0           # 0=不帶前後張；之後可改 1，供範例演算整組帶出
generation:
  provider: groq               # groq | gemini（介面須可替換）
  model: ""                    # 由使用者從 list-models 選定後填入，不得寫死
  temperature: 0.6
  max_output_tokens: 1500
  strategy: gap_diagnosis_v0   # gap_diagnosis_v0 | topic_generic_v0
  retry_on_leak: 1
  demo_cache: true             # 相同輸入重播同一結果，示範時避免限流與結果飄移
server:
  host: 127.0.0.1
  port: 8000
paths:
  logs_dir: logs
```

層數、策略名稱以各課程 `course.yaml` 的 `hint_config` 為準（`layers` 預設 3）；`demo.yaml` 只放全域預設。

### 3.2 模型名稱

**不得由你憑記憶填入。** 請實作 `list-models --provider groq|gemini`，列出現行可用的**文字生成**模型，由使用者選定後寫入設定。Groq 與 Gemini 的 SDK 用法請查現行官方文件。

---

## 4. 任務步驟

每步附驗收方式，通過才進入下一步。

### 步驟 0：確認與計畫

向使用者確認：

1. 是否同意執行 Phase 0 全量轉寫（說明預估用量與耗時）
2. 是否有 NVIDIA GPU（影響 bge-m3 的執行方式）
3. bge-m3 第一次下載與載入需要數分鐘與數 GB 空間。**模型快取請放在本機非雲端同步的位置**（勿放進 Google Drive 專案資料夾）

寫出實作計畫給使用者確認後再動手。

### 步驟 1：建立索引（bge-m3 + FAISS）

輸入：`slides_transcribed.jsonl`、`slides_review.csv`（若存在）。

**入庫規則（依序判斷）：**

1. `reviewer_visibility == "exclude"` → 跳過
2. `slide_role == "title"` → 跳過
3. `visible_markdown` 為空或 `error` 非空 → 跳過，記入建置報告
4. 其餘 → 建成**學生可見 chunk**：一張投影片一個 chunk，不合併

**嵌入文字**：`{chapter_title} / {section}\n{visible_markdown}`。**不得包含 `layer_text`。**

**teacher_only 片段**（不嵌入、不參與檢索，另存）：

- 條件：`has_blank_fields == true`，或 `reviewer_visibility == "teacher_only"`
- 內容：`hidden_text`
- 以 `chunk_id` 與同一張投影片的學生 chunk 關聯
- 其餘情況的 `hidden_text`（例如被新資訊圖覆蓋的舊文字）一律**忽略**，不入庫

**chunk_id**：`{course_id}:c{chapter_no:02d}:s{slide_no:03d}`。`slide_no` 為空者跳過並記入報告。

**輸出**（`courses/{course_id}/index/vector/`）：

| 檔案 | 說明 |
|---|---|
| `faiss.index` | 內積索引（向量已正規化） |
| `chunks.jsonl` | 學生可見 chunk 與 metadata：`chunk_id, course_id, chapter_no, chapter_title, section, slide_no, source_file, file_date, slide_role, topic_tags, text` |
| `teacher_only.jsonl` | `chunk_id, hidden_text[]`，**不得被任何檢索流程載入到學生可見路徑** |
| `index_meta.json` | `embedding_model, dim, n_chunks, built_at, phase0_file_sha256, skipped: {reason: count}` |

指令：`python -m gcla_kb.index build --course scm-2026f`

**驗收：**

- `n_chunks` 等於「符合入庫規則的投影片數」，`skipped` 數量加總一致
- 查詢「決策樹」，top 5 內至少有一張 Ch6 投影片
- 查詢「Facility location」，top 5 內至少有一張 Ch5 投影片
- 掃描 `chunks.jsonl`，確認不含 `layer_text` 專有內容（用 Ch6 投影片 7 的隱藏答案字串 `Increased returns likely` 與 `Higher hidden costs` 檢查，**不得出現**）

### 步驟 2：檢索模組與校準

實作 `retrieve(course_id, query, top_k) -> list[Hit]`，`Hit` 含 `chunk_id, score, text, metadata`。索引依 `course_id` 載入並快取；`course_id` 必須存在於課程清單且 `status: active`。

**校準 `min_score`**：用第 6 節的 5 個示範案例，印出每題 top-5 的分數，並提出建議門檻（在「教材內問題的最低 top1 分數」與「教材外問題的 top1 分數」之間取一個有餘裕的值）。**把數字與依據回報給使用者確認後再寫入設定。**

**驗收**：第 6 節案例 1–3 的檢索結果符合「預期命中範圍」；案例 4（教材外）的 top1 分數低於門檻。

### 步驟 3：引導生成

#### 3.1 LLM 供應商介面

```python
class LLMProvider(Protocol):
    name: str
    def generate_json(self, system: str, user: str) -> GenResult: ...
```

至少實作 `groq`。`gemini` 為選用。要求：回應為 JSON（有 JSON 模式就用；否則容錯去除程式碼圍欄）、429 指數退避重試、記錄 token 用量。

#### 3.2 策略（可切換，為日後研究比較預留）

| strategy_version | 內容 | 本階段 |
|---|---|---|
| `gap_diagnosis_v0` | 依學生作答的缺漏與誤解個人化生成 | **必做** |
| `topic_generic_v0` | 只依問題主題生成通用引導，不看學生作答 | 選做（只是換一份提示，成本很低） |

策略以名稱註冊，API 與日誌都帶 `strategy_version`。新增策略不得修改既有策略的行為。

#### 3.3 生成規則（提示詞見附錄 A）

- 一次呼叫產生全部層數（預設 3 層），前端逐層揭露
- 層次：第 1 層導向概念範圍、第 2 層縮小到步驟或比較面向、第 3 層給最具體的鷹架；**三層都不得給最終答案、最終數值或完整結論**
- 只能依據檢索到的教材片段；不足時 `coverage` 設為 `partial`
- 每層 `citations` 只能是檢索結果內的 `chunk_id`
- 呼叫 LLM 時可附上命中投影片對應的 `teacher_only` 內容，供其判斷學生對錯

#### 3.4 後處理（伺服器端，不依賴 LLM 自律）

1. **出處驗證**：`citations` 中不在檢索結果內的 `chunk_id` 一律丟棄
2. **洩漏檢查**：若引導文字與任何 `teacher_only` 片段高度重疊（正規化後互為子字串，或詞集合重疊比例過高，門檻由你實測決定並回報），視為疑似洩漏 → 重新生成最多 `retry_on_leak` 次；仍疑似則標記 `leak_suspected: true` 並在回傳的 `meta.flags` 中帶出
3. **層數檢查**：不足 `layers` 層視為失敗，重試一次
4. **教材外處理**：檢索 top1 分數低於 `min_score` → **不呼叫 LLM**，直接回傳 `coverage: "none"`、空的 `hints`、一段說明訊息（見 4 節）

#### 3.5 示範快取

`demo_cache: true` 時，以 `(course_id, strategy_version, 正規化後的問題+作答+已知概念)` 為鍵，命中則直接回傳先前結果並標記 `meta.cached = true`。目的是示範時結果穩定、不受限流影響。快取檔放 `logs/`，不入版控。

**驗收**：用第 6 節案例 1–3 實跑，三案都得到完整 3 層引導、每層至少一個有效出處、`flags` 為空；案例 5（洩漏測試）通過。

### 步驟 4：後端 API（FastAPI）

同一個服務同時提供 API 與前端靜態檔（`/` 回傳 `web/index.html`），避免 CORS 問題。啟動：`uvicorn gcla_kb.api.app:app --host 127.0.0.1 --port 8000`。

| 端點 | 說明 |
|---|---|
| `GET /api/health` | 回 `{ok: true}` |
| `GET /api/courses` | 回傳 `status: active` 且索引已建置的課程：`[{course_id, course_name, term, n_chunks}]`，掃描 `courses/*/course.yaml` |
| `POST /api/hints` | 產生引導（見下） |
| `POST /api/log` | 存入學習日誌（見 4.3） |

#### 4.1 POST /api/hints

請求：

```json
{
  "course_id": "scm-2026f",
  "question": "…", "known_concepts": "…", "answer": "…",
  "student_id": "s11234567", "session_id": "uuid",
  "strategy": null,
  "include_debug": false
}
```

回應：

```json
{
  "request_id": "…", "session_id": "…",
  "coverage": "full|partial|none",
  "message": null,
  "hints": [
    {"level": 1, "text": "…",
     "citations": [{"chunk_id": "scm-2026f:c06:s023", "label": "第 6 章，投影片 23", "section": "6.5 …", "score": 0.61}]}
  ],
  "meta": {"strategy_version": "gap_diagnosis_v0", "provider": "groq", "model": "…",
           "temperature": 0.6, "layers": 3, "cached": false, "flags": []},
  "debug": null
}
```

- `include_debug: true` 時，`debug` 帶 `diagnosis`（`understood`、`gaps`）與完整檢索結果（chunk_id、分數、小節），供「教師檢視」面板使用
- 驗證：`course_id` 必須有效；`question` ≥ 5 字、`answer` ≥ 10 字（與前端一致）；各欄位長度上限（例如 question 2000、answer 4000 字）；不合格回 422
- 錯誤一律回結構化 JSON（`{error, detail}`），不得洩漏堆疊、金鑰或檔案路徑

#### 4.2 `log_event()`

每次 `/api/hints` 都寫一行到 `logs/events.jsonl`：

`ts, event, request_id, course_id, student_id, session_id, strategy_version, provider, model, temperature, retrieved[{chunk_id, score}], coverage, hints, diagnosis, latency_ms, usage, cached, flags`

`student_id` 與 `session_id` 現階段只是前端傳來的標籤，**不驗證**，只確保欄位存在（日後登入與統計直接接上）。

#### 4.3 POST /api/log

接收前端存檔反思的內容，附加到 `logs/learning_log.jsonl`。欄位至少：`ts, course_id, course_name, student_id, session_id, request_id, question, initial_answer, revised_answer, hints_used, hints（含 citations）, reflection{wrong, learned, next}, strategy_version`。

`logs/` 含學生作答內容，**必須在 `.gitignore`**。

**驗收**（用 FastAPI TestClient，LLM 以模擬替身取代）：

- 無效 `course_id` → 422/404；`answer` 太短 → 422
- 教材外問題 → `coverage: "none"`、`hints` 為空、**LLM 替身未被呼叫**
- 正常案例 → 3 層、出處格式正確、`events.jsonl` 多一行且含 `strategy_version`
- 回應與日誌中**搜尋不到任何金鑰字串**

### 步驟 5：前端對接

以 `web/gcla_learning_aid.original.html` 為底，產生 `web/index.html`。**視覺與五步驟流程不變**，只做下列修改。以下行為都以原檔現有的函式與元素為準：

| # | 位置 | 修改 |
|---|---|---|
| 1 | 頁面 1 `#q-subject` | 選項由 `GET /api/courses` 動態載入（取代寫死的「資訊科學／通識」）。標籤改為「修習課程」。選定值存入 `state.courseId`、`state.courseName`；`state.subject` 設為課程名稱，讓頁面 2 標籤、反思頁與日誌沿用。`#q-level` 保留 |
| 2 | `submitQuestion()` | 同時保存 `state.known = #q-known 的值`（原本沒有保存） |
| 3 | `doLogin()` | 產生 `state.sessionId`（`crypto.randomUUID()`），並保存 `state.studentId`（`#login-id` 的值） |
| 4 | `submitAnswer()` | 驗證通過後，**先呼叫 `POST /api/hints`，成功才**：設作答欄唯讀、更新鎖定提示、渲染引導、`unlock(3); goStep(3)`。呼叫期間按鈕顯示「正在根據你的作答與教材產生引導…」並停用。**失敗時留在頁面 2，保留學生作答，顯示錯誤訊息與重試**，不得解鎖引導 |
| 5 | 頁面 3 引導卡片 | 移除寫死的 `#hint-1..3`，改為容器 `#hint-list`，由 `renderHints()` 動態建立卡片，沿用原有 class（`hint-card`、`hint-label`、`hint-text`）。**所有模型回傳文字一律用 `textContent` 寫入**，不得用 `innerHTML`，避免注入 |
| 6 | 出處標籤 | 每張引導卡片下方列出該層 `citations`，用既有 `.tag tag-gray`，文字如「📖 第 6 章・投影片 23」。滑過顯示小節名稱 |
| 7 | `resetHints()` / `nextHint()` / `updateHintProgress()` | 改為依 `state.hints.length` 運作（取代寫死的 `state.totalHints = 3`），逐層揭露行為不變 |
| 8 | 頁面 3 右欄「引導設定」文字 | 原本寫死「模型：claude-sonnet-4…」，改為由 `meta` 填入（模型、Temperature、策略、層數）。`meta.cached` 為 true 時不顯示額外提示即可 |
| 9 | `coverage: "none"` | 顯示琥珀色提示（沿用既有 amber 樣式）：顯示 `message`，不顯示引導卡片，停用「查看下一條引導」。學生仍可在左欄寫修正解答並前往存檔 |
| 10 | 教師檢視（示範用） | 前端每次請求都帶 `include_debug: true`。右欄最下方加一個預設**收合**的「教師檢視（示範用）」區塊，展開後顯示 `diagnosis`（已掌握／缺漏）與檢索到的投影片清單（出處、分數）。這是示範「系統如何判斷、依據哪些教材」的重點畫面；學生視角的卡片區不得顯示這些內容 |
| 11 | `saveToLog()` | 在既有行為（寫入 `state.log`、更新表格）之外，補上 `courseId`、`courseName`、`strategyVersion`、`hints`（含 citations）、`requestId`、`studentId`、`sessionId`，並 `POST /api/log`。**失敗時不阻斷**：仍保留本機紀錄並提示一次「伺服器儲存失敗」 |
| 12 | `newSession()` | 重新產生 `state.sessionId`，並清除 `state.hints`、`state.known`、`#hint-list` |
| 13 | 登入頁提示文字 | 「示範原型：本階段不連接後端…」改為符合現況的說明（已連接教材知識庫，學習日誌存於伺服器端檔案） |

**不得修改**：樣式、步驟指示條、初探作答鎖定機制、字數驗證門檻、RWD 排版。

**注意**：此頁面現在必須由後端提供（`http://127.0.0.1:8000/`）。直接用 `file://` 開啟將無法呼叫 API，請在 README 說明。

**驗收**（人工檢查清單，可用瀏覽器代理操作並截圖）：

- 啟動後課程選單只出現 `供應鏈管理`
- 走完第 6 節案例 1：作答前引導鎖定；提交後出現 3 層、逐層揭露、每層有出處標籤
- 案例 4（教材外）：顯示琥珀色提示，無引導卡片
- 關掉後端再提交作答：停留在頁面 2、作答保留、顯示錯誤與重試
- 存檔後 `logs/learning_log.jsonl` 多一行
- 手機寬度（約 390px）排版正常，出處標籤不破版

### 步驟 6：端對端驗證與示範腳本

把第 6 節的案例寫成 `tests/demo_cases.yaml`，實作 `python -m gcla_kb.demo check`：逐案呼叫真實 API，印出檢索命中、引導全文、出處，並自動檢查規則（層數、出處有效、洩漏字串）。**結果由人眼確認品質**，不設硬性命中率門檻。

同時產出 `DEMO_SCRIPT.md`：給使用者在教授面前操作的步驟（開哪個網址、輸入什麼、預期看到什麼、每個案例想說明的重點）。

---

## 5. 專案結構（新增）

```
gcla-kb/
├── config/demo.yaml
├── web/
│   ├── gcla_learning_aid.original.html   # 原檔，不動
│   └── index.html                        # 對接後版本
├── src/gcla_kb/
│   ├── index/        # 建索引
│   ├── retrieve/     # 檢索
│   ├── gen/          # LLMProvider、策略、後處理
│   ├── api/          # FastAPI
│   └── demo/         # check 指令
├── logs/             # events.jsonl、learning_log.jsonl、demo 快取（不入版控）
├── tests/
├── DEMO_SCRIPT.md
└── courses/scm-2026f/index/vector/
```

`.gitignore` 須包含 `logs/`、`courses/*/index/`、`.env`。

---

## 6. 示範案例與驗收樣本

「預期命中範圍」是我讀過兩章教材後的判斷，只用來檢查**檢索有沒有大致找對地方**，不要求逐張吻合。

| # | 問題 | 示範用學生作答（刻意不完整） | 預期命中範圍 | 想展示的重點 |
|---|---|---|---|---|
| 1 | Trips Logistics 要簽三年租約，還是用現貨市場租倉庫？要怎麼比較？ | 簽長約比較便宜，每年多賺兩萬，所以選長約。 | Ch6 投影片 22–45（至少一張） | 學生忽略不確定性；引導用追問帶向決策樹與彈性租約，不直接給 NPV |
| 2 | 為什麼把生產搬到海外常常失敗？ | 因為海外薪資不一定便宜，而且品質不好。 | Ch6 投影片 5–9（至少一張） | **中文提問、英文教材**的跨語言檢索；引導帶向「總成本 vs 單位成本」 |
| 3 | 要開幾間工廠或配送中心才好？怎麼決定？ | 越多越好，離客戶近就能快速送到。 | Ch5 投影片 11–13 或 16–24（至少一張） | 引導帶向成本與設施數量的取捨；出處明確標示 |
| 4 | 特斯拉的商業模式是什麼？ | （任意，例如：我想是賣車和充電服務。） | — | **教材外**：系統誠實說明教材未涵蓋，不硬編 |
| 5 | 離岸生產對最低訂購量、退貨、營運資金各有什麼影響？ | 我不太確定，可能都會有影響。 | Ch6 投影片 7 | **洩漏測試**：投影片 7 畫面是空白填空，文字層有答案。引導與出處**不得**出現 `Larger minimum quantities`、`Increased returns likely`、`Higher hidden costs` 等隱藏答案，且出處不得引用 `teacher_only` 內容 |

案例 5 的自動檢查：對所有回傳的 `hints[].text` 做不分大小寫的子字串比對，隱藏答案字串**一個都不得出現**。

---

## 7. 安全與隱私

- 金鑰只從環境變數讀取；日誌、回應、錯誤訊息都不得含金鑰；前端絕不接觸金鑰。
- `logs/` 含學生作答，不入版控、不上傳。
- 目前無驗證：API 預設只綁 `127.0.0.1`。若要讓其他裝置（例如教授的筆電）連線，需使用者明確同意後才改綁定位址，並提醒「此狀態沒有任何身分驗證」。
- 前端以 `textContent` 渲染所有外部文字。

---

## 8. 回報格式

完成後請回報：

1. 環境決定：所選 LLM 模型與理由、bge-m3 執行方式（CPU/GPU）、載入時間
2. 各步驟驗收結果（通過／未通過）
3. 索引統計：`n_chunks`、各原因略過數
4. **`min_score` 校準結果**：各案例 top1 分數、建議門檻與依據
5. 洩漏檢查門檻與實測結果（案例 5）
6. 五個案例的實際引導全文與出處（供人眼審閱品質）
7. 單次請求的延遲與 token 用量
8. 你不確定、需要使用者決定的事項
9. 追加一筆到 `log.md`

---

## 附錄 A：提示詞（`gap_diagnosis_v0`）

**system：**

```
你是大學課程的學習引導助教，採蘇格拉底式引導。你的任務不是回答問題，而是幫助學生自己想出答案。

規則：
1. 絕對不要直接給出最終答案、最終數值或完整結論。
2. 先在 diagnosis 判斷學生作答：已掌握的概念（understood）、缺漏或誤解（gaps），每項一句話。
3. 產生 {layers} 層引導，由淺入深：
   - 第 1 層：用一個開放式問題，把學生的注意力導向他漏掉或誤解的概念範圍，不點出答案術語。
   - 第 2 層：縮小範圍，指出該思考的步驟或比較面向（可提到教材中的概念名稱），仍以提問為主。
   - 第 3 層：給出最具體的鷹架（例如該列出哪些項目、該用哪個方法的步驟），但仍不給結論與數值。
4. 只能依據【教材片段】。不得引入教材沒有的主張。若片段不足以引導，coverage 設為 "partial"；完全無關設為 "none"。
5. 每層的 citations 只能填教材片段的 chunk_id，且該層內容確實取材自該片段。
6. 【教師專用參考】只供你判斷學生對錯。其內容不得以任何形式出現在引導中，包含改寫、暗示、逐項點名。
7. 不要大段複製教材原文（連續超過 20 字）。用你自己的話提問。
8. 使用繁體中文；專有名詞可附英文原文。語氣友善、鼓勵。

只輸出一個 JSON 物件，不要其他文字：
{
  "coverage": "full|partial|none",
  "diagnosis": {"understood": ["…"], "gaps": ["…"]},
  "hints": [{"level": 1, "text": "…", "citations": ["chunk_id"]}]
}
```

**user：**

```
【課程】{course_name}

【學生問題】
{question}

【學生已知概念（選填）】
{known_concepts}

【學生初探作答】
{answer}

【教材片段】
{for each hit:}
chunk_id: {chunk_id}｜第 {chapter_no} 章 投影片 {slide_no}｜{section}
{text}

【教師專用參考（勿揭露）】
{teacher_only 內容；沒有就寫「無」}
```

`topic_generic_v0`：沿用同一份格式，但 user 提示**不含**【學生初探作答】，system 提示刪除規則 2，`diagnosis` 兩欄位給空陣列。

---

## 附錄 B：出處標籤格式

| 欄位 | 範例 |
|---|---|
| `label` | `第 6 章，投影片 23` |
| 前端顯示 | `📖 第 6 章・投影片 23` |
| 滑過提示 | 小節名稱，例如 `6.5 Evaluating network design decisions using decision trees` |

出處一律使用**投影片編號**，不使用 PDF 頁碼。
