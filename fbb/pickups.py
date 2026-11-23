"""撿人回顧：這季撿的自由球員／waiver，哪些撿得最成功、哪些釋出最後悔、串流先發投手值不值得。全部由 Python 計算。

資料：ESPN 正式異動紀錄（data/season2026/transactions.json：誰撿了誰、同時放掉誰）＋每日名單快照（待了幾天、放先發拿了幾分）。
撿人紀錄全聯盟都看得到（不像交易只看得到自己的）。
"""
import statistics as st
from functools import lru_cache

from .constants import BENCH_SLOTS
from .data import load_season
from .moves import _daily_points, _transactions
from .players import _snapshot
from .session import my_team


@lru_cache(maxsize=1)
def _roster_index():
    """(隊伍, ESPN 球員 id) → [(scoringPeriod, 欄位, 分數)]，用來算撿來之後待了多久、放先發拿了幾分。"""
    season = load_season()
    idx = {}
    for sp, d in season.days.items():
        for tid, rows in d["teams"].items():
            for pid, slot, pts, stt in rows:
                idx.setdefault((tid, pid), {})[sp] = (slot, pts)
    return idx


def effective_sp(team, espn_id, tx_sp, move):
    """異動實際生效的 scoringPeriod。紀錄上的日期是「處理」的那天：比賽前處理的當天生效，
    比賽中處理的隔天才生效（全季統計：撿人當天生效 462 次、隔天 695 次）。所以到名單上找：
    ADD → 第一次出現在名單上的那天；DROP → 第一次從名單消失的那天。"""
    days = _roster_index().get((team, espn_id), {})
    for o in (0, 1, 2, -1):
        sp = tx_sp + o
        if move == "ADD" and sp in days and sp - 1 not in days:
            return sp
        if move == "DROP" and sp not in days and sp - 1 in days:
            return sp
    return None


def _tenure(team, pid, start_sp):
    """從 start_sp 起連續待在 team 名單上的天數（scoringPeriod 清單）。"""
    days = _roster_index().get((team, pid), {})
    sps, sp = [], start_sp
    while sp in days:
        sps.append(sp)
        sp += 1
    return sps


def _raw_points(espn_id, sps):
    """一位球員在某些天的分數（不管在哪一隊、甚至是自由球員；用 MLB 逐場紀錄，快照沒有就回傳 None）。"""
    _, e2m = _snapshot()
    mid = e2m.get(espn_id)
    if mid is None:
        return None
    season = load_season()
    pts = _daily_points()[mid]
    return round(sum(pts.get(season.days[sp]["date"], 0) for sp in sps), 1)


def pickups(team=None):
    """這一隊每一次撿人的明細（team 沒給 → 這個使用者選的隊伍）。"""
    return _pickups(my_team() if team is None else team)


@lru_cache(maxsize=16)
def _pickups(team):
    season = load_season()
    players, e2m = _snapshot()
    final = max(season.days)
    out = []
    for t in _transactions():
        if t["type"] not in ("free_agent", "waiver") or t["after_season"]:
            continue
        adds = [i for i in t["items"] if i["move"] == "ADD" and i["to"] == team]
        drops = [i for i in t["items"] if i["move"] == "DROP" and i["from"] == team]
        for a in adds:
            start = effective_sp(team, a["espn_id"], t["scoring_period"], "ADD")
            stay = _tenure(team, a["espn_id"], start) if start else []
            if not stay:                                             # 名單上找不到（撿了又在生效前換掉），略過
                continue
            rec = _roster_index()[(team, a["espn_id"])]
            counted = round(sum(rec[sp][1] for sp in stay if rec[sp][0] not in BENCH_SLOTS), 1)
            total = round(sum(rec[sp][1] for sp in stay), 1)
            mid = e2m.get(a["espn_id"])
            row = {"date": season.days[start]["date"], "type": "waiver" if t["type"] == "waiver" else "自由球員",
                   "player": a["player"], "pitcher": players[mid]["pitcher"] if mid in players else None,
                   "days_on_roster": len(stay), "kept_to_season_end": stay[-1] == final,
                   "points_as_starter": counted, "points_incl_bench": total}
            if drops:
                d = drops[0]
                lost = _raw_points(d["espn_id"], stay)
                row["dropped"] = d["player"]
                row["dropped_points_same_period"] = lost
                row["net_vs_dropped"] = None if lost is None else round(counted - lost, 1)
            out.append(row)
    return out


def _who_got(espn_id, after_sp):
    """被釋出的球員之後被哪一隊撿走。"""
    season = load_season()
    for sp in range(after_sp, max(season.days) + 1):
        for tid, rows in season.days.get(sp, {"teams": {}})["teams"].items():
            if any(pid == espn_id for pid, *_ in rows):
                return season.team_name(tid), sp
    return None, None


def review_pickups(team=None, top=5):
    """撿人回顧（整季）：最成功、最失敗、最後悔的釋出、串流投手、和全聯盟比。"""
    from .moves import _team_id
    season = load_season()
    tid = _team_id(team)
    who = "你" if tid == my_team() else season.team_name(tid)
    rows = pickups(tid)
    if not rows:
        return {"ok": False, "error": f"{who}這季沒有撿人紀錄"}
    stream = [r for r in rows if r["pitcher"] and r["days_on_roster"] <= 3]
    others = [r for r in rows if r not in stream]
    # 最後悔的釋出：被放掉的人之後到季末拿了多少分（用 MLB 逐場紀錄）、被誰撿走
    regrets = []
    seen = set()
    for t in _transactions():
        if t["type"] not in ("free_agent", "waiver") or t["after_season"]:
            continue
        for i in t["items"]:
            if i["move"] == "DROP" and i["from"] == tid:
                gone = effective_sp(tid, i["espn_id"], t["scoring_period"], "DROP")
                if gone is None or (i["espn_id"], gone) in seen:
                    continue
                seen.add((i["espn_id"], gone))
                back = next((sp for sp in range(gone, max(season.days) + 1)                 # 之後又被自己撿回來就算到那天為止
                             if (tid, i["espn_id"]) in _roster_index() and sp in _roster_index()[(tid, i["espn_id"])]), None)
                after = list(range(gone, (back or max(season.days) + 1)))
                pts = _raw_points(i["espn_id"], after)
                if pts is not None:
                    by, sp = _who_got(i["espn_id"], gone)
                    if by == season.team_name(tid):
                        by, sp = None, None
                    regrets.append({"player": i["player"], "dropped_on": season.days[gone]["date"], "points_after_drop": pts,
                                    "until": season.days[back]["date"] + "（又被撿回來）" if back else "球季結束",
                                    "picked_up_by": by or "沒有人撿", "picked_up_on": season.days[sp]["date"] if sp else None})
    regrets.sort(key=lambda r: -r["points_after_drop"])
    league = []
    for t2 in season.teams:
        rs = pickups(t2)
        if rs:
            league.append((t2, len(rs), round(st.mean(r["points_as_starter"] for r in rs), 2),
                           round(sum(r["points_as_starter"] for r in rs), 1)))
    pick = lambda r: {**{k: r[k] for k in ("date", "player") if k in r},
                      **({"role": "投手" if r["pitcher"] else "打者"} if r.get("pitcher") is not None else {}),
                      **{k: r[k] for k in ("days_on_roster", "points_as_starter", "dropped", "net_vs_dropped") if k in r}}
    best_league = sorted(({"team": season.team_name(t2), **pick(r)} for t2 in season.teams for r in pickups(t2)),
                         key=lambda r: -r["points_as_starter"])
    rank_of = lambda key: sorted(league, key=lambda x: -x[key]).index(next(x for x in league if x[0] == tid)) + 1
    rank, count_rank, total_rank = rank_of(2), rank_of(1), rank_of(3)
    avg = lambda rs: round(st.mean(r["points_as_starter"] for r in rs), 2) if rs else None
    return {
        "ok": True, "perspective": who, "season": "2026 例行賽＋季後賽（季後異動不列）",
        "pickups": len(rows), "pickups_rank_in_league": f"撿人次數全聯盟第 {count_rank}（共 {len(league)} 隊）",
        "total_points_as_starter": round(sum(r["points_as_starter"] for r in rows), 1),
        "total_rank_in_league": f"撿人總共替{who}拿到的分數，全聯盟第 {total_rank}",
        "avg_points_per_pickup": avg(rows),
        "avg_rank_in_league": f"平均每次撿人替{who}拿到的分數，全聯盟第 {rank}",
        "rank_note": "串流先發投手次數多、每次分數少，會拉低「平均每次」；比較撿人整體貢獻要看總分",
        "league_table": [{"team": season.team_name(t2), "pickups": n, "total_points_as_starter": tot, "avg_per_pickup": a}
                         for t2, n, a, tot in sorted(league, key=lambda x: -x[3])],
        "streaming_pitchers": {"count": len(stream), "avg_points_as_starter": avg(stream),
                               "total_points_as_starter": round(sum(r["points_as_starter"] for r in stream), 1),
                               "note": "撿投手、3 天內就放掉（串流先發）"},
        "other_pickups": {"count": len(others), "avg_points_as_starter": avg(others)},
        "best_pickups": [pick(r) for r in sorted(rows, key=lambda r: -r["points_as_starter"])[:top]],
        "worst_pickups": [pick(r) for r in sorted(rows, key=lambda r: r["points_as_starter"])[:3]],
        "best_swaps_vs_dropped": [pick(r) for r in sorted((r for r in rows if r.get("net_vs_dropped") is not None),
                                                         key=lambda r: -r["net_vs_dropped"])[:3]],
        "most_regretted_drops": regrets[:top],
        "league_best_pickups": best_league[:top],
        "best_pickups_other_teams": [r for r in best_league if r["team"] != season.team_name(tid)][:top],
        "note": "points_as_starter：撿來之後待在隊上期間、放先發欄位真的拿到的分數；net_vs_dropped：同一段期間減掉被放掉那位的分數",
    }
