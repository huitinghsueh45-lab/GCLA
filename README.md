# GCLA 教材知識庫（gcla-kb）

GCLA（Guidance-based LLM-assisted Learning Aid）後端教材知識庫專案。  
專案層級規範請見 [AGENTS.md](./AGENTS.md)，Phase 0 任務規格請見 [docs/specs/SPEC_phase0.md](./docs/specs/SPEC_phase0.md)。

---

## 環境建置與換機重建 SOP（Windows / PowerShell）

本專案採用「**本機獨立虛擬環境**」（置於雲端同步資料夾之外，例如 `C:\venvs\gcla-kb`），避免 Google Drive 同步大量小檔案造成卡頓或鎖檔。

### 1. 初次建置或更換電腦時

```powershell
# 1. 取得程式碼（新電腦建議 clone 到非雲端本機路徑，如 C:\projects\GCLA）
git clone https://github.com/huitinghsueh45-lab/GCLA.git
cd GCLA

# 2. 建立並啟動本機專屬 Python 3.11 虛擬環境
python -m venv C:\venvs\gcla-kb
C:\venvs\gcla-kb\Scripts\Activate.ps1

# 3. 安裝相依套件並以可編輯模式掛載本專案
pip install -r requirements.txt
pip install -e .
```

### 2. 設定金鑰與教材（不入 Git 版控）

1. 複製 `.env.example` 為 `.env`，填入 `GEMINI_API_KEY` 與 `GROQ_API_KEY`。
2. 將課程 PDF 教材放入 `courses/<course_id>/materials/`（唯讀，程式不會修改原檔）。
3. 若為更換電腦且欲沿用既有轉寫快取，可將舊電腦的 `courses/<course_id>/index/` 一併帶到新電腦對應路徑，即可避免重複呼叫 API。

---

## 常用指令（Phase 0）

```powershell
# 啟動虛擬環境
C:\venvs\gcla-kb\Scripts\Activate.ps1

# 查詢供應商目前可用且支援圖片輸入的模型
python -m gcla_kb.phase0 list-models --provider gemini
python -m gcla_kb.phase0 list-models --provider groq

# 供應商比較測試（SPEC 第 6 節驗收樣本）
python -m gcla_kb.phase0 compare --providers gemini,groq

# 執行 Phase 0 轉寫與品質檢查（預設依 config/phase0.yaml 的 test_limit 處理）
python -m gcla_kb.phase0 run --course scm-2026f
```
