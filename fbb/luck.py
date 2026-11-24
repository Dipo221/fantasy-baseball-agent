"""運氣分析（例行賽）：全部由 Python 計算。和局一律算半場勝。

- 期望勝場（all-play）：每週拿自己的分數跟全聯盟另外 11 隊比，贏幾隊就得幾分之幾場勝，代表「實力」；
  實際勝場 − 期望勝場 ＝ 賽程運氣（正 = 運氣好，負 = 被賽程坑）。
- 換賽程矩陣：如果 A 隊每週的分數不變、但改打 B 隊的賽程，A 會贏幾場。
- 惜敗：分數全聯盟前 3 卻輸；險勝：分數全聯盟倒數 3 卻贏。
"""
from functools import lru_cache

from .data import load_season
from .session import my_team
from .standings import weekly_results


@lru_cache(maxsize=1)
def _tables():
    scores, opp, result = {}, {}, {}
    for wk, t, o, pf, pa, res in weekly_results():
        scores.setdefault(wk, {})[t] = pf
        opp[(wk, t)] = o
        result[(wk, t)] = {"W": 1.0, "L": 0.0, "T": 0.5}[res]
    return scores, opp, result


def _beat(a, b):
    return 1.0 if a > b else 0.0 if a < b else 0.5


def weekly_expected(team, week):
    """那一週的期望勝場（0～1）：贏了全聯盟另外 11 隊裡的幾成。"""
    scores, _, _ = _tables()
    me = scores[week][team]
    others = [v for t, v in scores[week].items() if t != team]
    return sum(_beat(me, v) for v in others) / len(others)


@lru_cache(maxsize=1)
def luck_table():
    """[{team_id, team, actual_wins, expected_wins, luck, avg_opp_vs_you}]，依運氣由好到壞。"""
    season = load_season()
    scores, opp, result = _tables()
    weeks = sorted(scores)
    rows = []
    for t in season.teams:
        actual = sum(result[(w, t)] for w in weeks)
        expected = sum(weekly_expected(t, w) for w in weeks)
        # 對手碰到你時，比他自己整季平均多拿幾分（正 = 對手對你特別兇）
        avg = {o: sum(scores[w][o] for w in weeks) / len(weeks) for o in season.teams}
        opp_extra = sum(scores[w][opp[(w, t)]] - avg[opp[(w, t)]] for w in weeks) / len(weeks)
        rows.append({"team_id": t, "team": season.team_name(t), "actual_wins": actual, "expected_wins": round(expected, 2),
                     "luck": round(actual - expected, 2), "opp_extra_vs_you": round(opp_extra, 1)})
    return sorted(rows, key=lambda r: -r["luck"])


@lru_cache(maxsize=1)
def schedule_swap():
    """{(A, B): A 用 B 的賽程會贏幾場}。B 的對手剛好是 A 的那週，改成跟 B 打。"""
    season = load_season()
    scores, opp, _ = _tables()
    out = {}
    for a in season.teams:
        for b in season.teams:
            w = 0.0
            for wk in scores:
                o = opp[(wk, b)]
                if o == a:
                    o = b
                w += _beat(scores[wk][a], scores[wk][o])
            out[(a, b)] = w
    return out


def running_luck(team):
    """逐週累計（實際勝場 − 期望勝場）：[(週, 累計運氣, 當週分數排名, 當週結果)]。"""
    scores, _, result = _tables()
    cum, out = 0.0, []
    for wk in sorted(scores):
        cum += result[(wk, team)] - weekly_expected(team, wk)
        rank = sorted(scores[wk].values(), reverse=True).index(scores[wk][team]) + 1
        out.append((wk, round(cum, 2), rank, {1.0: "勝", 0.0: "敗", 0.5: "和"}[result[(wk, team)]]))
    return out


@lru_cache(maxsize=1)
def bad_beats_and_steals(top=3):
    """全聯盟的惜敗（分數前 3 卻輸）與險勝（分數倒數 3 卻贏）。"""
    season = load_season()
    scores, opp, result = _tables()
    n = len(season.teams)
    beats, steals = [], []
    for wk in sorted(scores):
        order = sorted(scores[wk].values(), reverse=True)
        for t, v in scores[wk].items():
            rank = order.index(v) + 1
            o = opp[(wk, t)]
            row = {"week": wk, "team_id": t, "team": season.team_name(t), "points": v, "rank": rank,
                   "opponent": season.team_name(o), "opp_points": scores[wk][o]}
            if rank <= top and result[(wk, t)] == 0.0:
                beats.append(row)
            if rank > n - top and result[(wk, t)] == 1.0:
                steals.append(row)
    return beats, steals


def luck_story(team):
    """選定隊伍的運氣摘要（Python 寫好，不經過 LLM）。"""
    season = load_season()
    rows = {r["team_id"]: r for r in luck_table()}
    r = rows[team]
    rank = [x["team_id"] for x in luck_table()].index(team) + 1
    swap = schedule_swap()
    own = swap[(team, team)]
    best_b = max(season.teams, key=lambda b: swap[(team, b)])
    worst_b = min(season.teams, key=lambda b: swap[(team, b)])
    beats, steals = bad_beats_and_steals()
    mine_b = [b for b in beats if b["team_id"] == team]
    mine_s = [s for s in steals if s["team_id"] == team]
    fmt = lambda x: f"{x:g}"
    lines = [f"**{season.team_name(team)}**：實際 {fmt(r['actual_wins'])} 勝、期望 {fmt(r['expected_wins'])} 勝，"
             f"運氣 {r['luck']:+g} 場（全聯盟運氣第 {rank} 好）。",
             f"- 對手碰到{'你' if team == my_team() else '他們'}時，平均比自己整季平均{'多' if r['opp_extra_vs_you'] >= 0 else '少'}拿 "
             f"{abs(r['opp_extra_vs_you']):g} 分",
             f"- 換賽程：用自己的賽程 {fmt(own)} 勝；換成 {season.team_name(best_b)} 的賽程最多 {fmt(swap[(team, best_b)])} 勝、"
             f"換成 {season.team_name(worst_b)} 的賽程最少 {fmt(swap[(team, worst_b)])} 勝",
             f"- 惜敗（分數全聯盟前 3 卻輸）{len(mine_b)} 次" + ("：" + "、".join(
                 f"第 {b['week']} 週 {fmt(b['points'])} 分（第 {b['rank']} 高）輸給 {b['opponent']}" for b in mine_b) if mine_b else ""),
             f"- 險勝（分數全聯盟倒數 3 卻贏）{len(mine_s)} 次" + ("：" + "、".join(
                 f"第 {s['week']} 週 {fmt(s['points'])} 分贏 {s['opponent']}" for s in mine_s) if mine_s else "")]
    return "\n".join(lines)


def beats_table_markdown():
    """全聯盟惜敗／險勝紀錄（表格）。"""
    beats, steals = bad_beats_and_steals()
    fmt = lambda x: f"{x:g}"
    out = ["**惜敗**（分數全聯盟前 3 高卻輸）", "", "| 週 | 隊伍 | 分數（全聯盟第幾高） | 對手 | 對手分數 |", "|---|---|---|---|---|"]
    out += [f"| {b['week']} | {b['team']} | {fmt(b['points'])}（第 {b['rank']}） | {b['opponent']} | {fmt(b['opp_points'])} |"
            for b in sorted(beats, key=lambda b: b["rank"])]
    out += ["", "**險勝**（分數全聯盟倒數 3 卻贏）", "", "| 週 | 隊伍 | 分數（全聯盟第幾高） | 對手 | 對手分數 |", "|---|---|---|---|---|"]
    out += [f"| {s['week']} | {s['team']} | {fmt(s['points'])}（第 {s['rank']}） | {s['opponent']} | {fmt(s['opp_points'])} |"
            for s in sorted(steals, key=lambda s: -s["rank"])]
    return "\n".join(out)
