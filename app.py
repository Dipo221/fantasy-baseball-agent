"""Fantasy Baseball 軍師：Gradio 介面。

本機執行：GROQ_API_KEY="$(cat .groq_key)" .venv/bin/python app.py   → 瀏覽器打開 http://127.0.0.1:7860
分頁：①② 球員分析＋交易撿人（Agent：Tool Use＋RAG＋Planning）　③ 對戰戰報（讀已產生的戰報；可重新產生）
　　　④ 聯盟排名走勢（含動畫）　⑤ 運氣分析　⑥ 競標選秀（Plotly 互動圖）
"""
import json
from pathlib import Path

import gradio as gr

from fbb.agent import run_agent_iter
from fbb.charts import matchup_chart
from fbb.constants import MY_TEAM_ID, SEASON
from fbb.data import load_season

ROOT = Path(__file__).resolve().parent
RECAPS = ROOT / "outputs" / f"season{SEASON}"
season = load_season()

EXAMPLES = ["Bobby Witt Jr. 今年是不是運氣不好？", "Zack Wheeler 下半季表現怎麼樣？畫個走勢圖",
            "比較 Kyle Stowers 和 Jonathan Aranda 下半季誰比較值得留", "xwOBA 是什麼？跟 wOBA 差在哪？",
            "我們聯盟一支全壘打值幾分？", "回到第 18 週，我該撿哪個投手？",
            "第 16 週如果我用 Jonathan Aranda 和 Kyle Stowers 換 Bobby Witt Jr.，划算嗎？",
            "回顧Zack Wheeler交易案", "我這季撿人撿得好不好？", "我最後悔放掉誰？"]


def format_step(step):
    req = step["request"]
    if req is None:
        return f"第 {step['step']} 步｜模型輸出格式不對，下一步讓它修正"
    head = f"第 {step['step']} 步｜{req['tool']}　{json.dumps(req['arguments'], ensure_ascii=False)}"
    if req["why"]:
        head += f"\n　理由：{req['why']}"
    if step["kind"] == "plan":
        return f"第 {step['step']} 步｜📋 Planning：先列計畫\n　" + "\n　".join(step["result"]["plan"])
    if step["kind"] == "finish":
        return head + "\n　→ 資料夠了，交給回答階段"
    r = step["result"] or {}
    if step["kind"] == "tool" and r.get("ok") is False:
        return head + f"\n　Python：失敗（{r.get('error', '')}）"
    return head + "\n　Python：完成"


def ask(question):
    for t in run_agent_iter(question):
        steps = "\n\n".join(format_step(s) for s in t["steps"])
        foot = []
        if t["status"] == "完成":
            foot.append(f"停止原因：{t['stop_reason']}｜本題用了 {t.get('tokens', 0):,} tokens")
            foot.append("數字核對：" + ("全部數字都查得到來源 ✅" if not t["unchecked_numbers"] else
                                      f"⚠️ 這些數字在工具結果裡找不到，請小心：{'、'.join(t['unchecked_numbers'])}"))
        else:
            foot.append(t["status"])
        charts = t.get("charts") or []
        yield t["answer"] or "（思考中…）", steps, "\n".join(foot), (charts[-1] if charts else None)


def week_choices():
    out = []
    for w in sorted(season.weeks):
        opp, m = season.matchup(w, MY_TEAM_ID)
        if opp is None:
            continue
        me, op = ("home", "away") if m["home"] == MY_TEAM_ID else ("away", "home")
        out.append((f"第 {w} 週　{m[me + '_points']:g} : {m[op + '_points']:g}　{season.team_name(opp)}", w))
    return out


def show_recap(week):
    p = RECAPS / f"w{int(week):02d}_t{MY_TEAM_ID}.json"
    if not p.exists():
        return "這一週的戰報還沒產生，可以按「重新產生」。", None, ""
    r = json.loads(p.read_text(encoding="utf-8"))
    info = f"版本 {r.get('version', '?')}｜產生時用了 {r.get('tokens', 0):,} tokens｜程式核對：" + \
           ("全部通過 ✅" if not r["final_program_notes"] else "⚠️ " + "；".join(r["final_program_notes"]))
    return r["final"], matchup_chart(r["facts"]), info


def regenerate(week):
    from fbb.recap import write_recap
    r = write_recap(season, int(week), MY_TEAM_ID, log=lambda m: None)
    info = f"剛產生｜用了 {r['tokens']:,} tokens｜程式核對：" + \
           ("全部通過 ✅" if not r["final_program_notes"] else "⚠️ " + "；".join(r["final_program_notes"]))
    return r["final"], matchup_chart(r["facts"]), info


ANIM_DIR = ROOT / "outputs" / "animations"


def make_animation(team_id):
    """排名動畫：產生過的就直接用（存在 outputs/animations/，不上傳 GitHub）。"""
    from fbb.charts import standings_animation
    ANIM_DIR.mkdir(parents=True, exist_ok=True)
    path = ANIM_DIR / f"standings_t{int(team_id)}.gif"
    if not path.exists():
        standings_animation(int(team_id), str(path))
    return gr.update(value=str(path), visible=True)


def show_draft(team_id, mode):
    from fbb.draft import draft_board_markdown, league_draft_table_markdown, team_summary, trend
    from fbb.draft_charts import draft_scatter
    t = int(team_id) or None
    if t is None and mode == "team":
        mode = "league"
    head = (team_summary(t) if t else
            f"全聯盟 276 位、總成交 $3330。成交價只能解釋約 {trend()['r2'] * 100:.0f}% 的分數差異（R²={trend()['r2']}），受傷、爆發讓競標很像在賭。")
    from fbb.draft import comeback_summary, tier_takeaways
    from fbb.draft_charts import draft_vs_final_slope, price_tier_strip, score_sources_bar
    return (head, draft_scatter(t, mode), draft_board_markdown(t) if t else "（請選一隊）", league_draft_table_markdown(),
            comeback_summary(t) if t else "選一隊就會用藍色標出來。", draft_vs_final_slope(t), score_sources_bar(t),
            tier_takeaways() + "\n\n（選了隊伍的話，這隊的球員會加黑框。地雷：整季 < 150 分；大爆發：≥ 400 分）",
            price_tier_strip(t))


def show_luck(team_id):
    from fbb.charts import luck_scatter, running_luck_chart, schedule_swap_heatmap
    from fbb.luck import beats_table_markdown, luck_story
    t = int(team_id)
    return luck_story(t), luck_scatter(t), running_luck_chart(t), schedule_swap_heatmap(t), beats_table_markdown()


def show_standings(team_id):
    from fbb.charts import standings_bump_chart
    from fbb.standings import final_table_markdown, team_story
    return standings_bump_chart(int(team_id)), team_story(int(team_id)), final_table_markdown(int(team_id))


with gr.Blocks(title="Fantasy Baseball 軍師") as demo:
    gr.Markdown(f"# ⚾ Fantasy Baseball 軍師\n{season.league['name']}（{SEASON} 球季，ESPN H2H 積分制）。"
                "數字都由 Python 依聯盟計分規則計算，AI 只負責選工具和寫成人話。")
    with gr.Tab("①② 球員分析／交易撿人"):
        q = gr.Textbox(label="問題", placeholder="例如：Bobby Witt Jr. 今年是不是運氣不好？", lines=2)
        gr.Examples(EXAMPLES, inputs=q)
        btn = gr.Button("問軍師", variant="primary")
        ans = gr.Markdown()
        chart = gr.Plot(label="圖表", show_label=False)
        with gr.Accordion("Agent 每一步做了什麼", open=False):
            steps = gr.Textbox(lines=12, show_label=False)
        foot = gr.Markdown()
        btn.click(ask, q, [ans, steps, foot, chart])
        q.submit(ask, q, [ans, steps, foot, chart])
    with gr.Tab("③ 對戰戰報"):
        choices = week_choices()
        wk = gr.Dropdown(choices, value=choices[0][1], label="對戰週（我方 : 對手）")
        with gr.Row():
            show = gr.Button("看戰報", variant="primary")
            again = gr.Button("重新產生（會用掉約 2 萬 tokens）")
        recap = gr.Markdown()
        recap_chart = gr.Plot(label="每日得分與累計分差", show_label=False)
        recap_info = gr.Markdown()
        show.click(show_recap, wk, [recap, recap_chart, recap_info])
        wk.change(show_recap, wk, [recap, recap_chart, recap_info])
        again.click(regenerate, wk, [recap, recap_chart, recap_info])
    with gr.Tab("④ 聯盟排名走勢"):
        team_choices = [(season.team_name(t), t) for t in sorted(season.teams, key=lambda t: season.teams[t]["playoff_seed"])]
        team_pick = gr.Dropdown(team_choices, value=MY_TEAM_ID, label="要看哪一隊（其他隊會變成灰色）")
        bump = gr.Plot(label="例行賽每週排名", show_label=False)
        with gr.Row():
            anim_btn = gr.Button("▶ 播放動畫（第一次產生約 30 秒）")
        anim = gr.Image(label="排名變化動畫", type="filepath", visible=False)
        story = gr.Markdown()
        with gr.Accordion("例行賽最終戰績", open=False):
            table = gr.Markdown()
        team_pick.change(show_standings, team_pick, [bump, story, table])
        team_pick.change(lambda _: gr.update(visible=False), team_pick, anim)
        anim_btn.click(make_animation, team_pick, anim)
    with gr.Tab("⑤ 運氣分析"):
        gr.Markdown("期望勝場：每週拿分數跟全聯盟另外 11 隊比，贏幾隊就算幾成勝場，代表實力。運氣 ＝ 實際勝場 − 期望勝場（和局算半勝）。")
        luck_pick = gr.Dropdown(team_choices, value=MY_TEAM_ID, label="要看哪一隊")
        luck_text = gr.Markdown()
        luck_sc = gr.Plot(label="運氣 vs 實力", show_label=False)
        luck_run = gr.Plot(label="逐週累計運氣", show_label=False)
        luck_hm = gr.Plot(label="換賽程矩陣", show_label=False)
        with gr.Accordion("全聯盟慘輸／偷贏紀錄", open=False):
            luck_tbl = gr.Markdown()
        luck_pick.change(show_luck, luck_pick, [luck_text, luck_sc, luck_run, luck_hm, luck_tbl])
    with gr.Tab("⑥ 競標選秀"):
        gr.Markdown("這個聯盟是競標選秀（每隊 $280）。虛線是「這個價錢的預期分數」（用全聯盟 276 筆成交擬合），"
                    "點在虛線以上 = 超值、以下 = 買貴。滑鼠移到點上可以看是誰。")
        with gr.Row():
            draft_pick = gr.Dropdown([("全聯盟（不強調）", 0)] + team_choices, value=MY_TEAM_ID, label="隊伍")
            draft_mode = gr.Radio([("全聯盟 276 位", "league"), ("只看這隊（頭像）", "team")], value="league", label="顯示")
        draft_text = gr.Markdown()
        draft_plot = gr.Plot(label="成交價 vs 整季分數", show_label=False)
        with gr.Accordion("這隊的選秀板", open=False):
            draft_board = gr.Markdown()
        gr.Markdown("### 競標做得好，最後就會贏嗎？")
        comeback_text = gr.Markdown()
        slope_plot = gr.Plot(label="翻身圖：競標排名 → 最終名次", show_label=False)
        sources_plot = gr.Plot(label="分數從哪裡來", show_label=False)
        with gr.Accordion("各隊競標成績（和最終名次對照）", open=False):
            draft_league = gr.Markdown()
        gr.Markdown("### 錢該花在哪裡？")
        tier_text = gr.Markdown()
        tier_plot = gr.Plot(label="各價位的整季分數分佈", show_label=False)
        outs = [draft_text, draft_plot, draft_board, draft_league, comeback_text, slope_plot, sources_plot, tier_text, tier_plot]
        for comp in (draft_pick, draft_mode):
            comp.change(show_draft, [draft_pick, draft_mode], outs)
    demo.load(show_recap, wk, [recap, recap_chart, recap_info])
    demo.load(show_draft, [draft_pick, draft_mode], outs)
    demo.load(show_luck, luck_pick, [luck_text, luck_sc, luck_run, luck_hm, luck_tbl])
    demo.load(show_standings, team_pick, [bump, story, table])

if __name__ == "__main__":
    demo.launch()
