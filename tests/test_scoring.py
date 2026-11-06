"""自動測試：用整季快照驗證算分模組。執行：.venv/bin/python -m pytest -q"""
import pytest

from fbb.data import load_season
from fbb.scoring import player_points, team_week_points


@pytest.fixture(scope="module")
def season():
    return load_season()


def test_every_player_day_matches_espn(season):
    """每一位球員每一天：依聯盟規則重算 = ESPN 給的分數。"""
    bad = []
    for sp, day in season.days.items():
        for tid, rows in day["teams"].items():
            for pid, slot, pts, stats in rows:
                if abs(player_points(stats, season.scoring) - pts) > 0.01:
                    bad.append((sp, tid, season.player_name(pid), pts))
    assert not bad, bad[:5]


def test_weekly_totals_match_espn_scoreboard(season):
    """每一場對戰：先發球員每天得分加總 ≈ ESPN 記分板上的總分，而且勝負一定相同。

    已知例外：ESPN 自己的記分板和球員成績有 7 個「隊伍日」差 1～2 分（第 22、24 週），
    連 ESPN 回傳的當天名單合計都和記分板不同，推測是 MLB 賽後更正成績、記分板沒有重算。
    所以這裡容許每隊每週最多差 2 分，但勝負必須一致。"""
    checked, diffs, flipped = 0, [], []
    for m in season.league["schedule"]:
        if m["away"] is None or m["home_points"] is None:
            continue
        ours = {side: team_week_points(season, m["week"], m[side]) for side in ("home", "away")}
        for side in ("home", "away"):
            checked += 1
            if abs(ours[side] - m[f"{side}_points"]) > 0.01:
                diffs.append((m["week"], season.team_name(m[side]), ours[side], m[f"{side}_points"]))
        our_winner = "HOME" if ours["home"] > ours["away"] else "AWAY" if ours["home"] < ours["away"] else "TIE"
        if m["winner"] in ("HOME", "AWAY", "TIE") and our_winner != m["winner"]:
            flipped.append((m["week"], season.team_name(m["home"]), season.team_name(m["away"])))
    assert checked > 250
    assert not flipped, flipped
    assert all(abs(a - b) <= 2 for *_, a, b in diffs), diffs
    assert len(diffs) <= 8, diffs


def test_known_box_score(season):
    """對照 MLB 官方 box score：Jackson Jobe 2026-09-13 6.1 局 3 安 1 責失 8 K 勝投。"""
    sp = next(sp for sp, d in season.days.items() if d["date"] == "2026-09-13")
    row = next(r for t in season.days[sp]["teams"] for r in season.roster(sp, t) if r["name"] == "Jackson Jobe")
    st = row["stats"]
    assert (st.get(34), st.get(37), st.get(45), st.get(48), st.get(53)) == (19, 3, 1, 8, 1)
    assert row["points"] == 23.0
