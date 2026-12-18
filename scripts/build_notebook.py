"""產生期末繳交用的 Colab notebook（FantasyBaseball_Final.ipynb）。
改這支腳本再重新產生，不要手動改 .ipynb。（12-18 依老師公布的期末規定更新：繳交簡報 PDF，裡面附這本 notebook 的 Colab 連結）
用法：python scripts/build_notebook.py
"""
from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parent.parent
REPO = "Dipo221/fantasy-baseball-agent"
NB_NAME = "FantasyBaseball_Final.ipynb"

cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip("\n")))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip("\n")))

md(f"""
<a href="https://colab.research.google.com/github/{REPO}/blob/main/{NB_NAME}" target="_parent"><img src="https://colab.research.google.com/assets/colab-badge.svg" alt="Open In Colab"/></a>
""")
md("""
# 淡江大學 615470183 電機系碩一 鄭名陽 Fantasy Baseball 軍師 ⚾

## 會查數據、會寫戰報的 AI 助理（ESPN Fantasy Baseball，H2H 積分制）

用中文問 Fantasy Baseball 的問題（「這個球員是不是運氣不好？」「這筆交易划不划算？」），
或選一個對戰週，Agent 會依**我們聯盟自己的計分規則**查真實數據、用 Python 算分，再寫成建議或對戰戰報。

| 功能 | 使用的技術（對應課程） | 這本 notebook 的段落 |
|---|---|---|
| ① 球員分析＋整季回顧（21 個工具） | Tool Use、RAG（MLB 官方名詞表＋聯盟規則）、Router | 第 5 節 |
| ② 交易／撿人評估（含回測、回顧） | Planning、Tool Use | 第 6 節 |
| ③ 每週對戰戰報 | Reflection（程式核對＋LLM 查核＋修改） | 第 4 節 |
| 加分：排名走勢、運氣分析、競標選秀 | Python 分析＋圖表 | 第 7 節 |
| 聯盟版網站（給聯盟 12 隊成員用） | Hugging Face Spaces、多模型備援 | 第 8 節 |

**設計原則：數字和規則都由 Python 負責，LLM 只負責理解問題、選工具、寫成人話；能用程式保證的，就不要只靠 prompt。**

> 執行方式：Colab「執行階段 → 全部執行」。需要在 Colab Secrets 新增名為 `Groq` 的金鑰（免費）。
> 資料來自 2026 球季的快照（已存在專案裡），**不需要登入 ESPN**。
""")
md("## 0. 老師的固定套件")
code("""
%matplotlib inline
import numpy as np
import matplotlib.pyplot as plt
import pandas as pd
""")
md("""
## 1. 安裝套件、下載專案、中文字型

- 專案程式（`fbb/`）、2026 球季資料快照（`data/`）都在 GitHub repo，這格會下載下來。
- Colab 沒有中文字型，圖上的中文會變成方框，所以先安裝 Noto Sans CJK。
""")
code(f"""
import os, sys, subprocess
from pathlib import Path

IN_COLAB = "google.colab" in sys.modules
if IN_COLAB:
    %pip install -q "aisuite==0.2.0" "groq==1.7.0" "gradio==6.31.0" "opencc-python-reimplemented==0.1.7" \\
        "sentence-transformers==6.1.0" "transformers==5.20.1" "faiss-cpu==1.15.1" plotly
    if not Path("fantasy-baseball-agent").exists():
        subprocess.run(["git", "clone", "-q", "https://github.com/{REPO}.git"], check=True)
    os.chdir("fantasy-baseball-agent")
    subprocess.run("apt-get -qq -y install fonts-noto-cjk > /dev/null", shell=True)
sys.path.insert(0, os.getcwd())

from matplotlib import font_manager
for f in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"):
    if Path(f).exists():
        font_manager.fontManager.addfont(f)
print("工作目錄：", os.getcwd())
""")
md("""
## 2. 資料：2026 球季快照，以及「依聯盟規則算分」的驗證

- ESPN 私人聯盟的資料（12 隊、187 天、5 萬多筆球員日）已經抓下來存成快照，這裡只讀檔，不連 ESPN。
- 聯盟有 22 項計分規則（例如打者被三振 −1.5、全壘打實際 +6）。Python 依規則重算每位球員每天的分數，
  **和 ESPN 給的分數逐筆比對**；也檢查每週排名和 ESPN 公布的季後賽種子一致。
""")
code("""
from fbb.data import load_season
from fbb.scoring import player_points
from fbb.standings import standings_after

season = load_season()
rows = [(pts, player_points(st, season.scoring)) for d in season.days.values() for r in d["teams"].values() for _, _, pts, st in r]
bad = sum(abs(a - b) > 0.01 for a, b in rows)
print(f"聯盟：{season.league['name']}｜{len(season.teams)} 隊｜{len(season.days)} 天｜球員日 {len(rows):,} 筆")
print(f"依聯盟規則重算 vs ESPN：不一致 {bad} 筆")

final = standings_after(season.league["regular_season_weeks"])
ok = [r["team_id"] for r in final] == sorted(season.teams, key=lambda t: season.teams[t]["playoff_seed"])
print("例行賽最終排名和 ESPN 季後賽種子一致：", ok)
pd.DataFrame([{"排名": r["rank"], "隊伍": r["team"], "戰績": f"{r['wins']}-{r['losses']}-{r['ties']}", "總得分": r["points_for"]} for r in final])
""")
md("""
## 3. Groq 金鑰（Colab Secrets）

LLM 用 Groq 免費的 `openai/gpt-oss-120b`（AISuite）。金鑰從 Colab Secrets 的 `Groq` 讀取，不會印出來。
""")
code("""
from fbb import llm
try:
    llm._get_client()
    print("Groq 金鑰：已讀取 ✅（模型", llm.MODEL, "）")
except RuntimeError as e:
    print("⚠️", e)
""")
md("""
## 4. ③ 每週對戰戰報（Reflection）

流程：**Python 整理事實 → LLM 寫手 → 程式核對＋LLM 查核 → 修改 → 程式最後防線（刪掉有編造數字的句子）→ 簡轉繁**。

全季 25 週的戰報已經產生好（存在 `outputs/season2026/`，程式核對全部通過），這裡先看一篇，再現場產生一篇看 Reflection 的過程。
""")
code("""
import json
from IPython.display import Markdown, display
from fbb.charts import matchup_chart

saved = json.loads(Path("outputs/season2026/w23_t2.json").read_text(encoding="utf-8"))
display(Markdown(saved["final"]))
matchup_chart(saved["facts"]);
""")
md("""
### 現場產生一篇（第 16 週：303.5 比 303.5 平手）

會印出每一輪 Reflection 的程式核對與 LLM 查核結果。約用 1.5～2.5 萬 tokens。
""")
code("""
from fbb.recap import write_recap
try:
    result = write_recap(season, 16, 2)
    print("定稿程式核對：", result["final_program_notes"] or "全部通過", "｜LLM 呼叫", result["calls"], "次、", result["tokens"], "tokens")
    display(Markdown(result["final"]))
except Exception as e:                       # 額度用完時印出原因，不要讓「全部執行」停在這裡
    print("⚠️ 這次沒有產生戰報：", llm.friendly_error(e) if hasattr(llm, "friendly_error") else e)
""")
md("""
## 5. ① 球員分析 Agent（Tool Use＋RAG）

調度員（LLM）每一步只輸出一個 JSON 選工具 → Python 執行 → 資料夠了交給回答者寫成人話，最後程式核對回答裡的數字。
工具（21 個）：找球員、依聯盟規則算分、Statcast 實際 vs 預期（運氣）、比較球員、畫趨勢圖、名詞解釋（RAG）、計分值幾分、
整季戰績與季後賽、隊上貢獻排行、競標選秀回顧、MLB 真實數據排行（OPS、ERA、xwOBA 進步…）、板凳與陣容管理……
""")
code("""
from fbb.agent import run_agent

def show(question):
    t = run_agent(question)
    print("問題：", question)
    for s in t["steps"]:
        req = s["request"]
        print(f"  第 {s['step']} 步｜{req['tool'] if req else '格式錯誤'} {json.dumps(req['arguments'], ensure_ascii=False) if req else ''}")
    if not t["answer"]:                       # 額度用完等錯誤：印出原因（12-18 全部執行時 Groq 每日額度用完，只看到空白）
        print("⚠️", t.get("status", "沒有產生回答"))
        return t
    display(Markdown(t["answer"]))
    print("數字核對：", t["unchecked_numbers"] or "全部查得到來源", "｜", t.get("tokens", 0), "tokens")
    for fig in t.get("charts", []):
        display(fig)
    return t

_ = show("Bobby Witt Jr. 今年是不是運氣不好？")
""")
code("""
_ = show("我們聯盟一支全壘打值幾分？")
""")
md("""
### 整季回顧的問題（後來依「聯盟成員會問什麼」新增的工具）

請其他模型扮演第一次用的聯盟成員想問題、實際測試後，補上答不出來的類型：整季戰績與季後賽、選秀、MLB 真實數據排行、板凳管理。
""")
code("""
_ = show("我最終排第幾？季後賽輸在哪？")
""")
code("""
_ = show("這季誰的 OPS 最高？")
""")
code("""
_ = show("我是不是常常忘記調陣容？卡了多少分數在板凳？")
""")
md("""
## 6. ② 交易／撿人評估（Planning＋回測）

現在是休賽季，所以用**回測**驗證建議品質：選一個球季中的日期，只用那天以前的資料預估，再拿之後的實際分數比對。

先看預估方法是怎麼選的（全部由 Python 計算，不用 LLM）：
""")
code("""
import datetime as dt, statistics as st
from fbb.moves import free_agents
dates = [str(dt.date(2026, 5, 4) + dt.timedelta(days=14 * i)) for i in range(9)]
res = {"我們的預估（前 5 名）": [], "近 14 天手感最熱（前 5 名）": [], "全部候選平均": []}
for d in dates:
    c = free_agents(d, top=999)["candidates"]
    hot = sorted([x for x in c if x["last14_per_game"] is not None], key=lambda x: -(x["last14_per_game"] * x["games_per_week"]))[:5]
    res["我們的預估（前 5 名）"].append(st.mean(x["actual_next_4_weeks"]["per_week"] for x in c[:5]))
    res["近 14 天手感最熱（前 5 名）"].append(st.mean(x["actual_next_4_weeks"]["per_week"] for x in hot))
    res["全部候選平均"].append(st.mean(x["actual_next_4_weeks"]["per_week"] for x in c))
pd.DataFrame({k: [round(st.mean(v), 1)] for k, v in res.items()}, index=["撿來之後 4 週，實際每週平均分數"])
""")
code("""
_ = show("回到第 18 週，我該撿哪個投手？")
""")
code("""
_ = show("回顧Zack Wheeler交易案")
""")
code("""
_ = show("我這季撿人撿得好不好？")
""")
md("""
## 7. 加分分析：排名走勢、運氣、競標選秀（Python 計算，不用 LLM）
""")
code("""
from fbb.charts import standings_bump_chart, luck_scatter
from fbb.standings import team_story
display(Markdown(team_story(2)))
standings_bump_chart(2);
""")
code("""
from fbb.luck import luck_story
display(Markdown(luck_story(2)))
luck_scatter(2);
""")
code("""
from fbb.draft import comeback_summary, tier_takeaways
from fbb.draft_charts import draft_vs_final_slope, price_tier_strip
display(Markdown(comeback_summary(2)))
draft_vs_final_slope(2).show()
display(Markdown("**錢該花在哪裡？**\\n" + tier_takeaways()))
price_tier_strip(2).show()
""")
md("""
## 8. Gradio 介面

所有功能的互動介面（球員分析／交易撿人、對戰戰報、排名走勢與動畫、運氣分析、競標選秀）。

> 另外有給聯盟 12 隊成員用的**聯盟版網站**（Hugging Face Spaces，聯盟共用密碼）：https://dipo221-fantasy-baseball-league.hf.space
> 可以選「我是哪一隊」、範例問題跟著隊伍換、手機可用；和這本 notebook 共用同一份核心程式 `fbb/`。
""")
code("""
import app
app.demo.launch(share=IN_COLAB, quiet=True)
""")
md("""
## 9. 測試與改良紀錄

- 自動測試：`python -m pytest -q`（算分、排名、戰報檢查、agent 流程等）。
- 改良紀錄（每一輪實際抓到的錯、怎麼改成由程式保證）：見 repo 的 `docs/改良紀錄.md`。
""")
code("""
r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_scoring.py",
                    "tests/test_standings.py", "tests/test_recap_checks.py", "tests/test_agent.py"], capture_output=True, text=True)
print(r.stdout.strip().splitlines()[-1])
""")
md("""
## 10. 生成式 AI 使用說明

（待補：請 AI 做了什麼、我的理解、Prompt 與生成結果截圖）
""")

nb = nbf.v4.new_notebook()
nb["cells"] = cells
nb["metadata"] = {"kernelspec": {"name": "python3", "display_name": "Python 3"}, "language_info": {"name": "python"},
                  "colab": {"provenance": []}}
(ROOT / NB_NAME).write_text(nbf.writes(nb), encoding="utf-8")
print("已產生", NB_NAME, "（", len(cells), "格 ）")
