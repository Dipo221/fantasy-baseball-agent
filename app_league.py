"""Fantasy Baseball 軍師：聯盟版網站（給聯盟成員回顧 2026 球季）。

和 app.py（課程版）共用 fbb/ 核心，差別：
- 最上方選「我是哪一隊」：回答裡的「你」、戰報的「我方」都跟著這隊走（記在這個瀏覽器，下次打開還在）。
- AI 用每個人自己的模型和 API key：key 只放在這個分頁的輸入框裡，按按鈕時才跟著那一次請求送出，
  伺服器不儲存（不寫檔、不寫 log、不放環境變數）。不用 AI 的內容（排名、運氣、選秀、已產生的戰報）不需要 key。
- key 留空就用聯盟公用額度（fbb/shared.py：Gemini 3.8 Flash → Groq → Flash-Lite，全聯盟每天有次數上限）。
- 文字有複製、下載按鈕；圖有下載、全螢幕按鈕（互動圖右上角也能存成圖片）。
- 全站共用一組密碼：環境變數 LEAGUE_PASSWORD（Hugging Face 上放 Space Secrets）。帳號隨便填。

本機執行：LEAGUE_PASSWORD=自己設 .venv/bin/python app_league.py   → http://127.0.0.1:7861
"""
import hmac
import os
from pathlib import Path

import gradio as gr

from fbb import recap_store, shared
from fbb.examples import CATEGORIES, COUNTS, examples_for
from fbb.agent import run_agent_iter
from fbb.constants import MY_TEAM_ID, SEASON
from fbb.data import load_season
from fbb.llm import MODELS, model_label
from fbb.recap import STYLES
from fbb.session import LLMConfig, Session, use
from fbb.webui import fig_png, footer, steps_text, text_file

ROOT = Path(__file__).resolve().parent
ANIM_DIR = ROOT / "outputs" / "animations"
season = load_season()

TEAMS = sorted(season.teams, key=lambda t: season.teams[t]["playoff_seed"])
TEAM_CHOICES = [(season.team_name(t), t) for t in TEAMS]
MODEL_CHOICES = [(label, model) for label, model, _ in MODELS]
KEY_URL = {model: url for _, model, url in MODELS}

# 範例問題：分類、跟著選的隊伍換（fbb/examples.py；11-27 使用者要求，讓剛用的人知道能問什麼、知道會依自己的隊伍回答）

NEED_KEY = "這個功能要用 AI：請先打開上方的「🔑 AI 設定」，選模型並貼上你自己的 API key。"
SHARED_NOTE = (f"**沒有 key 也能用**：key 留空就用聯盟公用額度（{' → '.join(model_label(m) for m, _ in shared.CHAIN)}，"
               f"忙線或額度用完會自動換下一個）。全聯盟每天共 {shared.TOTAL} 次（問一題 1 次、產生戰報 {shared.RECAP_COST} 次）。"
               "貼上自己的 key 就用你選的模型、不受限制。\n\n"
               f"「Groq 約剩多少」是網站自己估的：Groq 每天上限約 {shared.GROQ_DAILY // 10_000} 萬 tokens、邊用邊回補"
               "（用完後每 7 分鐘左右回補 1,000），不會在固定時間歸零；網站重新啟動後會從滿的開始估，額度真的用完時會自動校正。\n\n"
               "用公用額度時，問題會送到 Google 或 Groq 產生回答；備用的免費方案，內容可能被拿去改進他們的產品。")


def _team(team):
    return int(team) if team not in (None, "") else MY_TEAM_ID


def _session(team, model, key):
    """聯盟版：回顧模式（球季已結束，回答寫「啟示」不寫操作建議）。key 留空 → 公用額度。"""
    key = (key or "").strip()
    return Session(team=_team(team), llm=LLMConfig(model, key) if key else shared.config(), retrospective=True)


def _take_shared(key, cost):
    """(是否用公用額度, 錯誤訊息)。有自己的 key 就不用；沒 key 又沒有公用額度、或今天用完了 → 錯誤訊息。"""
    if (key or "").strip():
        return False, ""
    if not shared.available():
        return False, NEED_KEY
    return shared.QUOTA.take(cost)


def _model_footer(usage, used_shared):
    lines = []
    if usage.get("model"):
        lines.append(f"模型：{model_label(usage['model'])}" + ("（聯盟公用額度）" if used_shared else ""))
    lines += [f"⚠️ {x}" for x in usage.get("fallbacks", [])]
    if used_shared:
        lines.append(f"公用額度：全聯盟今天還可以用 {shared.QUOTA.left()} 次")
    return "\n".join(lines)


# ---------- ①② 問軍師 ----------
# 思考中的小動畫（11-27 使用者：要明顯看得出 agent 還在想）：跳動的 ⚾＋閃爍的點點＋一行「正在做什麼」
TOOL_LABELS = {"find_player": "找球員", "fantasy_points": "聯盟分數", "luck_check": "Statcast 運氣", "compare_players": "球員比較",
               "explain_term": "名詞解釋", "weekly_chart": "畫走勢圖", "point_value": "計分規則", "free_agents": "自由球員",
               "player_outlook": "球員近況", "my_roster": "當時的陣容", "evaluate_trade": "試算交易", "review_trade": "回顧交易",
               "find_trades": "交易紀錄", "review_pickups": "撿人回顧", "team_leaders": "隊上得分王", "season_leaders": "積分排行",
               "compare_chart": "畫比較圖", "team_season": "隊伍整季成績", "draft_review": "競標選秀", "stat_leaders": "MLB 數據排行",
               "bench_report": "板凳與陣容", "plan": "規劃步驟"}


def thinking_html(steps):
    if not steps:
        doing = "理解問題、決定要查什麼"
    elif steps[-1]["kind"] == "finish":
        doing = "資料查好了，正在寫回答（寫完會再由程式核對數字）"
    else:
        req = steps[-1].get("request") or {}
        doing = f"第 {len(steps)} 步：剛查完「{TOOL_LABELS.get(req.get('tool'), req.get('tool') or '整理格式')}」，決定下一步"
    return ('<div class="thinking"><span class="ball">⚾</span><b>軍師思考中</b>'
            '<span class="dots"><i>.</i><i>.</i><i>.</i></span></div>'
            f'<div class="thinking-doing">{doing}</div>')


def ask(question, team, model, key):
    hidden = gr.update(visible=False)
    used_shared, err = _take_shared(key, 1)
    if err:
        yield err, "", "", hidden, hidden
        return
    chart_png, last_fig, done, spent = None, None, False, True
    yield thinking_html(None), "", "", hidden, hidden              # 一按下去就出現動畫（也把上一題的回答、圖清掉）
    try:
        for t in run_agent_iter(question, session=_session(team, model, key)):
            charts = t.get("charts") or []
            if charts and charts[-1] is not last_fig:              # 圖換了才重新存 PNG
                last_fig = charts[-1]
                chart_png = fig_png(last_fig, "chart.png")
            done = t["status"] == "完成" and bool(t["answer"])
            spent = t.get("tokens", 1) > 0                       # 程式直接回覆（例如拒絕嗆人）沒有呼叫模型，不扣次數
            dl = gr.update(visible=True, value=text_file(f"# 問題\n{question}\n\n# 軍師的回答\n{t['answer']}\n", "answer.md")) \
                if done else hidden
            chart = gr.update(value=chart_png, visible=True) if chart_png else hidden     # 有圖才出現（手機上不佔空間）
            running = t["status"].startswith("執行中")
            foot = "" if running else "\n".join(x for x in (footer(t), _model_footer(t.get("usage", {}), used_shared)) if x)
            text = t["answer"] if done else thinking_html(t["steps"]) if running else (t["answer"] or f"⚠️ {t['status']}")
            yield text, steps_text(t), foot, chart, dl
    finally:
        if used_shared and (not done or not spent):                            # 沒有產生回答（出錯、關掉分頁）→ 次數還回去
            shared.QUOTA.refund(1)


# ---------- ③ 對戰戰報：週次 → 對戰 → 視角（中立／某隊）× 風格；每次產生都存成新版本，大家共用 ----------
STYLE_CHOICES = [(label, key) for key, (label, _) in STYLES.items()]
REG_WEEKS = season.league["regular_season_weeks"]
HIDDEN = gr.update(visible=False)


def week_options():
    return [(f"第 {w} 週（{'例行賽' if w <= REG_WEEKS else '季後賽'}）", w) for w in sorted(season.weeks)]


def _matches(week):
    """這週的對戰 [(主隊, 客隊, 主隊分數, 客隊分數)]（輪空的不算）。"""
    return [(m["home"], m["away"], m["home_points"], m["away_points"]) for m in season.league["schedule"]
            if m["week"] == int(week) and m["home"] is not None and m["away"] is not None]


def match_options(week, me):
    """這週的對戰選單，「我是哪一隊」那場排第一（預設選它）。"""
    ms = sorted(_matches(week), key=lambda m: _team(me) not in m[:2])
    return [(f"{season.team_name(a)} {pa:g} : {pb:g} {season.team_name(b)}", f"{a}-{b}") for a, b, pa, pb in ms]


def _ab(match):
    a, b = map(int, str(match).split("-"))
    return a, b


def persp_options(match):
    """視角選項的值固定是 neutral／a／b（這場的第一、二隊），只有顯示的隊名會變：
    Gradio 會檢查選到的值在不在「一開始的」選項裡，值跟著對戰變的話換週之後會被擋下。"""
    a, b = _ab(match)
    return [("中立", "neutral"), (season.team_name(a), "a"), (season.team_name(b), "b")]


def _persp(p, match):
    """neutral／a／b → "neutral" 或隊伍編號。"""
    if p in ("a", "b"):
        return _ab(match)[0 if p == "a" else 1]
    return "neutral"


def on_week(week, me):
    opts = match_options(week, me)
    return gr.update(choices=opts, value=opts[0][1] if opts else None)


def on_match(match):
    return gr.update(choices=persp_options(match), value="neutral") if match else gr.update(choices=[], value=None)


def show_recap(week, match, persp, style, version=None):
    """(戰報, 圖, 說明, 下載, 版本選單, 產生按鈕)。"""
    from fbb.charts import matchup_chart
    if not match:
        return "這週沒有對戰。", HIDDEN, "", HIDDEN, gr.update(choices=[], value=None, visible=False), gr.update()
    a, b = _ab(match)
    p = _persp(persp, match)
    vs = recap_store.versions(week, a, b, p, style)
    if not vs:
        return ("這個組合還沒有戰報。可以按最下面的「產生這篇戰報」（約 1 分鐘；沒有 key 會用聯盟公用額度），"
                "產生後大家都看得到。", HIDDEN, "", HIDDEN, gr.update(choices=[], value=None, visible=False),
                gr.update(value="產生這篇戰報"))
    chosen = version if version in [v["path"] for v in vs] else vs[0]["path"]
    r = recap_store.load(chosen)
    label = next(v["label"] for v in vs if v["path"] == chosen)
    who = "中立" if p == "neutral" else f"{season.team_name(p)} 視角"
    checks = "全部通過 ✅" if not r.get("final_program_notes") else "⚠️ " + "；".join(r["final_program_notes"])
    info = f"{who}｜{STYLES[style][0]}｜{label}｜程式核對：{checks}"
    md = text_file(r["final"] + "\n", f"recap_w{int(week):02d}_{a}v{b}.md")
    png = fig_png(matchup_chart(r["facts"], neutral=p == "neutral"), f"recap_w{int(week):02d}.png")
    return (r["final"], gr.update(value=png, visible=True), info, gr.update(visible=True, value=md),
            gr.update(choices=[(v["label"], v["path"]) for v in vs], value=chosen, visible=len(vs) > 1,
                      label=f"版本（共 {len(vs)} 個，預設最新）"),
            gr.update(value="再產生一個新版本（舊的會保留）"))


def generate_recap(week, match, persp, style, nickname, model, key):
    from fbb.recap import write_recap
    if not match:
        return "這週沒有對戰。", HIDDEN, "", HIDDEN, gr.update(), gr.update()
    used_shared, err = _take_shared(key, shared.RECAP_COST)
    if err:
        return err, HIDDEN, "", HIDDEN, gr.update(), gr.update()
    a, b = _ab(match)
    p = _persp(persp, match)
    tid = a if p == "neutral" else p                       # 中立視角：事實以主隊為 team_a
    s = _session(tid, model, key)
    try:
        with use(s):
            r = write_recap(season, int(week), tid, log=lambda m: None, neutral=p == "neutral", style=style)
    except (RuntimeError, ValueError) as exc:
        if used_shared:
            shared.QUOTA.refund(shared.RECAP_COST)
        return f"產生失敗：{exc}", HIDDEN, "", HIDDEN, gr.update(), gr.update()
    actual = s.usage.get("model", model)                   # 公用額度可能換過模型
    rec = recap_store.save(r, week, a, b, p, style, model_label(actual) + ("（公用額度）" if used_shared else ""), nickname)
    return show_recap(week, match, persp, style, rec["path"])


# ---------- ④ 排名、⑤ 運氣、⑥ 選秀（不用 AI） ----------
def show_standings(team):
    from fbb.charts import standings_bump_chart
    from fbb.standings import final_table_markdown, team_story
    t = _team(team)
    return fig_png(standings_bump_chart(t), "standings.png"), team_story(t), final_table_markdown(t)


def make_animation(team):
    """排名動畫：產生過的就直接用（上線前會先把 12 隊都產生好）。"""
    from fbb.charts import standings_animation
    ANIM_DIR.mkdir(parents=True, exist_ok=True)
    path = ANIM_DIR / f"standings_t{_team(team)}.gif"
    if not path.exists():
        standings_animation(_team(team), str(path))
    return gr.update(value=str(path), visible=True)


def show_luck(team, me):
    """team：要看哪一隊；me：使用者自己是哪一隊（文字裡的「你」）。"""
    from fbb.charts import luck_scatter, running_luck_chart, schedule_swap_heatmap
    from fbb.luck import beats_table_markdown, luck_story
    t = _team(team)
    with use(Session(team=_team(me))):
        story = luck_story(t)
    return (story, fig_png(luck_scatter(t), "luck.png"), fig_png(running_luck_chart(t), "luck_by_week.png"),
            fig_png(schedule_swap_heatmap(t), "schedule_swap.png"), beats_table_markdown())


def show_draft(team, mode):
    from fbb.draft import (comeback_summary, draft_board_markdown, league_draft_table_markdown, team_summary,
                           tier_takeaways, trend)
    from fbb.draft_charts import draft_scatter, draft_vs_final_slope, price_tier_strip, score_sources_bar
    t = int(team) or None if team not in (None, "") else None
    if t is None and mode == "team":
        mode = "league"
    head = (team_summary(t) if t else
            f"全聯盟 276 位、總成交 $3330。成交價只能解釋約 {trend()['r2'] * 100:.0f}% 的分數差異（R²={trend()['r2']}），受傷、爆發讓競標很像在賭。")
    return (head, draft_scatter(t, mode, mobile=True), draft_board_markdown(t) if t else "（請選一隊）",
            league_draft_table_markdown(), comeback_summary(t) if t else "選一隊就會用藍色標出來。",
            draft_vs_final_slope(t, mobile=True), score_sources_bar(t, mobile=True),
            tier_takeaways() + "\n\n（選了隊伍的話，這隊的球員會加黑框。地雷：整季 < 150 分；大爆發：≥ 400 分）",
            price_tier_strip(t, mobile=True))


# ---------- 版面 ----------
IMG = dict(type="filepath", buttons=["download", "fullscreen"], show_label=False, interactive=False)
# 手機版面（大多數人用手機看）：複製按鈕浮在文字右上角，第一行留位置，不然會蓋住戰報標題
CSS = """
.with-copy .md > :first-child { padding-right: 2.8em; }
/* 表格（選秀板、各隊競標成績、最終戰績、惜敗險勝）：手機上欄位太多，原本會被壓到一個字一行 →
   每格不換行，整張表在框框裡左右滑 */
/* 思考中的動畫 */
.thinking { display: flex; align-items: center; gap: 8px; font-size: 1.05em; padding-top: 6px; }
.thinking .ball { display: inline-block; font-size: 1.3em; animation: fbb-bounce 0.55s ease-in-out infinite alternate; }
.thinking .dots i { font-style: normal; font-weight: bold; animation: fbb-blink 1.2s infinite; }
.thinking .dots i:nth-child(2) { animation-delay: 0.2s; }
.thinking .dots i:nth-child(3) { animation-delay: 0.4s; }
.thinking-doing { font-size: 0.85em; opacity: 0.75; margin: 2px 0 6px 2.1em; }
@keyframes fbb-bounce { from { transform: translateY(2px) rotate(0deg); } to { transform: translateY(-7px) rotate(200deg); } }
@keyframes fbb-blink { 0%, 100% { opacity: 0.15; } 50% { opacity: 1; } }
/* 範例問題：類別是一排可以左右滑的標籤；題目按鈕靠左、可以換行 */
/* 11-27 使用者：「範例問題」那行可以上下滑 → Gradio 的區塊預設 overflow: auto，文字比框高一點就能捲；標籤列只准左右滑 */
.example-head { font-size: 0.9em; overflow: visible !important; }
.chip-row { flex-wrap: nowrap !important; overflow-x: auto !important; overflow-y: hidden !important; gap: 6px !important;
            padding-bottom: 4px; scrollbar-width: thin; }
.chip-row > * { flex: 0 0 auto !important; }
.chip { white-space: nowrap !important; border-radius: 999px !important; padding: 4px 12px !important; }
.example-list { gap: 6px !important; }
.example-btn { justify-content: flex-start !important; text-align: left !important; white-space: normal !important; height: auto !important; }
.prose table { display: block; overflow-x: auto; -webkit-overflow-scrolling: touch; }
.prose table th, .prose table td { white-space: nowrap; word-break: keep-all; }
@media (max-width: 640px) { .prose table th, .prose table td { padding: 6px 9px; } }   /* 手機上格子留白小一點，一次看到更多欄 */
"""

# 11-27 使用者：手機上點選單會跳出鍵盤（Gradio 的下拉選單是可以打字篩選的輸入框）。大部分選單用 filterable=False 關掉；
# 「對戰」「版本」的選項會跟著週次換，Gradio 規定要 allow_custom_value＝一定可以打字 → 用這段把所有選單的輸入框設成不叫出鍵盤
NO_KEYBOARD_JS = """<script>
(() => {
  const fix = () => document.querySelectorAll('.wrap-inner input, input[role="listbox"], .dropdown input').forEach(el => {
    if (el.getAttribute('inputmode') !== 'none') { el.setAttribute('inputmode', 'none'); el.setAttribute('readonly', ''); }
  });
  new MutationObserver(fix).observe(document.documentElement, {childList: true, subtree: true});
  document.addEventListener('DOMContentLoaded', fix);
})();
</script>"""

with gr.Blocks(title="Fantasy Baseball 軍師｜聯盟版", delete_cache=(3600, 86400)) as demo:
    gr.Markdown(f"# ⚾ Fantasy Baseball 軍師\n{season.league['name']}　{SEASON} 球季回顧")
    team = gr.Dropdown(TEAM_CHOICES, value=MY_TEAM_ID, label="我是哪一隊（記在這個瀏覽器）", filterable=False)
    saved_team = gr.BrowserState(None, storage_key="fbb_league_team")
    with gr.Accordion("🔑 AI 設定（選填）" if shared.available() else "🔑 AI 設定（問軍師、產生戰報才需要）", open=False):
        if shared.available():
            gr.Markdown(SHARED_NOTE)
        model = gr.Dropdown(MODEL_CHOICES, value=MODEL_CHOICES[0][1], label="模型（貼自己的 key 時才用得到）", filterable=False)
        key = gr.Textbox(type="password", label="你的 API key（選填）" if shared.available() else "你的 API key",
                         placeholder="貼上 key：只留在這個分頁，按按鈕時才送出，伺服器不會儲存；關掉分頁就消失")
        key_help = gr.Markdown(f"還沒有 key？到 {KEY_URL[MODEL_CHOICES[0][1]]} 申請。")
        model.change(lambda m: f"還沒有 key？到 {KEY_URL[m]} 申請。", model, key_help)

    with gr.Tab("問軍師"):
        q = gr.Textbox(label="問題", placeholder="例如：我這季撿人撿得好不好？", lines=2)
        btn = gr.Button("問軍師", variant="primary", elem_id="ask-btn")
        ask_status = gr.Markdown(shared.status_line())
        # 範例問題（11-27 使用者：直排的類別太長，問完要滑很遠才看到回答）→ 類別是一排可以左右滑的標籤，
        # 點了才展開那類的題目、一次只開一類，點同一個標籤或選了題目就收起來
        gr.Markdown("📋 範例問題（左右滑選類別 →）", elem_classes="example-head")
        open_cat = gr.State(None)
        with gr.Row(elem_classes="chip-row"):
            chips = [gr.Button(cat, size="sm", variant="secondary", scale=0, min_width=0, elem_classes="chip") for cat in CATEGORIES]
        with gr.Column(visible=False, elem_classes="example-list") as ex_list:
            ex_btns = [gr.Button("", size="sm", variant="secondary", elem_classes="example-btn", visible=False)
                       for _ in range(max(COUNTS.values()))]
        ans = gr.Markdown(buttons=["copy"], elem_classes="with-copy")
        ans_dl = gr.DownloadButton("下載回答（.md）", visible=False, size="sm")
        chart = gr.Image(label="圖表", visible=False, **IMG)
        with gr.Accordion("Agent 每一步做了什麼", open=False):
            steps = gr.Textbox(lines=12, show_label=False)
        foot = gr.Markdown(line_breaks=True)                     # 頁尾每一行分開（停止原因、數字核對、模型、公用額度）
        for trigger in (btn.click, q.submit):
            trigger(ask, [q, team, model, key], [ans, steps, foot, chart, ans_dl], concurrency_limit=4,
                    show_progress="hidden").then(                 # 不用 Gradio 的橘色進度條（會壓到下面的框），改用自己的動畫
                shared.status_line, None, ask_status)

    with gr.Tab("戰報"):
        first_matches = match_options(1, MY_TEAM_ID)
        wk = gr.Dropdown(week_options(), value=1, label="週次", filterable=False)
        # allow_custom_value：選項會跟著週次換（Gradio 預設只認一開始的選項）
        match = gr.Dropdown(first_matches, value=first_matches[0][1], label="對戰（你這隊的那場排第一）", allow_custom_value=True)
        persp = gr.Radio(persp_options(first_matches[0][1]), value="neutral", label="視角")
        style = gr.Radio(STYLE_CHOICES, value="news", label="風格")
        version = gr.Dropdown([], label="版本", visible=False, allow_custom_value=True)
        recap_info = gr.Markdown()
        recap = gr.Markdown(buttons=["copy"], elem_classes="with-copy")
        recap_dl = gr.DownloadButton("下載戰報（.md）", visible=False, size="sm")
        recap_chart = gr.Image(label="每日得分與累計分差", visible=False, **IMG)
        gr.Markdown("<small>產生的戰報會存成新版本（不會蓋掉舊的），全聯盟都看得到。</small>")
        nick = gr.Textbox(label="署名（選填）", placeholder="例如你的暱稱，最多 20 字", max_length=20)
        gen_btn = gr.Button("產生這篇戰報", size="sm")
        recap_status = gr.Markdown(shared.status_line())
        recap_ins = [wk, match, persp, style]
        recap_outs = [recap, recap_chart, recap_info, recap_dl, version, gen_btn]
        # .input 只在使用者自己改的時候觸發；程式改選單時用 .then 接下去，才不會連環觸發
        wk.input(on_week, [wk, team], match).then(on_match, match, persp).then(show_recap, recap_ins, recap_outs)
        match.input(on_match, match, persp).then(show_recap, recap_ins, recap_outs)
        persp.input(show_recap, recap_ins, recap_outs)
        style.input(show_recap, recap_ins, recap_outs)
        version.input(show_recap, recap_ins + [version], recap_outs)
        gen_btn.click(generate_recap, recap_ins + [nick, model, key], recap_outs, concurrency_limit=4).then(
            shared.status_line, None, recap_status)

    with gr.Tab("排名"):
        team_pick = gr.Dropdown(TEAM_CHOICES, value=MY_TEAM_ID, label="要看哪一隊（其他隊會變成灰色）", filterable=False)
        bump = gr.Image(label="例行賽每週排名", **IMG)
        anim_btn = gr.Button("▶ 播放排名變化動畫")
        anim = gr.Image(label="排名變化動畫", visible=False, **IMG)
        story = gr.Markdown()
        with gr.Accordion("例行賽最終戰績（表格可以左右滑）", open=False):
            table = gr.Markdown()
        team_pick.change(show_standings, team_pick, [bump, story, table])
        team_pick.change(lambda _: gr.update(visible=False), team_pick, anim)
        anim_btn.click(make_animation, team_pick, anim)

    with gr.Tab("運氣"):
        gr.Markdown("期望勝場：每週拿分數跟全聯盟另外 11 隊比，贏幾隊就算幾成勝場，代表實力。運氣 ＝ 實際勝場 − 期望勝場（和局算半勝）。")
        luck_pick = gr.Dropdown(TEAM_CHOICES, value=MY_TEAM_ID, label="要看哪一隊", filterable=False)
        luck_text = gr.Markdown()
        luck_sc = gr.Image(label="運氣 vs 實力", **IMG)
        luck_run = gr.Image(label="逐週累計運氣", **IMG)
        luck_hm = gr.Image(label="換賽程矩陣", **IMG)
        with gr.Accordion("全聯盟惜敗／險勝紀錄（表格可以左右滑）", open=False):
            luck_tbl = gr.Markdown()
        luck_outs = [luck_text, luck_sc, luck_run, luck_hm, luck_tbl]
        luck_pick.change(show_luck, [luck_pick, team], luck_outs)

    with gr.Tab("選秀"):
        gr.Markdown("這個聯盟是競標選秀（每隊 $280）。虛線是「這個價錢的預期分數」（用全聯盟 276 筆成交擬合），"
                    "點在虛線以上 = 超值、以下 = 買貴。點一下（手機）或滑過（電腦）可以看是誰；圖右上角可以存成圖片。")
        with gr.Row():
            # min_width：手機上放不下兩個並排就自動換行（不然隊名會被切掉），電腦上照樣並排
            draft_pick = gr.Dropdown([("全聯盟（不強調）", 0)] + TEAM_CHOICES, value=MY_TEAM_ID, label="隊伍", min_width=260, filterable=False)
            draft_mode = gr.Radio([("全聯盟 276 位", "league"), ("只看這隊（頭像）", "team")], value="league", label="顯示",
                                  min_width=260)
        draft_text = gr.Markdown()
        gr.Markdown("**成交價 vs 整季分數**（虛線以上 = 超值，以下 = 買貴）")
        draft_plot = gr.Plot(label="成交價 vs 整季分數", show_label=False)
        with gr.Accordion("這隊的選秀板（表格可以左右滑）", open=False):
            draft_board = gr.Markdown()
        gr.Markdown("### 競標做得好，最後就會贏嗎？")
        comeback_text = gr.Markdown()
        gr.Markdown("**翻身圖**：左邊是競標排名（超值分數），右邊是最終名次（含季後賽）")
        slope_plot = gr.Plot(label="翻身圖：競標排名 → 最終名次", show_label=False)
        gr.Markdown("**分數從哪裡來**：例行賽先發分數，依球員是競標買的、撿來的、還是交易來的拆開（依最終名次排列）")
        sources_plot = gr.Plot(label="分數從哪裡來", show_label=False)
        with gr.Accordion("各隊競標成績（和最終名次對照；表格可以左右滑）", open=False):
            draft_league = gr.Markdown()
        gr.Markdown("### 錢該花在哪裡？")
        tier_text = gr.Markdown()
        gr.Markdown("**各價位的整季分數分佈**（每點一位球員；藍 = 打者、橘 = 投手；黑線 = 中位數）")
        tier_plot = gr.Plot(label="各價位的整季分數分佈", show_label=False)
        draft_outs = [draft_text, draft_plot, draft_board, draft_league, comeback_text, slope_plot, sources_plot,
                      tier_text, tier_plot]
        for comp in (draft_pick, draft_mode):
            comp.change(show_draft, [draft_pick, draft_mode], draft_outs)

    gr.Markdown("<small>數字都由 Python 依聯盟計分規則計算，AI 只負責選工具和寫成人話。"
                "資料：ESPN 聯盟 2026 快照、MLB Stats API、Baseball Savant。API key 只用在你按下按鈕的那一次請求，不會被儲存。</small>")

    # 「我是哪一隊」：記在瀏覽器；換隊時，戰報的週次和各分頁的隊伍跟著換
    def restore_team(saved):
        return saved if saved in TEAMS else MY_TEAM_ID

    def on_team(t, week):
        return t, on_week(week, t), t, t, t

    demo.load(restore_team, saved_team, team)
    # 範例問題的標籤：點了展開那類（換成這隊的題目）、再點一次收起；選了題目就帶入問題框並收起；換隊時收起
    def _examples(cat, team_id):
        qs = examples_for(team_id)[cat] if cat else []
        return ([cat, gr.update(visible=bool(cat))]
                + [gr.update(variant="primary" if c == cat else "secondary") for c in CATEGORIES]
                + [gr.update(value=qs[i], visible=True) if i < len(qs) else gr.update(visible=False) for i in range(len(ex_btns))])

    ex_outs = [open_cat, ex_list, *chips, *ex_btns]
    for chip, cat in zip(chips, CATEGORIES):
        chip.click(lambda cur, t, cat=cat: _examples(None if cur == cat else cat, t), [open_cat, team], ex_outs, show_progress="hidden")
    for b in ex_btns:
        b.click(lambda v, t: [v] + _examples(None, t), [b, team], [q, *ex_outs], show_progress="hidden")
    team.change(lambda t: _examples(None, t), team, ex_outs, show_progress="hidden")
    team.change(on_team, [team, wk], [saved_team, match, team_pick, luck_pick, draft_pick]).then(
        on_match, match, persp).then(show_recap, recap_ins, recap_outs)
    demo.load(show_standings, team_pick, [bump, story, table])
    demo.load(show_luck, [luck_pick, team], luck_outs)
    demo.load(show_recap, recap_ins, recap_outs)
    demo.load(show_draft, [draft_pick, draft_mode], draft_outs)
    demo.load(lambda: (shared.status_line(),) * 2, None, [ask_status, recap_status])   # 每次打開頁面重新估


PASSWORD = os.environ.get("LEAGUE_PASSWORD", "")


def check_login(username, password):
    """全聯盟共用一組密碼，帳號隨便填。用 compare_digest 比對（不讓人用回應時間猜密碼）。"""
    return bool(PASSWORD) and hmac.compare_digest((password or "").encode(), PASSWORD.encode())


if __name__ == "__main__":
    if not PASSWORD:
        if os.environ.get("SPACE_ID"):                       # 在 Hugging Face 上沒設密碼 → 不准啟動
            raise SystemExit("沒有設定 LEAGUE_PASSWORD（Space Secrets），為了保護聯盟資料，不啟動。")
        print("⚠️ 沒有設定 LEAGUE_PASSWORD：本機測試模式，不需要密碼。")
    if os.environ.get("SPACE_ID"):
        # 名詞解釋的向量模型第一次要下載約 1.5 GB：開站時先載入，第一個問名詞的人才不用等。
        # ZeroGPU 一定要在 launch 之前載入完（平台開站時打包放在 "cuda" 的權重）；其他硬體放背景就好
        import threading
        from fbb import rag
        warm = lambda: (rag._model(), rag._index())
        warm() if rag.ZERO_GPU else threading.Thread(target=warm, daemon=True).start()
    demo.queue(default_concurrency_limit=8)
    demo.launch(auth=check_login if PASSWORD else None, css=CSS, head=NO_KEYBOARD_JS,
                auth_message="Fantasy Baseball 軍師（聯盟版）：帳號隨便填（例如你的隊名），密碼請問聯盟管理員。",
                # 本機用 7861（課程版 app.py 用 7860）；Hugging Face 上一定要 7860（None = Gradio 預設），不然一直卡在「啟動中」
                server_port=None if os.environ.get("GRADIO_SERVER_PORT") or os.environ.get("SPACE_ID") else 7861,
                ssr_mode=False,          # Space 預設開 SSR（多一層 Node 代理）；本機測試都沒開，線上保持一樣
                footer_links=["gradio", "settings"],
                # 程式和原始資料不能用網址直接下載（網站只給畫好的圖和文字）；多一層保護，主要還是靠密碼
                blocked_paths=[str(ROOT / p) for p in ("fbb", "data", "cache_raw", "app_league.py", "outputs/season2026",
                                                       "outputs/league")],
                run_history=False)       # Gradio 6 預設會把每次的輸入存在瀏覽器（可能包含 API key）→ 關掉
