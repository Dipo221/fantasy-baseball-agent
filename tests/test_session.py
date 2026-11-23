"""網站版：好幾個人同時用時互不干擾（每個人的隊伍、圖、用量、API key 各自分開）。用假的 LLM，不花額度。"""
import io
import threading
import time

from fbb.agent import ROUTER_PROMPT, run_agent
from fbb.session import LLMConfig, Session, current, use
from tests.test_agent import J



def _team_id(name):
    from fbb.data import load_season
    return next(t for t, v in load_season().teams.items() if v["name"] == name)


def test_team_perspective_follows_session():
    """「你」跟著這個使用者選的隊伍走，不是寫死 Merrill Madness。"""
    from fbb.pickups import review_pickups
    ozuna = _team_id("Ozuna Lost The Job")
    assert review_pickups()["perspective"] == "你"                      # 沒綁定 → 預設 Merrill Madness
    with use(Session(team=ozuna)):
        r = review_pickups()
        assert r["perspective"] == "你"
        assert "Ozuna" not in r["total_rank_in_league"]                # 寫「你」
        assert review_pickups("Merrill Madness")["perspective"] == "Merrill Madness"
    assert review_pickups("Ozuna Lost The Job")["perspective"] == "Ozuna Lost The Job"


def test_detect_teams_marks_session_team():
    from fbb.agent import detect_teams
    ozuna = _team_id("Ozuna Lost The Job")
    with use(Session(team=ozuna)):
        assert detect_teams("Ozuna Lost The Job 跟 Merrill Madness") == {
            "Ozuna Lost The Job": "使用者自己的隊伍", "Merrill Madness": "聯盟隊伍"}


def test_concurrent_questions_do_not_share_charts_or_usage():
    """兩個人同時問：各畫各的圖、各算各的 tokens（以前 CHARTS、USAGE 是全伺服器共用）。"""
    results = {}

    def ask(who, player, team, delay):
        def chat(system, user, temperature=0.0):
            time.sleep(delay)                                          # 故意讓兩個請求交錯
            from fbb import llm
            for bag in (llm.USAGE, current().usage):                   # 模擬真的 LLM 呼叫會記用量
                bag["tokens"] += 100 if who == "A" else 1
            if system != ROUTER_PROMPT:
                return "（假的回答）"
            return J("weekly_chart", name=player) if not chat.done else J("finish")
        chat.done = False

        def chat2(system, user, temperature=0.0):
            out = chat(system, user, temperature)
            if system == ROUTER_PROMPT:
                chat.done = True
            return out
        results[who] = run_agent("畫圖", chat=chat2, session=Session(team=team))

    a = threading.Thread(target=ask, args=("A", "Aaron Judge", 2, 0.05))
    b = threading.Thread(target=ask, args=("B", "Kyle Stowers", 5, 0.02))
    a.start(); b.start(); a.join(); b.join()
    ta, tb = results["A"], results["B"]
    assert len(ta["charts"]) == 1 and len(tb["charts"]) == 1           # 沒有被合成別人的比較圖
    assert "Aaron Judge" in ta["charts"][0].axes[0].get_title()
    assert "Kyle Stowers" in tb["charts"][0].axes[0].get_title()
    assert ta["tokens"] == 300 and tb["tokens"] == 3                    # 3 次呼叫：調度、調度、回答


def test_session_key_is_masked_and_required():
    from fbb import llm
    fake = "gsk_" + "x" * 40
    with use(Session(llm=LLMConfig("groq:openai/gpt-oss-120b", fake))):
        assert fake not in llm.safe_error(RuntimeError(f"bad key {fake}"))
    with use(Session(llm=LLMConfig("openai:gpt-test", "  "))):
        try:
            llm.chat("s", "u")
            raise AssertionError("沒有 key 應該要停")
        except RuntimeError as exc:
            assert "API key" in str(exc)
    assert "sk-abcdefghijkl" not in llm.safe_error(RuntimeError("openai key sk-abcdefghijkl leaked"))


def test_session_key_not_in_repr():
    s = Session(llm=LLMConfig("groq:openai/gpt-oss-120b", "gsk_secret_value"))
    assert "gsk_secret_value" not in repr(s)


def test_charts_closed_but_still_render():
    """畫完的圖要從 pyplot 移除（不然伺服器記憶體一直長），但還要能存成圖片給 Gradio。"""
    import matplotlib.pyplot as plt
    from fbb.charts import running_luck_chart
    before = len(plt.get_fignums())
    fig = running_luck_chart(2)
    assert len(plt.get_fignums()) == before
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    assert buf.tell() > 10_000


def test_retrospective_mode_turns_advice_into_lessons():
    """聯盟版（回顧 2026）：比較圖這類題目也不給「留著、交易爭取」；但回測工具（站在第 N 週）的建議保留。"""
    from fbb.agent import final_cleanup, review_heading
    from tests.test_agent import fake_llm
    ans = ("**結論**：Witt 明顯運氣不好（可以考慮趁低買進）。\n\n**數據**\n- 393.5 分\n\n"
           "**建議**\n- 留著或交易爭取。\n\n**啟示**\n- 穩定出賽最重要。")
    for retro in (False, True):
        t = run_agent("x", chat=fake_llm([J("compare_chart", names=["Aaron Judge", "Kyle Stowers"]), J("finish")]),
                      session=Session(retrospective=retro))
        steps = t["steps"]
        with use(Session(retrospective=retro)):
            out = review_heading(final_cleanup(ans, steps)[0], steps)
        if retro:
            assert "建議" not in out and "交易爭取" not in out and "趁低買" not in out
            assert "**結論**：Witt 明顯運氣不好。" in out and out.count("**啟示**") == 1
        else:
            assert "**建議**" in out                          # 課程版：球員分析照原本的設計可以給建議
    with use(Session(retrospective=True)):                    # 回測（站在第 18 週）→ 建議保留
        steps = run_agent("x", chat=fake_llm([J("free_agents", as_of="week_18"), J("finish")]))["steps"]
        assert "**建議**" in review_heading(final_cleanup("**建議**：撿起來。", steps)[0], steps)


def test_run_restores_outer_session():
    from fbb.session import bound
    from tests.test_agent import fake_llm
    assert bound() is None
    run_agent("x", chat=fake_llm([J("finish")]), session=Session(team=7, retrospective=True))
    assert bound() is None and current().team == 2 and not current().retrospective
