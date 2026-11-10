"""① 球員分析工具：只讀快照，不用網路。"""
from fbb.data import load_season
from fbb.players import fantasy_summary, lookup, luck_check, weekly_points


def espn_total(name):
    s = load_season()
    days = {d["date"]: pts for d in s.days.values() for rows in d["teams"].values()
            for pid, slot, pts, st in rows if st and s.player_name(pid) == name}
    return len(days), round(sum(days.values()), 1)


def test_lookup_variants():
    assert lookup("witt")["name"] == "Bobby Witt Jr."                 # 只打姓
    assert lookup("Kyle Stovers")["name"] == "Kyle Stowers"           # 拼錯
    assert lookup("Mike Nobody") is None                              # 找不到就說找不到，不亂猜
    assert lookup("Zack Wheeler")["fantasy_team"] == "Merrill Madness"


def test_season_points_equal_espn():
    """整季都在聯盟名單上的球員：工具算的整季分數 = ESPN 每天分數加總。"""
    for name in ("Bobby Witt Jr.", "Zack Wheeler"):
        games, total = espn_total(name)
        s = fantasy_summary(name)
        assert (s["games"], s["total_points"]) == (games, total)


def test_points_by_category_add_up():
    s = fantasy_summary("Bobby Witt Jr.")
    assert abs(sum(s["points_by_category"].values()) - s["total_points"]) < 0.05
    assert s["points_by_category"]["被三振"] == -163.5


def test_luck_verdicts():
    witt = luck_check("Bobby Witt Jr.")
    assert witt["luck_wOBA"] == -0.033 and witt["verdict"].startswith("明顯運氣不好")
    assert luck_check("Zack Wheeler")["verdict"].startswith("運氣大致正常")


def test_weekly_points_sum():
    assert round(sum(v for _, v in weekly_points("Bobby Witt Jr.")), 1) == fantasy_summary("Bobby Witt Jr.")["total_points"]
