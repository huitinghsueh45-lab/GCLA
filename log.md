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
