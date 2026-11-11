"""① 球員分析 Agent 的流程控制：用照劇本回話的假 LLM 測，不花 API 額度（沿用第八週作業的做法）。"""
import json

from fbb.agent import NO_TOOL_REPLY, ROUTER_PROMPT, check_numbers, run_agent

J = lambda _tool, **args: json.dumps({"tool": _tool, "arguments": args, "why": "測試"}, ensure_ascii=False)


def fake_llm(router_outputs, answer="（假的回答）"):
    outputs = iter(router_outputs)
    calls = {"n": 0}

    def chat(system, user, temperature=0.0):
        calls["n"] += 1
        return next(outputs) if system == ROUTER_PROMPT else answer
    chat.calls = calls
    return chat


def test_two_tools_then_finish():
    chat = fake_llm([J("luck_check", name="Bobby Witt Jr."), J("fantasy_points", name="witt", period="second_half"), J("finish")])
    t = run_agent("Witt 是不是運氣不好？下半季表現如何？", chat=chat)
    assert [s["kind"] for s in t["steps"]] == ["tool", "tool", "finish"]
    assert t["steps"][0]["result"]["verdict"].startswith("明顯運氣不好")
    assert t["steps"][1]["result"]["period_label"].startswith("下半季")
    assert chat.calls["n"] == 4 and t["answer"] == "（假的回答）"


def test_bad_period_is_reported_back_and_fixed():
    """調度員把期間寫成中文 → 工具回 ok=false 和可用代碼 → 下一輪改正。"""
    chat = fake_llm([J("fantasy_points", name="witt", period="下半季"), J("fantasy_points", name="witt", period="second_half"),
                     J("finish")])
    t = run_agent("Witt 下半季", chat=chat)
    assert t["steps"][0]["result"]["ok"] is False and "second_half" in t["steps"][0]["result"]["error"]
    assert t["steps"][1]["result"]["ok"] is True


def test_format_error_and_wrong_args_do_not_crash():
    chat = fake_llm(["我想查 Witt", J("fantasy_points", player="witt"), J("fantasy_points", name="witt"), J("finish")])
    t = run_agent("Witt", chat=chat)
    assert [s["kind"] for s in t["steps"]] == ["error", "error", "tool", "finish"]


def test_repeat_stops_early():
    t = run_agent("Witt", chat=fake_llm([J("luck_check", name="witt")] * 2))
    assert t["steps"][-1]["kind"] == "repeat" and len(t["steps"]) == 2


def test_no_tool_means_program_reply():
    """一個工具都沒用就 finish → 程式直接回覆，回答者不會被呼叫。"""
    chat = fake_llm([J("finish")])
    t = run_agent("Ohtani 明年會拿 MVP 嗎？", chat=chat)
    assert t["answer"] == NO_TOOL_REPLY and chat.calls["n"] == 1


def test_clarify_first_step():
    chat = fake_llm([J("clarify", question="你想問哪一位球員？")])
    t = run_agent("他最近怎麼樣", chat=chat)
    assert t["answer"].endswith("你想問哪一位球員？") and chat.calls["n"] == 1


def test_sources_added_by_program():
    t = run_agent("xwOBA 是什麼", chat=fake_llm([J("explain_term", question="xwOBA"), J("finish")], answer="xwOBA 是預期加權上壘率。"))
    assert "資料來源（程式附上）" in t["answer"] and "mlb.com/glossary" in t["answer"]


def test_chart_is_drawn():
    t = run_agent("Witt 走勢", chat=fake_llm([J("weekly_chart", name="witt"), J("finish")]))
    assert len(t["charts"]) == 1 and t["steps"][0]["result"]["weeks_played"] > 20


def test_number_check():
    steps = run_agent("Witt", chat=fake_llm([J("luck_check", name="witt"), J("finish")]))["steps"]
    ok = "實際 wOBA .345、預期 .378，差 0.033，246 位裡排第 3。"
    assert check_numbers(ok, "Witt", steps) == []
    assert check_numbers("預估明年打擊率 .310，可以拿 450 分。", "Witt", steps) == [".310", "450"]
