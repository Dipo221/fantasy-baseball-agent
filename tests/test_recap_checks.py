"""戰報的程式核對：用試跑時真的出現過的錯誤句子當測試（不需要呼叫 LLM）。"""
import pytest

from fbb.data import load_season
from fbb.recap import build_facts, program_checks, situation


@pytest.fixture(scope="module")
def w16():
    return build_facts(load_season(), 16, 2)          # 303.5 : 303.5 平手的那週


def test_situation_labels():
    assert situation(-52, 2.5).startswith("反超")
    assert situation(0.5, -39.5).startswith("被反超")
    assert situation(-30, -89).startswith("落後擴大")
    assert situation(-89, -83.5).startswith("落後縮小")
    assert situation(-29.5, 0) == "追平"


def test_fake_comeback_is_caught(w16):
    """第 1 版：第 3 天還落後 83.5 分，卻寫「翻盤」。"""
    notes = program_checks("第 3 天（7/22 週三）我方終於翻盤，拿下 40.0 分，累計仍落後 83.5 分。", w16)
    assert any("翻盤" in n for n in notes)


def test_field_name_is_caught(w16):
    """第 1 版：把程式欄位 lead_changes 寫進戰報。"""
    assert any("lead_changes" in n for n in program_checks("本週沒有領先交換（lead_changes 為 0）。", w16))


def test_wrong_best_player_is_caught(w16):
    """第 2 版：第 7 天全場最高是對手的 Connor Prielipp（18 分），不是 Ranger Suarez（14 分）。"""
    text = "第 7 天（7/26 週日）我方追平。Ranger Suarez 交出全場最高的 14.0 分。"
    assert any("全場最高是 Connor Prielipp" in n for n in program_checks(text, w16))


def test_combined_points_must_name_all_players(w16):
    """第 2 版：44.5 分是四個人的合計，只寫了三個人。"""
    text = "Ranger Suarez、Geraldo Perdomo、Kyle Stowers 合計 44.5 分。"
    assert any("少寫了 Carson Whisenhunt" in n for n in program_checks(text, w16))


def test_missing_final_score_is_caught(w16):
    """第 3 版：通篇沒寫最終比分。"""
    assert any("最終比分" in n for n in program_checks("雙方握手言和。", w16))


def test_correct_sentence_passes(w16):
    text = ("Merrill Madness 與富邦總冠軍看來下半季烙賽了以 303.5 : 303.5 握手言和。"
            "第 7 天（7/26 週日）我方追平，Connor Prielipp 拿下全場最高的 18.0 分。"
            "扯後腿：Joe Ryan 失 8 分；Jonathan Aranda 整週吞 11 次三振；對手 Jake McCarthy 吞 9 次三振，Sonny Gray 失 5 分。")
    assert program_checks(text, w16) == []


def test_made_up_superlative_is_caught(w16):
    """第 4 版：說第 4 天是「縮小分差最大」「首次」單日贏球，其實是第 5 天最大、第 3 天就首次贏了。"""
    text = "第 4 天（7/23 週四）Shane Bieber 22.0 分。此役是本週我方縮小分差的最大單日貢獻，亦是首次將日差轉為正向的關鍵。"
    assert any("最大" in n for n in program_checks(text, w16))


def test_drag_facts(w16):
    """扯後腿：Joe Ryan 第 1 天 4 局失 8 分（-9 分）；Aranda、Okamoto 各吞 11 次三振。"""
    d = w16["drag"]["我方"]
    assert d["worst_single_days"][0]["name"] == "Joe Ryan" and d["worst_single_days"][0]["points"] == -9.0
    assert {x["name"] for x in d["strikeout_leaders"]} == {"Jonathan Aranda", "Kazuma Okamoto"}
    assert d["strikeout_leaders"][0]["points_lost_to_strikeouts"] == -16.5
    assert w16["highlights"]["week_mvp"]["我方"]["name"] == "Rafael Devers"
    assert w16["highlights"]["first_day_my_team_won_the_day"].startswith("第 3 天")


def test_narrow_space_in_name_is_normalized(w16):
    """第 5 版：LLM 用了 U+202F 窄空白「Jonathan Aranda」，字串比對會失敗。"""
    text = "Jonathan Aranda 整週吞 11 次三振。"
    assert not any("Jonathan Aranda" in n for n in program_checks(text, w16))


def test_missing_strikeout_king_is_caught(w16):
    assert any("吞 K 王：Jonathan Aranda" in n for n in program_checks("雙方 303.5 : 303.5 平手。", w16))


def test_unsupported_number_sentence_is_dropped(w16):
    """第 6 版：寫手把兩人的三振扣分自己加總成 -33.0，改兩次都沒改掉 → 程式刪掉那句。"""
    from fbb.recap import drop_unsupported_sentences
    text = "我方負分總計 -55.0 分。Aranda 與 Harper 兩人共因 11 次三振損失 -33.0 分。Joe Ryan 失 8 分。"
    out, removed = drop_unsupported_sentences(text, w16)
    assert "33.0" not in out and "-55.0" in out and "Joe Ryan" in out
    assert len(removed) == 1


def test_number_note_quotes_the_sentence(w16):
    notes = program_checks("雙方 303.5 : 303.5 平手。兩人共損失 -33.0 分。", w16)
    assert any("「兩人共損失 -33.0 分。」" in n for n in notes)


def test_games_played_not_days(w16):
    assert "games_played" in w16["highlights"]["week_mvp"]["我方"]
    assert "Jonathan Aranda 整週被三振 11 次，三振被扣 16.5 分" in w16["drag"]["我方"]["strikeout_leaders"][0]["summary"]


def test_wrong_week_high_is_caught(w16):
    """第 7 版：說本週我方單日最高是 Jared Jones 20 分，其實是 Zack Wheeler 24 分。"""
    text = "Emerson Hancock 砍下 14 分，但本週我方單日最高得分仍是第 5 天 Jared Jones 的 20 分。"
    assert any("本週我方單日最高是 Zack Wheeler" in n for n in program_checks(text, w16))


def test_combined_with_other_wording(w16):
    """第 7 版：用「共同貢獻」而不是「合計」，一樣要列出四個人。"""
    text = "Ranger Suarez 與 Geraldo Perdomo 及 Kyle Stowers 共同貢獻 44.5 分。"
    assert any("少寫了 Carson Whisenhunt" in n for n in program_checks(text, w16))


def test_strikeout_king_needs_count(w16):
    """第 7 版：提到 Aranda 但沒寫 11 次三振。"""
    notes = program_checks("三振災難的 Jonathan Aranda（-4.5 分）。", w16)
    assert any("吞 K 王：Jonathan Aranda" in n for n in notes)


def test_v8_issues(w16):
    """第 8 版：「根據 highlights」寫出欄位名稱；第 7 天只是追平卻寫「逆轉」（句子本身沒寫第幾天）；只寫姓的 MVP 被誤報。"""
    notes = program_checks("根據 highlights，雙方 303.5 : 303.5 平手。", w16)
    assert any("highlights" in n for n in notes)
    notes = program_checks("第 7 天（7/26 週日）最後一天。Ranger Suarez 砍下 14 分，完成絕佳逆轉。", w16)
    assert any("逆轉" in n for n in notes)
    notes = program_checks("本週雙方的 MVP 已如前述，Devers 的穩定輸出與 Bibee 的高分表現各自亮眼。", w16)
    assert not any("MVP" in n for n in notes)


def test_situation_quotes_removed(w16):
    from fbb.recap import postprocess
    assert postprocess("我方開局即「開始落後 30 分」。", w16) == "我方開局即開始落後 30 分。"


def test_misspelled_name_is_fixed():
    """第 9 版（第 23 週）：寫手把 Kyle Stowers 拼成 Kyle Stovers → 程式自動改正。"""
    from fbb.recap import build_facts, fix_names, unknown_name_errors
    f = build_facts(load_season(), 23, 2)
    text, fixed = fix_names("Kyle Stovers 整週被三振 10 次。Elly De La Cruz 吞 9 次。", f)
    assert text.startswith("Kyle Stowers") and fixed == [("Kyle Stovers", "Kyle Stowers")]
    assert unknown_name_errors("Mike Trout 轟出全壘打。Merrill Madness 獲勝。", f) == \
        ["「Mike Trout」不是本週雙方名單裡的球員，請確認名字或刪掉"]


def test_bench_paragraph_removed_any_wording(w16):
    """第 9 版（第 1 週）：板凳沒有分數，寫手換了寫法「本週板凳上並無任何白白浪費的分數」→ 整段刪掉。"""
    from fbb.recap import postprocess
    text = "雙方平手。\n\n**扯後腿**\nJoe Ryan 失 8 分。\n\n本週板凳上並無任何「白白浪費的分數」可供提及。\n\n期待下週。"
    out = postprocess(text, w16)
    assert "板凳" not in out and "期待下週" in out and "扯後腿" in out
    out = postprocess("雙方平手。\n\n**板凳上的遺憾**\n\n本週沒有板凳分數。\n\n期待下週。", w16)
    assert "板凳" not in out and out.endswith("期待下週。")


def test_playoff_stage_names():
    """第 25 週：第 3、4 名打的是季軍戰；冠軍戰是第 1、2 名；第 16 週平手會出現在交手紀錄。"""
    from fbb.recap import stage_of
    s = load_season()
    stage = lambda w, t: stage_of(s, w, s.matchup(w, t)[1])
    assert stage(25, 2) == "季軍戰（第 3 名決定戰）"
    yunlin = next(t for t, v in s.teams.items() if v["name"] == "Yunlin Bear")
    assert stage(25, yunlin) == "冠軍戰"
    assert stage(24, 2) == "季後賽準決賽" and stage(23, 2) == "季後賽首輪" and stage(16, 2) == "例行賽"
    f = build_facts(s, 25, 2)
    assert f["previous_meetings_this_season"][-1] == {"week": 16, "my": 303.5, "opp": 303.5, "result": "平手"}
    assert f["final_standings"]["my_team"] == 3


@pytest.fixture(scope="module")
def w25():
    return build_facts(load_season(), 25, 2)          # 季軍戰：第 2 天起一路領先，沒有換人領先過


def test_v10_issues(w25):
    """第 10 版（第 25 週）：一路領先卻在標題寫「逆襲」；第 2 天其實是「取得領先」卻寫「領先擴大」；
    第 1 天雙方都 0 分卻有「最佳球員」。"""
    notes = program_checks("**Merrill Madness 逆襲季軍戰　最終 366.5‑310.0 取勝**", w25)
    assert any("逆襲" in n for n in notes)
    notes = program_checks("第 2 天（9/22 週二）Jared Jones 拿下 31.0 分，單日領先擴大至 58.5 分。", w25)
    assert any("取得領先 58.5 分" in n for n in notes)
    assert w25["daily"][0]["my_best_player"] is None and w25["daily"][0]["best_player_both_teams"] is None


def test_v11_issues(w25):
    """第 11 版（第 25 週）：
    - 「從 58.5 分縮至 36 分」：第 4 天其實從 45 分縮到 36 分（58.5 剛好是事實裡別處的數字，數字檢查攔不到）
    - 「兩人合計吞掉 13.5 分」：自己加總（13.5 也剛好在事實裡別處出現）
    - 最後一句沒寫第幾天，不能沿用上一段的「第 4 天」"""
    notes = program_checks("第 4 天（9/24 週四）我方 57.0 分對手 66.0 分，累計領先從 58.5 分縮至 36 分。", w25)
    assert any("從 45 分變成 36 分" in n for n in notes)
    notes = program_checks("Corey Seager 與 Jake Bauers 兩人合計吞掉 13.5 分的三振罰分。", w25)
    assert any("13.5" in n and "自己加總" in n for n in notes)
    text = "第 4 天（9/24 週四）Patrick Sandoval 在板凳上得 3.0 分。\n\n我方以關鍵時刻的領先擴大笑到最後。"
    assert not any("領先擴大" in n for n in program_checks(text, w25))


def test_correct_totals_pass(w25):
    text = "我方以 366.5 比 310.0 獲勝。我方負分合計 -37.0 分。Jake Bauers 整週被三振 12 次，累計被扣 18 分。"
    assert not any("自己加總" in n for n in program_checks(text, w25))


def test_multi_day_paragraph_no_false_alarm(w25):
    """第 12 版：前句寫「第 3 天與第 4 天」，下一句講第 3 天的「從 58.5 分縮小至 45 分」是對的，不能誤報。"""
    text = "第 3 天（9/23 週三）與第 4 天（9/24 週四）出現領先縮小的局面。Sonny Gray 拿 18 分，將我方領先從 58.5 分縮小至 45 分。"
    assert not any("58.5" in n for n in program_checks(text, w25))


def test_margin_written_as_score(w25):
    """第 12 版（第 25 週）：第 7 天我方得 93.5 分、淨勝 48 分，卻寫「單日貢獻 48 分」。"""
    text = "第 7 天（9/27 週日）Zack Wheeler 以 18 分領銜，單日貢獻 48 分，將領先擴大至 56.5 分。"
    assert any("淨勝分" in n for n in program_checks(text, w25))
    ok = "第 7 天（9/27 週日）我方單日拿下 93.5 分，淨勝 48 分，Zack Wheeler 得 18 分。"
    assert not any("淨勝分" in n for n in program_checks(ok, w25))
    assert w25["daily"][6]["day_summary"] == "我方單日得 93.5 分、對手單日得 45.5 分，我方單日淨勝 48 分"


def test_margin_with_lead_word_is_ok():
    """第 23 週：「單日取得 30.5 分的領先」「單日拿下 54.5 分的最大單日差距」是在講淨勝，不能誤報。"""
    f = build_facts(load_season(), 23, 2)
    text = ("第 4 天（9/10 週四）Jared Jones 貢獻 28 分，單日取得 30.5 分的領先。"
            "第 7 天（9/13 週日）單日拿下 54.5 分的最大單日差距。")
    assert not any("淨勝分" in n for n in program_checks(text, f))


def test_traditional_conversion_char_by_char():
    """第 15 週：OpenCC 整段轉換把「投手表現」改成「投手錶現」；逐字轉換只改真正的簡體字。"""
    from fbb.recap import to_traditional
    assert to_traditional("投手表現与发挥") == "投手表現與發揮"


def test_chart_name_without_emoji():
    from fbb.charts import no_emoji
    assert no_emoji("🚧in TSGH") == "in TSGH"


def test_v14_issues():
    """第 14 版（全季批次）：
    - 第 7 週「Zack Wheeler 爆發，單日斬獲 101.0 分」：101 是全隊當天得分
    - 第 5 週對手隊名被拆開改寫成「富邦總冠軍 看似下半季烙賽的對決」"""
    S = load_season()
    w7 = build_facts(S, 7, 2)
    text = "隨後在第 7 天（5/17 週日），Zack Wheeler 爆發，單日斬獲 101.0 分，對手僅得 24.5 分。"
    assert any("Zack Wheeler 頭上" in n for n in program_checks(text, w7))
    ok = "第 7 天（5/17 週日）我方單日拿下 101 分，Zack Wheeler 貢獻 26 分。"
    assert not any("頭上" in n for n in program_checks(ok, w7))
    w5 = build_facts(S, 5, 2)
    assert any("隊名" in n for n in program_checks("Merrill Madness 逆轉富邦總冠軍 看似下半季烙賽的對決", w5))
    assert not any("隊名" in n for n in program_checks("Merrill Madness 擊敗富邦總冠軍看來下半季烙賽了", w5))


def test_v15_false_alarms():
    """第 15 版（第 10、14 週）：
    - 「第 5、6 天雖有領先縮小，但第 7 天再度擴大領先」：要看得懂「第 5、6 天」
    - 「第 4 天被反超之後……第 5 天與第 6 天持續擴大劣勢」：反超講的是第 4 天
    - 「雖未翻盤」：否定說法不算"""
    from fbb.recap import days_in
    assert days_in("第 5、6 天雖有領先縮小") == [5, 6]
    assert days_in("第 5 至 7 天") == [5, 6, 7]
    assert days_in("第 5 天與第 6 天") == [5, 6]
    S = load_season()
    w10, w14 = build_facts(S, 10, 2), build_facts(S, 14, 2)
    t10 = "第 5、6 天雖有領先縮小，但第 7 天（6/7 週日）再度擴大領先至 59.5 分。"
    assert not any("領先縮小" in n for n in program_checks(t10, w10))
    t14 = ("局勢的關鍵轉折點出現在第 4 天被反超之後，隨後第 5 天與第 6 天持續擴大劣勢。"
           "第 7 天 Joe Ryan 與 Emerson Hancock 聯手追分，雖未翻盤，仍留下亮點。")
    assert not any("反超" in n or "翻盤" in n for n in program_checks(t14, w14))


# ---------- 聯盟版：中立視角、風格（v16） ----------
def test_neutral_situation_subject_is_the_leader():
    from fbb.recap import neutral_situation
    assert neutral_situation(-30, -89, "A", "B") == "B 領先擴大：從領先 30 分變成領先 89 分"
    assert neutral_situation(5, -10, "A", "B") == "B 反超：從落後 5 分變成領先 10 分"
    assert neutral_situation(10, 4, "A", "B") == "A 領先縮小：從領先 10 分變成領先 4 分"
    assert neutral_situation(-29.5, 0, "A", "B") == "兩隊追平"


def test_neutral_view_has_no_side_words(w16):
    import json
    import re
    from fbb.recap import neutral_view
    s = neutral_view(w16)
    v = json.loads(s)
    assert "我方" not in s and "對手" not in s
    assert not re.findall(r'"(my_\w+|opp_\w+|my|opp|opponent)"', s)
    assert v["team_a"] == w16["my_team"] and v["team_b"] == w16["opponent"]
    assert v["daily"][1]["situation"].startswith(w16["opponent"] + " 領先擴大")


def test_trend_subject_same_clause_only(w16):
    """第 16 週第 2 天：我方落後擴大 30 → 89。「對手領先擴大」是對的；前面幾個子句外的「對手」不算主詞（舊戰報第 13 週誤報過）。"""
    from fbb.recap import lead_claim_errors, to_team_view
    ok = ["第 2 天（7/21 週二）對手領先擴大到 89 分。", "第 2 天（7/21 週二）對手狂轟，我方落後擴大至 89 分。",
          "第 2 天（7/21 週二）我方僅得 16.5 分，對手攻下 105.5 分，最終落後擴大至 89 分。"]
    assert all(not lead_claim_errors(t, w16) for t in ok)
    assert lead_claim_errors("第 2 天（7/21 週二）領先縮小到 89 分。", w16)
    b = w16["opponent"]
    assert not lead_claim_errors(to_team_view(f"第 2 天（7/21 週二）{b} 領先擴大，差距來到 89 分。", w16), w16, neutral=True)
    assert lead_claim_errors(to_team_view(f"第 2 天（7/21 週二）{b} 落後擴大至 89 分。", w16), w16, neutral=True)


def test_team_names_with_emoji_round_trip():
    from fbb.recap import from_team_view, to_team_view
    f = build_facts(load_season(), 24, 2)                    # 對手是「🚧in TSGH」，寫手常省略表情符號
    assert to_team_view(f"in TSGH 與 {f['opponent']} 都是 Merrill Madness 的對手", f) == "對手 與 對手 都是 我方 的對手"
    assert from_team_view("我方贏了對手", f) == f"Merrill Madness贏了{f['opponent']}"


def test_neutral_checks_need_both_names_and_no_my_side(w16):
    from fbb.recap import neutral_checks
    notes = neutral_checks("我方本週表現不錯，最終 303.5 : 303.5 平手。", w16)
    assert any("不要用「我方」" in n for n in notes) and sum("兩隊隊名都要完整寫出" in n for n in notes) == 2


def test_roast_style_must_not_insult_people(w16):
    from fbb.recap import STYLES, insult_errors, writer_prompt
    assert insult_errors("Aranda 整週被三振 11 次，三振被扣 16.5 分，手感冰冷。") == []
    assert insult_errors("這隊真是廢物。")
    p = writer_prompt(neutral=True, style="roast")
    assert STYLES["roast"][1] in p and "不要用「我方」「對手」" in p and "用「我方」稱呼 my_team" not in p


def test_double_negative_deduction_is_fixed(w16):
    """試寫時出現「合計倒扣 -42.5 分」：扣就已經是負的，負號重複由程式拿掉。"""
    from fbb.recap import postprocess
    assert postprocess("負分出賽 19 次、合計倒扣 -42.5 分，被扣 - 13.5 分。", w16) == "負分出賽 19 次、合計倒扣 42.5 分，被扣 13.5 分。"
    assert postprocess("單日 -9.0 分最慘。", w16) == "單日 -9.0 分最慘。"           # 一般的負分不動
