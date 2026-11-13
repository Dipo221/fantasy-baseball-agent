"""競標選秀回顧：只讀快照（頭像需要網路，不在這裡測）。"""
from fbb.data import load_season
from fbb.draft import picks, team_summary, trend


def test_draft_records():
    p = picks()
    assert len(p) == 276
    season = load_season()
    for t in season.teams:
        mine = [x for x in p if x["team"] == t]
        assert len(mine) == 23 and sum(x["price"] for x in mine) <= 280


def test_value_is_residual_of_trend():
    p = picks()
    assert abs(sum(x["value"] for x in p)) < 5            # 迴歸殘差加總 ≈ 0
    assert 0.1 < trend()["r2"] < 0.2


def test_known_values():
    p = {x["player"]: x for x in picks()}
    assert p["Shohei Ohtani"]["price"] == 109 and p["Shohei Ohtani"]["season_points"] == 659.0
    assert p["Aaron Judge"]["value"] < -250
    s = team_summary(2)
    assert "全聯盟第 12" in s and "Bryce Harper" in s and "Brent Rooker" in s
