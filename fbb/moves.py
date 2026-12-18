"""② 交易／撿人評估的工具：全部由 Python 計算，而且可以「回測」——選一個球季中的日期，只用那天以前的資料做建議，
再拿之後實際的分數驗證建議準不準（現在是休賽季，這是驗證建議品質唯一的方法）。

預估方法（2026-11-12 用整季資料比較過，見 CLAUDE.md）：
- 打者：整季每場平均，往同期打者平均收縮 20 場（「最近 14 天手感」反而是最不準的預測）
- 投手：0.7 × 整季 ＋ 0.3 × 近 30 天，往同期投手平均收縮 5 場
- 每週預估 = 預估每場 × 近 28 天平均每週出賽數（最近因傷缺陣的，預估自然會低）
注意：不能用整季的 Statcast 預期數據來做回測，那等於偷看未來。
"""
import re
import datetime as dt
from functools import lru_cache

from .session import my_team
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
           "team_on_date": "自由球員" if tid is None else season.team_name(tid) + ("（你的隊伍）" if tid == my_team() else ""),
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
    roster = rosters_on(as_of)[my_team()]
    rows = []
    for mid, slot in roster.items():
        r = _row(mid, as_of, with_actual)
        r["slot"] = SLOTS.get(slot, str(slot))
        r["injured_list"] = slot == 17
        r["bench"] = slot in BENCH_SLOTS
        rows.append(r)
    rows.sort(key=lambda r: r["weekly_projection"])
    return {"ok": True, "as_of": as_of, "team": load_season().team_name(my_team()), "players": rows}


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
    mine = {m for m in rosters_on(as_of)[my_team()]}
    not_mine = [r["name"] for r in sides["give"] if lookup(r["name"])["mlb_id"] not in mine]
    if not_mine:
        before = _my_roster_ids(_shift(as_of, -1))
        hint = ("；他們前一天還在你隊上，這筆交易可能已經生效了，回顧已完成的交易請用 review_trade"
                if all(lookup(n)["mlb_id"] in before for n in not_mine) else "")
        return {"ok": False, "error": f"{'、'.join(not_mine)} 在 {as_of} 不在你的隊伍，不能拿去交易{hint}"}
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
        out["lesson"] = trade_lesson(net, real)
    return out


def trade_lesson(net, real):
    """假設交易的「啟示」（聯盟版：球季已結束，不給操作建議），由 Python 依預估和回測寫好。
    11-26 Groq 寫出「不划算……建議放掉或拿去交易 Rasmussen」，建議和結論矛盾。"""
    if abs(net) <= 1:
        return f"當時的預估差不多（每週 {net:+g} 分），之後 4 週實際每週 {real:+g} 分。"
    good = net > 0
    if (real > 0) == good:
        return (f"當時的預估（每週 {net:+g} 分）和之後 4 週的實際結果（每週 {real:+g} 分）都顯示這筆交易"
                + ("划算，換了會更好。" if good else "不划算，不換是對的。"))
    return (f"當時的預估是{'划算' if good else '不划算'}（每週 {net:+g} 分），但之後 4 週實際每週 {real:+g} 分，結果相反："
            "預估只看交易前的表現，短期結果不一定照預估走。")


def _roster_ids(team, date):
    return set(rosters_on(date).get(team, {}))


def _my_roster_ids(date):
    return _roster_ids(my_team(), date)


def _shift(date, days):
    return str(D(date) + dt.timedelta(days=days))


def _team_id(team):
    """隊名或 id → id；None、空字串、「我／我方／我的隊」都代表使用者的隊伍（調度員常傳空字串）。"""
    t = "" if team is None else str(team).strip().lower()
    # 12-18 Groq 在課程版 notebook 填 "my"（bench_report）→ 反問是哪一隊
    if t in ("", "我", "我方", "me", "my", "my team", "myself", "self", "own", "ours", "default", "預設", "user", "mine", "你") \
            or re.search(r"使用者|自己|我的|你的|我方", t):
        return my_team()
    season = load_season()
    if isinstance(team, int) or str(team).isdigit():
        return int(team)
    hits = [tid for tid, t in season.teams.items() if str(team).strip().lower() in t["name"].lower()]
    if not hits:                                                # 拼錯一兩個字（「merril madness」）→ 找最像的隊名
        import difflib
        names = {t["name"].lower(): tid for tid, t in season.teams.items()}
        close = difflib.get_close_matches(str(team).strip().lower(), list(names), n=1, cutoff=0.85)
        hits = [names[close[0]]] if close else []
    if len(hits) != 1:
        raise ValueError(f"找不到隊伍「{team}」（可用：{'、'.join(t['name'] for t in season.teams.values())}）")
    return hits[0]


def find_trade_date(give_ids, get_ids, around, window=3, team=None):
    """在 around 前後 window 天內，找出 team 名單「送出 give、換來 get」真的發生變化的那一天（交易生效日）。
    ESPN 的日期是美國時間：台灣 8/9 下午按下交易，ESPN 從 8/9 開始計分。"""
    team = my_team() if team is None else team
    season = load_season()
    dates = sorted(d["date"] for d in season.days.values())
    for i in range(-window, window + 1):
        day = _shift(around, i)
        prev = _shift(day, -1)
        if day not in dates or prev not in dates:
            continue
        before, after = _roster_ids(team, prev), _roster_ids(team, day)
        if set(give_ids) <= before and not set(give_ids) & after and not set(get_ids) & before and set(get_ids) <= after:
            return day
    return None


def _points_for_team(mid, team_id, start, end):
    """某位球員在 start～end 之間，放在某隊「先發欄位」時拿的分數（板凳、傷兵不算），也就是真的替那隊拿到的分數。"""
    from .constants import BENCH_SLOTS
    season = load_season()
    _, e2m = _snapshot()
    total = 0.0
    for d in season.days.values():
        if start <= d["date"] <= end:
            for pid, slot, pts, st in d["teams"].get(team_id, []):
                if e2m.get(pid) == mid and slot not in BENCH_SLOTS:
                    total += pts
    return round(total, 1)


def fill_open_spots(day, give_ids, get_ids, open_spots, window=3, team=None):
    """二換一空出的位子後來補了誰：從交易當天起逐日看名單的淨變化，
    只有「加入比離開多」的那天，多出來的人才算補空位（同一天一換一的異動不算），補滿就停。
    例：8/9 交易當天同時撿了 Sam Antonacci → 他才是補空位的人；8/12 撿 Cal Quantrill 是換掉 Jake Irvin，不算。"""
    team = my_team() if team is None else team
    filled = []
    for i in range(window + 1):
        if len(filled) >= open_spots:
            break
        d = _shift(day, i)
        try:
            prev, cur = _roster_ids(team, _shift(d, -1)), _roster_ids(team, d)
        except StopIteration:
            continue
        adds = sorted(cur - prev - set(get_ids))
        drops = prev - cur - (set(give_ids) if i == 0 else set())
        extra = len(adds) - len(drops)
        filled += adds[:max(0, min(extra, open_spots - len(filled)))]
    return filled


# ---------------- 全聯盟的交易 ----------------
@lru_cache(maxsize=1)
def _transactions():
    import json
    from .data import DATA
    path = DATA / "transactions.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


@lru_cache(maxsize=1)
def league_trades():
    """全聯盟這季的交易。ESPN 的正式交易紀錄只看得到自己參與的（別隊的交易只看得到投票），所以：
    1. 用名單快照找「同一天從 A 隊移到 B 隊」的球員；
    2. 排除「被釋出後馬上被別隊撿走」（對照正式的撿人／waiver 紀錄，例：6/22 Robert Gasser）；
    3. 有我方參與的，再用正式紀錄補上交易時順便釋出了誰。
    季後交易（使用者說是好玩做的）不在名單快照裡，自然不會出現。"""
    season = load_season()
    claims = {}
    for t in _transactions():
        if t["type"] in ("free_agent", "waiver"):
            for i in t["items"]:
                if i["move"] == "ADD":
                    claims.setdefault((i["espn_id"], i["to"]), []).append(t["scoring_period"])
    sps = sorted(season.days)
    owners = lambda sp: {pid: t for t, rows in season.days[sp]["teams"].items() for pid, *_ in rows}
    prev, groups = owners(sps[0]), {}
    for sp in sps[1:]:
        cur = owners(sp)
        for pid, team in cur.items():
            old = prev.get(pid)
            if old is not None and old != team and not any(abs(x - sp) <= 3 for x in claims.get((pid, team), [])):
                groups.setdefault((sp, tuple(sorted((old, team)))), []).append((pid, old, team))
        prev = cur
    official = [t for t in _transactions() if t["type"] == "trade" and not t["after_season"]]
    out = []
    for (sp, (a, b)), moves in sorted(groups.items()):
        a_gave = [season.player_name(p) for p, f, to in moves if f == a]
        a_got = [season.player_name(p) for p, f, to in moves if to == a]
        released, source = {a: [], b: []}, "名單變化（ESPN 只公開自己參與的交易細節）"
        for t in official:
            if t["scoring_period"] == sp and {i["espn_id"] for i in t["items"] if i["move"] == "TRADE"} == {p for p, *_ in moves}:
                for i in t["items"]:
                    if i["move"] == "DROP" and i["from"] in released:
                        released[i["from"]].append(i["player"])
                source = f"ESPN 正式交易紀錄（台灣時間 {t['processed_taipei']} 處理）"
        out.append({"date": season.days[sp]["date"], "team_a": a, "team_b": b, "a_gave": a_gave, "a_got": a_got,
                    "released": released, "source": source})
    return out


def find_trades(name=None, team=None, review=False):
    """這季的交易（全聯盟，季後交易不列）。name：只列跟這位球員有關的；team：只列這一隊的，而且從這一隊的角度寫。
    沒指定 team 時，有使用者參與的交易從使用者角度寫（「你送出／你換來」）。"""
    season = load_season()
    target = lookup(name)["mlb_id"] if name and lookup(name) else None
    if name and target is None:
        return {"ok": False, "error": f"找不到「{name}」"}
    tid = _team_id(team) if team is not None else None
    out = []
    for t in league_trades():
        a, b = t["team_a"], t["team_b"]
        gave, got = t["a_gave"], t["a_got"]
        focus = tid if tid is not None else my_team()          # 問哪一隊就從那一隊的角度寫；沒指定就從使用者角度
        if focus == b:
            a, b, gave, got = b, a, got, gave
        if tid is not None and tid != a:
            continue
        if target is not None and not any(lookup(n) and lookup(n)["mlb_id"] == target for n in gave + got):
            continue
        who = "你" if a == my_team() else season.team_name(a)
        out.append({"date": t["date"], "team": season.team_name(a), "other_team": season.team_name(b),
                    "involves_you": a == my_team(), f"{who}送出": gave, f"{who}換來": got,
                    "released_in_trade": t["released"][a], "source": t["source"],
                    "review_args": {"give": gave, "get": got, "date": t["date"], "team": None if a == my_team() else season.team_name(a)}})
    result = {"ok": True, "trades": out, "count": len(out),
              "note": "全聯盟這季的交易（不含球季結束後的交易）；要回顧哪一筆，就把 review_args 原封不動交給 review_trade"}
    if tid is not None:
        result["note"] = f"{season.team_name(tid)}這季的交易（不含球季結束後的交易）；要回顧哪一筆，就把 review_args 原封不動交給 review_trade"
        if not out:                                       # 11-27：Yunlin Bear 整季 0 交易，模型拿全聯盟的 16 筆回答「你的交易」
            result["summary"] = f"{season.team_name(tid)}這季沒有做任何交易" + ("（不含球季結束後的交易）" if name is None else f"（和 {name} 有關的）")
    else:
        result["scope"] = "全聯盟（不是某一隊的交易；問「我的交易」要把 team 填「我」）"
    if review and out:                                   # 一次回顧全部（一隊做了好幾筆時，不用叫好幾次工具）
        for t in out:
            a = t["review_args"]
            r = review_trade(a["give"], a["get"], a["date"], team=a["team"])
            t["review"] = ({k: r[k] for k in ("after_trade_total_got", "after_trade_total_gave", "after_trade_net", "verdict")}
                           if r["ok"] else {"error": r["error"]})
        nets = [t["review"]["after_trade_net"] for t in out if "after_trade_net" in t["review"]]
        who = out[0]["team"] if tid is not None else "各筆交易的主角"
        result["summary"] = (f"{who}這季 {len(out)} 筆交易：事後看划算 {sum(n > 0 for n in nets)} 筆、不划算 {sum(n < 0 for n in nets)} 筆，"
                             f"合計交易後淨 {round(sum(nets), 1):+g} 分")
        result["note"] = "每一筆都已經回顧好了（review），不用再呼叫 review_trade"
    return result


def review_trade(give, get, around, window=3, team=None):
    """回顧一筆已經做完的交易：找出生效日，比較交易「之後」雙方球員的實際表現（不是整季）。
    team：從哪一隊的角度看（預設我方）；window：在 around 前後幾天內找生效日。"""
    season = load_season()
    tid = _team_id(team)
    who = "你" if tid == my_team() else season.team_name(tid)
    ids = {}
    for n in list(give) + list(get):
        p = lookup(n)
        if not p:
            return {"ok": False, "error": f"找不到「{n}」"}
        ids[n] = p["mlb_id"]
    give_ids, get_ids = [ids[n] for n in give], [ids[n] for n in get]
    day = find_trade_date(give_ids, get_ids, around, window, tid)
    if day is None:
        return {"ok": False, "error": f"{around} 前後 {window} 天內，找不到{who}的名單「送出 {'、'.join(give)}、換來 {'、'.join(get)}」的變化，"
                                      "請確認日期、球員名字和隊伍（季後交易不列入）"}
    record = next((t for t in league_trades() if t["date"] == day and tid in (t["team_a"], t["team_b"])), None)
    released_names = record["released"][tid] if record else []
    released_ids = [lookup(n)["mlb_id"] for n in released_names if lookup(n)]
    end = max(d["date"] for d in season.days.values())
    other = owner_on(give_ids[0], day)
    weeks = (D(end) - D(day)).days / 7 + 1 / 7

    def side(names, mids, team_id):
        rows = []
        for n, m in zip(names, mids):
            a = actual_after(m, day, days=(D(end) - D(day)).days + 1)
            rows.append({"name": lookup(n)["name"], "projection_at_trade": project(m, day)["weekly_projection"],
                         "after_trade_games": a["games"], "after_trade_points": a["points"],
                         "after_trade_per_week": round(a["points"] / weeks, 1),
                         "points_as_starter_for_team": _points_for_team(m, team_id, day, end)})
        return rows

    got = side(get, get_ids, tid)
    gave = side(give, give_ids, other)
    released = []
    for n, m in zip(released_names, released_ids):                 # 交易時順便釋出的人：他們之後的分數算進代價
        a = actual_after(m, day, days=(D(end) - D(day)).days + 1)
        released.append({"name": lookup(n)["name"], "after_trade_points": a["points"]})
    players, _ = _snapshot()
    filled = []
    for m in fill_open_spots(day, give_ids + released_ids, get_ids, len(give) + len(released_ids) - len(get), team=tid):
        a = actual_after(m, day, days=(D(end) - D(day)).days + 1)
        filled.append({"name": players[m]["name"], "after_trade_points": a["points"],
                       "points_as_starter_for_team": _points_for_team(m, tid, day, end)})
    got_total = round(sum(r["after_trade_points"] for r in got) + sum(r["after_trade_points"] for r in filled), 1)
    gave_total = round(sum(r["after_trade_points"] for r in gave) + sum(r["after_trade_points"] for r in released), 1)
    counted = round(sum(r["points_as_starter_for_team"] for r in got) + sum(r["points_as_starter_for_team"] for r in filled), 1)
    proj_released = sum(project(m, day)["weekly_projection"] for m in released_ids)
    proj_filled = sum(project(lookup(r["name"])["mlb_id"], day)["weekly_projection"] for r in filled)
    proj_net = round(sum(r["projection_at_trade"] for r in got) + proj_filled
                     - sum(r["projection_at_trade"] for r in gave) - proj_released, 1)
    reasons = []                                                   # 預估和結果不同的具體原因，由 Python 依資料寫
    for r, m in zip(got + gave, get_ids + give_ids):
        pj = project(m, day)
        if pj["games_before"] == 0:
            reasons.append(f"{r['name']} 交易前還沒有出賽紀錄（可能剛從傷兵名單回來）")
        elif pj.get("games_per_week", 1) == 0:
            reasons.append(f"{r['name']} 交易前 4 週都沒出賽（傷兵或下放）")
        elif pj["games_before"] < 10:
            reasons.append(f"{r['name']} 交易前只有 {pj['games_before']} 場，樣本太少")
    net = round(got_total - gave_total, 1)
    return {"ok": True, "perspective": who,
            "perspective_note": f"這筆從「{who}」的角度看：got 是{who}換來的、gave 是{who}送出的" + ("" if who == "你" else "（不是使用者的交易，主詞用隊名，不要寫「你」）"),
            "trade_date": day, "trade_date_note": f"交易在 ESPN 的 {day} 生效（ESPN 用美國日期）",
            "other_team": season.team_name(other) if other else "（找不到）",
            "period_after_trade": f"{day}～{end}（約 {weeks:.1f} 週，含季後賽）",
            "source": record["source"] if record else "名單變化",
            "got": got, "gave": gave, "released_in_trade": released, "filled_open_roster_spot": filled,
            "after_trade_total_got": got_total, "after_trade_total_gave": gave_total,
            "after_trade_net": net,
            "after_trade_calculation": f"{who}換來的 {got_total:g}（含用空位撿的人）− {who}送出的 {gave_total:g}"
            + ("（含交易時釋出的人）" if released else "") + f" ＝ {net:+g} 分（交易後到球季結束）",
            "points_that_counted": counted,
            "points_that_counted_note": f"換來的人（和用空位撿的人）放在{who}先發欄位時真的拿到的分數",
            "projection_at_trade_net_per_week": proj_net,
            "projection_note": "交易當時的每週預估（含交易時釋出的人、用空位撿的人），只用交易前的比賽",
            "verdict": (f"從{who}的角度事後看划算：交易後換來的人比送出的人多拿 " if net > 0
                        else f"從{who}的角度事後看不划算：交易後換來的人比送出的人少拿 ") + f"{abs(net):g} 分"
            + ("；但交易當時的預估是不划算" if proj_net < 0 < net else "；交易當時的預估是划算，結果卻相反" if proj_net > 0 > net
               else "；和交易當時的預估方向一致")
            + ("。預估只看交易前的表現：" + "；".join(reasons) if reasons and (proj_net > 0) != (net > 0) else "。")}
