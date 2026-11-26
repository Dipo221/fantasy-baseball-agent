"""隊伍／全聯盟的單週、單日、整季最高得分球員。全部由 Python 從每日名單快照計算。

只算「放在先發欄位、真的計入比分」的分數（板凳、傷兵名單不算），而且是待在那一隊時拿的分數：
球員中途被交易或釋出，換隊前後分開算。
"""
from collections import defaultdict
from functools import lru_cache

from .constants import BENCH_SLOTS
from .data import load_season
from .session import my_team

KINDS = {"week": "單週", "day": "單日", "season": "整季"}


@lru_cache(maxsize=1)
def _totals():
    """(kind, 隊伍, 球員, 期間) → 計入比分的分數。"""
    season = load_season()
    out = {k: defaultdict(float) for k in KINDS}
    for sp, d in season.days.items():
        for tid, rows in d["teams"].items():
            for pid, slot, pts, _ in rows:
                if slot in BENCH_SLOTS or not pts:
                    continue
                out["week"][(tid, pid, d["week"])] += pts
                out["day"][(tid, pid, sp)] += pts
                out["season"][(tid, pid, 0)] += pts
    return out


def _week_label(season, w):
    info = season.weeks[w]
    n = len(info["scoring_periods"])
    tag = "例行賽" if w <= 22 else "季後賽"
    return f"第 {w} 週（{info['start'][5:].replace('-', '/')}～{info['end'][5:].replace('-', '/')}，{n} 天，{tag}）"


def team_leaders(team=None, kind="week", top=5):
    """某一隊（team=None → 使用者的隊；team="all" → 全聯盟）的最高得分球員。
    kind：week 單週最高、day 單日最高、season 整季替這隊拿最多分。"""
    from .moves import _team_id
    if kind not in KINDS:
        raise ValueError(f"kind 只能是 {'、'.join(KINDS)}（{'、'.join(KINDS.values())}）")
    season = load_season()
    league = str(team).strip().lower() in ("all", "league", "全聯盟")
    tid = None if league else _team_id(team)
    from .players import _snapshot
    players, e2m = _snapshot()
    rows = [(k, v) for k, v in _totals()[kind].items() if league or k[0] == tid]
    rows.sort(key=lambda kv: -kv[1])
    out = []
    for (t, pid, period), pts in rows[:top]:
        mid = e2m.get(pid)
        r = {"player": season.player_name(pid), "role": pitcher_role(mid)[0] if mid in players else season.position(pid),
             "points": round(pts, 1)}
        if league:
            r["team"] = season.team_name(t) + ("（你）" if t == my_team() else "")
        if kind == "week":
            r["week"] = _week_label(season, period)
        elif kind == "day":
            d = season.days[period]
            r["date"] = f"{d['date']}（第 {d['week']} 週）"
        out.append(r)
    who = "全聯盟" if league else ("你" if tid == my_team() else season.team_name(tid))
    res = {"ok": True, "perspective": who, "kind": f"{KINDS[kind]}最高得分球員（前 {len(out)} 名）",
           "leaders": out, "ranking_lines": ranking_lines(out), "role_counts": role_counts(out),
           "note": "只算放在先發欄位（不是板凳）、真的計入比分的分數（板凳、傷兵名單不算）；球員換隊前後分開算。2026 例行賽＋季後賽。"
                   "role 是球員類型（打者／先發投手／後援投手），和「放在先發欄位」無關"}
    if kind == "week":
        long = "、".join(f"第 {w} 週 {len(v['scoring_periods'])} 天" for w, v in season.weeks.items() if len(v["scoring_periods"]) != 7)
        res["week_note"] = f"大部分的週是 7 天，但{long}（含開季或明星賽），天數多的週分數自然比較高"
    return res


ROLES = {"all": "全部球員", "打者": "打者", "投手": "投手", "先發投手": "先發投手", "後援投手": "後援投手"}


ROLE_ALIASES = {"": "all", "全部": "all", "batter": "打者", "hitter": "打者", "pitcher": "投手", "starter": "先發投手",
                "starting pitcher": "先發投手", "sp": "先發投手", "先發": "先發投手", "reliever": "後援投手",
                "relief pitcher": "後援投手", "relief": "後援投手", "rp": "後援投手", "closer": "後援投手",
                "後援": "後援投手", "救援投手": "後援投手", "中繼": "後援投手"}


def ranking_lines(leaders):
    """排行榜由 Python 寫好一行一位（名次、球員、分數、隊伍），回答照抄，不讓模型只列分數不寫名字。"""
    out = []
    for i, r in enumerate(leaders, 1):
        team = r.get("team") or r.get("fantasy_team_at_season_end", "")
        when = r.get("week") or r.get("date") or ""
        extra = "，".join(x for x in (when, team) if x)
        out.append(f"第 {i} 名 {r['player']}（{r['role']}）{r['points']} 分" + (f"，{extra}" if extra else ""))
    return out


def role_counts(leaders):
    """前 N 名各類型幾位，由 Python 數好（11-27 Flash-Lite：前 5 名只有 3 位先發投手，卻寫「有四位」）。"""
    from collections import Counter
    c = Counter(r["role"] for r in leaders)
    return f"前 {len(leaders)} 名：" + "、".join(f"{k} {v} 位" for k, v in c.most_common())


def pitcher_role(mid, start=None, end=None):
    """先發或後援：看那段期間實際出賽有幾場是先發（MLB 官方 gamesStarted），一半以上算先發投手。
    （ESPN 登記的守位不準：Reid Detmers 登記為 RP，實際先發 32 場。）"""
    from .players import _snapshot
    players, _ = _snapshot()
    p = players[mid]
    if not p["pitcher"]:
        return "打者", 0, 0
    apps = [st for d, st in p["logs"].items() if st.get(35) and (not start or d >= start) and (not end or d <= end)]
    gs = sum(st.get(33, 0) for st in apps)
    return ("先發投手" if apps and gs >= len(apps) / 2 else "後援投手"), gs, len(apps)


def season_leaders(role="all", start=None, end=None, top=10):
    """依聯盟計分規則，某段期間 MLB 實際比賽拿最多分的球員（不管在哪一隊、有沒有被放先發）。
    role：all、打者、投手、先發投手、後援投手。"""
    from .moves import _daily_points
    from .players import _owner_map, _snapshot
    role = ROLE_ALIASES.get(str(role).strip().lower(), role)
    if role not in ROLES:
        raise ValueError(f"role 只能是 {'、'.join(ROLES)}")
    players, _ = _snapshot()
    rows = []
    for mid, games in _daily_points().items():
        r, gs, apps = pitcher_role(mid, start, end)
        if role != "all" and not (role == r or (role == "投手" and r != "打者")):
            continue
        g = {d: v for d, v in games.items() if (not start or d >= start) and (not end or d <= end)}
        if not g:
            continue
        logs = [players[mid]["logs"][d] for d in g]
        row = {"player": players[mid]["name"], "role": r, "points": round(sum(g.values()), 1), "games": len(g),
               "points_per_game": round(sum(g.values()) / len(g), 2)}
        if r != "打者":
            row["games_started"] = gs
            row["innings"] = f"{sum(s.get(34, 0) for s in logs) // 3}.{sum(s.get(34, 0) for s in logs) % 3}"
            if r == "後援投手":
                if gs:
                    row["role_detail"] = f"{apps} 次出賽中 {gs} 場先發，大部分是後援（搖擺人）"
                row["saves"] = sum(s.get(57, 0) for s in logs)
                row["holds"] = sum(s.get(60, 0) for s in logs)
        row["fantasy_team_at_season_end"] = _owner_map().get(mid, "自由球員（整季都沒有被聯盟任何一隊放進名單）")
        rows.append(row)
    rows.sort(key=lambda r: -r["points"])
    out = rows[:top]
    return {"ok": True, "role": ROLES[role], "leaders": out, "ranking_lines": ranking_lines(out[:5]), "role_counts": role_counts(out[:5]),
            "role_note": "先發／後援依這段期間實際出賽：一半以上的出賽是先發就算先發投手" if role != "打者" else "",
            "note": f"依聯盟計分規則算 MLB 實際比賽的分數（不管在哪一隊、有沒有放先發）。範圍：2026 有被聯盟任一隊放進名單過的球員＋部分自由球員，共 {len(players)} 位。",
            "innings_note": "局數寫法 6.2 表示 6 又 2/3 局"}
