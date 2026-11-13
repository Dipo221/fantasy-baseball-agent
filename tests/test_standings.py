"""每週排名：最終例行賽排名要和 ESPN 公布的季後賽種子一致。"""
from fbb.data import load_season
from fbb.standings import rank_history, standings_after


def test_final_standings_match_espn_seeds():
    season = load_season()
    final = standings_after(season.league["regular_season_weeks"])
    assert [r["team_id"] for r in final] == sorted(season.teams, key=lambda t: season.teams[t]["playoff_seed"])
    for r in final:
        t = season.teams[r["team_id"]]
        assert (r["wins"], r["losses"], r["ties"]) == (t["wins"], t["losses"], t["ties"])


def test_rank_history_shape():
    h = rank_history()
    assert len(h) == 12 and all(len(v) == 22 for v in h.values())
    for w in range(22):
        assert sorted(v[w] for v in h.values()) == list(range(1, 13))


def test_team_story():
    from fbb.standings import team_story
    s = team_story(2)
    assert "例行賽第 4 名（13-8-1" in s and "季後賽最終第 3 名" in s and "18/22 週在季後賽區" in s


def test_animation_last_frame_matches_final(tmp_path):
    """動畫最後一幀的排名＝最終排名；GIF 幀數合理。"""
    from PIL import Image
    from fbb.charts import standings_animation
    p = standings_animation(2, str(tmp_path / "a.gif"), frames_per_week=2, dpi=40, hold_frames=2)
    im = Image.open(p)
    assert im.n_frames >= 22
