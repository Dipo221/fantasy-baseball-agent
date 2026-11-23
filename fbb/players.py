"""① 球員分析的工具：全部由 Python 計算，LLM 只負責選工具、把結果寫成人話。

資料：data/season2026/mlb_logs.json.gz（MLB 逐場紀錄快照）、Statcast CSV、ESPN 快照（判斷球員在哪一隊）。
"""
import datetime as dt
import difflib
import gzip
import json
from functools import lru_cache

from .constants import SEASON
from .session import my_team
from .data import DATA, load_season
from .names import norm
from .scoring import player_points
from .statcast import expected_stats

CATEGORY = {  # statId → 中文類別（用來拆解「分數從哪裡來」）
    1: "安打", 6: "長打", 5: "全壘打", 10: "保送", 20: "得分", 21: "打點", 23: "盜壘", 24: "盜壘失敗",
    27: "被三振", 30: "完全打擊", 72: "守備失誤",
    34: "投球局數（出局數）", 48: "三振", 37: "被安打", 39: "保送", 45: "自責分", 46: "被全壘打", 57: "救援成功",
    58: "救援失敗", 60: "中繼成功", 62: "完投", 63: "優質先發",
}


@lru_cache(maxsize=1)
def _snapshot():
    raw = json.loads(gzip.decompress((DATA / "mlb_logs.json.gz").read_bytes()))
    players = {}
    for mid, p in raw["players"].items():
        logs = {d: {int(k): v for k, v in st.items()} for d, st in p["logs"].items()}
        players[int(mid)] = {**p, "mlb_id": int(mid), "logs": logs}
    return players, {int(k): v["mlb_id"] for k, v in raw["espn_to_mlb"].items()}


@lru_cache(maxsize=1)
def _owner_map():
    """MLB id → 在聯盟哪一隊。球季最後一天還在名單上就寫隊名；不在的話寫「自由球員」並註明最後待過哪一隊、到哪天
    （例如 Aaron Judge 最後幾天在傷兵名單、最後一週被釋出，只寫「自由球員」會誤導）。"""
    season = load_season()
    _, espn_to_mlb = _snapshot()
    last_day = max(season.days)
    seen = {}
    for sp in sorted(season.days):
        for tid, rows in season.days[sp]["teams"].items():
            for pid, *_ in rows:
                if pid in espn_to_mlb:
                    seen[espn_to_mlb[pid]] = (sp, season.team_name(tid))
    out = {}
    for mid, (sp, team) in seen.items():
        if sp == last_day:
            out[mid] = team
        else:
            d = season.days[sp]["date"]
            out[mid] = f"自由球員（球季結束時不在任何隊伍名單上；最後在 {team}，到 {int(d[5:7])}/{int(d[8:])}）"
    return out


def lookup(name):
    """找球員：先比對正規化後的全名，再用相似度（容許拼錯）。回傳 None 表示找不到。"""
    players, _ = _snapshot()
    key = norm(name)
    index = {}
    for mid, p in players.items():
        for n in {p["name"], p.get("espn_name") or p["name"]}:
            index.setdefault(norm(n), mid)
    mid = index.get(key)
    if mid is None:
        close = difflib.get_close_matches(key, index, n=1, cutoff=0.8)
        mid = index[close[0]] if close else None
    if mid is None:                                  # 只打姓（例如 Witt）：唯一符合才算
        hits = [m for k, m in index.items() if k.endswith(key) and len(key) >= 4]
        mid = hits[0] if len(set(hits)) == 1 else None
    if mid is None:
        return None
    p = players[mid]
    team = _owner_map().get(mid, "自由球員（整季都沒有被聯盟任何一隊放進名單）")
    return {"mlb_id": mid, "name": p["name"], "type": "投手" if p["pitcher"] else "打者",
            "fantasy_team": team, "availability": availability(team)}


def availability(team):
    """這位球員對「我方」來說拿不拿得到：Python 判斷好，建議要照這個寫（不要叫使用者去撿別隊的球員）。"""
    mine = load_season().team_name(my_team())
    if team == mine:
        return f"已經在你的隊伍（{mine}）：建議只能是「繼續留著」或「放掉／拿去交易」"
    if team.startswith("自由球員"):
        return "自由球員：可以直接撿，不用交易"
    return f"在別隊（{team}）：要用交易才拿得到，不能直接撿"


def _games(mid, start=None, end=None):
    players, _ = _snapshot()
    logs = players[mid]["logs"]
    return {d: st for d, st in sorted(logs.items()) if (not start or d >= start) and (not end or d <= end) and
            (st.get(16) or st.get(34) or st.get(35))}


def fantasy_summary(name, start=None, end=None):
    """依聯盟規則算某段期間的 Fantasy 分數：總分、場數、每場平均、每月、最好／最差、分數來源拆解。"""
    p = lookup(name)
    if not p:
        return {"error": f"找不到球員「{name}」"}
    scoring = load_season().scoring
    games = _games(p["mlb_id"], start, end)
    if not games:
        return {**p, "error": "這段期間沒有出賽紀錄"}
    pts = {d: player_points(st, scoring) for d, st in games.items()}
    by_month, cats = {}, {}
    for d, st in games.items():
        m = f"{int(d[5:7])} 月"
        acc = by_month.setdefault(m, {"month": m, "games": 0, "points": 0.0})
        acc["games"] += 1
        acc["points"] = round(acc["points"] + pts[d], 1)
        for k, v in st.items():
            if scoring.get(k):
                cats[CATEGORY.get(k, str(k))] = round(cats.get(CATEGORY.get(k, str(k)), 0) + v * scoring[k], 1)
    for acc in by_month.values():
        acc["per_game"] = round(acc["points"] / acc["games"], 2)
    ordered = sorted(pts.items(), key=lambda kv: kv[1])
    total = round(sum(pts.values()), 1)
    return {**p, "period": f"{min(games)} ~ {max(games)}", "games": len(games), "total_points": total,
            "per_game": round(total / len(games), 2), "by_month": list(by_month.values()),
            "points_by_category": dict(sorted(cats.items(), key=lambda kv: -abs(kv[1]))),
            "season_best_game": {"date": ordered[-1][0], "points": ordered[-1][1], "note": "這段期間單場最高"},
            "season_worst_game": {"date": ordered[0][0], "points": ordered[0][1], "note": "這段期間單場最低"},
            "best_games": [{"date": d, "points": v} for d, v in ordered[::-1][:3]],
            "worst_games": [{"date": d, "points": v} for d, v in ordered[:3]]}


def luck_check(name, year=SEASON):
    """Statcast 實際 vs 預期（wOBA、打擊率、長打率）。結論由 Python 依門檻判定。
    打者：實際 − 預期 < 0 → 運氣不好（打得比結果好）。投手：被打的實際 − 預期 > 0 → 運氣不好（被打得比應有的差）。"""
    p = lookup(name)
    if not p:
        return {"error": f"找不到球員「{name}」"}
    kind = "pitcher" if p["type"] == "投手" else "batter"
    df = expected_stats(year, kind)
    row = df[df["player_id"] == p["mlb_id"]]
    if row.empty:
        return {**p, "error": f"{year} 年 Statcast 排行榜沒有這位球員（打席或局數未達規定）"}
    r = row.iloc[0]
    gap = round(float(r["woba"] - r["est_woba"]), 3)
    luck = -gap if kind == "pitcher" else gap                 # 統一成「正 = 運氣好、負 = 運氣差」
    rank = int((df["luck"] * (-1 if kind == "pitcher" else 1) <= luck).sum())       # 由差到好第幾位
    n = len(df)
    pool = f"{n} 位規定{'局數投手' if kind == 'pitcher' else '打席打者'}"
    rank_text = f"{pool}中運氣第 {rank} 差" if rank <= n / 2 else f"{pool}中運氣第 {n - rank + 1} 好"
    if luck <= -0.020:
        verdict = "明顯運氣不好：實際成績比擊球品質應有的差，之後有機會回升（可以考慮趁低買進）"
    elif luck >= 0.020:
        verdict = "明顯運氣好：實際成績比擊球品質應有的好，之後可能下滑（可以考慮趁高賣出）"
    else:
        verdict = "運氣大致正常：實際成績和擊球品質相符"
    who = "被打出的" if kind == "pitcher" else ""
    return {**p, "year": int(year), "sample": f"{int(r['pa'])} 打席" if kind == "batter" else f"面對 {int(r['pa'])} 位打者",
            f"{who}wOBA（實際）": round(float(r["woba"]), 3), f"{who}xwOBA（預期）": round(float(r["est_woba"]), 3),
            f"{who}打擊率（實際）": round(float(r["ba"]), 3), f"{who}xBA（預期）": round(float(r["est_ba"]), 3),
            f"{who}長打率（實際）": round(float(r["slg"]), 3), f"{who}xSLG（預期）": round(float(r["est_slg"]), 3),
            "luck_wOBA": luck, "luck_rank": rank_text,
            "verdict": verdict, "threshold": "實際和預期 wOBA 差 .020 以上才算明顯",
            "luck_summary": luck_sentence(kind, float(r["woba"]), float(r["est_woba"]), rank_text)}


def luck_sentence(kind, actual, expected, rank_text):
    """Python 寫好的一句話（高低、差多少、有沒有超過門檻），避免寫手把方向或門檻講反。"""
    f = lambda x: f"{x:.3f}".lstrip("0")
    diff = abs(actual - expected)
    side = "低" if actual < expected else "高" if actual > expected else "等於"
    over = "超過" if diff >= 0.020 else "沒有超過"
    who = "被打出的 wOBA" if kind == "pitcher" else "wOBA"
    return (f"實際{who} {f(actual)} 比預期 {f(expected)} {side} {f(diff)}，{over} .020 的門檻；{rank_text}")


def weekly_points(name, start=None, end=None):
    """每週（週一到週日）的 Fantasy 分數，畫趨勢圖用。"""
    p = lookup(name)
    if not p:
        return []
    scoring = load_season().scoring
    weeks = {}
    for d, st in _games(p["mlb_id"], start, end).items():
        day = dt.date.fromisoformat(d)
        monday = str(day - dt.timedelta(days=day.weekday()))
        weeks[monday] = round(weeks.get(monday, 0) + player_points(st, scoring), 1)
    return sorted(weeks.items())
