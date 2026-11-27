# GCLA 專案開發進度總覽（PROGRESS.md）

> 最後更新：2026-11-27 11:12（UTC+8）  
> 適用對象：專案交接、換機續做、新對話快速接軌與 Claude 規格檢核  
> 詳細逐次稽核紀錄請見 [log.md](./log.md)；專案規範請見 [AGENTS.md](./AGENTS.md)。

---

## 一、目前環境與設定快照

| 項目 | 現況 |
|---|---|
| 作業系統 / Python | Windows 10 (64-bit) / Python 3.11.9 |
| 虛擬環境（非雲端） | `C:\venvs\gcla-kb`（相依套件固定於 `requirements.txt`） |
| 向量模型快取（非雲端） | `C:\hf-cache`（`BAAI/bge-m3`，CPU 模式，重載約 3.8s，dim=1024） |
| 教材範圍（`scm-2026f`） | Ch5（47 張）+ Ch6（70 張）= **117 張**全量轉寫（`gemini-3.5-flash-lite`，0 失敗）；向量庫 **115 chunks**（略過 2 張 title）、`teacher_only` 隔離 **2 張真正空白題**（`c06:s006`、`s007`；已於 `slides_review.csv` 覆寫誤判之 `s043`、`s046` 為 `student_visible` 並重建索引） |
| 現行預設設定（`config/demo.yaml`） | `min_score: 0.49`、`neighbor_window: 0`、`second_pass: false`、`provider: groq`、`model: openai/gpt-oss-120b`、`strategy: gap_diagnosis_v1_1`（`reasoning_effort: low`）、`demo_cache: true`（已加異常結果不入快取防護） |
| Git 版控狀態 | 本次 `v1_1` 與示範前檢核修補變更尚未 commit / push；`.gitignore` 已排除 `製作檔/`、`.env`、`logs/`、`courses/*/index/`、`courses/*/materials/*`（保留 `.gitkeep`）、`desktop.ini` |
| 自動化測試狀態 | `pytest -v` **37 / 37 全數通過** |

---

## 二、本次（`SPEC_gap_v1_1` 輕量修補＋`SPEC_predemo_checks` 示範前檢核）修改與新增的關鍵檔案

| 檔案 | 變更說明 |
|---|---|
| [docs/specs/SPEC_gap_v1_1.md](./docs/specs/SPEC_gap_v1_1.md) / [docs/specs/SPEC_predemo_checks.md](./docs/specs/SPEC_predemo_checks.md) | 納入規格書：`v1_1` 引導品質修補規格與示範前最小檢核規格（A–F） |
| [config/demo.yaml](./config/demo.yaml) / [src/gcla_kb/demo_config.py](./src/gcla_kb/demo_config.py) | 新增策略層級設定 `strategy_configs.gap_diagnosis_v1_1.reasoning_effort: low`；經檢核確認後將預設切換為 `strategy: gap_diagnosis_v1_1`、`min_score: 0.49`（`neighbor_window` 維持 `0`） |
| [src/gcla_kb/gen/strategies.py](./src/gcla_kb/gen/strategies.py) | 新增註冊 `gap_diagnosis_v1_1`（附錄 A'' system prompt＋沿用 `v0` user 模板）；**`gap_diagnosis_v0`、`gap_diagnosis_v1`、`topic_generic_v0` 全部逐字不動** |
| [src/gcla_kb/gen/providers.py](./src/gcla_kb/gen/providers.py) | `GroqLLMProvider` 與 `create_llm_provider()` 支援選擇性傳入 `reasoning_effort`（僅套用於 `v1_1`，不動既有策略呼叫參數） |
| [src/gcla_kb/gen/engine.py](./src/gcla_kb/gen/engine.py) | 支援策略層級選項、全策略紀錄 `meta.attempts`；收緊 `demo_cache` 寫入防護（禁止將 `coverage == "none"`、殘缺層數或無出處結果寫入快取） |
| [src/gcla_kb/index/builder.py](./src/gcla_kb/index/builder.py) | 尊重 `slides_review.csv` 的 `reviewer_visibility == "student_visible"` 覆寫，避免誤判之 `has_blank_fields` 進入 `teacher_only.jsonl` |
| [src/gcla_kb/demo/check.py](./src/gcla_kb/demo/check.py) / [tests/demo_cases.yaml](./tests/demo_cases.yaml) | 案例 5 補齊 22 詞 `forbidden_terms`；新增 `find_forbidden_term_hits()` 檢查引導全文與出處標籤，並於 `demo check` 顯示 `attempts` |
| [tests/test_strategy_v1_1.py](./tests/test_strategy_v1_1.py) / [tests/test_predemo_checks.py](./tests/test_predemo_checks.py) | 新增 7 項單元測試：鎖定 `v0` prompt SHA-256、快取隔離、`reasoning_effort` 隔離、`forbidden_terms` 抓回 `v1` 案例 5 方向預設、4 種異常結果不入快取、`student_visible` 覆寫索引規則 |
| [PREDEMO_CHECKS_REPORT.md](./PREDEMO_CHECKS_REPORT.md) | 檢核 A–F 完整回報（12 次重跑穩定度表、案例 2/3 全文、案例 5 `forbidden_terms` 命中明細、快取分析、4 張 `teacher_only` 核對、6 題 `min_score` 校準表） |
| [data_quality_spotcheck.md](./data_quality_spotcheck.md) | 12 張示範投影片（Ch5 s9–13、Ch6 s5–8/24/32–33）`visible_markdown`、數字單位與 PDF 頁碼對照表（零 `teacher_only` 洩漏）；另於 `courses/scm-2026f/index/phase0/spotcheck/` 產出 12 張裁切圖 *(不入版控)* |
| `courses/scm-2026f/index/`、`logs/demo_cache.jsonl` *(不入版控)* | `slides_review.csv` 覆寫 `c06:s043`/`s046` 為 `student_visible` 並重建 FAISS 索引（`n_teacher_only: 4 → 2`）；清除快取檔中舊有 1 筆 `coverage="none"` 殘留紀錄（8 → 7 筆） |

---

## 三、目前已達成的功能里程碑

### 1. Phase 0 — 教材 PDF 視覺轉寫與品質檢查（✅ 完成）
- 實作 A4 雙投影片切頁、跨行頁尾編號擷取、空白尾頁跳過、多版本檔去重與快取續跑（`src/gcla_kb/phase0/`）。
- 完成 `scm-2026f` Ch5（47 張）+ Ch6（70 張）共 **117 張**全量轉寫，隔離空白填答框答案，並記錄已知教材矛盾至 `courses/scm-2026f/index/phase0/data_quality_notes.md`（不更動原始 PDF）。

### 2. SPEC_demo — 向量索引、檢索校準、蘇格拉底引導、FastAPI 與前端對接（✅ 完成）
- **向量庫與課程隔離**：`BAAI/bge-m3` + FAISS（支援 Windows 中文路徑序列化讀寫），僅嵌入 `visible_markdown`，`teacher_only` 獨立存放且永不進檢索路徑（`src/gcla_kb/index/`、`src/gcla_kb/retrieve/`）。
- **檢索門檻校準**：五案例與示範前 6 題模糊口語校準分離清晰（教材外最高 `0.4608` vs 極短縮寫教材內 `0.5035`），定案設定 `min_score: 0.49`；低於門檻直接短路不呼叫 LLM。
- **引導生成與安全防護**：實作可替換 `LLMProvider`（Groq / Gemini）、四策略註冊表（`gap_diagnosis_v0`、`gap_diagnosis_v1`、`gap_diagnosis_v1_1`、`topic_generic_v0`）、伺服器端出處白名單與 `teacher_only` 洩漏偵測重試、以及具異常防護之 `logs/demo_cache.jsonl` 示範快取（`src/gcla_kb/gen/`）。
- **FastAPI 與前端對接**：`uvicorn gcla_kb.api.app:app --host 127.0.0.1 --port 8000` 同源提供 API（`/api/health`、`/api/courses`、`/api/hints`、`/api/log`）與 [web/index.html](./web/index.html)（原檔 [web/gcla_learning_aid.original.html](./web/gcla_learning_aid.original.html) 完整保留不動）。已由瀏覽器完成全部 6 項實機驗收，並附教授示範腳本 [DEMO_SCRIPT.md](./DEMO_SCRIPT.md)。

### 3. SPEC_gap_v1 — `gap_diagnosis_v1` 品質補丁、策略比較與檢索診斷（✅ 完成）
- 驗證 `v1` 可消除 `v0` 的編號解題流程與整串項目清單，並完成個人化對照 `case_1b` 與案例 3 檢索診斷（`DEMO_COMPARE_v0_v1.md`）。

### 4. SPEC_gap_v1_1（輕量修補）＋ SPEC_predemo_checks（示範前最小檢核）（✅ 完成，系統已達教授示範就緒狀態）
- **穩定度與速度達標**：查證 Groq `openai/gpt-oss-120b` 原生支援 `reasoning_effort="low"`；`gap_diagnosis_v1_1` 12 次關閉快取實測達成 **12 / 12（100%）首次生成即完整 3 層（`attempts=1`）**、`insufficient_layers` 為 0、熱狀態平均延遲約 **2.0 秒**、平均 **3,545.8 tokens**。
- **示範風險排除**：補齊 `demo_cache` 防護並清除舊有 `coverage="none"` 殘留；透過原 PDF 視覺核對排除 `c06:s043`/`s046` 空白題誤判並重建索引；完成 12 張示範投影片數字抽查對照資料（`data_quality_spotcheck.md`＋裁切圖）；調整 `min_score` 至 `0.49` 以接住教授現場即興短口語提問。

---

## 四、下一個階段待處理項目（依優先順序）

### P0｜指導教授可行性示範與收尾確認
1. **現場示範**：依 [DEMO_SCRIPT.md](./DEMO_SCRIPT.md) 啟動本機服務（預設已切換為 `gap_diagnosis_v1_1`＋`min_score: 0.49`），向指導教授展示教材檢索、作答鎖定、3 層蘇格拉底引導、出處標註與「教師檢視」面板。
2. **人工抽查數字**：對照 [data_quality_spotcheck.md](./data_quality_spotcheck.md) 與 `courses/scm-2026f/index/phase0/spotcheck/` 的 12 張裁切圖確認轉寫數字無誤（特別是 `Ch6 s24` NPV 數字與 `Ch5 s10–11`）。
3. **版本提交與推送**：確認示範無需再微調後，將本次變更 commit 至本機 git，並視需要執行 `git push -u origin main`（已確認教材、`.env`、`logs/`、`製作檔/`、`courses/*/index/` 皆不入版控）。

### P1｜Agentic 教材一鍵入庫（`ingest`）流程設計與實作（下一階段核心目標）
- **目標**：未來只要放入新的課程 PDF，下達一條指令（或由 Agent 自動執行）即可自動增量轉寫、更新對應課程的 FAISS RAG 向量庫並立即供 GCLA 索引與詢答。
- **盤點與實作重點**（底層已完成約 90%）：
  1. 封裝單一入口指令（例如 `python -m gcla_kb.ingest --course <course_id>`）與對應 Agent Skill；
  2. 若為全新課程自動初始化 `courses/{course_id}/course.yaml`；
  3. 串接 `phase0 run --limit 0`（同章自動取最新日期檔＋快取續跑不重轉舊投影片）→ `index build`（重建 FAISS 索引與 `teacher_only` 隔離）→ 觸發索引快取重載（或通知執行中服務重新載入）；
  4. 輸出精簡入庫摘要（新增章節／投影片數與需教師確認之 `blank_fields` 清單）。

### P2｜正式研究實驗前之品質補完（視教授回饋決定是否啟用）
- **原 `SPEC_gap_v1_1` 暫緩項目**（進入正式論文實驗前可評估補齊）：
  1. 案例 5 第 3 層方向詞防護：導入 `direction_presupposed` 洩漏重試檢查（並區分「增加或減少」中性雙向問句與「批次變大／若庫存增加」單向預設）；
  2. `generation_incomplete` 前端友善提示與保留作答狀態；
  3. 新增含數字題幹之案例 6 與 `retrieval.neighbor_scope: top1_chapter` 同章節鄰居檢索回歸比較。
- **教材資料品質**：放入完整 8 週課程 PDF 進行全量入庫，並向授課教師確認 `data_quality_notes.md` 記錄的 3 項教材數值／符號矛盾。

### P3｜正式版與研究對照實驗功能（後續 SPEC）
- 學生登入驗證、資料庫取代 JSONL、教師管理介面與使用狀況統計。
- 使用 `python -m gcla_kb.demo compare --a gap_diagnosis_v1_1 --b topic_generic_v0` 與線上記錄之 `strategy_version`，展開「個人化缺漏診斷引導 vs 主題通用引導」研究對照實驗。

---

## 五、快速啟動與驗證指令

```powershell
# 啟動虛擬環境
C:\venvs\gcla-kb\Scripts\Activate.ps1

# 執行全部自動化測試（目前 37/37 通過）
pytest -v

# 執行 5 案例檢查（預設 gap_diagnosis_v1_1）與策略並列對照
python -m gcla_kb.demo check
python -m gcla_kb.demo compare --a gap_diagnosis_v1_1 --b topic_generic_v0

# 啟動本機示範伺服器（瀏覽器開 http://127.0.0.1:8000/）
uvicorn gcla_kb.api.app:app --host 127.0.0.1 --port 8000
```
