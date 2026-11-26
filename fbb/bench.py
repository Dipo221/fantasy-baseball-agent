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
    """名次（同分並列）：「第 8 多」或「並列第 7 多」。11-27：hong 和 TSGH 板凳分數都是 122.5，以前寫第 8、模型自己改成並列。"""
    v = values[tid]
    better = sum((x > v) if high_first else (x < v) for x in values.values())
    tied = sum(x == v for x in values.values()) > 1
    return f"{'並列' if tied else ''}第 {better + 1}"


def _verdict(rate, rates):
    """陣容管理的結論由 Python 判斷（11-27 Groq 把「比平均少空轉」解讀成「可能有遺漏調整」）。"""
    avg, low = sum(rates) / len(rates), min(rates)
    if rate <= low + 0.01:
        return f"空轉比例 {rate:.1%}，接近全聯盟最少的 {low:.1%}：幾乎每天都有調陣容"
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
                        f"全聯盟{_rank(idle, t)} 多；板凳分數 {bench[t]:g}，全聯盟{_rank(bench, t)} 多；"
                        f"傷兵名單上拿的分數 {round(v['il_points'], 1):g}"),
            "league_avg": (f"全聯盟平均：空轉 {sum(idle.values()) / len(idle):.0f} 人次、板凳分數 {sum(bench.values()) / len(bench):.0f}"),
            "verdict": _verdict(idle[t] / v["hitter_starts"], [idle[x] / st[x]["hitter_starts"] for x in st]),
            "biggest_bench_games": [f"{p[1]} {p[2]}（第 {p[3]} 週）在板凳上拿了 {p[0]:g} 分" for p in top]}
