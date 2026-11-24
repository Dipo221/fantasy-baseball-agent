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


def _no_shared_keys(monkeypatch):
    from fbb import shared
    for _, env in shared.CHAIN:
        monkeypatch.delenv(env, raising=False)


def test_no_key_no_llm_call(monkeypatch):
    from fbb import llm
    _no_shared_keys(monkeypatch)                                # 沒有公用額度時，沒 key 就不呼叫 LLM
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


def _fake_agent(question, session=None):
    """假的 agent：只呼叫一次 llm.chat，看公用額度的備援和次數。"""
    from fbb import llm
    from fbb.session import use
    try:
        with use(session):
            text = llm.chat("s", "u")
    except RuntimeError as exc:                                 # 真的 agent 也是這樣：錯誤放進 status
        yield {"status": f"失敗：{exc}", "answer": "", "steps": [], "usage": dict(session.usage), "charts": []}
        return
    yield {"status": "完成", "answer": text, "steps": [], "stop_reason": "測試", "unchecked_numbers": [], "tokens": 1,
           "usage": dict(session.usage), "charts": []}


def test_shared_quota_fallback_and_daily_limit(monkeypatch):
    """key 留空 → 公用額度：3.8 Flash 到了支出上限就換 Groq（沒設定的免費 key 跳過）；每隊每天的次數用完就擋下；失敗會還次數。"""
    from fbb import llm, shared
    _no_shared_keys(monkeypatch)
    monkeypatch.setenv("SHARED_GEMINI_PAID_KEY", "paid-test")
    monkeypatch.setenv("GROQ_API_KEY", "groq-test")
    monkeypatch.setattr(shared, "QUOTA", shared.Quota(per_team=2, total=10))
    monkeypatch.setattr(app, "run_agent_iter", _fake_agent)
    seen = []

    def capped(name, key, *a):
        seen.append((name, key))
        raise Exception("429 RESOURCE_EXHAUSTED. Your project has exceeded its monthly spending cap.")

    def groq(name, key, *a):
        seen.append((name, key))
        return "Groq 的回答", 10, 5
    monkeypatch.setitem(llm.CALLERS, "gemini", capped)
    monkeypatch.setitem(llm.CALLERS, "groq", groq)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    ans, _, foot, _, _ = list(app.ask("問題", 5, app.MODEL_CHOICES[0][1], ""))[-1]
    assert ans == "Groq 的回答"
    assert seen == [("gemini-3.8-flash", "paid-test"), ("openai/gpt-oss-120b", "groq-test")]   # 支出上限不重試，直接換
    assert "改用 Groq" in foot and "公用額度：這隊今天還可以用 1 次" in foot
    assert shared.QUOTA.left(5) == 1
    assert "這隊今天的公用額度用完了" in app.generate_recap(5, 16, app.MODEL_CHOICES[0][1], "")[0]   # 戰報要 2 次，只剩 1 次

    monkeypatch.setitem(llm.CALLERS, "groq", capped)            # 全部失敗 → 次數還回去
    list(app.ask("問題", 5, app.MODEL_CHOICES[0][1], ""))
    assert shared.QUOTA.left(5) == 1


def test_own_key_skips_shared_quota(monkeypatch):
    from fbb import llm, shared
    monkeypatch.setenv("SHARED_GEMINI_PAID_KEY", "paid-test")
    monkeypatch.setattr(shared, "QUOTA", shared.Quota(per_team=0, total=0))
    monkeypatch.setattr(app, "run_agent_iter", _fake_agent)
    seen = []
    monkeypatch.setitem(llm.CALLERS, "groq", lambda name, key, *a: (seen.append(key), ("好", 1, 1))[1])
    ans, _, foot, _, _ = list(app.ask("問題", 5, "groq:openai/gpt-oss-120b", " my-own-key "))[-1]
    assert ans == "好" and seen == ["my-own-key"] and "公用額度" not in foot
