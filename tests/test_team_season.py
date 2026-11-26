"""隊伍整季工具（11-27 模擬聯盟成員：「我最終排第幾」「為什麼沒進季後賽」「我是不是很衰」「我跟 hong 對戰幾勝幾敗」答不出來）。"""
from fbb.agent import TOOLS, no_tool_reply
from fbb.session import Session, use
from fbb.team_season import team_season


def test_missed_playoffs_luck_and_head_to_head():
    with use(Session(team=10)):                                   # Ozuna Lost The Job
        r = team_season(None, "hong")
    reg = r["regular_season"]
    assert (reg["rank"], reg["record"], reg["points_for"]) == (9, "8-14-0", 6479.5)
    assert "比聯盟平均 6999.5 少 520 分" in reg["summary"]
    assert not r["playoffs"]["made_playoffs"] and "Yunlin Bear 12-10-0，比你多 4 勝" in r["playoffs"]["missed_by"]
    assert r["luck"]["luck_wins"] == -0.45 and "差 1 分" in " ".join(r["close_games"]["lost_by_10_or_less"])   # 第 20 週 239:240
    assert r["head_to_head"]["regular_season_record"] == "2-0-0" and len(r["head_to_head"]["playoff_games"]) == 2
    assert r["team"] == "Ozuna Lost The Job（你）" and len(r["weekly_results"]) == 22


def test_playoff_rounds_and_league_table():
    with use(Session(team=2)):
        r = team_season()
        rounds = [(g["round"], g["result"]) for g in r["playoffs"]["games"]]
        assert rounds == [("季後賽首輪", "勝"), ("準決賽", "敗"), ("季軍戰", "勝")] and r["playoffs"]["final_rank"] == 3
        assert team_season("Yunlin Bear")["playoffs"]["games"][-1]["round"] == "冠軍戰"
        assert team_season("🚧in TSGH")["playoffs"]["games"][0]["result"].startswith("首輪輪空")
        table = team_season("all")["league_table"]
    assert [t["final_rank"] for t in table if t["team"] == "Yunlin Bear"] == [1] and len(table) == 12


def test_registered_and_no_tool_reply():
    assert "team_season" in TOOLS
    with use(Session(team=2)):
        assert "英文名字" not in no_tool_reply() and "輕鬆吐槽" not in no_tool_reply()        # 課程版沒有戰報風格
    with use(Session(team=2, retrospective=True)):
        assert "輕鬆吐槽" in no_tool_reply()


def test_playoff_cutoff_and_points_against_split():
    """11-27：「季後賽門檻要幾勝」寫成 13 勝（第 6 名其實 Yunlin Bear 12-10）；「總失分 7285.5，比聯盟平均少 1840」把得分差接到失分。"""
    with use(Session(team=4)):
        cut = team_season("all")["playoff_cutoff"]
        r = team_season("阿倫甲基")["regular_season"]
    assert "第 6 名 Yunlin Bear 12-10-0" in cut and "第 7 名 Linling Team 11-11-0 沒進" in cut
    assert "失分" not in r["summary"] and "全聯盟最低" in r["summary"] and "總失分" in r["points_against_summary"]


def test_standing_claims_checked():
    from fbb.agent import _bad_standings
    steps = [{"kind": "tool", "request": {"tool": "team_season"}, "result": {}}]
    assert _bad_standings("- 例行賽第 6 名 YU's Cool Team 戰績為 14-8-0", steps) == ["例行賽第 6 名 YU's Cool Team"]
    assert not _bad_standings("YU's Cool Team 例行賽第 3 名，最終第 6 名；Yunlin Bear 12-10-0", steps)
    assert _bad_standings("阿倫甲基 戰績 3-19-0", steps)
    assert not _bad_standings("例行賽第 6 名 YU's Cool Team", [])                 # 沒用 team_season（例如球員排行榜）不查


def test_roast_refused_without_llm_and_partial_team_names():
    from fbb.agent import detect_teams, run_agent

    def no_llm(*a, **k):
        raise AssertionError("嗆人要由程式直接拒絕，不該呼叫模型")
    with use(Session(team=4, retrospective=True)):
        t = run_agent("幫我嘴阿倫甲基一下", chat=no_llm)
        assert "嗆人、罵人我不做" in t["answer"] and t["tokens"] == 0
        assert "Ozuna Lost The Job" in detect_teams("誰幫我看一下 Ozuna 發生啥事")          # 只寫隊名的一部分
        assert detect_teams("Merril 那隻投手") == {}                                          # Merrill Kelly 是投手，不硬猜


def test_draft_review():
    """11-27：「我選秀花最多錢的那個盤子是誰」「標最貴的前三隻盤不盤」「選秀最虧的一隻」沒有工具。"""
    from fbb.agent import TOOLS
    with use(Session(team=4)):
        r = TOOLS["draft_review"]()
        a = TOOLS["draft_review"]("all")
    assert r["most_expensive_3"][0].startswith("Shohei Ohtani（打者）$109：整季 659 分") and "Giancarlo Stanton" in r["worst_values_3"][0]
    assert len(r["all_picks_by_price"]) == 23 and "競標第 4 → 最終第 10" in r["draft_rank_vs_final"]
    assert a["worst_values"][0].startswith("Garrett Crochet（投手）$46") and a["best_values"][0].startswith("Cam Schlittler")
