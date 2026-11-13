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


def test_score_sources_sum_to_regular_season_points():
    """三種來源加起來 = 各隊例行賽總分（容許 ESPN 記分板和球員成績已知的 1～2 分差異）。"""
    from fbb.draft import score_sources
    from fbb.standings import standings_after
    pf = {r["team_id"]: r["points_for"] for r in standings_after(22)}
    for t, s in score_sources().items():
        assert abs(sum(s.values()) - pf[t]) <= 2.01
    assert score_sources()[next(t for t, v in load_season().teams.items() if v["name"] == "Yunlin Bear")]["交易"] == 0


def test_comeback_summary():
    from fbb.draft import comeback_summary
    s = comeback_summary(2)
    assert "競標第 12 → 最終第 3（往上翻身 9 名，翻身幅度全聯盟第 1）" in s


def test_tier_stats():
    """各價位 × 打者／投手的人數加起來 = 276；結論句由數據產生。"""
    from fbb.draft import tier_stats, tier_takeaways
    rows = tier_stats()
    assert sum(r["n"] for r in rows) == 276
    top_p = next(r for r in rows if r["tier"] == "$30 以上" and r["kind"] == "投手")
    assert round(top_p["boom_rate"], 2) == 0.58 and top_p["median"] > max(r["median"] for r in rows if r is not top_p)
    assert "打者的甜蜜點在 $2～9" in tier_takeaways()
