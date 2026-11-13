"""撿人回顧：只讀快照，不用網路。"""
from fbb.pickups import effective_sp, pickups, review_pickups


def test_effective_day_from_roster():
    """紀錄上的日期是處理日：比賽中處理的隔天才生效 → 要到名單上找實際生效日（初版只對上 169 次裡的 54 次）。"""
    rows = pickups()
    assert len(rows) >= 150
    assert all(r["days_on_roster"] >= 1 for r in rows)


def test_regretted_drops_not_picked_by_self():
    """初版「最後悔的釋出」全部顯示被自己撿走（用了釋出還沒生效的那天）。"""
    r = review_pickups()
    assert r["most_regretted_drops"][0]["player"] == "Cade Cavalli"
    assert all(x["picked_up_by"] != "Merrill Madness" for x in r["most_regretted_drops"])


def test_summary_numbers_consistent():
    r = review_pickups()
    assert r["pickups"] == r["streaming_pitchers"]["count"] + r["other_pickups"]["count"]
    assert r["pickups_rank_in_league"].startswith("撿人次數全聯盟第 1")
    assert r["best_pickups"][0]["player"] == "Emerson Hancock"
    assert [x["team"] for x in r["league_table"]][0] == "🚧in TSGH"
