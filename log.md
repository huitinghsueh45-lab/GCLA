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
