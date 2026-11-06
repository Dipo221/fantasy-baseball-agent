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
    assert any("吞 K 王 Jonathan Aranda" in n for n in program_checks("雙方 303.5 : 303.5 平手。", w16))
