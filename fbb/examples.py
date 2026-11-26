"""網站「問軍師」的範例問題：依類別分組，而且跟著使用者選的隊伍換（用那隊真的球員、對手、交易、選秀）。

2026-11-27 使用者：剛用的人不知道能問什麼 → 分類＋展開選單引導；問題要像是根據自己隊伍問的，
不然會以為是固定答案；畫圖也要有範例，讓大家知道有這個功能。
每個類別的題數固定（網站上的按鈕數量固定，換隊時只換文字）。題目都是測試過答得好的類型。
"""
from functools import lru_cache

from .data import load_season
from .session import Session, use

CATEGORIES = ["🏆 我這隊的整季", "🔄 交易與撿人", "💰 競標選秀", "⚾ 球員", "📈 畫圖", "📊 數據排行", "📖 規則與名詞"]
COUNTS = {"🏆 我這隊的整季": 5, "🔄 交易與撿人": 4, "💰 競標選秀": 4, "⚾ 球員": 4, "📈 畫圖": 3, "📊 數據排行": 5, "📖 規則與名詞": 4}
RULES = ["全壘打在我們聯盟值幾分？", "板凳上的球員分數算不算？", "H2H 積分制是什麼？", "xwOBA 是什麼？跟 wOBA 差在哪？"]


def _rival(t):
    """對手：季後賽把這隊淘汰的那隊；冠軍 → 冠軍戰對手；沒進季後賽 → 最終名次在前一名的隊伍。"""
    from .team_season import _playoff_games
    season = load_season()
    names = {v["name"]: k for k, v in season.teams.items()}
    for g in _playoff_games(t):
        if g.get("result") == "敗" and "排名賽" not in g["round"] and "名次賽" not in g["round"]:
            return season.team_name(names.get(g["opponent"].replace("（你）", ""), t))
    if season.teams[t]["final_rank"] == 1:
        g = [g for g in _playoff_games(t) if g["round"] == "冠軍戰"]
        if g:
            return g[0]["opponent"].replace("（你）", "")
    rank = season.teams[t]["final_rank"]
    other = next(k for k, v in season.teams.items() if v["final_rank"] == (rank - 1 if rank > 1 else 2))
    return season.team_name(other)


def _hypothetical_trade(t):
    """「如果我在第 10 週用 A 換 B」：A 是那天這隊的打者、B 是別隊整季分數差不多的打者，而且 evaluate_trade 真的跑得出來。"""
    from .agent import resolve_date
    from .moves import _daily_points, _roster_ids, evaluate_trade
    from .players import _snapshot
    players, _ = _snapshot()
    pts = _daily_points()
    day = resolve_date("week_10")
    total = lambda mid: sum(pts.get(mid, {}).values())
    hitter = lambda mid: mid in players and players[mid]["pitcher"] is False          # _roster_ids 回傳的是 MLB 編號
    mine = sorted((m for m in _roster_ids(t, day) if hitter(m)), key=total, reverse=True)
    if len(mine) < 3:
        return None
    give = mine[2]                                                    # 隊上第 3 好的打者（不是招牌球星，比較像真的會拿去換）
    others = [m for o in load_season().teams if o != t for m in _roster_ids(o, day) if hitter(m)]
    for get in sorted(others, key=lambda m: abs(total(m) - total(give)))[:5]:
        a, b = players[give]["name"], players[get]["name"]
        with use(Session(team=t)):
            if evaluate_trade([a], [b], day).get("ok"):
                return f"如果我在第 10 週用 {a} 換 {b}，划算嗎？"
    return None


@lru_cache(maxsize=16)
def examples_for(team):
    """{類別: [問題…]}，每個類別的題數固定（COUNTS）。"""
    from .draft import picks
    from .leaders import team_leaders
    from .moves import find_trades
    from .names import norm
    from .statcast import expected_stats
    season = load_season()
    t = int(team)
    with use(Session(team=t)):
        leaders = team_leaders(None, "season")["leaders"]
        trades = find_trades(None, None).get("trades", [])
        trades = [x for x in trades if x.get("involves_you")]
        league = team_leaders("all", "season")["leaders"]
    hitters = [r["player"] for r in leaders if r["role"] == "打者"]
    pitchers = [r["player"] for r in leaders if r["role"] != "打者"]
    top = leaders[0]["player"]
    second = leaders[1]["player"] if len(leaders) > 1 else "Yordan Alvarez"
    star = next((r["player"] for r in league if r["role"] == "打者" and r["player"] not in hitters), "Yordan Alvarez")
    qualified = {norm(n) for n in expected_stats(2026, "batter")["name"]}
    luck_hitter = next((h for h in hitters if norm(h) in qualified), "Juan Soto")
    made = season.teams[t]["playoff_seed"] <= season.league["playoff_team_count"]
    champion = season.teams[t]["final_rank"] == 1
    mine = sorted((p for p in picks() if p["team"] == t), key=lambda p: -p["price"])
    trade_q = (f"回顧我用 {trades[0]['review_args']['give'][0]} 換 {trades[0]['review_args']['get'][0]} 的那筆交易"
               if trades else "全聯盟誰做過最盤的交易？")
    hypo = _hypothetical_trade(t) or "第 10 週我隊上哪裡最弱？該撿哪個自由球員？"
    out = {
        "🏆 我這隊的整季": [
            "我是怎麼拿到冠軍的？" if champion else ("我最終排第幾？季後賽輸在哪？" if made else "我最終排第幾？為什麼沒進季後賽？"),
            "我是不是很衰？賽程有沒有坑我？",
            f"我跟 {_rival(t)} 今年對戰幾勝幾敗？",
            "我這季誰最有貢獻？",
            "我是不是常常忘記調陣容？卡了多少分數在板凳？"],
        "🔄 交易與撿人": ["我這季做的交易有賺嗎？" if trades else "全聯盟誰交易最多？", trade_q, "我撿人撿得好不好？最後悔放掉誰？", hypo],
        "💰 競標選秀": [
            "我選秀最虧的是誰？",
            f"我花 ${mine[0]['price']} 標的 {mine[0]['player']} 盤不盤？" if mine else "我標最貴的前三隻盤不盤？",
            "我選秀選得怎樣？跟最後名次比呢？",
            "今年全聯盟選秀最大的盤子是誰？"],
        "⚾ 球員": [
            f"{top} 今年拿幾分？表現怎樣？",
            f"{luck_hitter} 今年是不是運氣不好？",
            f"{pitchers[0]} 最好的一場是哪天？" if pitchers else "今年聯盟分數最高的先發投手是誰？",
            "今年聯盟分數最高的後援投手是誰？"],
        "📈 畫圖": [
            f"畫出 {top} 每週得分的走勢圖",
            f"比較 {top} 和 {second}，畫圖比較一下",
            f"{hitters[0] if hitters else top} 跟 {star} 誰比較強？畫圖比較"],
        "📊 數據排行": ["我隊的打擊率排聯盟第幾？", "我隊投手的 ERA 排第幾？", "這季誰的 OPS 最高？",
                       "xERA 跟 ERA 落差最大的投手是誰？", "今年 xwOBA 進步最多的打者是誰？"],
        "📖 規則與名詞": RULES,
    }
    assert all(len(out[c]) == COUNTS[c] for c in CATEGORIES)
    return out
