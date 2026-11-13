"""運氣分析：一定要成立的條件。"""
from fbb.data import load_season
from fbb.luck import bad_beats_and_steals, luck_table, running_luck, schedule_swap


def test_expected_wins_sum_equals_actual():
    rows = luck_table()
    total_games = 22 * 6
    assert abs(sum(r["expected_wins"] for r in rows) - total_games) < 0.05
    assert sum(r["actual_wins"] for r in rows) == total_games


def test_actual_wins_match_records():
    season = load_season()
    for r in luck_table():
        t = season.teams[r["team_id"]]
        assert r["actual_wins"] == t["wins"] + 0.5 * t["ties"]


def test_swap_diagonal_is_actual_record():
    swap = schedule_swap()
    for r in luck_table():
        assert swap[(r["team_id"], r["team_id"])] == r["actual_wins"]


def test_running_luck_ends_at_total():
    for r in luck_table():
        assert abs(running_luck(r["team_id"])[-1][1] - r["luck"]) < 0.02


def test_my_bad_beats():
    beats, _ = bad_beats_and_steals()
    assert [(b["week"], b["points"]) for b in beats if b["team_id"] == 2] == [(9, 408.0), (14, 381.0)]
