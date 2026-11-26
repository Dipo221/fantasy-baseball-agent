"""網站範例問題：分類、跟著隊伍換（11-27 使用者要求）。"""
from fbb.data import load_season
from fbb.examples import CATEGORIES, COUNTS, examples_for

season = load_season()


def test_every_team_has_fixed_counts_and_own_players():
    for t in season.teams:
        ex = examples_for(t)
        assert [len(ex[c]) for c in CATEGORIES] == [COUNTS[c] for c in CATEGORIES]     # 網站按鈕數量固定
        assert ex["🔄 交易與撿人"][3].startswith("如果我在第 10 週用 ")                    # 每隊都有試算得出來的假設交易
        assert any("畫圖" in q or "走勢圖" in q for q in ex["📈 畫圖"])


def test_personalized():
    hong, bear = examples_for(4), examples_for(7)
    assert "Shohei Ohtani" in hong["📈 畫圖"][0] and "$109" in hong["💰 競標選秀"][1]
    assert bear["🏆 我這隊的整季"][0] == "我是怎麼拿到冠軍的？" and "🚧in TSGH" in bear["🏆 我這隊的整季"][2]
    assert hong["🏆 我這隊的整季"][0].endswith("為什麼沒進季後賽？")
    assert "回顧我用 Zack Wheeler 換 Freddie Freeman" in hong["🔄 交易與撿人"][1]
    assert bear["🔄 交易與撿人"][:2] == ["全聯盟誰交易最多？", "全聯盟誰做過最盤的交易？"]      # 冠軍整季 0 交易


def test_team_without_trades_says_so():
    """11-27：Yunlin Bear 問「我這季做的交易有賺嗎」，模型拿全聯盟 16 筆回答。"""
    from fbb.moves import find_trades
    from fbb.session import Session, use
    with use(Session(team=7)):
        r = find_trades(None, "我", review=True)
        assert r["count"] == 0 and r["summary"].startswith("Yunlin Bear這季沒有做任何交易")
        assert "全聯盟" in find_trades(None, None)["scope"]


def test_team_id_accepts_model_wordings():
    """11-27：模型把 team 填成 "default"、"使用者"、"使用者自己的隊伍"（照抄 detected_teams 的標籤）。"""
    from fbb.moves import _team_id
    from fbb.session import Session, use
    with use(Session(team=10)):
        assert {_team_id(x) for x in ("使用者自己的隊伍", "使用者", "default", "我的隊伍", None, "")} == {10}
        assert _team_id("hong") == 4
