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
