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


def test_round1_issues_are_caught():
    """第 1 輪真實測試抓到的錯：
    - 第 5 題「全壘打實際可達 +5 分」（正確是 6 分）：小整數後面接「分」也要查
    - 第 9 題把 6/30 的 18 分說成單日最高（最高是 8/17 的 19 分）
    - 第 1 題寫出 luck_rank、verdict 欄位名稱
    - 使用者問題裡的 .350 要認得（引用使用者的說法不算編造）"""
    from fbb.agent import answer_problems
    steps = run_agent("Witt", chat=fake_llm([J("fantasy_points", name="witt"), J("luck_check", name="witt"), J("finish")]))["steps"]
    assert any("2026-08-17" in n for n in answer_problems("2026-06-30 單日最高 18.0 分。", "Witt", steps))
    assert any("luck_rank" in n for n in answer_problems("luck_rank 在 246 位中第 3 差。", "Witt", steps))
    assert answer_problems("你說的 .350 不對，實際打擊率是 .281。", "Witt 打擊率 .350", steps) == []
    rules = run_agent("全壘打幾分", chat=fake_llm([J("explain_term", question="全壘打 分數"), J("finish")]))["steps"]
    assert any("數字 5" in n for n in answer_problems("全壘打實際貢獻可達 +5 分。", "全壘打幾分", rules))
    assert not any("數字 6" in n for n in answer_problems("全壘打 = +6 分。", "全壘打幾分", rules))


def test_revision_and_drop():
    """回答有編造的數字 → 退回修改一次；修改後還有 → 程式刪掉那一句。"""
    chat = fake_llm([J("luck_check", name="witt"), J("finish")], answer="預期 .378。明年會打 .320。")
    t = run_agent("Witt", chat=chat)
    assert t["reflection"]["program_notes"] and ".320" not in t["answer"] and ".378" in t["answer"]
    assert t["reflection"]["removed"] == ["明年會打 .320。"]


def test_availability():
    from fbb.players import lookup
    assert lookup("witt")["availability"].startswith("在別隊")
    assert lookup("Zack Wheeler")["availability"].startswith("已經在你的隊伍")
    assert lookup("Kyle Stowers")["availability"].startswith("自由球員")


def test_wrong_arg_type_does_not_crash():
    """第 2 輪真實測試：調度員把 name 填成陣列，程式當掉 → 改成回報型別錯誤，讓下一步修正。"""
    chat = fake_llm([J("fantasy_points", name=["Kyle Stowers", "Jonathan Aranda"]),
                     J("compare_players", names=["Kyle Stowers", "Jonathan Aranda"]), J("finish")])
    t = run_agent("比較 Stowers 和 Aranda", chat=chat)
    assert t["steps"][0]["result"]["ok"] is False and "compare_players" in t["steps"][0]["result"]["error"]
    assert t["steps"][1]["result"]["ok"] is True


def test_luck_summary_sentence():
    """第 2 輪：寫手把「差 .033 超過 .020 門檻」講成「低於門檻」、把總人數 246 講成排名 → 改由 Python 寫好整句。"""
    from fbb.players import luck_check
    assert luck_check("Bobby Witt Jr.")["luck_summary"] == \
        "實際wOBA .345 比預期 .378 低 .033，超過 .020 的門檻；246 位規定打席打者中運氣第 3 差"


def test_point_value_tool():
    """第 2 輪：「全壘打值幾分」靠 RAG 讓 LLM 自己拆解，拆錯 → 改成 Python 工具算。"""
    from fbb.agent import tool_point_value
    hr = tool_point_value("全壘打")
    assert hr["total_points"] == 6 and hr["breakdown"].startswith("安打 +1＋長打 +2＋全壘打 +3")
    assert tool_point_value("打者被三振")["total_points"] == -1.5
    assert tool_point_value("投手投一局")["total_points"] == 3
    assert tool_point_value("觸身球")["ok"] is False


def test_latex_is_caught():
    from fbb.agent import answer_problems
    assert any("LaTeX" in n for n in answer_problems("公式：\\[ a ÷ b \\]", "xwOBA", []))


def test_planning_step():
    """Planning：第一步先列計畫，之後照計畫呼叫工具；plan 只能在第一步。"""
    chat = fake_llm([J("plan", steps=["1. my_roster 看弱點", "2. free_agents 找投手"]),
                     J("my_roster", as_of="week_18"), J("free_agents", as_of="week_18", kind="投手"), J("finish")])
    t = run_agent("回到第 18 週，我該撿哪個投手？", chat=chat)
    assert [s["kind"] for s in t["steps"]] == ["plan", "tool", "tool", "finish"]
    assert t["steps"][2]["result"]["as_of"] == "2026-08-03" or t["steps"][2]["result"]["as_of"].startswith("2026-")
    late = run_agent("x", chat=fake_llm([J("luck_check", name="witt"), J("plan", steps=["a"]), J("finish")]))
    assert late["steps"][1]["kind"] == "error"


def test_resolve_date():
    from fbb.agent import resolve_date
    from fbb.data import load_season
    assert resolve_date("week_18") == load_season().weeks[18]["start"]
    assert resolve_date("2026-07-20") == "2026-07-20"


def test_round4_planning_loop_fixed():
    """第 4 輪：第 1 步格式錯 → 第 2 步才給 plan 被擋（舊規則「只能第一步」）→ 一直重複 plan 到用完 7 步。
    改成：還沒呼叫工具前都能 plan；同樣的錯誤連續兩次就提前停。"""
    plan = J("plan", steps=["1. my_roster", "2. free_agents"])
    t = run_agent("回到第 12 週，我該撿哪個投手？", chat=fake_llm(["不是 JSON", plan, J("my_roster", as_of="week_12"), J("finish")]))
    assert [s["kind"] for s in t["steps"]] == ["error", "plan", "tool", "finish"]
    t = run_agent("x", chat=fake_llm([J("luck_check", name="witt"), plan, plan, J("finish")]))
    assert [s["kind"] for s in t["steps"]] == ["tool", "error", "error"] and "連續兩次" in t["stop_reason"]


def test_trade_fills_same_type():
    """第 4 輪：送出 2 打者換 1 打者，空位補了投手 → 改成補同類型；算式由 Python 寫好。"""
    from fbb.moves import evaluate_trade
    t = evaluate_trade(["Jonathan Aranda", "Kyle Stowers"], ["Bobby Witt Jr."], "2026-07-20")
    assert all(r["type"] == "打者" for r in t["fill_with_free_agents"])
    assert t["calculation"].startswith("換來") and t["calculation"].endswith("分／週")


def test_detect_dates():
    """第 5 輪：問題寫了「第 18 週」，調度員還是反問日期 → 由 Python 先找出時間點交給它。"""
    from fbb.agent import detect_dates
    assert detect_dates("回到第 18 週，我該撿哪個投手？") == {"week_18": "第 18 週"}
    assert detect_dates("7/20 那時候我該撿誰") == {"2026-07-20": "7/20"}
    assert detect_dates("我該撿誰？") == {}


def test_review_trade_routing_and_date_note():
    chat = fake_llm([J("review_trade", give=["Jonathan Aranda", "Grant Holmes"], get=["Blake Snell"], date="2026-08-09"),
                     J("finish")], answer="事後看划算，多拿 67 分。")
    t = run_agent("我在8/9拿Jonathan Aranda和Grant Holmes換Blake Snell，回過頭看划算嗎", chat=chat)
    assert t["steps"][0]["result"]["trade_date"] == "2026-08-09"
    assert "比較期間（程式附上）" in t["answer"] and "2026-08-09～2026-09-27" in t["answer"]


def test_review_trade_by_week_searches_whole_week():
    """只說「第 N 週」時要搜尋整週（交易可能在週末才做）。"""
    from fbb.agent import tool_review_trade
    from fbb.data import load_season
    w = next(w for w, v in load_season().weeks.items() if v["start"] <= "2026-08-09" <= v["end"])
    assert tool_review_trade(["Jonathan Aranda", "Grant Holmes"], ["Blake Snell"], f"week_{w}")["trade_date"] == "2026-08-09"


def test_find_trades_then_review():
    chat = fake_llm([J("find_trades", name="Zack Wheeler"),
                     J("review_trade", give=["Freddie Freeman"], get=["Zack Wheeler", "Rafael Devers"], date="2026-04-21"),
                     J("finish")])
    t = run_agent("回顧Zack Wheeler交易案", chat=chat)
    assert t["steps"][0]["result"]["count"] == 1 and t["steps"][1]["result"]["ok"] is True


def test_hyphen_normalized():
    from fbb.agent import normalize_text
    assert normalize_text("2026\u201104\u201121") == "2026-04-21"


def test_detect_teams():
    """第 6 輪：「Ozuna Lost The Job 那隊做了哪些交易」→ 模型把 Ozuna 當成球員。由 Python 先找出隊名。"""
    from fbb.agent import detect_teams
    assert detect_teams("Ozuna Lost The Job 那隊這季做了哪些交易？") == {"Ozuna Lost The Job": "聯盟隊伍"}
    assert detect_teams("in TSGH 撿人撿得好嗎") == {"🚧in TSGH": "聯盟隊伍"}
    assert detect_teams("Bobby Witt Jr. 運氣好嗎") == {}


def test_other_team_trade_subject():
    """第 6 輪：回顧 🚧in TSGH 的交易，回答卻寫「你得到的總分」→ 程式要抓出來。"""
    from fbb.agent import answer_problems
    steps = run_agent("x", chat=fake_llm([J("review_trade", give=["Sam Antonacci", "Kevin Gausman"], get=["Corbin Carroll"],
                                               date="2026-07-24", team="🚧in TSGH"), J("finish")]))["steps"]
    assert steps[0]["result"]["perspective"] == "🚧in TSGH"
    assert any("不是使用者的" in n for n in answer_problems("交易後你得到的總分 271.5 分。", "x", steps))
    assert not any("不是使用者的" in n for n in answer_problems("🚧in TSGH 換來的總分 271.5 分。", "x", steps))


def test_review_heading_by_program():
    """第 9 輪：prompt 要求回顧類問題寫「啟示」，模型還是寫「建議」→ 程式換標題。"""
    t = run_agent("我這季撿人撿得好不好？", chat=fake_llm([J("review_pickups"), J("finish")],
                                                    answer="**結論**：不錯。\n\n**建議**：少串流投手。"))
    assert "**啟示**" in t["answer"] and "**建議**" not in t["answer"]
    t = run_agent("Witt 運氣", chat=fake_llm([J("luck_check", name="witt"), J("finish")], answer="**建議**：趁低買。"))
    assert "**建議**" in t["answer"]                          # 一般問題不換


def test_team_typo_and_leaders():
    """使用者試用：「merril madness今年單週最高得分球員是誰」→ 隊名拼錯沒認出來、也沒有工具，只好反問哪一週。"""
    from fbb.agent import detect_teams
    from fbb.moves import _team_id
    from fbb.leaders import team_leaders
    assert detect_teams("merril madness今年單週最高得分球員是誰") == {"Merrill Madness": "使用者自己的隊伍"}
    assert detect_teams("hing 撿人") == {}                       # 短隊名不做模糊比對
    assert _team_id("merril madness") == 2
    r = team_leaders(None, "week")
    assert r["leaders"][0]["player"] == "Ketel Marte" and r["leaders"][0]["points"] == 62.5
    assert "第 8 週" in r["leaders"][0]["week"] and "14 天" in r["week_note"]   # 第 15 週含明星賽 14 天
    assert team_leaders("all", "week")["leaders"][0]["team"] == "富邦總冠軍看來下半季烙賽了"
    t = run_agent("merril madness今年單週最高得分球員是誰", chat=fake_llm([J("team_leaders"), J("finish")]))
    assert t["steps"][0]["result"]["ok"]


def test_league_best_pickups():
    """使用者試用：「除了我之外，誰撿到最好的球員」→ 工具只有自己隊的資料。加上全聯盟與「不含我」的清單。"""
    from fbb.pickups import review_pickups
    r = review_pickups(None)
    assert r["league_best_pickups"][0]["player"] == "Parker Messick"
    assert all(x["team"] != "Merrill Madness" for x in r["best_pickups_other_teams"])
    pts = [x["points_as_starter"] for x in r["league_best_pickups"]]
    assert pts == sorted(pts, reverse=True)


def test_review_answers_no_advice_no_fields():
    """使用者試用：回顧題寫「留著或拿去交易」、撿人寫成「這筆交易」、括號寫出 points_as_starter → 程式核對＋最後防線。"""
    from fbb.agent import answer_problems, final_cleanup
    steps = run_agent("x", chat=fake_llm([J("review_pickups"), J("finish")]))["steps"]
    bad = "- Messick 拿 492.0 分（points_as_starter）。\n- 這筆交易同時放掉 Landen Roupp。\n\n**啟示**：請留著或拿去交易。"
    notes = answer_problems(bad, "x", steps)
    assert any("points_as_starter" in n for n in notes) and any("不是交易" in n for n in notes) and any("留著" in n for n in notes)
    clean, dropped = final_cleanup(bad, steps)
    assert "points_as_starter" not in clean and "留著" not in clean and "**啟示**" not in clean and dropped
    steps2 = run_agent("x", chat=fake_llm([J("luck_check", name="witt"), J("finish")]))["steps"]
    assert final_cleanup("**建議**：趁低買。", steps2)[0] == "**建議**：趁低買。"     # 一般問題可以建議


def test_reliever_leaders():
    """使用者試用：「今年聯盟分數最高的後援投手是誰」→ 沒有可篩選類型的工具，拿全聯盟前 5 名回答，還把打者標成「先發」。
    ESPN 登記守位也不準（Reid Detmers 登記 RP、實際先發 32 場），改用 MLB 官方 gamesStarted。"""
    from fbb.leaders import season_leaders, pitcher_role
    from fbb.players import lookup
    r = season_leaders("後援投手")
    assert r["leaders"][0]["player"] == "Mason Miller" and r["leaders"][0]["saves"] == 38
    assert all(x["role"] == "後援投手" for x in r["leaders"])
    assert pitcher_role(lookup("Reid Detmers")["mlb_id"])[0] == "先發投手"
    assert season_leaders("all")["leaders"][0]["player"] == "Shohei Ohtani"
    t = run_agent("今年聯盟分數最高的後援投手是誰", chat=fake_llm([J("season_leaders", role="後援投手"), J("finish")]))
    assert t["steps"][0]["result"]["ok"] and t["steps"][0]["result"]["period_label"] == "2026 整季"


def test_leader_lines_need_names():
    """使用者試用（後援投手）：調度員填英文 relief pitcher 浪費一步；回答「其餘分別為 357.0、349.0…」只列分數沒寫名字。"""
    from fbb.agent import answer_problems, final_cleanup
    from fbb.leaders import season_leaders
    assert season_leaders("relief pitcher")["role"] == "後援投手"
    steps = run_agent("x", chat=fake_llm([J("season_leaders", role="後援投手"), J("finish")]))["steps"]
    assert steps[0]["result"]["ranking_lines"][0].startswith("第 1 名 Mason Miller（後援投手）365.0 分")
    notes = answer_problems("- Mason Miller 365.0 分\n- 其餘分別為 357.0、349.0 分", "x", steps)
    assert any("357" in n for n in notes) and not any("Mason Miller 365" in n for n in notes)
    assert final_cleanup("**啟示**\n  \n- 多一點。", steps)[0] == "**啟示**\n\n- 多一點。"


def test_leader_points_do_not_match_longer_numbers():
    """Gemini 測試第 19 題：Wheeler 57.0 分被比對到「Rafael Devers 57.5 分」那行 → 誤報沒寫名字。"""
    from fbb.agent import leader_name_errors
    steps = [{"kind": "tool", "request": {"tool": "team_leaders"},
              "result": {"leaders": [{"player": "Rafael Devers", "points": 57.5}, {"player": "Zack Wheeler", "points": 57.0}]}}]
    assert leader_name_errors("第 1 名 Rafael Devers 57.5 分\n第 2 名 Zack Wheeler 57.0 分", steps) == []
    assert leader_name_errors("第 2 名 57 分。", steps)                       # 真的沒寫名字還是要抓


def test_compare_chart():
    """使用者試用：「pete-crow armstrong 跟 Yordan Alvarez 得分比較，畫個圖」→ 畫了兩張單人圖，介面只顯示最後一張。
    改成一張比較圖（上：累計、下：近 4 個出賽週平均），誰超前由 Python 算。"""
    from fbb.charts import rolling_played
    assert rolling_played([10, None, 20, 30, 40, 50]) == [10.0, None, 15.0, 20.0, 25.0, 35.0]   # 沒出賽的週跳過、不當 0 分
    t = run_agent("x", chat=fake_llm([J("compare_chart", names=["pete-crow armstrong", "Yordan Alvarez"]), J("finish")]))
    r = t["steps"][0]["result"]
    assert r["ok"] and r["final_totals"] == {"Pete Crow-Armstrong": 538.5, "Yordan Alvarez": 598.0}
    assert "Yordan Alvarez 領先" in r["total_leader_changes"][0] and len(t["charts"]) == 1
    r = run_agent("x", chat=fake_llm([J("compare_chart", names=["Aaron Judge", "Zack Wheeler"]), J("finish")]))["steps"][0]["result"]
    assert r["total_leader_changes"] == ["2026-06-15 那週起 Zack Wheeler 超前 Aaron Judge"]
    # 模型還是用 weekly_chart 各畫一張 → 程式合成一張比較圖
    t = run_agent("x", chat=fake_llm([J("weekly_chart", name="Aaron Judge"), J("weekly_chart", name="Kyle Stowers"), J("finish")]))
    assert len(t["charts"]) == 1 and "合成" in t["steps"][1]["result"]["note"]


def test_flash_lite_leaks_field_names_with_digits_and_foreign_words():
    """Gemini Flash-Lite 測試：寫出「peak_4wk_avg」（欄位名稱含數字，以前沒被認出來）、「且 realmente 計入比分」（西班牙文）。"""
    from fbb.agent import answer_problems, final_cleanup, foreign_words
    steps = [{"step": 1, "kind": "tool", "request": {"tool": "compare_chart", "arguments": {}},
              "result": {"players": [{"name": "Yordan Alvarez", "peak_4wk_avg": 36.2}], "note": "exit velocity 與 launch angle"}}]
    notes = answer_problems("Alvarez 的 peak_4wk_avg 是 36.2 分，且 realmente 計入比分。", "比較 Alvarez", steps)
    assert any("peak_4wk_avg" in n for n in notes) and any("realmente" in n for n in notes)
    assert foreign_words("用 exit velocity 算；hong 隊；merril madness 的球員", "merril madness 最高分", steps) == []
    assert final_cleanup("只算先發且 realmente 計入比分的分數。", steps, "x")[0] == "只算先發且計入比分的分數。"


def test_projection_not_translated_as_touying():
    """11-26 使用者截圖（Groq）：「Drew Rasmussen 週投影 10.6 分」——weekly_projection 被直翻成「投影」，由程式改成「預估」。"""
    from fbb.agent import final_cleanup
    text, _ = final_cleanup("- Drew Rasmussen 週投影 10.6 分\n- Tatis 每週投影 8.9 分，投影只看交易前", [])
    assert "投影" not in text and "Drew Rasmussen 每週預估 10.6 分" in text and "Tatis 每週預估 8.9 分，預估只看" in text


def test_detect_dates_chinese_week_numbers():
    """11-26 使用者用 Flash-Lite 問「如果我在第五週用 Drew Rasmussen 換 Tatis」→ 程式沒認出「第五週」，模型反問哪一天。"""
    from fbb.agent import detect_dates
    assert detect_dates("如果我在第五週用Drew Rasmussen換Tatis，划算嗎") == {"week_5": "第五週"}
    assert list(detect_dates("第十週、第十二周、第二十五週、第 18 週")) == ["week_10", "week_12", "week_25", "week_18"]
    assert detect_dates("第一百週") == {}


def test_hypothetical_trade_lesson_in_retrospective():
    """11-26 Groq：「不划算……建議放掉或拿去交易 Rasmussen」（建議和結論矛盾）→ 聯盟版（回顧模式）的假設交易，
    最後一段改成「啟示」，內容由 Python 依預估＋回測寫好。課程版照舊可以給建議。"""
    from fbb.agent import _review_only, final_cleanup, resolve_date, review_heading, trade_lessons
    from fbb.moves import evaluate_trade, trade_lesson
    from fbb.session import Session, use
    assert "不換是對的" in trade_lesson(-1.7, -13.4) and "結果相反" in trade_lesson(-1.7, 5) and "差不多" in trade_lesson(0.5, 3)
    with use(Session(team=3)):                                                     # 🚧in TSGH 第 5 週（使用者的截圖）
        r = evaluate_trade(["Drew Rasmussen"], ["Fernando Tatis Jr."], resolve_date("week_5"))
    steps = [{"kind": "tool", "request": {"tool": "evaluate_trade"}, "result": r}]
    draft = "**結論**：不划算。\n\n**建議**：你已持有 Drew Rasmussen，建議「放掉或拿去交易」以免持續損失分數。"
    with use(Session(team=3, retrospective=True)):
        assert _review_only(steps)
        text, _ = final_cleanup(draft, steps)
        text = trade_lessons(review_heading(text, steps), steps)
    assert "**啟示**：" + r["lesson"] in text and "放掉" not in text and "建議" not in text and text.startswith("**結論**")
    with use(Session(team=3)):                                                  # 課程版：照舊是回測建議
        assert not _review_only(steps) and trade_lessons(draft, steps) == draft


def test_role_count_claims_checked():
    """11-27 Flash-Lite（MVP 題）：前 5 名只有 3 位先發投手，卻寫「排行榜前五名中有四位是先發投手」。"""
    from fbb.agent import TOOLS, count_errors, final_cleanup
    r = TOOLS["season_leaders"]("all", "season")
    assert r["role_counts"] == "前 5 名：先發投手 3 位、打者 2 位"
    steps = [{"kind": "tool", "request": {"tool": "season_leaders"}, "result": r}]
    bad = "**結論**：Ohtani 是 MVP。\n**啟示**：排行榜前五名中有四位是先發投手，顯示投手很重要。"
    assert count_errors(bad, steps) and not count_errors("前 5 名中有 3 位是先發投手", steps)
    assert not count_errors("兩位先發投手 Misiorowski 和 Schlittler 緊追在後", steps)        # 點名的不查
    text, removed = final_cleanup(bad, steps)
    assert "四位" not in text and text.startswith("**結論**") and removed


def test_bench_rule_found_and_no_unrelated_source():
    """11-27 Flash-Lite（為什麼板凳分數不算）：規則第一段沒被搜到 → 模型湊出「全壘打 +3 分」，程式又附上不相關的 OBP 出處。"""
    from fbb.agent import add_sources
    from fbb.rag import search
    assert any("板凳" in d["title"] for d in search("板凳分數不算")) and "板凳" in search("板凳")[0]["title"]   # 同分時關鍵字優先
    hr = next(d for d in search("全壘打幾分") if "打者計分" in d["title"])
    assert "一支全壘打實際 +6 分" in hr["text"]
    obp = {"title": "上壘率、OBP（on base percentage）", "source": "https://www.mlb.com/glossary/standard-stats/on-base-percentage", "tags": ["上壘"]}
    steps = [{"kind": "tool", "request": {"tool": "explain_term"}, "result": {"documents": [obp]}}]
    assert add_sources("只有先發欄位的分數會計入比分。", steps) == "只有先發欄位的分數會計入比分。"


def test_paragraph_breaks_before_headings():
    """11-27 Flash-Lite：「…Mason Miller。\\n**數據**：」「- 第 5 名…\\n**啟示**：」只換一行，Markdown 會黏在一起。"""
    from fbb.agent import paragraph_breaks
    text = "**結論**：A。\n**數據**：\n- 第 1 名 X\n- 第 5 名 Y\n**啟示**：Z"
    assert paragraph_breaks(text) == "**結論**：A。\n\n**數據**：\n- 第 1 名 X\n- 第 5 名 Y\n\n**啟示**：Z"
    assert paragraph_breaks("- 第 1 名 **Ohtani** 659 分") == "- 第 1 名 **Ohtani** 659 分"        # 行中的粗體不動


def test_notebook_run_my_team_and_empty_advice():
    """12-18 課程版 notebook 用 Groq 全部執行：bench_report 的 team 填 "my" → 找不到隊伍反問；
    OPS 排行最後多一段「**啟示** 此為純統計查詢，無需進行交易或撿人操作。」"""
    from fbb.agent import final_cleanup
    from fbb.moves import _team_id
    from fbb.session import Session, use
    with use(Session(team=5)):
        assert all(_team_id(x) == 5 for x in ("my", "My", "myself", "ours"))
    text, _ = final_cleanup("**結論**：OPS 最高是 Yordan Alvarez。\n\n**啟示**\n此為純統計查詢，無需進行交易或撿人操作。", [])
    assert text == "**結論**：OPS 最高是 Yordan Alvarez。"
    keep = "**結論**：不划算。\n\n**建議**：不需要換，留著 A。"
    assert final_cleanup(keep, [])[0] == keep                       # 真的建議（不需要換）不能被當成空段落刪掉
