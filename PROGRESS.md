# GCLA 專案開發進度總覽（PROGRESS.md）

> 最後更新：2026-11-26 15:03（UTC+8）  
> 適用對象：專案交接、換機續做、新對話快速接軌與 Claude 規格檢核  
> 詳細逐次稽核紀錄請見 [log.md](./log.md)；專案規範請見 [AGENTS.md](./AGENTS.md)。

---

## 一、目前環境與設定快照

| 項目 | 現況 |
|---|---|
| 作業系統 / Python | Windows 10 (64-bit) / Python 3.11.9 |
| 虛擬環境（非雲端） | `C:\venvs\gcla-kb`（相依套件固定於 `requirements.txt`） |
| 向量模型快取（非雲端） | `C:\hf-cache`（`BAAI/bge-m3`，CPU 模式，重載約 3.8s，dim=1024） |
| 教材範圍（`scm-2026f`） | Ch5（47 張）+ Ch6（70 張）= **117 張**全量轉寫（`gemini-3.5-flash-lite`，0 失敗）；向量庫 **115 chunks**（略過 2 張 title）、`teacher_only` 隔離 **2 張真正空白題**（`c06:s006`、`s007`；已覆寫誤判之 `s043`、`s046` 為 `student_visible`） |
| 現行預設設定（`config/demo.yaml`） | `min_score: 0.49`、`neighbor_window: 0`、`second_pass: false`、`provider: groq`、`model: openai/gpt-oss-120b`、`strategy: gap_diagnosis_v1_1`（`reasoning_effort: low`）、`demo_cache: true`（已加異常結果不入快取防護） |
| Git 版控狀態 | 有最新示範前修補變更尚未 commit / push；`.gitignore` 已排除 `製作檔/`、`.env`、`logs/`、`courses/*/index/`、`courses/*/materials/*`（保留 `.gitkeep`）、`desktop.ini` |
| 自動化測試狀態 | `pytest -v` **37 / 37 全數通過** |

---

## 二、本次（`SPEC_gap_v1`）修改與新增的關鍵檔案

| 檔案 | 變更說明 |
|---|---|
| [docs/specs/SPEC_gap_v1.md](./docs/specs/SPEC_gap_v1.md) | 納入本機版控之 `gap_diagnosis_v1` 規格書 |
| [config/demo.yaml](./config/demo.yaml) / [src/gcla_kb/demo_config.py](./src/gcla_kb/demo_config.py) | 預留 `retrieval.second_pass: false`（尚未實作）；預設策略維持 `gap_diagnosis_v0`、預設 `neighbor_window` 維持 `0` |
| [src/gcla_kb/gen/strategies.py](./src/gcla_kb/gen/strategies.py) | 新增註冊 `gap_diagnosis_v1`（附錄 A' system prompt＋沿用 v0 user 模板）；**`gap_diagnosis_v0` 與 `topic_generic_v0` 一字未改** |
| [src/gcla_kb/gen/postprocess.py](./src/gcla_kb/gen/postprocess.py) | `RawHintItem` 新增向下相容選用欄位 `addresses_gap`；新增 4 項僅 v1 啟用之軟性檢查（`bad_gap_mapping`、`procedural_hint`、`too_many_questions`、`repeats_question_numbers`），只標記 `meta.flags` 不重試 |
| [src/gcla_kb/gen/engine.py](./src/gcla_kb/gen/engine.py) | 支援 v1 輸出 `addresses_gap` 與軟性旗標掛載，並支援實驗用 `neighbor_window_override`（v0 路徑與既有洩漏／層數檢查完全不動） |
| [src/gcla_kb/retrieve/retriever.py](./src/gcla_kb/retrieve/retriever.py) | `retrieve()` 新增可選參數 `neighbor_window`（預設 0），啟用時自動帶出同章前後鄰居投影片並計算真實相似度（絕不載入 `teacher_only.jsonl`） |
| [src/gcla_kb/demo/compare.py](./src/gcla_kb/demo/compare.py) / [check.py](./src/gcla_kb/demo/check.py) | 新增 `python -m gcla_kb.demo compare --a <策略A> --b <策略B>` 指令（支援任意已註冊策略、強制關快取、檢查零洩漏並輸出 Markdown） |
| [tests/demo_cases.yaml](./tests/demo_cases.yaml) | 新增個人化對照案例 `case_1b`（學生已知需求不確定與決策樹） |
| [tests/test_strategy_v1.py](./tests/test_strategy_v1.py) | 鎖定 v0 system/user prompt SHA-256 雜湊、驗證 v0/v1 快取隔離與 API `addresses_gap` 寫入 `events.jsonl` |
| [tests/test_postprocess_v1.py](./tests/test_postprocess_v1.py) | 完整覆蓋 4 項 v1 軟性旗標之觸發與不觸發單元測試 |
| [DEMO_COMPARE_v0_v1.md](./DEMO_COMPARE_v0_v1.md) | 6 案例（案例 1–5 + `case_1b`）v0 vs v1 並列對照實測報告 |
| `製作檔/GAP_V1_REPORT.md` *(不入版控)* | 對齊 `SPEC_gap_v1` 第 5 節 9 項回報格式，供回 Claude 檢核用 |

---

## 三、目前已達成的功能里程碑

### 1. Phase 0 — 教材 PDF 視覺轉寫與品質檢查（✅ 完成）
- 實作 A4 雙投影片切頁、跨行頁尾編號擷取、空白尾頁跳過、多版本檔去重與快取續跑（`src/gcla_kb/phase0/`）。
- 完成 `scm-2026f` Ch5（47 張）+ Ch6（70 張）共 **117 張**全量轉寫，隔離空白填答框答案，並記錄已知教材矛盾至 `courses/scm-2026f/index/phase0/data_quality_notes.md`（不更動原始 PDF）。

### 2. SPEC_demo — 向量索引、檢索校準、蘇格拉底引導、FastAPI 與前端對接（✅ 完成）
- **向量庫與課程隔離**：`BAAI/bge-m3` + FAISS（支援 Windows 中文路徑序列化讀寫），僅嵌入 `visible_markdown`，`teacher_only` 獨立存放且永不進檢索路徑（`src/gcla_kb/index/`、`src/gcla_kb/retrieve/`）。
- **檢索門檻校準**：五案例實測分離清晰（教材內最低 `0.5845` vs 教材外 `0.4608`），確認設定 `min_score: 0.52`；低於門檻直接短路不呼叫 LLM。
- **引導生成與安全防護**：實作可替換 `LLMProvider`（Groq / Gemini）、策略註冊表（`gap_diagnosis_v0`、`topic_generic_v0`、`gap_diagnosis_v1`）、伺服器端出處白名單與 `teacher_only` 洩漏偵測重試、以及 `logs/demo_cache.jsonl` 示範快取（`src/gcla_kb/gen/`）。
- **FastAPI 與前端對接**：`uvicorn gcla_kb.api.app:app --host 127.0.0.1 --port 8000` 同源提供 API（`/api/health`、`/api/courses`、`/api/hints`、`/api/log`）與 [web/index.html](./web/index.html)（原檔 [web/gcla_learning_aid.original.html](./web/gcla_learning_aid.original.html) 完整保留不動）。已由瀏覽器完成全部 6 項實機驗收（動態課程選單、作答鎖定、3 層逐層揭露與出處標籤、預設收合「教師檢視」面板、教材外琥珀提示、390px 手機版、斷線保留作答與重試、反思存檔寫入 `logs/learning_log.jsonl`），並附教授示範腳本 [DEMO_SCRIPT.md](./DEMO_SCRIPT.md)。

### 3. SPEC_gap_v1 — `gap_diagnosis_v1` 品質補丁、策略比較與檢索診斷（✅ 完成，待審閱調優）
- **品質改善已驗證**：在案例 1、3、5 與 `demo check` 案例 2 中，v1 成功消除 v0 的編號解題流程與整串項目清單，改為精簡聚焦的蘇格拉底問句且對準 `diagnosis.gaps`；個人化對照 `case_1b` 成功將「需求不確定、決策樹」納入 `understood` 並將第 1 層推進至下一個缺漏；4 項軟性旗標全為 0 誤報。
- **檢索診斷已完成**：確認案例 3 的 `c05:s012` 排第 10 名（`0.5871`）、`c05:s013` 排第 36 名（`0.5615`）；實測 `neighbor_window=1` 可補回 `s012` 但會多帶入無關章節鄰居；已完成二次檢索在 Groq 8,000 TPM 下的成本與限流風險評估。

---

## 四、下一個階段待處理項目（依優先順序）

### P0｜`gap_diagnosis_v1` 穩定度修補（建議與 Claude 確認後出 `v1.1` 再切預設）
1. **修復 `insufficient_layers`（案例 2 與 `case_1b` 偶發只輸出 1 層 `hints`）**：
   - 在 system prompt 明確要求「`hints` 陣列必須恰好包含 `{layers}` 個元素（level 1 到 {layers}）」並將 JSON 範例補齊 3 層結構。
   - 考量 `openai/gpt-oss-120b` 的 `max_tokens` 包含內部思考 token，評估將 `config/demo.yaml` 的 `max_output_tokens` 由 `1500` 調升至 `2500`，消除重試造成的雙倍 token 與 429 延遲。
2. **修復空白練習題偶發誤判 `coverage: "none"`（案例 5 於 `v1 demo check` 出現一次）**：
   - 在規則 6 明確補充：「若教材片段為空白練習表或題目框架，代表教材已涵蓋該主題，應設為 `partial` 或 `full` 引導學生填答，不得判為 `none`。」
3. **重跑 `compare` 與 `demo check` 確認 v1.1 5/5 穩定通過後**，再決定是否將 `config/demo.yaml` 預設策略由 `gap_diagnosis_v0` 切換為 `gap_diagnosis_v1`（或 `v1.1`）。

### P1｜檢索補強方案拍板（解決案例 3 漏檢 Ch5 s12–13）
- 依步驟 5 評估，二次 LLM 檢索在 Groq 8,000 TPM 下單題即佔 76%–81% 配額，不建議於免費方案啟用。
- 建議與 Claude 確認改採零 LLM 成本方案：
  - **(A)** 僅對「最高分主章節」啟用 `neighbor_window = 1`（避免帶入無關章節鄰居），或
  - **(B)** BM25＋Dense（`bge-m3`）混合檢索。

### P2｜教材擴充、人工審核與版本推送
- 放入完整 8 週教材 PDF，執行 Phase 0 全量轉寫與重新建置 FAISS 索引。
- 檢視 `courses/scm-2026f/index/phase0/slides_review.csv` 的 `blank_fields` 標記，並向授課教師確認 `data_quality_notes.md` 記錄的 3 項教材數值／符號矛盾。
- 經檢核確認後，執行 `git push -u origin main` 推送程式碼至 `https://github.com/huitinghsueh45-lab/GCLA.git`（已確認教材、`.env`、`logs/`、`製作檔/` 皆不入版控）。

### P3｜正式版與研究實驗功能（後續 SPEC）
- 學生登入驗證、資料庫取代 JSONL、教師管理介面與使用狀況統計。
- 使用 `python -m gcla_kb.demo compare --a gap_diagnosis_v1 --b topic_generic_v0` 與線上記錄之 `strategy_version`，展開「個人化缺漏診斷引導 vs 主題通用引導」研究對照實驗。

---

## 五、快速啟動與驗證指令

```powershell
# 啟動虛擬環境
C:\venvs\gcla-kb\Scripts\Activate.ps1

# 執行全部自動化測試（目前 30/30 通過）
pytest -v

# 執行 5 案例檢查（v0 / v1）與策略並列對照
python -m gcla_kb.demo check
python -m gcla_kb.demo compare --a gap_diagnosis_v0 --b gap_diagnosis_v1

# 啟動本機示範伺服器（瀏覽器開 http://127.0.0.1:8000/）
uvicorn gcla_kb.api.app:app --host 127.0.0.1 --port 8000
```
