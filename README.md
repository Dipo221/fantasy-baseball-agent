# Fantasy Baseball 軍師

生成式 AI 課程期末專案（淡江大學 電機系碩一 鄭名陽）。用中文問 ESPN Fantasy Baseball（H2H 積分制）的問題，或選一個對戰週，
Agent 依**聯盟自己的計分規則**查真實數據、用 Python 算分，再寫成建議或對戰戰報。

**設計原則：** 數字和規則都由 Python 負責，LLM 只負責理解問題、選工具、寫成人話；能用程式檢查的，就不要只靠 prompt。

## 目錄

| 路徑 | 內容 |
|---|---|
| `fbb/espn.py` | 讀 ESPN Fantasy API（私人聯盟用本機 cookie，不上傳）|
| `fbb/data.py` | 讀資料快照（不連網路，Colab 可直接全部執行）|
| `fbb/scoring.py` | 依聯盟 22 項計分規則算分 |
| `fbb/statcast.py` | Baseball Savant 實際 vs 預期數據 |
| `fbb/recap.py` | ③ 對戰戰報：事實 → 寫手 → Reflection → 修改 |
| `fbb/charts.py` | 每日得分與累計分差圖 |
| `fbb/llm.py` | Groq `openai/gpt-oss-120b`（AISuite）|
| `scripts/build_snapshot.py` | 抓整季資料存成 `data/season2026/` |
| `tests/` | 自動測試：整季每位球員每天的得分、每場對戰總分都要和 ESPN 一致 |

## 本機執行

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q                 # 測試（只讀快照）
GROQ_API_KEY="$(cat .groq_key)" .venv/bin/python scripts/run_recap.py 16   # 產生第 16 週戰報（需要 .groq_key）
.venv/bin/python scripts/build_snapshot.py    # 重抓快照（需要 .espn_cookies）
```
