# 交接說明（給 Claude Code 讀的；每次開這個資料夾都會自動載入）

> 最後更新：2026-11-06（實驗室電腦）。使用者週末改在自己的電腦繼續做，這份檔案是交接紀錄。
> 每次做完一段工作，請更新最下面的「目前進度」與「下一步」。

## 使用者與課程

- 使用者：淡江大學 615470183 電機系碩一 鄭名陽，GitHub 帳號 `Dipo221`。用台灣繁體中文溝通，喜歡白話、一步一步解釋。
- 課程：生成式 AI（炎龍老師），NTU COOL 繳交。老師範例 github.com/yenlung/Generative-AI。
- 這是**期末專案「Fantasy Baseball 軍師」**：使用者玩 ESPN Fantasy Baseball（H2H 積分制，12 隊私人聯盟，我方 teamId = 2，隊名 Merrill Madness），很熱衷研究數據。
- 三個功能：① 球員分析（Statcast 實際 vs 預期＋RAG 名詞解釋）② 交易／撿人評估（Planning）③ 每週對戰戰報（Reflection）。

### 課程固定規則（違反會扣分或被判抄襲）
- Colab notebook 開頭要有四行：`%matplotlib inline`、`import numpy as np`、`import matplotlib.pyplot as plt`、`import pandas as pd`。
- 用生成式 AI 必須揭露：改過的格子上方寫「請 AI 做了什麼、我的理解」，附 Prompt 與生成結果截圖。
- 助教要能「全部執行」：不可手動上傳、不可付費金鑰、不可卡在 `input()`。LLM 用 Colab Secrets 的 `Groq`（`groq:openai/gpt-oss-120b`，AISuite）。
- 標題格式：「淡江大學 615470183 電機系碩一 鄭名陽 主題」。

### 和使用者合作的約定
- **「我的理解」「動機」由使用者本人寫，不要代寫。**以前的做法：把重點縮成幾個問題，一題一題用比喻＋實際輸出講解，使用者用自己的話回答，再照原話放進去（只補標點、挑錯字）。
- **推上 GitHub、建 repo、改公開設定之前，先列出檔案讓使用者確認。**
- 使用者會自己實際試用、找 bug；修好後要記成「改良紀錄」（哪一版、什麼錯、怎麼改成由程式保證）。
- 測試結果要用真的執行結果，不要編造。

### 金鑰與登入資料（絕對不可印出、不可 commit、不可要求使用者貼到對話裡）
- `.groq_key`：Groq API key，放在專案根目錄，已在 .gitignore。執行時用 `GROQ_API_KEY="$(cat .groq_key)"` 傳入。
- `.espn_cookies`：ESPN 私人聯盟的 `espn_s2=`、`SWID=` 兩行，已在 .gitignore。**只有重抓資料才需要**；整季資料已經存成 `data/season2026/` 快照，平常用不到。
- 只能回報長度或格式是否正確，不要顯示內容；也不要在檔案系統裡到處搜尋金鑰。

## 環境設定（新電腦）

```bash
git clone https://github.com/Dipo221/fantasy-baseball-agent.git
cd fantasy-baseball-agent
python -m venv .venv
# Linux / macOS：
.venv/bin/pip install -r requirements.txt
# Windows（PowerShell）：
.venv\Scripts\pip install -r requirements.txt
```
- 自己建立 `.groq_key`（一行，只有金鑰本身）。
- 跑測試：`.venv/bin/python -m pytest -q`（Windows：`.venv\Scripts\python -m pytest -q`）。
- 產生戰報：`GROQ_API_KEY="$(cat .groq_key)" .venv/bin/python scripts/run_recap.py 16`
  （Windows PowerShell：`$env:GROQ_API_KEY = Get-Content .groq_key; .venv\Scripts\python scripts\run_recap.py 16`）
- 實驗室電腦特有：系統有 ROS，要加 `env -u PYTHONPATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` 才能跑 pytest。其他電腦不用。
- 圖表中文字型：`fbb/charts.py` 會依序找 Noto Sans CJK TC、Microsoft JhengHei、PingFang TC。Colab 要另外裝字型（之後做 notebook 時處理）。

## 設計原則

**數字和規則都由 Python 負責，LLM 只負責理解問題、選工具、寫成人話；能用程式保證的，就不要只靠 prompt。**
（延續第八週作業「電路計算小幫手」的教訓：LLM 會心算錯、會改錯。）

## 程式架構

| 檔案 | 內容 |
|---|---|
| `fbb/constants.py` | 聯盟 id、ESPN 代碼對照（欄位、守位、statId）。`GAMES = 999` 是自訂代碼：雙重賽當天打了幾場 |
| `fbb/espn.py` | 讀 ESPN Fantasy API（非官方），原始回應快取到 `cache_raw/`（不上傳，約 140 MB）|
| `fbb/data.py` | `load_season()` 讀快照，**不連網路** |
| `fbb/scoring.py` | 依聯盟 22 項計分規則算分 |
| `fbb/statcast.py` | Baseball Savant 實際 vs 預期數據，CSV 存在 `data/` |
| `fbb/names.py` | 球員名字正規化（ESPN／MLB／Statcast 寫法不同）|
| `fbb/recap.py` | ③ 戰報：`build_facts` → 寫手 → Reflection（`program_checks` 程式核對＋LLM 查核＋`verify_checker` 驗證查核意見）→ 修改 → 簡轉繁、清特殊空白 |
| `fbb/charts.py` | 每日得分與累計分差圖 |
| `fbb/llm.py` | Groq 呼叫（429 等待重試、遮蔽金鑰、`USAGE` 記用量）|
| `scripts/build_snapshot.py` | 重抓整季快照（需要 `.espn_cookies`）|
| `scripts/run_recap.py` | 產生一篇戰報到 `outputs/` |
| `tests/` | `test_scoring.py`（整季算分和 ESPN 一致）、`test_recap_checks.py`（用真的出過的錯當測試）|
| `demo/` | 發想階段的可行性 demo（路徑寫死在實驗室電腦，只當紀錄）|
| `期末專案發想.md`、`圖/` | 發想作業（已完成，使用者要貼到 NTU COOL）|

## 已驗證的資料事實（別再踩一次）

- ESPN API base：`https://lm-api-reads.fantasy.espn.com/apis/v3/games/flb/seasons/2026/segments/0/leagues/1063027670`，私人聯盟要 cookie。
- 欄位 slot 16 = 板凳、17 = 傷兵名單，這兩個**不計入比分**。scoringPeriod 1 = 2026-03-25，一天一期，共 187 天、25 週（例行賽 22 週，23～25 週季後賽）。
- **雙重賽**：同一天 ESPN 會給兩筆成績（每場一筆），要加總。漏掉的話會有 249 筆分數對不上。
- **ESPN 自己不一致**：第 22、24 週有 7 個「隊伍日」，記分板和球員成績差 1～2 分（推測 MLB 賽後更正成績）。勝負都沒變。測試容許每隊每週差 ≤ 2 分；戰報事實的 `official_scoreboard` 會註明。
- Statcast 排行榜的 `est_woba_minus_woba_diff` 數值其實是「實際 − 預期」，跟名稱相反，所以一律自己用 `woba − est_woba` 算。投手的 luck 正負意義和打者相反（投手實際被打得比預期好 = 運氣好）。
- Groq 免費額度：每分鐘 8,000 tokens（很容易撞到，程式會自動等）、每天約 20 萬 tokens（滾動回補）。一篇戰報目前約 2～2.4 萬 tokens（兩輪 Reflection）。

## 戰報改良紀錄（用第 16 週 303.5 : 303.5 平手測試，檔案在 `outputs/recap_w16_t2_v*.json`）

| 版本 | LLM 犯的錯 | 改成由程式保證 |
|---|---|---|
| demo | 自己加總算錯（62 vs 61）；查核 LLM 把對的改錯；板凳分數寫成有計入；日期寫錯 | 合計由 Python 算；查核意見的數字也要在事實裡；規則寫進事實；日期用固定標籤 |
| v1 | 還落後 83.5 分卻寫「翻盤」；寫出程式欄位名稱 lead_changes | 每天局勢 `situation` 由 Python 判斷；`lead_claim_errors`、`field_names_in` |
| v2 | 「全場最高」選錯人；四人合計只寫三人 | `best_player_both_teams`；`best_player_errors`；合計附球員名單 `coverage_errors` |
| v3 | 沒寫最終比分；名字裡有零寬字元 | 檢查必須有最終比分；定稿清掉零寬字元 |
| v4 | 「最大、首次、本週最佳」是自己推論的，而且錯 | `highlights` 由 Python 算好；`superlative_errors` 要求比較性說法要有依據 |
| v5 | （新增「扯後腿」段落，使用者提議）漏寫吞 K 王；名字中間是 U+202F 窄空白，字串比對失敗；沒有板凳分數還寫板凳段落 | `drag`（負分、吞三振、投手大爆炸）＋必寫檢查；`clean()` 統一特殊空白；沒有板凳分數時程式刪掉該段 |

## 目前進度（2026-11-06）

- ✅ 發想作業 `期末專案發想.md` 完成（動機是使用者自己寫的）。**使用者還要：貼到 NTU COOL（11/09 23:59 截止）、附 AI 討論截圖。**
- ✅ 資料層：整季快照、算分、Statcast CSV；14 項測試全過。
- ✅ 戰報 v5 程式完成，但 **v5 的程式改完後還沒用 LLM 重新產生**（`outputs/recap_w16_t2.md` 是改之前產生的）。
- 另外：第八週作業（電路計算小幫手，repo `Dipo221/circuit-tool-agent`）也是 11/09 截止，使用者還要重跑 Colab 並補截圖。它的 `繳交說明.md` 和 `截圖/` 只在實驗室電腦上。

## 下一步

1. 重跑第 16 週戰報，確認 v5 的檢查有效；再挑幾週（例如第 23 週逆轉、第 1 週大敗）測試。
2. 降低 token：事實 JSON 精簡（例如 daily 裡不需要的欄位）、第二輪 Reflection 只在程式核對有問題時才跑。
3. 全季每週都能產生戰報（注意 Groq 每日額度，產生的結果要存起來重複使用）。
4. 依時程：12/08 起做 ① 球員分析（Tool Use＋RAG）、② 交易／撿人評估（Planning）；12/22 起回測與 Gradio；最後做 Colab notebook（讀快照、全部執行）、測試集、簡報。
5. 使用者想到的戰報點子要加進 `drag` 或 `highlights`（例如 0 安天數、救援失敗）。
