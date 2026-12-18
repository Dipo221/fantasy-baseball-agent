# Fantasy Baseball 軍師 ⚾

生成式 AI 課程期末專案（淡江大學 電機系碩一 鄭名陽）。

<a href="https://colab.research.google.com/github/Dipo221/fantasy-baseball-agent/blob/main/FantasyBaseball_Final.ipynb"><img src="https://colab.research.google.com/assets/colab-badge.svg" alt="Open In Colab"/></a>

▶ **Demo 影片（2 分 43 秒）**：https://youtu.be/1ci1KZ9vBNo

用中文問 ESPN Fantasy Baseball（H2H 積分制、12 隊私人聯盟）的問題，或選一個對戰週，
Agent 依**我們聯盟自己的計分規則**查真實數據、用 Python 算分，再寫成回答或對戰戰報。

**設計原則：** 數字和規則都由 Python 負責，LLM 只負責理解問題、選工具、寫成人話；能用程式檢查的，就不要只靠 prompt。

## 兩個版本，共用同一份核心程式 `fbb/`

| | 課程版 | 聯盟版 |
|---|---|---|
| 入口 | `FantasyBaseball_Final.ipynb`（Colab 全部執行）、`app.py`（Gradio） | `app_league.py` → [Hugging Face Spaces 網站](https://dipo221-fantasy-baseball-league.hf.space)（聯盟共用密碼） |
| 模型 | Groq `openai/gpt-oss-120b`（Colab Secrets 的 `Groq`） | 公用額度（Gemini → Groq → Gemini Flash-Lite 備援），也可以貼自己的 key |
| 視角 | 固定 Merrill Madness | 選「我是哪一隊」，範例問題跟著隊伍換 |

## 功能

| 功能 | 技術 | 主要程式 |
|---|---|---|
| ① 球員分析＋整季回顧（21 個工具） | Tool Use、RAG、Router | `fbb/agent.py`、`players.py`、`rag.py`、`team_season.py`、`stat_leaders.py`、`bench.py` |
| ② 交易／撿人評估（回測、回顧） | Planning、Tool Use | `fbb/moves.py`、`pickups.py` |
| ③ 每週對戰戰報 | Reflection（程式核對＋LLM 查核＋修改） | `fbb/recap.py` |
| 排名走勢、運氣、競標選秀 | Python 分析＋圖表 | `fbb/standings.py`、`luck.py`、`draft.py`、`charts.py` |

- 2026 球季資料快照在 `data/season2026/`（只讀檔，不需要登入 ESPN）；依聯盟規則重算的分數和 ESPN 逐筆一致。
- 全季 25 週戰報：`outputs/season2026/`。
- 改良紀錄（每一輪實際抓到的錯、怎麼改成由程式保證）：`docs/改良紀錄.md`。

## 本機執行

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q                                  # 自動測試（只讀快照）
GROQ_API_KEY="$(cat .groq_key)" .venv/bin/python app.py         # 課程版 Gradio
GROQ_API_KEY="$(cat .groq_key)" .venv/bin/python scripts/run_recap.py 16   # 產生第 16 週戰報
```
