# 交接說明（給 Claude Code 讀的；每次開這個資料夾都會自動載入）

> 最後更新：2026-11-13（實驗室電腦）。使用者週末改在自己的電腦繼續做，這份檔案是交接紀錄。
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
- 不要重複提醒繳交期限或「還要做的事」；使用者說做完了就是做完了。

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
| `fbb/mlb.py` | MLB Stats API 逐場紀錄 → ESPN statId → 可用聯盟規則算任何球員（含自由球員）的分數；和 ESPN 快照比對一致率 99.9% |
| `scripts/run_season.py` | 批次產生全季戰報到 `outputs/season2026/`（跳過同版本已產生的週、每日額度用完自動停、產生 README 總覽表）|
| `fbb/players.py` | ① 球員分析工具：`lookup`（容許只打姓、拼錯）、`fantasy_summary`（聯盟分數、每月、分數來源拆解）、`luck_check`（Statcast 實際 vs 預期，結論由 Python 依 ±0.020 門檻判定）、`weekly_points` |
| `fbb/agent.py` | ① 球員分析 Agent（沿用 HW08）：調度員 JSON 選工具 → Python 執行 → 回答者；期間代碼由 Python 換算（`resolve_period`）、沒用工具由程式回覆、數字核對、RAG 出處由程式附上 |
| `app.py` | Gradio 介面：①② 球員分析／交易撿人、③ 對戰戰報、④ 聯盟排名走勢（下拉選隊伍＋動畫 GIF，存 `outputs/animations/` 不上傳）、⑤ 運氣分析、⑥ 競標選秀（Plotly 互動圖）。`python app.py` |
| `fbb/moves.py` | ② 交易／撿人（回測）：`review_trade`（回顧已完成的交易，只看交易後）、`project`（只用 as_of 以前的比賽）、`free_agents`、`my_roster`、`player_outlook`、`evaluate_trade`（人數不同自動補自由球員或釋出）、`actual_after`（事後 4 週實際） |
| `fbb/standings.py` | 每週排名（勝率 → 彼此對戰 → 總得分，照 ESPN `playoffSeedingRule=H2H_RECORD`；最終排名＝ESPN 種子）、`team_story` 摘要 |
| `fbb/luck.py` | 運氣分析：期望勝場（all-play）、換賽程矩陣、逐週累計運氣、惜敗／險勝；和局算半勝 |
| `fbb/draft.py`、`fbb/draft_charts.py` | 競標選秀回顧：預期分數（a+b√價格）、超值分數、替原隊拿的分數、選秀板；Plotly 互動圖（全聯盟小點／單隊圓形頭像） |
| `fbb/rag.py` | 名詞解釋＋聯盟規則 RAG：EmbeddingGemma-2 向量＋名稱／標籤關鍵字，RRF 合併（沿用 HW07）。資料在 `data/glossary/` |
| `fbb/rules_doc.py` | 由聯盟設定產生中文規則文件 `data/glossary/league_rules.md`（全壘打實際值 6 分等由 Python 算）|
| `scripts/fetch_transactions.py` | ESPN 正式異動紀錄（交易、撿人、釋出）快照，需要 `.espn_cookies` |
| `scripts/build_mlb_snapshot.py` | 主要球員的 MLB 逐場紀錄快照 `data/season2026/mlb_logs.json.gz`；ESPN 球員用「同名候選人逐一算分比對 ESPN」選對人 |
| `fbb/names.py` | 球員名字正規化（ESPN／MLB／Statcast 寫法不同）|
| `fbb/recap.py` | ③ 戰報：`build_facts` → 寫手 → Reflection（`program_checks` 程式核對＋LLM 查核＋`verify_checker` 驗證查核意見）→ 修改 → 簡轉繁、清特殊空白 |
| `fbb/charts.py` | 每日得分與累計分差圖 |
| `fbb/llm.py` | Groq 呼叫（429 等待重試、遮蔽金鑰、`USAGE` 記用量）|
| `scripts/build_snapshot.py` | 重抓整季快照（需要 `.espn_cookies`）|
| `scripts/run_recap.py` | 產生一篇戰報到 `outputs/` |
| `tests/` | `test_scoring.py`（整季算分和 ESPN 一致）、`test_recap_checks.py`（用真的出過的錯當測試）|
| `demo/` | 發想階段的可行性 demo（路徑寫死在實驗室電腦，只當紀錄）|
| `期末專案發想.md`、`圖/` | 發想作業（已繳交）|

## 已驗證的資料事實（別再踩一次）

- ESPN API base：`https://lm-api-reads.fantasy.espn.com/apis/v3/games/flb/seasons/2026/segments/0/leagues/1063027670`，私人聯盟要 cookie。
- 欄位 slot 16 = 板凳、17 = 傷兵名單，這兩個**不計入比分**。scoringPeriod 1 = 2026-03-25，一天一期，共 187 天、25 週（例行賽 22 週，23～25 週季後賽）。
- **雙重賽**：同一天 ESPN 會給兩筆成績（每場一筆），要加總。漏掉的話會有 249 筆分數對不上。
- **ESPN 自己不一致**：第 22、24 週有 7 個「隊伍日」，記分板和球員成績差 1～2 分（推測 MLB 賽後更正成績）。勝負都沒變。測試容許每隊每週差 ≤ 2 分；戰報事實的 `official_scoreboard` 會註明。
- **聯盟計分 22 項的意義**（2026-11-09 用 MLB 官方紀錄驗證）：6 = 長打數、30 = 完全打擊、62 = 完投、**72 = 打者守備失誤**（-1；投手的失誤 ESPN 不扣）、24 = 盜壘失敗。之前在 constants.py 誤標 72 為投手觸身球，已更正。
- MLB 逐場紀錄沒有「優質先發」欄位：用「先發、出局數 ≥ 18、自責分 ≤ 3」自己算，和 ESPN 一致。
- Statcast 排行榜的 `est_woba_minus_woba_diff` 數值其實是「實際 − 預期」，跟名稱相反，所以一律自己用 `woba − est_woba` 算。投手的 luck 正負意義和打者相反（投手實際被打得比預期好 = 運氣好）。
- **RAG 資料**：`data/glossary/mlb_glossary.json` 是 MLB.com 官方 Glossary 68 個名詞的定義原文＋網址（2026-11-10 抓），
  `zh_names`、`zh_tags` 是 AI 協助整理的中文名稱與概念標籤（要在 AI 使用說明揭露）。
- EmbeddingGemma-2 在 CPU 上**一定要用 float32**（bfloat16 在 CPU 慢 30 倍）；需要 torchvision。英文縮寫比對要整個單字相符（不然 ERA 會命中 E、ER）。
- Groq 免費額度：每分鐘 8,000 tokens（很容易撞到，程式會自動等）、每天約 20 萬 tokens（滾動回補）。一篇戰報約 1.6～2.5 萬 tokens（3～4 次呼叫）。

## 戰報改良紀錄（用第 16 週 303.5 : 303.5 平手測試，檔案在 `outputs/recap_w16_t2_v*.json`）

| 版本 | LLM 犯的錯 | 改成由程式保證 |
|---|---|---|
| demo | 自己加總算錯（62 vs 61）；查核 LLM 把對的改錯；板凳分數寫成有計入；日期寫錯 | 合計由 Python 算；查核意見的數字也要在事實裡；規則寫進事實；日期用固定標籤 |
| v1 | 還落後 83.5 分卻寫「翻盤」；寫出程式欄位名稱 lead_changes | 每天局勢 `situation` 由 Python 判斷；`lead_claim_errors`、`field_names_in` |
| v2 | 「全場最高」選錯人；四人合計只寫三人 | `best_player_both_teams`；`best_player_errors`；合計附球員名單 `coverage_errors` |
| v3 | 沒寫最終比分；名字裡有零寬字元 | 檢查必須有最終比分；定稿清掉零寬字元 |
| v4 | 「最大、首次、本週最佳」是自己推論的，而且錯 | `highlights` 由 Python 算好；`superlative_errors` 要求比較性說法要有依據 |
| v5 | （新增「扯後腿」段落，使用者提議）漏寫吞 K 王；名字中間是 U+202F 窄空白，字串比對失敗；沒有板凳分數還寫板凳段落 | `drag`（負分、吞三振、投手大爆炸）＋必寫檢查；`clean()` 統一特殊空白；沒有板凳分數時程式刪掉該段 |
| v6 | 寫手把 Aranda、Harper 的三振扣分自己加總成「-33.0」（配錯人，正確是 Aranda、Okamoto 各 -16.5）；程式抓到但改兩次都沒改掉。MVP「出賽 6 天」被寫成「出現在第 6 天」 | 數字錯誤的意見引用原句；`drag` 每項附 Python 寫好的 `summary` 句；欄位改名 `games_played`；**最後防線 `drop_unsupported_sentences`：還有事實外數字的句子由程式刪掉** |
| v7 | 「本週單日最高」說成 Jared Jones 20 分（其實 Wheeler 24 分）；「共同貢獻 44.5 分」只寫三人；提到 Aranda 卻沒寫 11 次三振；「23 天負面表現」（其實是 23 次負分出賽） | `highlights` 加雙方單日最高＋`week_high_errors`；合計檢查涵蓋「共同、共、聯手」；吞 K 王名字＋次數要同一句；`negative_games` 附說明 |
| v8 | 「根據 highlights」；第 7 天只是追平卻寫「逆轉」（句子沒寫第幾天）；只寫姓的 MVP 被誤報；局勢標籤加引號照抄 | 欄位名清單 `FIELD_WORDS`；逆轉檢查沿用前句的日期；只寫姓也算依據；程式拿掉局勢標籤的引號 |
| v9 | 換週測試（第 23 週、第 1 週）：把 Kyle Stowers 拼成 Stovers；換了說法的板凳段落沒被刪 | `fix_names`：和本週名單比對（difflib ≥ 0.85）自動改正、`unknown_name_errors` 抓不在名單的人；沒有板凳分數時提到板凳的段落整段刪 |

| v10 | 第 25 週（季軍戰，第 2 天起一路領先）：標題寫「逆襲」；第 2 天其實是「取得領先」卻寫「領先擴大」；雙方 0 分的日子也列了「最佳球員」 | 「逆襲、反攻」納入檢查；**整週沒換人領先就全文不准出現逆轉類詞（含標題）**；「領先擴大／落後縮小」要和當天 situation 一致；0 分不算最佳 |
| v11 | 「從 58.5 分縮至 36 分」（其實從 45 分）；「兩人合計 13.5 分」「累計扣除 13 分」自己加總——這些數字剛好在事實別處出現，數字檢查攔不到；沿用日期跨段落造成誤報 | `from_to_errors` 檢查前後分差；`total_errors`：「合計、兩人、共同」只能用團隊層級總和，「累計、一共」可用個人累計；沿用日期只在同一段 |
| v12 | 一次請求超過 8,000 tokens（Groq 413）；前句提到兩天時誤報 | 送給 LLM 的事實再精簡（drag 只留 summary）；413 時自動調低回覆上限重試；符合其中一天就算對。**已知未解：「單日貢獻 48 分」把淨勝分寫成得分** |

| v13 | 「單日貢獻 48 分」把淨勝分寫成得分；換週測試（第 19 週大勝 156 分、第 15 週整週落後 220 分）內容全對，但程式自己出錯：OpenCC 整段轉換把「投手表現」改成「投手錶現」，隊名表情符號讓圖表缺字 | daily 加 Python 寫好的 `day_summary`（得分 vs 淨勝）＋`margin_as_score_errors`（「30.5 分的領先」這種寫法不算錯）；`to_traditional` 逐字轉換；圖表隊名去掉表情符號 |

| v15 | 全季批次第 9～17 週：3 週被標記，其中 2 週是誤報（「第 5、6 天」看不懂、「第 4 天被反超……第 6 天」只看最後一天、「雖未翻盤」否定句）；第 15 週「各 22.5 分，合計扣除 45 分」是真錯 | `days_in` 讀列舉與範圍；提到多天時符合任一天即可；`lead_words_in` 排除否定說法 |
| v14 | 全季批次（第 1～8 週）抽查：第 7 週「Zack Wheeler 爆發，單日斬獲 101.0 分」（101 是全隊得分）；第 5 週對手隊名被拆開改寫 | `player_team_total_errors`（球員後面接的數字超過本週球員單日最高、又不是他的整週總分 → 錯；中間已有別的數字或「淨勝、領先」就不查）；`team_name_errors`（完整隊名至少一次）。初版誤報很多（MVP 整週總分、「Soroka 的 22 分帶領，單日拿下 53 分」），調整後 14 篇只抓到這 2 個真錯 |

流程（v6 起）：寫手 → 程式核對＋LLM 查核（**LLM 查核只做一次**）→ 修改 → 之後只用程式核對（不花 token），還有問題最多再改 2 次 → 最後防線刪句 → 簡轉繁。一篇約 3～4 次 LLM 呼叫、1.6～2.5 萬 tokens。

## ① 球員分析 Agent 改良紀錄（測試題 10 題：一般 5、邊界 3、刁難 2；結果在 `outputs/agent_tests/round*.json`）

| 輪次 | 抓到的錯 | 改成由程式保證 |
|---|---|---|
| 第 1 輪 | 建議「把 Witt 加入你的隊伍」（他在別隊）、「撿起 Wheeler」（已在你隊上）；「全壘打實際 +5 分」（應為 6，小整數不查所以沒抓到）；把第二高的 18 分說成單日最高；運氣「第 10 位（越差越好）」語意錯亂；寫出 verdict 等欄位名；問打擊率卻反問使用者 | `availability`（你的隊／別隊要交易／自由球員可撿）；接「分」的小數字也查、問題裡的 .350 認得；`season_best_game` 與 `extreme_errors`；運氣排名改「第 3 差」；`field_name_errors`；回答 Reflection（程式核對→修改一次→還有就刪句）；調度員規則（表現一定查分數、打擊率用 luck_check） |
| 第 2 輪 | 調度員把 name 填成陣列，程式當掉；「第 246 位」「差 .033 低於 .020 門檻」；全壘打拆解錯（3＋得分＋打點＋長打 1）；SF 翻成「犧牲觸擊」、出現 LaTeX；沒有 8 月數據卻建議撿 Judge | 參數型別檢查（`ARG_TYPES`）；`luck_summary` 由 Python 寫好整句；**新工具 `point_value`**：事件值幾分由 Python 依聯盟設定拆解；縮寫保留英文、LaTeX 由程式擋；沒數據不建議撿 |
| 第 4 輪（②） | 第 1 步格式錯→第 2 步 plan 被「只能第一步」擋→重複 plan 到用完 7 步（浪費 3 萬 tokens）；沒給日期卻自己假設第 18 週（照抄 prompt 範例）；交易算式寫反、2 打者換 1 打者卻補投手 | plan 在呼叫工具前都可用；**同樣的錯誤連續兩次就提前停**；prompt 範例改「第 N 週」；`calculation` 由 Python 寫；補人補同類型 |
| 第 5 輪（②） | 矯枉過正：問題寫「第 18 週」還反問日期 | `detect_dates`：Python 先從問題找出時間點交給調度員。之後第 18 週撿投手題完整走 Planning：計畫→陣容→自由投手→試算「放掉 IL 的 Pivetta 撿 Blackburn」（預估 +11.8、回測 +13.2） |
| 使用者試用（截圖） | 「我在 8/9 拿 Aranda、Holmes 換 Snell，划算嗎」：evaluate_trade 檢查 8/9 當天名單，但交易已生效 → 失敗；agent 改用整季分數比較（使用者要的是交易後） | **新工具 `review_trade`**：在使用者給的日期前後 3 天找出名單真正變化的生效日（ESPN 用美國日期）、只比交易後到季末、`fill_open_spots` 逐日看名單淨變化找出空位撿了誰（Sam Antonacci，不是 8/12 換掉 Irvin 的 Quantrill）；evaluate_trade 失敗時提示改用 review_trade；生效日由程式補上。結果：交易後 +67 分，但交易當時預估不划算（Snell 當時在傷兵名單） |
| 第 6～9 輪（交易回顧、撿人回顧） | 「Ozuna Lost The Job」被當成球員 Ozuna；別隊交易寫成「你得到」；撿人回顧時調度員傳 team=''；Quinn Priester（整季沒出賽）不在 MLB 快照；問一隊的交易只回顧 3/5 筆、自己數錯「3 筆划算」、2.3 萬 tokens；回顧題還在寫「建議留著」 | `detect_teams`；欄位改中性 `got/gave`＋主詞檢查；空字串／「我」視為我方；快照補上 11 位沒出賽的球員；`find_trades(review=True)` 由 Python 一次回顧全部並給 summary（8,700 tokens）；`review_heading` 由程式把「建議」換成「啟示」 |
| 使用者：「整季不是只有我做交易」、季後兩筆是好玩的 | 以為全聯盟只有 4 筆交易（正式紀錄只看得到自己的）；季後交易被當成正事 | `league_trades` 用名單快照偵測全聯盟 16 筆；`find_trades(name, team)`、`review_trade(..., team)` 可從任何一隊角度回顧；季後交易不列 |
| 使用者提問「回顧 Zack Wheeler 交易案」 | 只給球員、不給日期就找不到交易；用名單變化推交易會誤判（6/22 Gasser 是釋出後被撿走）；漏算交易時順便釋出的人；結論理由寫死「傷兵回歸」；季後交易沒提；日期出現特殊連字號 | `scripts/fetch_transactions.py` 抓 ESPN 正式異動紀錄（`data/season2026/transactions.json`，1,230 筆、交易 4 筆，含台灣時間處理時間與是否季後）；新工具 `find_trades(name)`；review_trade 用正式紀錄、交易時釋出的人算代價、理由由 Python 依資料寫（「Wheeler 交易前還沒有出賽紀錄」）；季後交易由程式補註；`normalize_text`。4/21 Freeman 換 Wheeler＋Devers：交易後淨 +288 分 |
| 使用者試用（第 10 輪，`outputs/agent_tests/round10.json`） | 「merril madness 今年單週最高得分球員是誰」隊名拼錯、沒有工具 → 反問哪一週；「除了我之外誰撿到最好的球員」只有自己隊的資料；修好後：回顧題建議「留著或拿去交易」、撿人寫成「這筆交易」、括號寫 points_as_starter | `detect_teams`／`_team_id` 模糊比對（隊名 ≥ 8 字、相似度 ≥ 0.85，並標出「使用者自己的隊伍」）；**新工具 `team_leaders`**（`fbb/leaders.py`：team 或 all × week/day/season，只算先發欄位）；`review_pickups` 加 `league_best_pickups`、`best_pickups_other_teams`、`role`；`review_advice_errors`＋`final_cleanup`（回顧題刪建議句、刪括號欄位名；`_field_names` 會找巢狀欄位） |
| 使用者試用（第 10 輪，續） | 「今年聯盟分數最高的後援投手是誰」→ 拿全聯盟前 5 名回答、打者標「先發」；ESPN `pos` 不準（Detmers 登記 RP、實際先發 32 場）；調度員填 `relief pitcher`；只列分數不寫名字；「啟示」寫「爭取」 | **新工具 `season_leaders(role, period)`**（`fbb/leaders.py`，MLB 實際比賽、不管在哪隊）；`pitcher_role` 用 MLB `gamesStarted`（statId 33，`fbb/mlb.py` 加入、`build_mlb_snapshot.py` 從快取重建，其他資料 0 筆不同；先發 ≥ 一半出賽算先發投手，搖擺人附 `role_detail`）；`ROLE_ALIASES`；`ranking_lines`＋`leader_name_errors`；`ADVICE_WORDS` 加「爭取、加入你的隊」 |
| 使用者試用（比較圖） | 兩位球員畫圖 → weekly_chart 各畫一張，app 只顯示 `charts[-1]` | **新工具 `compare_chart(names, period)`**：`charts.compare_trend_chart`（上累計、下 `rolling_played` 近 4 個出賽週平均；dataviz 分類色前 4 格驗證通過，黃綠對比 WARN → 線尾直接標名字＋總分、自動錯開）；`compare_story` 由 Python 算超前週次、高峰；`CHART_PLAYERS`：同一題第二次 weekly_chart 自動合成比較圖 |
| 使用者試用（11-26，🚧in TSGH 視角「如果我在第五週用 Drew Rasmussen 換 Tatis，划算嗎」） | Groq 寫「週投影 10.6 分」（weekly_projection 直翻）、「週投預估」；結論不划算卻「建議放掉或拿去交易 Rasmussen」；Flash-Lite 反問「第 5 週的哪一天」（`detect_dates` 只認「第 5 週」不認「第五週」，Groq 自己換算得出來） | prompt 寫明「每週預估」＋`final_cleanup` 把「投影」「週投／週打者預估」改成「每週預估」；`_zh_num`：國字週次（第五週、第十二周、第二十五週）；**回顧模式的假設交易（evaluate_trade）也當回顧**：`moves.trade_lesson` 由 Python 依預估＋回測寫啟示，`trade_lessons` 把「建議／啟示」整段換掉（課程版照舊給建議）。重跑：Groq、Flash-Lite 都答對（-1.7／回測 -13.4，「不換是對的」） |
| 模擬聯盟成員第一次用（11-27，25 題，Flash-Lite，Ozuna 身分；scratchpad 的 member_test） | 改之前約 10 題答得好；「我最終排第幾」「為什麼沒進季後賽」「我是不是很衰」「我跟 hong 對戰幾勝幾敗」「整季總分跟聯盟平均比」沒有工具；「我做的交易有賺嗎」反問哪一筆；「你是誰」「嗆人」「明年選秀」得到過時的固定回覆（還叫人寫英文名字） | 使用者選 1、3、4：**新工具 `team_season`**（`fbb/team_season.py`：例行賽名次／戰績／總得分 vs 聯盟平均、missed_by、季後賽每場（首輪、準決賽、冠軍戰、季軍戰、排名賽）、運氣、10 分以內的勝敗、每週結果、opponent 對戰紀錄；team="all" 全聯盟最終排名）；`no_tool_reply()` 重寫成自我介紹＋可以問的例子（聯盟版加「輕鬆吐槽」戰報）；調度規則：我的交易／撿人沒指定就回顧全部、明年的事直接 finish。重跑：這 8 題都答對（數字核對全過）。還答不出來：選秀（沒工具，使用者先不做）、哪個位置最弱、誰常放板凳很會打；MVP 題「前五名有四位先發投手」（其實 3 位，數數的錯）、板凳題附錯 OBP 出處、全壘打寫 +3 分（未處理） |
| 模擬成員（11-27，續）：答了但有錯的 2 題 | MVP 題「前五名中有四位是先發投手」（其實 3 位，模型自己數）；板凳題：規則第一段（先發／板凳／傷兵）標題是聯盟名稱、沒有關鍵字 → RAG 搜不到，模型從計分表湊出「全壘打 +3 分」，`add_sources` 都沒對上時附第一份 → 附了 OBP | `leaders.role_counts`（前 N 名各類型幾位，Python 數好）＋`count_errors`（「前 N 名／排行榜…有 N 位是 X」要對得上，點名的不查；改過還錯由 `final_cleanup` 刪句）；`rag`：第一段改名「賽制與名單（先發、板凳、傷兵名單）」＋關鍵字 `RULE_NAMES`；`rules_doc`：安打／長打／全壘打那幾行附上一支安打實際幾分（全壘打實際 +6）；出處沒對上改用中文標籤比，還是沒有就不附；規則出處改成「本聯盟的 ESPN 設定」。重跑兩題都對 |
| 其他模型想的問題（11-27；Gemini Flash-Lite、Groq 各扮 5 種成員想 120 題，挑 34 題用 Flash-Lite、hong 身分跑；scratchpad 的 brainstorm、member_test） | 約 19 題答得好；錯：季後賽門檻寫 13 勝（把例行賽第 3 名的 YU's 寫成第 6 名，YU's 最終剛好第 6 所以名次檢查要分例行賽／最終）、「幫我嘴阿倫甲基」照嗆、「總失分 7285.5 比聯盟平均少 1840」（得分差接到失分）、OPS 拿聯盟積分回答沒說沒資料、「Ozuna」只寫隊名一部分找不到；選秀 3 題沒工具 | team_season("all") 加 `playoff_cutoff`；`_bad_standings`（「例行賽／最終第 N 名＋隊名」「隊名＋戰績」要對，只在用了 team_season 時查，改過還錯刪句）；`ROAST_RE`＋`ROAST_REPLY`：嗆人由程式直接拒絕、不呼叫模型、不扣公用額度；summary 拆出 `points_against_summary`、最後一名寫「全聯盟最低」；沒有的數據（OPS、打擊率…）結論先說沒有；`detect_teams` 認得隊名裡的單字（Ozuna、Linling、TSGH，排除 team、cool…）；**新工具 `draft_review`**（`draft.draft_review`：最貴、最超值、最虧、全部選的人、競標排名 vs 最終；all：全聯盟最超值／最虧／最貴、各隊競標排名、價位結論）。重跑 12 題全對。**使用者決定（11-27）**：不做上下半季（MLB 沒有，「富邦下半季烙賽」是中職梗）、嗆人一律拒絕、「某週怎麼輸」看戰報、不管「以為球季還在進行」的問法。還沒做：MLB 真實數據排行（OPS、打擊率、xERA−ERA、Barrel%、隊伍失誤）、整季板凳卡分 |
| MLB 真實數據＋整季板凳（11-27，使用者要求接著做） | OPS、隊伍打擊率、隊伍失誤、xERA−ERA、Barrel% 進步、忘記換人都答不出來 | **新工具 `stat_leaders`**（`fbb/stat_leaders.py`）：MLB 實際成績（AVG/OBP/SLG/OPS/HR/RBI/R/H/BB/SB/SO/E、ERA/WHIP/K9/K/W/SV/HLD/QS/IP/HRA），players（比率類門檻 300 打席／100 局）或 teams（只算放先發那天，12 隊＋your_team）；Statcast wOBA/xwOBA/xBA/xSLG/xERA/ERA-xERA/wOBA-xwOBA，improvement＝2025→2026；Barrel%、擊球初速等沒存 → ok=false，調度員沒呼叫工具時 `no_tool_reply(question)` 也會直接說沒有、有哪些。OBP 要觸身球、高飛犧牲打：`scripts/add_obp_stats.py` 從 cache_raw/mlb 補進快照（自訂代碼 1001、1002，不計分；`mlb._convert` 也加了）。打擊率、長打率和 Savant 比對 246 位全部一致（測試）。**新工具 `bench_report`**（`fbb/bench.py`，例行賽）：板凳分數、先發欄位空轉（打者放先發那天沒上場；就算每天調也有，全聯盟最少 15.8%）、同分並列、`verdict` 由 Python 判斷勤不勤快（Groq 曾把「比平均少空轉」說成「有遺漏」）。`_team_id` 認得 "default"（Groq 這樣填）。重跑 11 題＋Groq 2 題都對。調度員說明約 5,800 字（Groq 每分鐘 8,000 tokens，一題 50～80 秒） |
| 範例問題改版（11-27 使用者要求） | 剛用的人不知道能問什麼；範例要像是根據自己隊伍問的（不然以為是固定答案）；要讓大家知道能畫圖 | `fbb/examples.py`：7 類（我這隊的整季、交易與撿人、競標選秀、球員、畫圖、數據排行、規則與名詞），每類題數固定，`examples_for(team)` 用那隊真的球員、對手（淘汰自己的隊／冠軍戰對手／最終名次前一名）、交易、最貴的選秀、可試算的假設交易（第 10 週隊上第 3 好的打者換別隊分數相近的打者，evaluate_trade 先試過）。網站：每類一個收起來的 Accordion、題目是按鈕，點了只帶入問題框（不直接送出），換隊時按鈕文字跟著換。Yunlin Bear、Merrill 實際跑 28 題都對、畫圖 4 題都有圖。順便修：調度規則「我的交易 team 不填」是錯的（不填＝全聯盟，Yunlin Bear 0 交易卻回答 16 筆）→ team 填「我」；find_trades 0 筆時 summary 寫明沒有交易、全聯盟加 scope；`_team_id` 認得「使用者自己的隊伍」「使用者」等（模型照抄 detected_teams 的標籤） |
| 範例問題改成橫向標籤（11-27 使用者：直排 7 個類別太長，問完要滑很遠才看到回答） | — | 類別改成一排可以左右滑的圓角標籤（`.chip-row` nowrap＋overflow-x），點了才展開那類的題目（最多 5 個按鈕，換成這隊的題目）、被選的標籤變 primary，再點一次或選了題目就收起，換隊時收起；「問軍師」按鈕移到範例上面（緊接問題框）。手機截圖：平常只佔一行 |
| 思考中動畫（11-27 使用者：要明顯看得出 agent 還在想；Gradio 的橘色進度條壓到「Agent 每一步」的框） | 回答區只寫「（思考中…）」 | `thinking_html`：跳動旋轉的 ⚾＋閃爍的點點＋一行「正在做什麼」（理解問題／第 N 步剛查完「工具中文名」／資料查好了正在寫回答），按下去立刻出現；ask 事件 `show_progress="hidden"`（不用橘色進度條）；執行中頁尾空白、出錯時回答區顯示 ⚠️ 狀態。順便修：Flash-Lite 只換一行，「**數據**」黏在結論後、「**啟示**」併進清單最後一點 → `paragraph_breaks` 段落標題前補空行；頁尾 `line_breaks=True` |
| 手機點選單會跳出鍵盤（11-27 使用者） | Gradio 的下拉選單是可以打字篩選的輸入框 | 隊伍、模型、週次、排名／運氣／選秀的隊伍選單 `filterable=False`；「對戰」「版本」選項會換、Gradio 規定要 allow_custom_value（不能關篩選）→ `launch(head=NO_KEYBOARD_JS)`：MutationObserver 把所有選單輸入框設 `inputmode=none`＋`readonly`。用無頭 Chrome 真的點擊確認：選單照樣打得開、選得到 |
| 課程版 notebook 交件前全部執行（12-18，Groq，14 分鐘） | 板凳題 Groq 把 team 填 "my" → 找不到隊伍反問；修好後又把「板凳分數 21.5，全聯盟第 12 多」（其實是最少）讀成偏多、啟示講反；空轉 19.1% vs 平均 18.6% 判成「比較常空轉」，模型結論卻寫沒忘記調；OPS 題多一段「啟示：此為純統計查詢，無需進行…」 | `_team_id` 認得 my／myself／ours／own／self；`bench._rank` 排在後半段改寫「第 N 少」「全聯盟最少」；新 `bench_verdict`（板凳分數由 Python 判斷多少）；`_verdict` 和平均差 0.6 個百分點以內寫「差不多」；`final_cleanup` 拿掉沒內容的建議／啟示段落（純統計查詢、無需進行…）。Groq 重問：結論、數據、啟示一致。notebook 加整季回顧 3 題（team_season、stat_leaders、bench_report）、第 8 節附聯盟網站連結、pip 拿掉 `aisuite[groq]`（乾淨環境 dry-run 解析成功） |
| 第 3 輪 | 全壘打 6 分拆解正確、Judge 建議改為查其他期間；xwOBA 公式漏寫「unintentional」（小瑕疵，未處理）；出處附了不相關的 xERA | 出處只附回答裡真的提到的名詞 |

結果：第 3 輪後 10 題中 9 題正確、1 題小瑕疵；刁難題（夾帶「打擊率 .350」）會主動查證並比較 Soto、Trout、Judge。一題約 3,500～9,700 tokens。

## ② 交易／撿人：預估方法與回測（2026-11-12）

- **預估方法是比較過的**（5,136 個「球員×日期」，預測之後兩週每場分數，MAE 越小越準）：
  打者 整季 1.166／近 30 天 1.287／**近 14 天 1.470（最差）**；投手 整季 3.035／近 14 天 3.776（最差）。
  → 短期手感會回歸平均。最後採用：打者整季平均往同期平均收縮 20 場（MAE 1.124）；投手 0.7 整季＋0.3 近 30 天、收縮 5 場（MAE 3.335）。
  每週預估 = 每場預估 × 近 28 天每週出賽數。
- **撿人回測**（2026-05-04～08-24 每兩週一次、共 9 次，每次挑 5 位自由球員，看之後 4 週實際每週分數）：
  我們的預估 **10.2 分**／近 14 天手感最熱 8.2 分／全部候選平均 7.1 分。9 次中 7 次贏「追熱門」。
- 回測**不能用 2026 整季 Statcast 預期數據**（等於偷看未來）；`luck_check` 只用在 ① 的球季回顧。
- Agent 加了 **Planning**：交易／撿人第一步先輸出 `{"tool": "plan", ...}` 計畫，再照計畫呼叫工具（`MAX_STEPS = 7`）；日期用 `week_18` 由 Python 換算。

## 撿人回顧（`fbb/pickups.py`，2026-11-13）

- 資料：`transactions.json` 的撿人／waiver（全聯盟都看得到）＋名單快照。**生效日要到名單上找**：紀錄日期是處理日，比賽中處理的隔天才生效（撿人當天生效 462 次、隔天 695 次）。
- 使用者這季：撿人 159 次（全聯盟第 1），撿人總分 3,719.5（第 4），平均每次 23.4（第 12，被 81 次串流先發投手拉低：串流平均 7 分、總共 565 分；其他 78 次平均 40.4）。
  冠軍 Yunlin Bear 只撿 67 次、總分 3,811。最成功：Emerson Hancock（291）、Jared Jones（276）；最後悔：5/11 放掉 Cade Cavalli（之後 388 分，被 🚧in TSGH 撿走）。
- Ozuna Lost The Job 5 筆交易：划算 2、不划算 3，合計 +221.5；其中用 Steven Kwan 換整季沒出賽的 Quinn Priester（-265.5）。

## ④ 聯盟排名走勢（2026-11-13，使用者要求）

- 使用者選了「排名走勢圖」（bump chart），**不要標註交易事件**（太複雜），要能**選擇看哪一隊**（其他隊灰色）。
- 冠軍 Yunlin Bear：例行賽第 6 種子（12-10）勉強進季後賽，第 1 週墊底、21/22 週在季後賽區。使用者：第 4 種子、最終第 3，第 5 週起連續 18 週在季後賽區。
- 排名動畫（使用者要求）：GIF，線條逐週延伸、隊名跟著滑動、右上角大字週數；一隊約 28 秒、2.8 MB，Gradio 按鈕產生並快取。
- 討論過但還沒做的點子：冷熱熱力圖、球季總回顧（冠軍之路＋LLM 敘事）、動畫加「拖拉週次」滑桿。

## ⑤ 運氣分析（2026-11-13，使用者選：散佈圖＋換賽程矩陣＋逐週累計＋惜敗險勝表）

- **用語（使用者 2026-11-24 要求）：「惜敗」＝分數全聯盟前 3 卻輸、「險勝」＝分數全聯盟倒數 3 卻贏。不要用「慘輸」「偷贏」（聽起來怪）。

- 散佈圖原本畫「實際 vs 期望」加 45 度線，運氣只差 ±1～3 場、點都黏在線上 → 改畫 Y = 實際 − 期望。
- 結果：使用者 −0.09 場（幾乎符合實力），惜敗 2 次（第 9 週 408 分第 3 高輸 YU's、第 14 週 381 分第 3 高輸 Yunlin），換成「富邦」的賽程會 16.5 勝。
  hong 最衰 −2.9（沒有惜敗，是一路小輸累積），「富邦」對手碰到他們平均少拿 17.6 分。Ozuna 被險勝 3 次（第 20 週 239:240）。

## ⑥ 競標選秀回顧（2026-11-13，使用者要求）

- 聯盟是 **AUCTION（每隊 $280）**，不是蛇形選秀；**使用者要求稱為「競標選秀」，不要用「拍賣」**；資料 `data/season2026/draft.json`（276 位、總 $3,330，由 fetch_transactions.py 產生）。
- 使用者決定：做「價格 vs 分數」散佈圖，**互動圖（Plotly）**，兩種模式：全聯盟 276 小點（hover 看是誰）／只看一隊（**圓形頭像**，背景保留全聯盟淡灰點）。
  頭像是 MLB 官方圖片（img.mlbstatic.com，用 MLB id），執行時下載裁圓、暫存 `cache_raw/headshots/`，**不上傳 GitHub**。
- 趨勢線比過直線／log／√價格，√價格 R² 最高但只有 0.132：成交價只能解釋一成多分數差異。
- 結果：使用者競標超值分數**全聯盟最後一名（−956.9）**、最終卻第 3（靠撿人與交易翻盤）；最超值 Harper $12（+144）、最虧 Rooker $29（−271.8）。
  競標第 1 的 Linling Team 最終第 8。全聯盟最超值 Cam Schlittler $12、最虧 Garrett Crochet $46；大谷 $109 拿 659 分（全場最高）。
- **翻身圖＋分數從哪裡來**（使用者選 B）：`draft_vs_final_slope`（左競標排名、右最終名次）、`score_sources_bar`（例行賽先發分數依來源拆成競標／撿人／交易，三色用 dataviz 驗證過的分類色前三格）。
  來源判斷：每段「待在隊上的期間」開季就在且是這隊競標買的 → 競標；加入當天是交易生效日 → 交易；其他 → 撿人。三者加總 = 例行賽總分（±2，ESPN 已知差異）。
  結果：使用者競標第 12 → 最終第 3（翻身 9 名，全聯盟第 1）；冠軍 Yunlin Bear 整季 0 交易（競標 55%、撿人 45%）；競標比例最高的 hong（63%）最終第 10。
- **A 價位分佈圖**（`price_tier_strip`、`tier_stats`、`tier_takeaways`）：4 價位 × 打者／投手，每點一位、中位數線、地雷（<150）／大爆發（≥400）比例。
  結論由 Python 產生：$30+ 投手 58% 拿 400 分以上、75% 超出預期；$9 以下投手 30% 地雷；$30+ 打者 0% 地雷但只有 45% 超值；打者甜蜜點 $2～9（61% 超值）。
- 還沒做：C 選秀板卡片牆（優先度低）。
- 版面：單隊模式頭像太近會左右錯開（`_dodge`，垂直間距要含名字標籤），hover 顯示的是實際價格。

## 聯盟版進度（2026-11-23 開始；課程版等老師公布細節再做）

使用者決定（11-23）：給聯盟成員用、**只回顧 2026**（不為 2027 準備）、手機隨時用（HF Spaces）、**全聯盟共用一組密碼**、
使用者可以自己選模型＋貼自己的 API key（只測主流幾個，測試時使用者會提供自己的 key，放檔案、不要看內容）、
產生的圖和文字要有**複製／下載**按鈕。戰報：**視角**（中立預設／站在某隊）＋**風格**（體育新聞預設／熱血轉播／輕鬆吐槽，酸數據不酸人）分開選，
「中立＋體育新聞」先產生 150 篇（6 場 × 25 週）共用，其他組合有人要時用他的 key 產生、存起來共用（不覆蓋、存新版本）。
使用者會自己註冊 Hugging Face 帳號。
**資料保密**：Space 要設公開（私人 Space 聯盟成員進不去）＋ Gradio 密碼；公開 Space 的檔案任何人都能下載，
所以**聯盟資料不能放在 Space repo**，要放私人 HF Dataset，Space 用 Secrets 裡的 token 讀。

順序：① 多人可用（✅ 完成）→ ② 模型切換（先 Groq、Gemini，再 GPT、Claude，每個跑測試題）→ ③ 上線（私人 Dataset＋密碼）→ ④ 其他隊戰報（中立視角＋共用存檔）

① 已完成（2026-11-23）：
- `fbb/session.py`：每次請求一份 `Session`（team、llm=`LLMConfig(model, api_key)`、charts、chart_players、usage），用 contextvars 綁定；
  `my_team()` 取代全部寫死的 `MY_TEAM_ID`（moves、pickups、leaders、players、agent）；`pickups()` 先決定隊伍再進快取（`_pickups`）。
- **Gradio 產生器每次 yield 後可能換執行緒、context 會重來**：`run_agent_iter(..., session=)` 每題開新 Session，yield 之後重新 `bind`。
  其他非產生器的 app 函式要用 `with use(session):` 包起來。
- `llm.py`：Session 有 LLMConfig 就每次新建 AISuite client（key 不進環境變數），沒有就照舊讀 GROQ_API_KEY／Colab Secrets（課程版不變）；
  用量同時記全域 `USAGE` 和 `current().usage`；錯誤訊息遮蔽 Session 的 key＋常見格式；401／402 轉中文說明。`reasoning_effort` 目前只對 gpt-oss 傳。
- `charts.py`：`@figure` 鎖住 pyplot（不能多執行緒同時畫）、畫完 `plt.close`（記憶體）；notebook 裡不關。排名動畫約 28 秒會佔住鎖 → 上線時要預先產生。
- `tests/test_session.py`：兩人同時問各畫各的圖、各算各的 tokens、隊伍視角、key 遮蔽（測試共 123 項）。真的 Groq 實測：Session 帶 key（環境變數沒有 key）、以 Ozuna 身分問撿人回顧 → 「你」＝Ozuna。
- ✅ `app_league.py`（2026-11-23）：本機 `LEAGUE_PASSWORD=… .venv/bin/python app_league.py` → http://127.0.0.1:7861（沒設密碼＝本機測試模式；有 `SPACE_ID` 卻沒密碼就拒絕啟動）。
  - 最上方「我是哪一隊」（`gr.BrowserState` 記在瀏覽器，只記隊伍、不記 key）；換隊時戰報週次、排名／運氣／選秀的隊伍跟著換。
  - 🔑 AI 設定：模型下拉（`llm.MODELS`，目前只有 Groq）＋ `type="password"` 的 key 輸入框；key 只隨那次請求送出。
    **`launch(run_history=False)`**：Gradio 6 預設會把每次的輸入存在瀏覽器（可能含 key）。`footer_links` 拿掉 API 連結。
  - 複製／下載：`gr.Markdown(buttons=["copy"])`＋`gr.DownloadButton`（.md）；matplotlib 圖改成 PNG 用 `gr.Image(buttons=["download","fullscreen"])`；Plotly 圖右上角本來就能存圖。
  - 戰報：先找網站上產生的（`outputs/league/recaps/`，不上傳；第 3、4 步改存私人 Dataset）→ 預先產生的 → 對手（Merrill）視角並標明；「用我的 key 產生」＝這隊視角。
  - **回顧模式** `Session.retrospective`（聯盟版開）：沒用回測工具（my_roster、free_agents、player_outlook、evaluate_trade）的題目都當回顧 →
    回答資料包加 `RETRO_NOTE`、程式刪括號裡的建議（運氣結論的「可以考慮趁低買進」）與建議句、「建議」「啟示」都有時整段拿掉「建議」。課程版不開（照發想設計給趁低買／趁高賣）。
  - `luck_story` 的「你」改成 `my_team()`（以前寫死 team == 2）；`show_luck(team, me)`。
  - 手機版：分頁名稱縮短（5 個才排得下，不然藏在「⋯」）、沒圖時不顯示圖框、範例 6 個。截圖工具：scratchpad 的 `tools/shoot.py`（DevTools 模擬 390px 手機；
    新版無頭 Chrome 視窗最小約 500px，用 `--window-size=390` 截圖會假裝被切掉）。已知：運氣、排名的 matplotlib 圖在手機上字很小，要點全螢幕放大看。
  - 實測（真的 Groq，經過網站）：Ozuna 身分問「整季貢獻最多＋畫圖」→「你隊」＝Ozuna、只寫啟示；產生 Ozuna 第 20 週戰報（239:240）程式核對全過；
    伺服器紀錄沒有 key；密碼：沒登入 401、錯密碼擋下、API 也要登入。測試共 130 項（`tests/test_app_league.py`）。

② 模型切換（2026-11-24：程式完成，等使用者的 key 實測）：
- `fbb/llm.py` 依模型前綴分四種呼叫：`groq:`（AISuite，課程版照舊）、`openai:`／`gemini:`／`anthropic:`（各家官方 SDK：openai 3.57.0、google-genai 3.6.1、anthropic 2.12.0，已寫進 requirements）。
  - AISuite 的 Gemini 不回傳用量、不接受 timeout → 不用；Claude 5.x 送 temperature 會 400、思考一定開 → 用 `output_config.effort`；
    OpenAI GPT-6.x 是推理模型 → 不送 temperature、用 `reasoning_effort`；Gemini 3+ 官方建議 temperature 維持預設 → 用 `thinking_level`。
    temperature 0（調度員、查核）→ 思考深度 low，其他 → medium。思考 tokens 算在輸出上限內 → 非 Groq 上限 ×4（至少 8,000）。
  - Claude Opus／Sonnet 5.5 預設開伺服器端備援（`client.beta.messages.create(..., betas=["server-side-fallback-2026-07-01"], fallbacks="default")`，claude-api skill 的建議；要告訴使用者）；`stop_reason == "refusal"` → 中文訊息、不重試。
  - 錯誤：`_status` 讀各家 SDK 的狀態碼（status_code／code／訊息），429 通用等待（retry-after、Gemini「retry in Ns」），401／403／402／404／429 轉中文；
    用假 key 實測三家都回「API key 不對」（不花錢）。用量分開記 input／output（估花費用）。
- `llm.CANDIDATES`：待測模型與官方價格（2026-11-23）；`llm.KEY_URLS`：各家申請 key 的網址（11-24 確認可開；Anthropic 已搬到 platform.claude.com）。
  實測通過才加進 `llm.MODELS`（網站的下拉選單）。
- `scripts/model_eval.py 模型 key檔 [--questions] [--recaps 16,23] [--name] [--course]`：22 題（`scripts/agent_testset.py`，含第 10 輪 4 題，每題有預期工具，`route_ok` 程式判斷選對工具）＋戰報；
  結果 `outputs/model_tests/<名稱>.json`（不含 key），可中斷續跑，總結含估計花費（美元、台幣約 ×32）。預設聯盟版回顧模式、Merrill 視角。
- 使用者要放 key 檔（`.gemini_key`、`.openai_key`、`.anthropic_key`，已被 `.*_key` 忽略），並決定要測哪幾個模型。測試共 137 項（`tests/test_llm.py`）。
- ✅ **Gemini 3.8 Flash 實測（2026-11-24，使用者綁帳單的 `.gemini_key`，花約 US$0.28）**：22 題全部選對工具、全部完成、數字都查得到來源；
  初稿被程式抓到 4 題（自己編的 11、50、500 三個數字 → 修改後都改掉；另 1 題是程式誤報）；戰報第 16、23 週程式核對全過、內容人工看過正確。
  一題平均 1.1 萬 tokens、14 秒。已加進 `llm.MODELS`（網站選單）。
  - 誤報修正：`leader_name_errors` 把 Wheeler 的 57.0 比對到「Devers 57.5 分」那行 → 數字後面不能接「.數字」。
- **公用額度（使用者 11-24 提問「有沒有免費讓大家都能用的方法」）**：使用者會另開**沒綁帳單的 Google 專案**拿新 key（`.gemini_free_key`），
  第 3 步上線時放 Space Secrets 當聯盟公用額度（成員不用自己申請 key）。要做：每日上限（每個瀏覽器＋總量）、公用 key 一次只處理一題、
  同隊同題沿用答案（球季已結束、資料不變）、範例題先答好、額度用完顯示中文說明、網站註明「公用額度的提問會送到 Google（免費方案條款）」。
  Gemini 免費額度是**每個專案**一份、美西午夜（台灣冬天 16:00）重置；Groq 備用要不要用待使用者決定（會和課程版共用每天 20 萬 tokens）。
- **免費 key 實測（11-24，`.gemini_free_key`，沒綁帳單）**：
  - **gemini-3.8-flash 免費方案一直 503 high demand／504**（10:40、11:18 都一樣；同時間綁帳單的 key 2～3 秒正常）→ 公用額度暫時不能用 3.8 Flash。
  - **gemini-3.5-flash-lite 免費可用**：每分鐘上限 **15 次**（錯誤訊息 `limit: 15 … requests per minute`），一題 3～5 次呼叫；當天用了約 150 次還沒碰到每日上限。
    22 題全部選對工具、戰報 2 篇程式核對全過（`outputs/model_tests/gemini-3.5-flash-lite_free.json`）。品質比 3.8 Flash 差：回答較簡短（撿人題沒寫回測結果）、
    Judge 8 月寫「錯誤訊息：沒有出賽紀錄」、寫出 `peak_4wk_avg`、冒出西班牙文「realmente」。已加進 `llm.MODELS`。
  - 修正：`_field_names` 認得含數字的欄位名稱；新檢查 `foreign_words`（全小寫外文單字、問題／工具結果／隊名都沒有 → 要求改中文，改完還在由 `final_cleanup` 拿掉）。
  - 修正（llm.py）：沒餘額（OpenAI `credit_balance_exhausted`）和 Gemini 每日額度不重試；**Gemini 每分鐘限制的訊息也有「exceeded your current quota… billing」**，
    不能看這些字（一度誤判成沒餘額），改看 description 的 `requests per minute／per day limit exceeded`；503／529 等伺服器太忙自動重試 3 次（5、10、15 秒）。
  - OpenAI：使用者的帳戶沒有餘額（建立 key 不用錢，呼叫要先儲值），**使用者決定先不測 OpenAI**。
- ✅ **公用額度（11-24 使用者決定：Flash-Lite 品質不夠就用綁帳單的 key＋AI Studio 每月支出上限；Groq 當備用；有人會貼自己的 key）**：
  - `fbb/shared.py`：`CHAIN` = 3.8 Flash（`SHARED_GEMINI_PAID_KEY`）→ Groq（`GROQ_API_KEY`）→ Flash-Lite（`SHARED_GEMINI_FREE_KEY`）（11-26 使用者要求 Groq 第二、Flash-Lite 第三），沒設定的跳過；
    `QUOTA`：每隊每天 10 次、全聯盟每天 60 次（環境變數 `SHARED_PER_TEAM_DAILY`、`SHARED_TOTAL_DAILY` 可改；問一題 1 次、戰報 2 次；失敗會還；台灣午夜歸零；存在記憶體，重啟歸零）。
  - `LLMConfig.fallbacks`＋`llm.chat`：這個模型失敗（支出上限 `spending cap`、每日額度、忙線、key 失效…）就換下一個，這題剩下的呼叫都用新模型；
    `usage["model"]` 實際用的模型、`usage["fallbacks"]` 換過的紀錄（網站頁尾顯示）。自己的 key 沒有備援，失敗直接報錯。
  - `app_league.py`：key 留空 → 公用額度（AI 設定裡寫明順序、上限、「免費方案的內容可能被拿去改進產品」）；戰報按鈕改「產生這隊視角的戰報」。
  - 實測（本機，三把 key 用環境變數傳入）：key 留空問「聯盟分數最高的後援投手」→ Gemini 3.8 Flash 回答、次數扣 1、伺服器紀錄沒有 key。測試共 147 項。
  - AI Studio 每月支出上限：Spend 分頁 → Monthly spend cap（帳單資料最多延遲約 10 分鐘，可能小超）。
  - 11-24 使用者：**不限制每隊，只限制全聯盟每天次數**（`Quota(total)`，預設 60）。
  - **Groq 剩多少（11-26 使用者要求給大家看，接受「約」；不顯示 3.8 Flash 花費）**：Groq 回應標頭只有每天次數（1000）和每分鐘 tokens（8000），
    **沒有每天 tokens 還剩多少**（11-26 實測）。`shared.GroqMeter` 用水桶估：公用 Groq key（`is_shared_groq`，使用者自己的 Groq key 不算）每次成功就加 tokens、
    每秒回補 上限÷86,400；碰到 TPD 錯誤就用訊息裡的 Limit／Used 校正。看不到別處（課程版、本機）用掉的量、Space 重啟歸零。
    `shared.status_line()` 顯示在「問軍師」按鈕下、「產生這篇戰報」按鈕下（開頁面、問完、產生完都更新）；說明寫在 AI 設定裡。
    實測：3.8 Flash 到支出上限（使用者設每月 20）→ Groq 回答、9,876 tokens，顯示從 20.0 萬降到 19.0 萬。

③ 上線（2026-11-24；使用者 HF 帳號 `Dipo221`（2025-09 註冊、信箱已驗證），token 在 `.hf_key`（fine-grained，自己 namespace 的 repo.write）；密碼在 `.league_password`（不要看內容））：
- **HF 2026 起免費帳號建 CPU 的 Gradio Space 會 402（要 PRO US$9/月）**；**ZeroGPU 免費帳號（信箱驗證、註冊滿 30 天）可以架 2 個** → 使用者選 ZeroGPU。
  AI 走 API；只有名詞解釋的問題向量用 GPU（見下面 ③），torch 釘 ZeroGPU 支援的 2.13.0（CUDA 版）、Python 3.12.12。
  備案（ZeroGPU 規定改了的話）：PRO 或 Google Cloud Run（私人 Dataset 都能沿用）。
- ✅ **11-24 上線**：https://dipo221-fantasy-baseball-league.hf.space（帳號隨便填、密碼在 `.league_password`）。
  上線時踩到的坑：① `aisuite[groq]` 要求 groq<1.0 和 groq==1.7.0 衝突（全新安裝失敗）→ 改 `aisuite==0.2.0`；
  ② 沒有 GRADIO_SERVER_PORT 時程式用 7861 → Space 一直卡 APP_STARTING（要 7860）→ 有 SPACE_ID 就用預設埠，並關 SSR（本機沒測過）；
  ③ **ZeroGPU 平台規定開站時至少要有一個 `@spaces.GPU` 函式**（RUNTIME_ERROR「No @spaces.GPU function detected during startup」，客戶端套件看不到這個檢查）
  → `rag._encode_on_gpu`（問題轉向量在 GPU 上算，模型開站前載入到 "cuda"，平台打包權重 1.08 GB），借不到 GPU 時 `search` 退回名稱比對。
  實測（線上）：未登入 API 401、錯密碼 400、登入後直接下載程式／資料 403；排名、動畫、運氣、戰報、選秀都正常；
  公用額度問「xwOBA 是什麼」→ Gemini 3.8 Flash、向量搜尋在 GPU 上成功；線上紀錄沒有任何 key／密碼。
  更新方式：改程式後 `scripts/deploy_space.py --go`（啟動檔沒變時會自動重啟 Space，重新下載 Dataset）。
- 架構：**公開 Space `Dipo221/fantasy-baseball-league` 只放 `deploy/space/`**（README 設定、`app.py` 啟動檔、requirements（ZeroGPU 版 torch）、`packages.txt` 中文字型 fonts-noto-cjk）；
  **程式＋聯盟資料放私人 Dataset `Dipo221/fantasy-baseball-league-data`**（GitHub repo 是私人的、程式註解有隊名，公開 Space 的檔案任何人都能下載），
  `app.py` 啟動時用 Secrets 的 `HF_TOKEN` 下載到 `private/` 再執行 `app_league.py`。
- `scripts/deploy_space.py`：預設只列清單（74 個檔案、約 37 MB：app_league.py、fbb/*.py、data/season2026、data/glossary、2026 Statcast CSV、25 篇預先產生的戰報 json、12 隊排名動畫）；
  上傳前檢查檔案裡沒有任何 key 或 ESPN cookie 值；`--go` 才建立／上傳、設定 Secrets（HF_TOKEN、三把公用 key、`.league_password`）與 Variables（DATA_REPO、SHARED_TOTAL_DAILY）。
- `scripts/make_animations.py`：預先產生 12 隊排名動畫（一隊約 28 秒、3 MB）。
- `app_league.py`：在 Space 上開站前載入 RAG 向量模型（ZeroGPU 要在 launch 前）；`blocked_paths` 擋掉 fbb、data、cache_raw、app_league.py、戰報原始檔的直接下載。
- 本機模擬（只用要上傳的檔案、從複製出來的資料夾執行）：未登入 API 401、錯密碼 400、登入後直接下載程式／資料 403；排名、動畫、運氣、戰報、選秀、公用額度問答都正常；紀錄沒有 key。

④ 其他隊戰報（✅ 2026-11-24 完成）：
- `fbb/recap.py` v16：`write_recap(..., neutral=False, style="news")`。
  - **中立視角**：事實以主隊為 team_a，`neutral_view` 把欄位改成 team_a／team_b、「我方／對手」換成隊名、每天局勢的主詞改成領先的那隊（`neutral_situation`）；
    核對時 `to_team_view` 把兩隊隊名換回我方／對手（含拿掉表情符號的寫法）沿用全部 `program_checks`，意見再 `from_team_view` 換回隊名；
    兩隊隊名都要寫、不能出現「我方」；兩隊的板凳都算（`opp_bench_points_not_counted`，隊伍視角照舊只送我方的）。
  - **風格** `STYLES`：news 體育新聞（原 prompt）／broadcast 熱血轉播／roast 輕鬆吐槽（只酸數據不酸人：`INSULT_RE`，改完還在就刪句）。
  - 「領先擴大／落後縮小」核對：**只看同一個子句**的主詞，是「對手」就反過來比；中立視角子句沒主詞時兩個方向都算對（第一版看整句前面最近的主詞，舊戰報第 13、21 週誤報）。
  - 試寫（Gemini 3.8 Flash）：中立第 16 週、中立熱血第 25 週冠軍戰、Merrill 吐槽第 9 週、網站上用公用額度產生中立第 20 週，程式核對全過；一篇 3 次呼叫、1.8～2.2 萬 tokens、32～51 秒、約 US$0.02～0.035。
- `fbb/recap_store.py`：組合＝週 × 對戰 × 視角 × 風格，每次產生存成新檔 `league_recaps/w16_2v9_neutral_news_時間.json`（不存 history），
  Space 上背景上傳到私人 Dataset 的 `league_recaps/`；早期 Merrill 視角 25 篇當成「Merrill 視角＋體育新聞」的一個版本；署名 `clean_nickname`（只留文字，最多 20 字）。
- 網站戰報分頁：週次 → 對戰（你那場排第一）→ 視角（中立／兩隊，**值固定 neutral／a／b**，Gradio 只認一開始的選項）→ 風格 → 版本（多於一個才顯示）；
  對戰、版本選單 `allow_custom_value`；使用者操作用 `.input`、程式連動用 `.then`（避免連環觸發）。產生按鈕＋署名放最下面（不藏在摺疊區）。
- `scripts/run_league_recaps.py`：批次產生中立戰報（全季 149 場，已有的跳過、可續跑、`--workers 3`）；`deploy_space.py` 會把 `league_recaps/` 只新增不刪除地上傳。
- ✅ **使用者決定（11-24）：三種風格都可以；剩下的戰報不批次產生，給要看的人自己按「產生這篇戰報」**（`run_league_recaps.py` 留著備用）。
  線上目前有 5 篇（中立第 16、20、25 週＋第 25 週熱血、Merrill 吐槽第 9 週）＋早期 Merrill 視角 25 篇。
  程式修正：「倒扣 -42.5 分」負號重複由 `postprocess` 拿掉。試寫看到但沒處理的：偶爾漏字（「週 MVP」少了 MVP）、加一點事實外的描述（「王牌左投」）。

## 聯盟版規劃（2026-11-14 討論）

使用者想把專案分享給聯盟成員使用，做兩個版本、共用 `fbb/`：
- **課程版**：Colab notebook、Groq（Colab Secrets）、使用者視角固定 Merrill Madness。**目前優先。**
- **聯盟版**：網站，**Hugging Face Spaces（Gradio）＋ Gradio 內建密碼**（聯盟資料不完全公開）。入口另寫 `app_league.py`。
  - 免費 CPU Space **48 小時沒人用會休眠**（官方文件，免費方案不能改）；有人打開網址就會自動喚醒，要等重新啟動（我們的 app 要載入資料與模型，可能要一兩分鐘）。
    和「暫停（pause）」不同：暫停要擁有者手動重啟。
  - **AI 讓使用者輸入自己的 API key**（GPT／Gemini／Groq，AISuite 都支援）：key **只存在該使用者的工作階段（gr.State）**，
    不寫檔、不寫 log、不放環境變數——現在 `fbb/llm.py` 把 key 放進 `os.environ` 是全伺服器共用，**聯盟版一定要改成每次呼叫帶入自己的 key**。
    沒有 key 也能看所有預先產生的內容。檢查機制是針對 gpt-oss 設計的，換模型要再測。
  - 預先產生、直接放：排名走勢與動畫、運氣、競標選秀、撿人與交易回顧、使用者隊伍的 25 週戰報。
  - 用使用者自己的 key 產生：球員分析 agent、其他隊的戰報（12 隊 × 25 週太多，不能用一個 key 全產）、球季故事（可選風格）。
  - 最上方要有「我是哪一隊」：目前很多地方寫死 `MY_TEAM_ID = 2`（recap、moves、pickups、agent 的 availability…），要改成可選。
  - **共享產生的內容**：Space 的檔案系統重啟就會清空，要存到持久的地方——建議存進一個 Hugging Face Dataset repo
    （Space 用自己的寫入 token，放 Space Secrets），每次產生都存成**新版本、不覆蓋**（附產生時間、模型、風格、選填暱稱），
    預設顯示最新一版、可切換舊版；已經有的內容先顯示，按「重新產生」才會花 token。（待使用者確認）
  - **只做 2026 這一季**（使用者決定；下一季要不要即時更新之後再考慮）。
- **球季故事**（使用者想做、先保留）：Python 依轉折點切章節（開季／4/21 交易／連續 18 週季後賽區／惜敗與運氣低點／8/9 交易／季後賽／尾聲），
  每章 AI 依事實＋當週戰報精彩片段撰寫，沿用戰報檢查；風格可選（體育特稿／紀錄片旁白／輕鬆吐槽）；約 7 章、2,000 字，可配圖。

## 長期規劃（使用者想在課程結束後繼續自己用；2026-11-09 討論）

- 核心程式都在 `fbb/`，Colab、Gradio、排程、聊天機器人都只是「外殼」，共用同一份核心。不要把邏輯寫死在 notebook 裡。
- 繳交用的 Colab 維持 Groq（課程規定、助教有 Groq 金鑰）。開發時若額度不夠，可透過 AISuite 改模型名稱換別家，但最後要用 Groq 完整跑一輪。
- 階段：① 期末先做本機 Gradio（一個指令／捷徑就能用）→ 下季開打前（2027 年 3 月）② Hugging Face Spaces（私人）手機隨時問 ＋ ③ GitHub Actions 每天抓數據、每週一推戰報到 Discord（webhook）→ ④ 有空再做 Discord／LINE bot（LINE Notify 已在 2025 年停止，要用 Messaging API）。
- 長期注意：ESPN cookie 會過期、非官方 API 可能改版，失效時要清楚提示；資料依賽季分資料夾（`data/season2027/`）。

## 目前進度（2026-11-08，實驗室電腦透過遠端操作）

- ✅ 發想作業已繳交（2026-11-06，`期末專案發想.md`，動機是使用者自己寫的）。
- ✅ 資料層：整季快照、算分、Statcast CSV；`fbb/mlb.py` 可算任何球員（含自由球員）的聯盟分數。
- ✅ 戰報 v15：讀得懂「第 5、6 天」「第 5 至 7 天」、否定句「雖未翻盤」不算逆轉、提到多天時符合任一天就算對。
- ✅ ① 球員分析 Agent（`fbb/agent.py`）＋ Gradio（`app.py`）：7 個工具、3 輪真實測試；測試共 67 項全過。
- ✅ ① 球員分析的資料、工具與 RAG：`data/season2026/mlb_logs.json.gz`（722 位球員；聯盟名單 568 位全部對到正確的人）、
  `fbb/players.py`、`fbb/rag.py`、球員趨勢圖（沒出賽的週標「未出賽」）。測試共 51 項全過。
  例：Witt 整季 393.5 分（= ESPN），被三振共扣 163.5 分；運氣倒數第 3（wOBA .345 vs xwOBA .378）。
- ✅ **全季 25 週戰報完成**（`outputs/season2026/`，README.md 是總覽表），程式核對全部通過。
  `run_season.py` 只重跑「不符合目前檢查」的週，程式改版不必整批重跑。
- 開發期的測試版本在 `outputs/recap_w{週}_t2*.json`（第 1、15、16、19、23、25 週），保留當作改良紀錄。
  第 15、19 週（v13 前的程式）人工逐句對照全部正確；第 15 週定稿裡的「錶現」是當時 OpenCC 的錯，v13 已修。
  第 25 週（季軍戰，366.5 : 310 勝，最終第 3 名）v12 定稿程式核對全過、人工對照正確（只剩「單日貢獻 48 分」用詞）。
  第 1、23 週套用 v12 程式處理後也全過。outputs 裡的定稿是當時版本的實際輸出，沒有事後修改。
- 第 24 週準決賽輸給 🚧in TSGH；冠軍是 Yunlin Bear（第 25 週 322 : 291.5 勝 🚧in TSGH）。使用者一開始以為自己打冠軍戰，已說明。
- **排名規則**：勝率（和局算半勝）→ 同勝率比彼此對戰成績 → 總得分。三隊 8-14 同分時 Ozuna（對另兩隊 3-1）> hong（2-2）> 成功遞補（1-3）。
  寫排名時踩過的坑：`list.sort(key=…)` 排序中清單會暫時清空，比較函式不能讀同一個清單。
- **交易否決門檻**：要 5 張否決票（`tradeSettings.vetoVotesRequired`）；4/21 那筆只有 3 張否決票所以成立。
- **交易時間**：ESPN 日期是美國日期。8/9 那筆是台灣時間 8/9 16:20 處理、ESPN 8/9 開始計分。
- **全聯盟交易 16 筆**（`moves.league_trades`）：ESPN 正式交易紀錄（mTransactions2）**只看得到自己參與的交易細節**，別隊的交易只看得到投票
  （聯盟有交易投票：TRADE_UPHOLD／TRADE_VETO 是各隊的票，不是交易本身）。所以改用名單快照找「同一天 A 隊→B 隊」，
  再用正式撿人／waiver 紀錄排除「釋出後被撿走」（6/22 Robert Gasser）；我方交易再用正式紀錄補「交易時順便釋出的人」。
  別隊交易時順便釋出了誰查不到（只知道我方的）。
- 使用者這季的交易：4/21 Freeman → Wheeler＋Devers（同時釋出 Colt Keith、Javier Assad；交易後 +288）、8/9 Aranda＋Holmes → Snell（+67），
  兩筆都是買在對方傷兵／低潮時。**季後（台灣時間 9/30）2 筆是使用者好玩做的，沒有意義，不列入、不要提。**
- 球員所屬隊伍以「球季最後一天的名單」為準；不在名單上的寫「自由球員」並註明最後待過哪隊、到哪天（例：Aaron Judge 最後在傷兵名單、最後一週被釋出）。
- 球季分段（快照驗證）：明星賽休兵 7/13～7/15，上半季到 7/12、下半季 7/16 起。
- 使用者回饋：戰報很刺激；想看「誰在扯後腿」（吞 K、投手大爆炸）→ 已做成 `drag`。
- Groq：2026-11-12 用了約 17 萬 tokens（5 篇戰報＋② 測試）。額度用完時介面會顯示中文說明（`llm.friendly_error`）。

## 課程版（2026-11-14 開始）

**期末繳交規定（老師公布，使用者 12-18 貼上）**：交一份**專案簡報 PDF**（NTU COOL 檔案上傳，12/21 23:59 前）。
- 首頁放**介紹專案的 YouTube 影片連結（三分鐘內）**；沒附 Demo 影片扣 1 分。
- Colab 實作附 Colab 連結＋重點截圖；能產生連結的（網站）附連結＋截圖。文字生成類要截「操作介面中的文字畫面」。
- 內容：一、使用的模型　二、專案目的　三、文字＋截圖呈現重點（含調整、引導的過程）　四、最終成果。
- 評分：完整度 35%（功能完成、穩定、測過不同輸入）／創意與實用性 35%（目標使用者、真的解決問題、自己的切入角度）／
  反思 30%（設計動機、遇到的問題與解法、取捨、限制、未來改進、Demo 影片）。
- 註一：程式連結要開權限。註二：請生成式 AI 幫忙的地方要說明＋理解後的說明＋截圖（Prompt 與生成結果），否則當抄襲（0 分）。

**使用者決定（12-18）**：① 現有 repo `Dipo221/fantasy-baseball-agent` 改公開（已檢查歷史沒有 key、聯盟資料只有隊名；email 只在 commit 作者欄）；
② 聯盟網站放**連結＋截圖，不給密碼**；③ 簡報用 **HTML 投影片轉 PDF**（像 HW10）。
④ **Demo 影片由 Claude Code 做**（使用者 12-18 選）：無頭 Chrome 錄網站實際操作＋簡報頁當段落卡＋ffmpeg 合成、燒中文字幕；
旁白用 **AI 語音 edge-tts 男聲 `zh-TW-YunJheNeural`**（講稿會送到微軟的服務 → 稿子裡不放名字、學號，只放在畫面上）；
先寫講稿給使用者改再做；簡報「生成式 AI 使用說明」要註明影片由 Claude Code 剪輯、配音用微軟 AI 語音。
- 簡報：`slides/index.html` → `python slides/build_pdf.py` → `slides/FantasyBaseball_期末簡報.pdf`（18 頁）；「我的理解」原話在 `slides/我的理解.md`。
- **Demo 影片**（12-18 第一版 2:43）：講稿 `slides/影片講稿.md`（使用者確認）→ ① 本機聯盟版（Flash-Lite 公用 key）＋ `slides/video/record_site.py ask|chart|recap 資料夾`
  錄網站（CDP screencast；**screencast 只照 CSS 像素輸出，deviceScaleFactor 沒用 → 視窗 1920×1080＋整頁 CSS zoom 1.6**；
  zoom 下 Gradio 下拉清單位置被放大兩次 → `fix_dropdown` 除回去；長清單用鍵盤 ↓ 選；假游標要除 zoom）→
  ② `slides/video/build_video.py 錄影資料夾 [Colab 截圖]`：逐句 edge-tts（偶爾斷線，有重試）、旁白對齊錄影事件、AI 思考壓成 2.5 秒標「快轉」、
  簡報頁當段落卡、燒字幕、loudnorm → `slides/FantasyBaseball_demo.mp4`（不進 git）。第 8 段等使用者的 Colab 截圖再重做。
  **已上傳 YouTube（12-18，使用者）：https://youtu.be/1ci1KZ9vBNo**（第一版；第 8 段畫面是封面，沒有換 Colab 截圖）。
  錄影時 Flash-Lite 曾寫「Zack Wheeler 超前 Zack Wheeler」（同一人），數字核對抓不到 → 重錄（還沒加程式檢查）。

- **Colab notebook**：`FantasyBaseball_Final.ipynb` 由 `scripts/build_notebook.py` 產生（**改腳本再重產，不要手改 .ipynb**）。
  0 固定四行 → 1 安裝／clone／中文字型 → 2 算分與排名驗證 → 3 Groq 金鑰 → 4 戰報（顯示＋現場產生第 16 週）→ 5 ① agent
  → 6 ② 回測表＋撿人／交易回顧 → 7 加分分析 → 8 Gradio → 9 測試 → 10 生成式 AI 使用說明（待使用者補）。
  2026-11-14 本機模擬全部執行成功（390 秒、約 5.8 萬 tokens）。修掉：`fbb/charts.py` 強制 Agg 讓 notebook 圖不顯示 → 只在非 ipykernel 時用 Agg。
  目前 commit 的是**沒有輸出**的版本；老師公布格式後調整，再實際跑一次並附輸出。
- **⚠️ repo 目前是私人的**：Colab 第 1 節要 `git clone`，助教會下載不到。繳交前要使用者決定改公開或其他方式（要先問，不能自己改）。
- `docs/改良紀錄.md`：報告用的改良紀錄（資料層 9 個坑、戰報 v1～v15、agent 各輪、18 題測試題、回測、111 項測試）。
- 還沒做：「我的理解」（使用者本人回答，照 HW08 的問答方式）、簡報。

## 下一步

1. 戰報已測過：逆轉勝、平手、大敗、季軍戰、大勝、整週落後、開季 12 天、有明星賽空檔的 14 天週。批次已寫好，每天跑 8 篇把第 9～25 週補完，抽查幾篇。
2. ① 球員分析 agent 已用真的 Groq 測 3 輪（見上方改良紀錄）。下一步：使用者自己在 Gradio 試用找 bug；Gradio 介面實際點一輪（含圖表顯示）。
   ② 交易／撿人＋Planning 已用真的 Groq 測 2 輪（見改良紀錄）。待改：撿人題一題約 2.3 萬 tokens（my_roster、free_agents 資料量大，可精簡）。
   交易回顧、撿人回顧都已用真的 Groq 測過（第 6～9 輪）。
   問交易的建議問法（已告訴使用者）：回顧用「我在 8/9 拿 A 換 B」或「回顧 X 交易案」；假設用「如果第 N 週用 A 換 B」。
   也可以做「其他隊伍視角」的戰報（例如冠軍戰 Yunlin Bear vs 🚧in TSGH），目前「我方」的稱呼是寫死給 teamId 那隊的。
3. 依時程：12/08 起做 ① 球員分析（Tool Use＋RAG）、② 交易／撿人評估（Planning）；12/22 起回測與 Gradio；最後做 Colab notebook（讀快照、全部執行）、測試集、簡報。
4. 使用者想到的戰報點子要加進 `drag` 或 `highlights`（例如 0 安天數、救援失敗）。
