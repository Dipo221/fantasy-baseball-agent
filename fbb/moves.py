"""② 交易／撿人評估的工具：全部由 Python 計算，而且可以「回測」——選一個球季中的日期，只用那天以前的資料做建議，
再拿之後實際的分數驗證建議準不準（現在是休賽季，這是驗證建議品質唯一的方法）。

預估方法（2026-11-12 用整季資料比較過，見 CLAUDE.md）：
- 打者：整季每場平均，往同期打者平均收縮 20 場（「最近 14 天手感」反而是最不準的預測）
- 投手：0.7 × 整季 ＋ 0.3 × 近 30 天，往同期投手平均收縮 5 場
- 每週預估 = 預估每場 × 近 28 天平均每週出賽數（最近因傷缺陣的，預估自然會低）
注意：不能用整季的 Statcast 預期數據來做回測，那等於偷看未來。
"""
import datetime as dt
from functools import lru_cache

from .constants import MY_TEAM_ID
from .data import load_season
from .players import _snapshot, lookup
from .scoring import player_points

SHRINK = {False: (20, 1.0), True: (5, 0.7)}          # 打者／投手：(收縮場數, 整季權重)
D = dt.date.fromisoformat


@lru_cache(maxsize=1)
def _daily_points():
    players, _ = _snapshot()
    scoring = load_season().scoring
    return {m: {d: player_points(st, scoring) for d, st in p["logs"].items() if st.get(16) or st.get(34) or st.get(35)}
            for m, p in players.items()}


@lru_cache(maxsize=64)
def _league_avg(as_of, pitcher):
    players, _ = _snapshot()
    xs = [v for m, g in _daily_points().items() if players[m]["pitcher"] == pitcher for d, v in g.items() if d < as_of]
    return sum(xs) / len(xs) if xs else 0.0


def _check_date(as_of):
    season = load_season()
    dates = sorted(d["date"] for d in season.days.values())
    if not (dates[0] < as_of <= dates[-1]):
        raise ValueError(f"日期要在球季中（{dates[0]} 之後、{dates[-1]} 以前）")
    return as_of


def project(mid, as_of):
    """只用 as_of 以前的比賽，預估之後每場、每週的分數。"""
    players, _ = _snapshot()
    pitcher = players[mid]["pitcher"]
    before = {d: v for d, v in _daily_points()[mid].items() if d < as_of}
    if not before:
        return {"games_before": 0, "weekly_projection": 0.0, "note": "這天以前沒有出賽紀錄"}
    a = D(as_of)
    n = len(before)
    season_pg = sum(before.values()) / n
    last = lambda days: [v for d, v in before.items() if D(d) >= a - dt.timedelta(days=days)]
    r30, r14 = last(30), last(14)
    r30_pg = sum(r30) / len(r30) if r30 else season_pg
    k, w = SHRINK[pitcher]
    pred_pg = (n * (w * season_pg + (1 - w) * r30_pg) + k * _league_avg(as_of, pitcher)) / (n + k)
    gpw = len(last(28)) / 4
    return {"games_before": n, "season_per_game": round(season_pg, 2), "last30_per_game": round(r30_pg, 2),
            "last14_per_game": round(sum(r14) / len(r14), 2) if r14 else None,
            "projected_per_game": round(pred_pg, 2), "games_per_week": round(gpw, 2),
            "weekly_projection": round(pred_pg * gpw, 1)}


def actual_after(mid, as_of, days=28):
    """回測用：as_of 之後 days 天實際拿了幾分。"""
    a = D(as_of)
    xs = [v for d, v in _daily_points()[mid].items() if a <= D(d) < a + dt.timedelta(days=days)]
    return {"days": days, "games": len(xs), "points": round(sum(xs), 1), "per_week": round(sum(xs) / (days / 7), 1)}


@lru_cache(maxsize=64)
def rosters_on(as_of):
    """as_of 那天每一隊的名單：{隊伍 id: {mlb_id: 欄位代碼}}（快照裡找得到逐場紀錄的球員）。"""
    season = load_season()
    _, e2m = _snapshot()
    sp = next(sp for sp, d in season.days.items() if d["date"] == as_of)
    return {tid: {e2m[pid]: slot for pid, slot, *_ in rows if pid in e2m} for tid, rows in season.days[sp]["teams"].items()}


def owner_on(mid, as_of):
    for tid, roster in rosters_on(as_of).items():
        if mid in roster:
            return tid
    return None


def _row(mid, as_of, with_actual):
    players, _ = _snapshot()
    p = players[mid]
    tid = owner_on(mid, as_of)
    season = load_season()
    row = {"name": p["name"], "type": "投手" if p["pitcher"] else "打者",
           "team_on_date": "自由球員" if tid is None else season.team_name(tid) + ("（你的隊伍）" if tid == MY_TEAM_ID else ""),
           **project(mid, as_of)}
    if with_actual:
        row["actual_next_4_weeks"] = actual_after(mid, as_of)
    return row


def player_outlook(name, as_of, with_actual=True):
    _check_date(as_of)
    p = lookup(name)
    if not p:
        return {"ok": False, "error": f"找不到「{name}」"}
    return {"ok": True, "as_of": as_of, **_row(p["mlb_id"], as_of, with_actual)}


def free_agents(as_of, kind="all", top=8, with_actual=True):
    """as_of 那天的自由球員，依每週預估分數排序。只列近 14 天有出賽、之前至少 5 場的（排除傷兵和小樣本）。"""
    _check_date(as_of)
    players, _ = _snapshot()
    owned = {m for r in rosters_on(as_of).values() for m in r}
    a = D(as_of)
    rows = []
    for mid, p in players.items():
        if mid in owned or (kind == "打者" and p["pitcher"]) or (kind == "投手" and not p["pitcher"]):
            continue
        recent = [d for d in _daily_points()[mid] if a - dt.timedelta(days=14) <= D(d) < a]
        proj = project(mid, as_of)
        if recent and proj["games_before"] >= 5:
            rows.append(_row(mid, as_of, with_actual))
    rows.sort(key=lambda r: -r["weekly_projection"])
    return {"ok": True, "as_of": as_of, "kind": kind, "candidates": rows[:top],
            "note": "只列快照裡有逐場紀錄、近 14 天有出賽、之前至少 5 場的自由球員；actual_next_4_weeks 是事後的實際分數（回測用）"}


def my_roster(as_of, with_actual=True):
    """as_of 那天我方的陣容和每個人的每週預估，依預估由低到高（最需要補強的在前面）。"""
    _check_date(as_of)
    from .constants import BENCH_SLOTS, SLOTS
    roster = rosters_on(as_of)[MY_TEAM_ID]
    rows = []
    for mid, slot in roster.items():
        r = _row(mid, as_of, with_actual)
        r["slot"] = SLOTS.get(slot, str(slot))
        r["injured_list"] = slot == 17
        r["bench"] = slot in BENCH_SLOTS
        rows.append(r)
    rows.sort(key=lambda r: r["weekly_projection"])
    return {"ok": True, "as_of": as_of, "team": load_season().team_name(MY_TEAM_ID), "players": rows}


def evaluate_trade(give, get, as_of, with_actual=True):
    """交易評估：比較送出和換來的球員每週預估加總。人數不同時，多出的名單空位用當天最好的自由球員補上
    （例如二換一，空出的位子可以撿一個自由球員）；少掉的位子要釋出我方預估最低的板凳球員。"""
    _check_date(as_of)
    sides = {}
    for label, names in (("give", give), ("get", get)):
        rows = []
        for n in names:
            p = lookup(n)
            if not p:
                return {"ok": False, "error": f"找不到「{n}」"}
            rows.append(_row(p["mlb_id"], as_of, with_actual))
        sides[label] = rows
    mine = {m for m in rosters_on(as_of)[MY_TEAM_ID]}
    not_mine = [r["name"] for r in sides["give"] if lookup(r["name"])["mlb_id"] not in mine]
    if not_mine:
        return {"ok": False, "error": f"{'、'.join(not_mine)} 在 {as_of} 不在你的隊伍，不能拿去交易"}
    diff = len(give) - len(get)                       # >0：我方名單多出空位，可以撿自由球員
    adjust, adjust_note = 0.0, "雙方人數相同，不用補人或釋出"
    if diff > 0:
        # 補「同類型」的自由球員：送出 2 打者換 1 打者，空出的是打者欄位，就補打者（不能拿投手補打者的位子）
        need = {t: sum(r["type"] == t for r in sides["give"]) - sum(r["type"] == t for r in sides["get"]) for t in ("打者", "投手")}
        fa = []
        for t, k in need.items():
            if k > 0:
                fa += free_agents(as_of, kind=t, top=k, with_actual=with_actual)["candidates"]
        fa = fa[:diff] if len(fa) >= diff else fa + free_agents(as_of, top=diff - len(fa), with_actual=with_actual)["candidates"]
        adjust = round(sum(r["weekly_projection"] for r in fa), 1)
        adjust_note = f"送出比換來多 {diff} 人，空出的位子撿當天最好的同類型自由球員：" + "、".join(
            f"{r['name']}（{r['type']}，每週預估 {r['weekly_projection']:g}）" for r in fa)
        sides["fill_with_free_agents"] = fa
    elif diff < 0:
        bench = sorted((r for r in my_roster(as_of, with_actual)["players"] if r["name"] not in [g["name"] for g in sides["give"]]),
                       key=lambda r: r["weekly_projection"])[:-diff]
        adjust = -round(sum(r["weekly_projection"] for r in bench), 1)
        adjust_note = f"換來比送出多 {-diff} 人，要釋出我方預估最低的：" + "、".join(
            f"{r['name']}（每週預估 {r['weekly_projection']:g}）" for r in bench)
        sides["release"] = bench
    give_w = round(sum(r["weekly_projection"] for r in sides["give"]), 1)
    get_w = round(sum(r["weekly_projection"] for r in sides["get"]), 1)
    net = round(get_w + adjust - give_w, 1)
    out = {"ok": True, "as_of": as_of, **sides, "give_weekly_projection": give_w, "get_weekly_projection": get_w,
           "roster_adjustment_weekly": adjust, "roster_adjustment_note": adjust_note, "net_weekly_change": net,
           "verdict": ("划算：預估每週多拿 " if net > 1 else "不划算：預估每週少拿 " if net < -1 else "差不多：每週差距在 1 分以內，")
           + (f"{abs(net):g} 分" if abs(net) > 1 else "看位置需求決定"),
           "calculation": f"換來 {get_w:g}" + (f" ＋ 補人 {adjust:g}" if adjust > 0 else f" − 釋出 {-adjust:g}" if adjust < 0 else "")
           + f" − 送出 {give_w:g} ＝ {net:+g} 分／週"}
    if with_actual:
        a_give = sum(r["actual_next_4_weeks"]["per_week"] for r in sides["give"])
        a_get = sum(r["actual_next_4_weeks"]["per_week"] for r in sides["get"])
        a_adj = sum(r["actual_next_4_weeks"]["per_week"] for r in sides.get("fill_with_free_agents", [])) - \
            sum(r["actual_next_4_weeks"]["per_week"] for r in sides.get("release", []))
        real = round(a_get + a_adj - a_give, 1)
        out["backtest_actual_net_per_week"] = real
        out["backtest_note"] = (f"事後驗證（之後 4 週實際）：每週淨變化 {real:+g} 分，"
                                + ("和預估方向一致" if (real > 0) == (net > 0) else "和預估方向相反"))
    return out
