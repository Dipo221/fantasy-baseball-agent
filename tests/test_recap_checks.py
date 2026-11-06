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
            "第 7 天（7/26 週日）我方追平，Connor Prielipp 拿下全場最高的 18.0 分。")
    assert program_checks(text, w16) == []
