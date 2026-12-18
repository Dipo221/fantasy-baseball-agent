"""整季板凳與陣容管理（agent 工具 bench_report）：全部由 Python 算，只看例行賽 22 週（各隊天數一樣才公平）。

2026-11-27 其他模型扮演聯盟成員：「誰跟我一樣整季常常忘記改 lineup」「誰整季陣容擺爛最多次」「卡一堆分數在板凳」。

- 板凳分數：放在板凳（BE）那天球員拿的分數（不計入比分）。傷兵名單（IL）另外算，不算「忘記換人」。
- 先發欄位空轉：打者放在先發欄位、那天卻沒有上場（休兵日、受傷還放先發、被換下沒出賽）。投手輪值本來就不是每天投，不算。
  這是「有沒有每天調陣容」最直接的指標；板凳分數高也可能只是板凳深、不一定是忘記換。
"""
from functools import lru_cache

from .constants import BENCH_SLOTS
from .data import load_season
from .session import my_team

PITCHER_SLOTS = {13, 14, 15}
BENCH, IL = 16, 17


@lru_cache(maxsize=1)
def _stats():
    from .players import _snapshot
    season = load_season()
    players, e2m = _snapshot()
    reg = season.league["regular_season_weeks"]
    out = {t: {"bench_points": 0.0, "il_points": 0.0, "idle_starts": 0, "hitter_starts": 0, "bench_games": []} for t in season.teams}
    for sp, d in season.days.items():
        if d["week"] > reg:
            continue
        for tid, rows in d["teams"].items():
            o = out[tid]
            for row in rows:
                pid, slot, pts = row[0], row[1], row[2]
                if slot == BENCH:
                    o["bench_points"] += pts
                    if pts:
                        o["bench_games"].append((pts, season.player_name(pid), d["date"], d["week"]))
                elif slot == IL:
                    o["il_points"] += pts
                elif slot not in PITCHER_SLOTS and slot not in BENCH_SLOTS:
                    o["hitter_starts"] += 1
                    mid = e2m.get(pid)
                    played = mid in players and d["date"] in players[mid]["logs"]
                    o["idle_starts"] += not played
    return out


def _rank(values, tid, high_first=True):
    """名次（同分並列），排在後半段改說「第幾少」：「第 5 多」「並列第 7 多」「全聯盟最少」。
    11-27：hong 和 TSGH 板凳分數都是 122.5，以前寫第 8、模型自己改成並列。
    12-18：Merrill 板凳分數 21.5 是全聯盟最少，寫成「第 12 多」→ Groq 讀成「偏多」、啟示也講反。"""
    v = values[tid]
    more = sum((x > v) if high_first else (x < v) for x in values.values())
    less = sum((x < v) if high_first else (x > v) for x in values.values())
    tied = "並列" if sum(x == v for x in values.values()) > 1 else ""
    if more < len(values) / 2:
        return f"{tied}第 {more + 1} 多" if more else f"{tied}最多"
    return f"{tied}第 {less + 1} 少" if less else f"{tied}最少"


def _bench_verdict(points, all_points):
    """板凳分數的結論也由 Python 判斷（12-18 Groq 把全聯盟最少說成「偏多」）。"""
    avg = sum(all_points) / len(all_points)
    if points <= min(all_points):
        return f"板凳分數 {points:g}，全聯盟最少（平均 {avg:.0f}）：幾乎沒有分數卡在板凳"
    if points < avg:
        return f"板凳分數 {points:g}，比全聯盟平均 {avg:.0f} 少：卡在板凳的分數不多"
    return f"板凳分數 {points:g}，比全聯盟平均 {avg:.0f} 多：有不少分數卡在板凳（也可能只是板凳深、不一定是忘記換人）"


def _verdict(rate, rates):
    """陣容管理的結論由 Python 判斷（11-27 Groq 把「比平均少空轉」解讀成「可能有遺漏調整」）。"""
    avg, low = sum(rates) / len(rates), min(rates)
    if rate <= low + 0.01:
        return f"空轉比例 {rate:.1%}，接近全聯盟最少的 {low:.1%}：幾乎每天都有調陣容"
    if abs(rate - avg) <= 0.006:          # 12-18：19.1% vs 平均 18.6%（各隊標準差約 1.9 個百分點）說成「比較常空轉」太重
        return f"空轉比例 {rate:.1%}，和全聯盟平均 {avg:.1%} 差不多：陣容管理在聯盟中間"
    if rate < avg:
        return f"空轉比例 {rate:.1%}，比全聯盟平均 {avg:.1%} 低：陣容管理比平均勤快"
    return f"空轉比例 {rate:.1%}，比全聯盟平均 {avg:.1%} 高：比較常讓沒上場的打者占著先發欄位"


def bench_report(team=None):
    """team=None → 使用者的隊；team="all" → 全聯盟排行（板凳分數、先發欄位空轉）。"""
    from .moves import _team_id
    season = load_season()
    st = _stats()
    bench = {t: round(v["bench_points"], 1) for t, v in st.items()}
    idle = {t: v["idle_starts"] for t, v in st.items()}
    me = my_team()
    name = lambda t: season.team_name(t) + ("（你）" if t == me else "")
    note = ("只看例行賽 22 週。板凳分數＝放在板凳（BE）那天球員拿的分數，不計入比分（傷兵名單另計）；"
            "先發欄位空轉＝打者放在先發欄位、那天卻沒上場（休兵日、受傷還放先發），投手不算。"
            "空轉越多越像「沒有每天調陣容」；板凳分數高也可能只是板凳深，不一定是忘記換人。")
    low = min(idle[t] / st[t]["hitter_starts"] for t in st)
    note += f"就算每天調陣容也一定有空轉（MLB 球隊每週大約休兵一天、板凳不一定有人可換），全聯盟最少的是 {low:.1%}，可以當參考。"
    if str(team).strip().lower() in ("all", "league", "全聯盟"):
        return {"ok": True, "note": note,
                "idle_starts_ranking": [f"第 {i} 名 {name(t)}：先發欄位空轉 {idle[t]} 人次（打者先發 {st[t]['hitter_starts']} 人次的 "
                                        f"{idle[t] / st[t]['hitter_starts']:.1%}）" for i, t in enumerate(sorted(idle, key=lambda t: -idle[t]), 1)],
                "bench_points_ranking": [f"第 {i} 名 {name(t)}：板凳分數 {bench[t]:g}" for i, t in enumerate(sorted(bench, key=lambda t: -bench[t]), 1)],
                "biggest_bench_games": [f"{p[1]} {p[2]}（第 {p[3]} 週）在 {name(t)} 的板凳上拿了 {p[0]:g} 分"
                                        for p, t in sorted(((g, t) for t in st for g in st[t]["bench_games"]), key=lambda x: -x[0][0])[:5]]}
    t = _team_id(team)
    v = st[t]
    top = sorted(v["bench_games"], key=lambda g: -g[0])[:5]
    return {"ok": True, "team": name(t), "note": note,
            "summary": (f"例行賽先發欄位空轉 {idle[t]} 人次（打者先發 {v['hitter_starts']} 人次的 {idle[t] / v['hitter_starts']:.1%}），"
                        f"全聯盟{_rank(idle, t)}；板凳分數 {bench[t]:g}，全聯盟{_rank(bench, t)}；"
                        f"傷兵名單上拿的分數 {round(v['il_points'], 1):g}"),
            "league_avg": (f"全聯盟平均：空轉 {sum(idle.values()) / len(idle):.0f} 人次、板凳分數 {sum(bench.values()) / len(bench):.0f}"),
            "verdict": _verdict(idle[t] / v["hitter_starts"], [idle[x] / st[x]["hitter_starts"] for x in st]),
            "bench_verdict": _bench_verdict(bench[t], list(bench.values())),
            "biggest_bench_games": [f"{p[1]} {p[2]}（第 {p[3]} 週）在板凳上拿了 {p[0]:g} 分" for p in top]}
