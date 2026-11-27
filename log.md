# GCLA 教材知識庫稽核紀錄（log.md）

> 本檔為稽核紀錄，**只追加、不改寫**。

---

## 2026-11-25 11:10 | INIT / Phase 0 步驟 1（專案骨架建置）

- **變更類型**：專案初始化與骨架建置
- **影響檔案**：
  - `AGENTS.md`（自本機規格檔複製）
  - `docs/specs/SPEC_phase0.md`（自本機規格檔複製）
  - `.gitignore`（排除 `製作檔/`、`.env`、`desktop.ini`、`courses/*/index/`、`courses/*/materials/*.pdf` 等）
  - `.env.example`
  - `config/phase0.yaml`
  - `courses/scm-2026f/course.yaml`
  - `courses/scm-2026f/materials/.gitkeep`
  - `src/gcla_kb/__init__.py`、`src/gcla_kb/phase0/__init__.py`
  - `tests/__init__.py`
  - `pyproject.toml`、`requirements.txt`、`README.md`、`log.md`
- **簡述**：
  - 依 `AGENTS.md` 第 4 節與 `SPEC_phase0.md` 步驟 1 建立專案目錄結構與設定檔。
  - 於本機非雲端路徑 `C:\venvs\gcla-kb` 建立 Python 3.11.9 虛擬環境並固定主要相依套件版本。

---

## 2026-11-25 13:44 | FEAT / Phase 0 步驟 2–8 實作與驗收完成（test_limit = 8 試跑）

- **變更類型**：功能實作、測試驗證與供應商比較
- **影響檔案**：
  - `config/phase0.yaml`（填入經使用者確認的模型：`gemini-3.6-flash`、`qwen/qwen3.8-27b`）
  - `src/gcla_kb/phase0/config.py`
  - `src/gcla_kb/phase0/schemas.py`
  - `src/gcla_kb/phase0/prompts.py`
  - `src/gcla_kb/phase0/pdf_parser.py`
  - `src/gcla_kb/phase0/diff_flags.py`
  - `src/gcla_kb/phase0/pipeline.py`
  - `src/gcla_kb/phase0/compare.py`
  - `src/gcla_kb/phase0/cli.py`、`src/gcla_kb/phase0/__main__.py`
  - `src/gcla_kb/phase0/providers/__init__.py`、`base.py`、`gemini.py`、`groq.py`
  - `tests/test_pdf_parser.py`、`test_providers.py`、`test_diff_flags.py`、`test_pipeline.py`、`test_compare.py`
  - 輸出檔（不入版控）：`courses/scm-2026f/index/phase0/` 下所有規格檔案與 `製作檔/PHASE0_REPORT.md`
- **簡述**：
  - 步驟 2–8 全部驗收通過，`pytest` 17/17 通過。
  - 原先經 `list-models` 選定之 `gemini-3.8-flash` 當下遭遇 Google 伺服器 503/504 高負載，經使用者確認改用 `gemini-3.6-flash`。
  - 步驟 7 七項驗收樣本比較：`gemini-3.6-flash`（7/7，133.0s）與 `qwen/qwen3.8-27b`（7/7，157.1s）皆通過且必過項 2、3 全數通過；因 Gemini 無 429 限流延遲且隱藏答案抽取更完整，建議正式採用 `gemini-3.6-flash`。
  - 步驟 8 以預設 `test_limit = 8` 完成 Ch5（8/47）與 Ch6（8/70）共 16 張試跑（0 失敗、10 張標記），二次重跑驗證 0 API 呼叫（16/16 快取命中）；待使用者確認全量推估後再執行 `--limit 0`。

---

## 2026-11-25 15:18 | FEAT / SPEC_demo 全量索引、引導生成、FastAPI 與前端對接完成

- **變更類型**：功能實作、全量教材轉寫、向量建庫、校準與端對端驗收
- **影響檔案**：
  - `docs/specs/SPEC_demo.md`、`config/demo.yaml`、`config/phase0.yaml`、`.gitignore`（新增 `logs/`）、`requirements.txt`、`README.md`、`DEMO_SCRIPT.md`
  - `src/gcla_kb/demo_config.py`
  - `src/gcla_kb/index/`（`embedder.py`、`builder.py`、`cli.py`、`__main__.py`）
  - `src/gcla_kb/retrieve/`（`retriever.py`）
  - `src/gcla_kb/gen/`（`providers.py`、`strategies.py`、`postprocess.py`、`cache.py`、`engine.py`、`cli.py`、`__main__.py`）
  - `src/gcla_kb/api/`（`app.py`、`logging_store.py`）
  - `src/gcla_kb/demo/`（`check.py`、`__main__.py`）
  - `src/gcla_kb/phase0/providers/base.py`、`gemini.py`（修正 SDK 隱藏重試與並發降載）
  - `web/gcla_learning_aid.original.html`（原檔不動）、`web/index.html`（完整 13 項對接）
  - `tests/demo_cases.yaml`、`tests/test_index_and_retrieve.py`、`tests/test_gen.py`、`tests/test_api.py`
  - 本機檢核紀錄（不入版控）：`製作檔/DEMO_REPORT.md`
- **簡述**：
  - Phase 0 全量轉寫因 `gemini-3.6-flash` 免費方案日上限 20 次，經使用者確認改用通過 6/7（含必過項 2、3）之 `gemini-3.5-flash-lite` 完成 117/117 張（0 失敗，253,621 tokens，564.6s）。
  - 步驟 1：`BAAI/bge-m3`（CPU，快取 `C:\hf-cache`，重載 3.69s）建置 `scm-2026f` FAISS 索引，共 115 chunks（略過 2 張 title）、4 筆 `teacher_only` 隔離；修正 Windows 中文路徑下 FAISS 序列化讀寫。
  - 步驟 2：五案例校準（教材內最低 top1 `0.5845`、教材外 `0.4608`），經使用者確認寫入 `min_score: 0.52`。
  - 步驟 3–6：引導生成採用 `groq` + `openai/gpt-oss-120b`（支援 `gap_diagnosis_v0` 與 `topic_generic_v0`）；`pytest` 23/23、`demo check` 5/5（含案例 5 零洩漏）、瀏覽器實機 6/6（含 390px 手機版與後端斷線不解鎖重試）全數通過。

---

## 2026-11-26 10:50 | FEAT / SPEC_gap_v1 引導品質補丁（gap_diagnosis_v1、軟性檢查、策略對照與檢索診斷）

- **變更類型**：新增策略版本、軟性後處理、對照工具與檢索診斷（預設策略維持 `gap_diagnosis_v0`、預設 `neighbor_window` 維持 `0`）
- **影響檔案**：
  - `docs/specs/SPEC_gap_v1.md`、`config/demo.yaml`（預留 `retrieval.second_pass: false`，預設策略未切換）
  - `src/gcla_kb/demo_config.py`
  - `src/gcla_kb/gen/strategies.py`（新增 `gap_diagnosis_v1`，v0 prompt 逐字未動）
  - `src/gcla_kb/gen/postprocess.py`、`src/gcla_kb/gen/engine.py`（支援 `addresses_gap` 與 4 項 v1 軟性檢查旗標）
  - `src/gcla_kb/retrieve/retriever.py`（支援可選參數 `neighbor_window`，預設 0）
  - `src/gcla_kb/demo/compare.py`、`src/gcla_kb/demo/check.py`（新增 `compare --a ... --b ...` 指令）
  - `tests/demo_cases.yaml`（新增 `case_1b`）、`tests/test_strategy_v1.py`、`tests/test_postprocess_v1.py`
  - `DEMO_COMPARE_v0_v1.md`（並列對照輸出，已驗證零含 `teacher_only` 片段）
  - 本機檢核紀錄（不入版控）：`製作檔/GAP_V1_REPORT.md`
- **簡述**：
  - `pytest -v` 30/30 全數通過（含 v0 system/user prompt SHA-256 鎖定、v0/v1 快取隔離、4 項軟性旗標觸發與不觸發測試）。
  - `demo check`：v0 5/5 PASS；v1 4/5 PASS（案例 5 在單次 `demo check` 偶發過度保守回 `coverage=none`，但在 `compare` 則正常通過且零洩漏）。
  - `demo compare --a gap_diagnosis_v0 --b gap_diagnosis_v1` 完成 5 案例＋個人化 `case_1b` 並列對照：v1 在案例 1、3、5 明顯消除清單與步驟流程且對準缺漏，但於案例 2 與 `case_1b` 出現 `insufficient_layers`（只回 1 層），需與 Claude 討論微調（例如明確強制輸出 3 個元素與調高 `max_output_tokens`）。
  - 步驟 5 檢索診斷：案例 3 中 `c05:s012` 排第 10 名（`0.5871`）、`c05:s013` 排第 36 名（`0.5615`）；實驗 `neighbor_window=1` 可帶出 `c05:s012` 但未達 `c05:s013`，並已完成二次檢索於 Groq 8,000 TPM 下之延遲與用量評估。

---

## 2026-11-26 14:04 | FEAT / SPEC_gap_v1_1 輕量修補（gap_diagnosis_v1_1 與策略層級 reasoning_effort）

- **變更類型**：輕量策略修補（依使用者選擇之選項 B，聚焦修補示範痛點，暫緩細部後處理擴充、案例 6、鄰居檢索回歸比較、18 輪壓測與附錄 D；預設策略維持 `gap_diagnosis_v0`、預設 `neighbor_window` 維持 `0`）
- **影響檔案**：
  - `config/demo.yaml`、`src/gcla_kb/demo_config.py`（新增 `generation.strategy_configs.gap_diagnosis_v1_1.reasoning_effort: low`，預設策略不更動）
  - `src/gcla_kb/gen/providers.py`（`GroqLLMProvider` 僅於策略設定指定時傳入 `reasoning_effort`，不動 `v0`/`v1`）
  - `src/gcla_kb/gen/strategies.py`（新增註冊 `gap_diagnosis_v1_1`：附錄 A'' system prompt＋沿用 `v0` user 模板；`v0`/`v1`/`topic_generic_v0` 逐字不動）
  - `src/gcla_kb/gen/engine.py`、`src/gcla_kb/demo/check.py`（支援策略層級選項與 `meta.attempts` 紀錄）
  - `tests/test_strategy_v1_1.py`（新增 4 項單元測試：v0 prompt SHA-256 不變、v1_1 提示詞與快取隔離、`reasoning_effort` 僅套用於 v1_1、`meta.attempts` 紀錄）
- **簡述**：
  - 查證 `groq 1.7.0` 與線上 `openai/gpt-oss-120b` 原生支援 `reasoning_effort="low"` 搭配 `json_object`。
  - `pytest -v` **34 / 34 全數通過**。
  - `python -m gcla_kb.demo check --strategy gap_diagnosis_v1_1 --no-cache` **5 / 5 全數 PASS**，4 個教材內案例全數 **1 次成功輸出完整 3 層（`attempts=1`）**、`flags=[]`、輸出精簡至 `458–571` output tokens；案例 1 三層延續不確定性主線不再轉教計算順序，案例 5 中性提問零洩漏且未預設「較大批量」等方向詞。

---

## 2026-11-26 14:36 | AUDIT / SPEC_predemo_checks 示範前最小檢核（檢核 A–F）

- **變更類型**：示範前品質與風險檢核（未更動策略提示詞、後處理、`config/demo.yaml` 預設值或前端；發現問題均記錄於報告供使用者決定）
- **影響檔案**：
  - `tests/demo_cases.yaml`（案例 5 新增 22 詞 `forbidden_terms`）
  - `src/gcla_kb/demo/check.py`（新增 `find_forbidden_term_hits()` 檢查引導全文與出處標籤）
  - `tests/test_predemo_checks.py`（新增檢核 B 回歸測試與檢核 C 快取邊界測試）
  - `PREDEMO_CHECKS_REPORT.md`、`data_quality_spotcheck.md`
  - 本機裁切對照圖（不入版控）：`courses/scm-2026f/index/phase0/spotcheck/`（12 張）
- **簡述**：
  - `pytest -v` **36 / 36 全數通過**；`config/demo.yaml` 預設值（`strategy: gap_diagnosis_v0`、`neighbor_window: 0`、`min_score: 0.52`）未變。
  - **檢核 A**：`gap_diagnosis_v1_1` 12 次重跑 **12 / 12（100%）首次生成即完整 3 層（`attempts=1`）**、`insufficient_layers` 為 0、熱狀態平均延遲 `~2.0s`、平均 `3,545.8` tokens。
  - **檢核 B**：單元測試確認新 `forbidden_terms` 可抓出 `DEMO_COMPARE_v0_v1.md` 中 `v1` 案例 5 的「較大的批量」；套用於檢核 A 案例 5 三次輸出時，3 次英文隱藏答案與第 1–2 層均 0 命中，但第 3 層均命中一對雙向方向詞（`增加/減少`、`上升/下降`、`更大/更小`）且後半句仍略帶「變大／增加」預設。
  - **檢核 C**：`insufficient_layers` 與 `leak_suspected` **不會**寫入 `demo_cache.jsonl`，但檢索過門檻後若 LLM 自判 `coverage="none"`（`flags=[]`）**會**被寫入快取，已提出修正方案待確認。
  - **檢核 D**：目視原 PDF 確認 `c06:s006`、`c06:s007` 確為空白題，而 **`c06:s043` 與 `c06:s046` 皆屬誤判（非空白題，僅重點外框）**；兩張仍保留於 `chunks.jsonl`，惟 `s046` 一格在 `visible_markdown` 被誤標 `[BLANK]`。
  - **檢核 E**：6 題 `min_score` 校準中，2 題教材外皆正確短路（最高 `0.4602`），3 題課程內通過（`0.6535–0.6599`），極短縮寫口語題 E3（`DC 開太多會怎樣？`）精準命中 `c05:s011` 但因分數 `0.5035 < 0.52` 被誤擋，建議可評估微調至 `0.48–0.49`。
  - **檢核 F**：產出 12 張示範投影片對照表 `data_quality_spotcheck.md` 並附 12 張裁切圖（s7 以 `[空白框]` 表示，確認零洩漏）。

---

## 2026-11-26 15:03 | CHORE / 示範前建議值套用與索引重建（v1_1 預設、min_score=0.49、快取防護、s43/s46 覆寫）

- **變更類型**：經使用者確認後套用 `PREDEMO_CHECKS_REPORT.md` 四項建議修正並驗證
- **影響檔案**：
  - `config/demo.yaml`（`retrieval.min_score: 0.52 -> 0.49`、`generation.strategy: gap_diagnosis_v0 -> gap_diagnosis_v1_1`、`neighbor_window` 維持 `0`）
  - `src/gcla_kb/gen/engine.py`（收緊 `demo_cache` 寫入條件：`not flags and final_coverage != "none" and len(final_hints) == layers and all(h.get("citations") for h in final_hints)`）
  - `src/gcla_kb/index/builder.py`（尊重 `slides_review.csv` 之 `reviewer_visibility == "student_visible"` 覆寫，略過誤判之 `has_blank_fields`）
  - `tests/test_strategy_v1_1.py`、`tests/test_predemo_checks.py`（更新預設值與快取防護斷言，新增 `student_visible` 覆寫單元測試）
  - 本機資料檔（不入版控）：`courses/scm-2026f/index/phase0/slides_review.csv`（標記 `c06:s043`、`s046` 為 `student_visible`）、重建 `courses/scm-2026f/index/vector/`、`logs/demo_cache.jsonl`（清除 1 筆舊 `coverage="none"` 紀錄：8 → 7 筆）
- **簡述**：
  - 重新建置 `scm-2026f` 向量索引：`n_chunks = 115`、`n_teacher_only = 2`（僅保留真正空白題 `c06:s006`、`c06:s007`）。
  - `pytest -v` **37 / 37 全數通過**（11.85s）。系統已就緒可供指導教授示範。
