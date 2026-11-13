"""② 交易／撿人評估（回測）：只讀快照，不用網路。"""
import pytest

from fbb.moves import evaluate_trade, free_agents, my_roster, player_outlook, project
from fbb.players import lookup


def test_projection_uses_only_past_games():
    """預估只能用 as_of 以前的比賽（回測不能偷看未來）。"""
    mid = lookup("Bobby Witt Jr.")["mlb_id"]
    a = project(mid, "2026-07-20")
    from fbb.moves import _daily_points
    assert a["games_before"] == len([d for d in _daily_points()[mid] if d < "2026-07-20"])


def test_free_agents_are_really_free():
    fa = free_agents("2026-07-20", top=5)["candidates"]
    assert fa and all(c["team_on_date"] == "自由球員" for c in fa)
    assert fa == sorted(fa, key=lambda c: -c["weekly_projection"])


def test_trade_two_for_one_fills_with_free_agent():
    t = evaluate_trade(["Jonathan Aranda", "Kyle Stowers"], ["Bobby Witt Jr."], "2026-07-20")
    assert t["ok"] and len(t["fill_with_free_agents"]) == 1
    assert t["net_weekly_change"] == round(t["get_weekly_projection"] + t["roster_adjustment_weekly"] - t["give_weekly_projection"], 1)


def test_cannot_trade_someone_else_player():
    t = evaluate_trade(["Bobby Witt Jr."], ["Jonathan Aranda"], "2026-07-20")
    assert t["ok"] is False and "不在你的隊伍" in t["error"]


def test_date_must_be_in_season():
    with pytest.raises(ValueError):
        free_agents("2026-12-01")


def test_roster_and_outlook():
    assert my_roster("2026-07-20")["players"][0]["weekly_projection"] <= my_roster("2026-07-20")["players"][-1]["weekly_projection"]
    assert player_outlook("Zack Wheeler", "2026-07-20")["team_on_date"].endswith("（你的隊伍）")


def test_review_completed_trade():
    """使用者截圖回報：8/9 拿 Aranda、Holmes 換 Snell，工具卻說「8/9 不在你的隊伍」（那天交易已生效），
    agent 改用整季分數比較。→ 新工具 review_trade：自動找生效日、只看交易後、找出空位撿了誰。"""
    from fbb.moves import review_trade
    r = review_trade(["Jonathan Aranda", "Grant Holmes"], ["Blake Snell"], "2026-08-09")
    assert r["trade_date"] == "2026-08-09" and r["other_team"] == "成功遞補本屆賽會"
    assert [x["name"] for x in r["filled_open_roster_spot"]] == ["Sam Antonacci"]      # 不是 8/12 換掉 Irvin 的 Quantrill
    assert r["after_trade_net"] == round(r["after_trade_total_got"] - r["after_trade_total_gave"], 1)
    assert review_trade(["Jonathan Aranda", "Grant Holmes"], ["Blake Snell"], "2026-08-10")["trade_date"] == "2026-08-09"


def test_evaluate_trade_hints_review():
    t = evaluate_trade(["Jonathan Aranda", "Grant Holmes"], ["Blake Snell"], "2026-08-09")
    assert t["ok"] is False and "review_trade" in t["error"]


def test_find_trades_league_wide():
    """使用者：「整季不是只有我做交易」——ESPN 正式交易紀錄只看得到自己參與的，改用名單快照偵測全聯盟交易（16 筆），
    排除「釋出後被撿走」（6/22 Robert Gasser）；季後交易（使用者說是好玩做的）不列。"""
    from fbb.moves import find_trades, league_trades
    assert len(league_trades()) == 16
    assert not any("Robert Gasser" in str(t) for t in league_trades())
    w = find_trades("Zack Wheeler")["trades"]
    assert len(w) == 1 and w[0]["date"] == "2026-04-21" and w[0]["released_in_trade"] == ["Colt Keith", "Javier Assad"]
    c = find_trades("Corbin Carroll")["trades"][0]
    assert c["involves_you"] is False and c["review_args"]["team"] == "🚧in TSGH"


def test_review_other_teams_trade():
    from fbb.moves import find_trades, review_trade
    args = find_trades("Corbin Carroll")["trades"][0]["review_args"]
    r = review_trade(args["give"], args["get"], args["date"], team=args["team"])
    assert r["ok"] and r["perspective"] == "🚧in TSGH" and r["trade_date"] == "2026-07-24"


def test_review_trade_counts_released_players():
    from fbb.moves import review_trade
    r = review_trade(["Freddie Freeman"], ["Zack Wheeler", "Rafael Devers"], "2026-04-21")
    assert [x["name"] for x in r["released_in_trade"]] == ["Colt Keith", "Javier Assad"]
    assert r["after_trade_total_gave"] == round(sum(x["after_trade_points"] for x in r["gave"] + r["released_in_trade"]), 1)
    assert "Zack Wheeler 交易前還沒有出賽紀錄" in r["verdict"]
    assert review_trade(["Zack Wheeler", "Bryce Harper"], ["Casey Mize"], "2026-09-27")["ok"] is False   # 季後交易不列入


def test_find_trades_by_team_perspective_and_empty_team():
    """第 7 輪：問「Ozuna 那隊做了哪些交易」卻從交易對手的角度寫；撿人回顧時調度員傳 team=''，被當成找不到隊伍。"""
    from fbb.moves import _team_id, find_trades
    from fbb.constants import MY_TEAM_ID
    r = find_trades(team="Ozuna Lost The Job")
    assert r["count"] == 5 and all(t["team"] == "Ozuna Lost The Job" for t in r["trades"])
    assert all(t["review_args"]["team"] == "Ozuna Lost The Job" for t in r["trades"])
    assert _team_id("") == MY_TEAM_ID and _team_id("我") == MY_TEAM_ID


def test_players_without_games_are_found():
    """第 7 輪：Quinn Priester 整季在傷兵名單、沒出賽，MLB 快照漏掉他 → 交易回顧卡住。"""
    from fbb.players import lookup
    assert lookup("Quinn Priester") is not None
    from fbb.moves import review_trade
    t = next(t for t in __import__("fbb.moves", fromlist=["x"]).find_trades(team="Ozuna Lost The Job")["trades"]
             if "Steven Kwan" in str(t))
    a = t["review_args"]
    assert review_trade(a["give"], a["get"], a["date"], team=a["team"])["ok"]


def test_find_trades_review_all():
    """第 8 輪：問「Ozuna 那隊做了哪些交易」，5 筆只回顧 3 筆、用了 2.3 萬 tokens → 一次由 Python 回顧全部。"""
    from fbb.moves import find_trades
    r = find_trades(team="Ozuna Lost The Job", review=True)
    assert r["count"] == 5 and all("after_trade_net" in t["review"] for t in r["trades"])
    assert r["summary"].startswith("Ozuna Lost The Job這季 5 筆交易")
    kwan = next(t for t in r["trades"] if "Steven Kwan" in str(t))
    assert kwan["review"]["after_trade_total_got"] == 0          # Quinn Priester 整季沒出賽
