# GCLA 教材知識庫與示範系統（gcla-kb）

GCLA（Guidance-based LLM-assisted Learning Aid）後端教材知識庫與示範系統。  
專案規範見 [AGENTS.md](./AGENTS.md)；Phase 0 規格見 [docs/specs/SPEC_phase0.md](./docs/specs/SPEC_phase0.md)；示範版規格見 [docs/specs/SPEC_demo.md](./docs/specs/SPEC_demo.md)。

---

## 一、環境建置與換機重建 SOP（Windows / PowerShell）

本專案採用「**本機獨立虛擬環境**」（`C:\venvs\gcla-kb`）與「**本機非雲端模型快取**」（`C:\hf-cache`），避免 Google Drive 同步大量小檔或數 GB 模型造成卡頓或鎖檔。

```powershell
# 1. 取得程式碼（新電腦建議 clone 到非雲端本機路徑，如 C:\projects\GCLA）
git clone https://github.com/huitinghsueh45-lab/GCLA.git
cd GCLA

# 2. 建立並啟動本機專屬 Python 3.11 虛擬環境
python -m venv C:\venvs\gcla-kb
C:\venvs\gcla-kb\Scripts\Activate.ps1

# 3. 若新電腦無 NVIDIA GPU，先安裝 CPU 版 PyTorch，再安裝其餘套件
pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0
pip install -r requirements.txt
pip install -e .
```

### 設定金鑰與教材（不入 Git 版控）

1. 複製 `.env.example` 為 `.env`，填入 `GEMINI_API_KEY` 與 `GROQ_API_KEY`。
2. 將課程 PDF 教材放入 `courses/<course_id>/materials/`（唯讀，程式不會修改原檔）。
3. 換機若欲沿用既有轉寫快取或向量索引，將舊機的 `courses/<course_id>/index/` 帶至新機對應路徑即可。

---

## 二、常用指令

```powershell
# 啟動虛擬環境
C:\venvs\gcla-kb\Scripts\Activate.ps1

# ── Phase 0：教材轉寫 ──
python -m gcla_kb.phase0 list-models --provider gemini
python -m gcla_kb.phase0 compare --providers gemini,groq
python -m gcla_kb.phase0 run --course scm-2026f --limit 0

# ── 向量索引與檢索校準 ──
python -m gcla_kb.index build --course scm-2026f
python -m gcla_kb.demo calibrate

# ── 引導生成模型查詢與端對端檢查 ──
python -m gcla_kb.gen list-models --provider groq
python -m gcla_kb.demo check

# ── 啟動本機示範伺服器（同時提供 API 與前端）──
uvicorn gcla_kb.api.app:app --host 127.0.0.1 --port 8000
```

> **重要提醒**：前端頁面必須透過後端伺服器網址 **`http://127.0.0.1:8000/`** 開啟。直接以檔案總管雙擊 `web/index.html`（`file://` 協定）將無法呼叫 `/api/*` 端點。
> 預設僅綁定 `127.0.0.1`（限本機存取，無登入驗證）。詳細示範操作步驟請見 [DEMO_SCRIPT.md](./DEMO_SCRIPT.md)。
