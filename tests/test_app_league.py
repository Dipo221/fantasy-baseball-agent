"""聯盟版網站的函式（不啟動伺服器、不花 API 額度）。"""
import os
from pathlib import Path

import app_league as app
from fbb.data import load_season

season = load_season()


def _opp(week, team):
    return season.matchup(week, team)[0]


def test_every_team_has_weeks():
    for t in app.TEAMS:
        weeks = app.week_choices(t)
        assert len(weeks) >= 22, (t, len(weeks))              # 例行賽 22 週一定有


def test_find_recap_preset_and_opponent_view():
    r, note = app.find_recap(16, 2)
    assert r and "Merrill Madness 視角" in note
    opp = _opp(16, 2)
    r, note = app.find_recap(16, opp)                          # 對手看同一場：先給 Merrill 視角，並標明
    assert r and "對手 Merrill Madness 視角" in note
    other = next(t for t in app.TEAMS if t not in (2, opp))
    week = next(w for _, w in app.week_choices(other) if _opp(w, other) != 2)
    assert app.find_recap(week, other) == (None, "")


def test_no_key_no_llm_call(monkeypatch):
    from fbb import llm
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不該呼叫 LLM")))
    out = list(app.ask("我這季撿人撿得好不好？", 5, app.MODEL_CHOICES[0][1], "   "))
    assert out[-1][0] == app.NEED_KEY
    assert app.generate_recap(5, 16, app.MODEL_CHOICES[0][1], "")[0] == app.NEED_KEY


def test_password(monkeypatch):
    monkeypatch.setattr(app, "PASSWORD", "league-pw")
    assert app.check_login("隨便", "league-pw")
    assert not app.check_login("隨便", "wrong")
    assert not app.check_login("隨便", None)
    monkeypatch.setattr(app, "PASSWORD", "")
    assert not app.check_login("隨便", "")                    # 沒設密碼時不能用空密碼登入


def test_pages_render_png_for_download():
    png, story, table = app.show_standings(7)
    assert Path(png).suffix == ".png" and Path(png).stat().st_size > 10_000 and story
    text, *pngs, tbl = app.show_luck(7, 7)
    assert all(Path(p).exists() for p in pngs) and "碰到你時" in text
    assert "碰到他們時" in app.show_luck(7, 2)[0]                # 看別隊時不寫「你」
    text, img, info, dl = app.show_recap(2, 16)
    assert "Merrill Madness" in info and Path(img).exists() and dl["visible"]
