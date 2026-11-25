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
