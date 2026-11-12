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
