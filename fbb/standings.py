"""聯盟每週排名（例行賽）。照 ESPN 這個聯盟的設定（playoffSeedingRule = H2H_RECORD）：
先比勝率（和局算半場勝）；勝率相同時比「彼此之間的對戰成績」；再相同才比總得分。
用 ESPN 公布的最終季後賽種子驗證（tests/test_standings.py）。"""
from functools import lru_cache

from .data import load_season


@lru_cache(maxsize=1)
def weekly_results():
    """[(週, 隊伍, 對手, 得分, 失分, 結果 W/L/T)]，只含例行賽。"""
    season = load_season()
    reg = season.league["regular_season_weeks"]
    out = []
    for m in season.league["schedule"]:
        if m["week"] > reg or m["away"] is None:
            continue
        h, a, hp, ap = m["home"], m["away"], m["home_points"], m["away_points"]
        res = "W" if hp > ap else "L" if hp < ap else "T"
        out.append((m["week"], h, a, hp, ap, res))
        out.append((m["week"], a, h, ap, hp, {"W": "L", "L": "W", "T": "T"}[res]))
    return out


def standings_after(week):
    """第 week 週結束後的排名：[{rank, team_id, team, wins, losses, ties, pct, points_for}]。"""
    season = load_season()
    rec, h2h = {}, {}
    for wk, t, opp, pf, pa, res in weekly_results():
        if wk > week:
            continue
        r = rec.setdefault(t, {"wins": 0, "losses": 0, "ties": 0, "points_for": 0.0})
        r[{"W": "wins", "L": "losses", "T": "ties"}[res]] += 1
        r["points_for"] += pf
        h2h[(t, opp)] = h2h.get((t, opp), 0) + {"W": 1, "L": 0, "T": 0.5}[res]
    pct = lambda r: (r["wins"] + 0.5 * r["ties"]) / max(1, r["wins"] + r["losses"] + r["ties"])

    def h2h_score(t, group):
        return sum(h2h.get((t, o), 0) for o in group if o != t)

    # 先依勝率分組，同勝率的組內再比對戰成績、總得分
    ordered = []
    for p in sorted({round(pct(r), 6) for r in rec.values()}, reverse=True):
        group = [t for t, r in rec.items() if round(pct(r), 6) == p]
        members = list(group)          # 注意：list.sort() 排序時會暫時把清單清空，比較函式不能讀同一個清單
        ordered += sorted(group, key=lambda t: (-h2h_score(t, members), -rec[t]["points_for"]))
    return [{"rank": i, "team_id": t, "team": season.team_name(t), **rec[t], "points_for": round(rec[t]["points_for"], 1),
             "pct": round(pct(rec[t]), 3)} for i, t in enumerate(ordered, 1)]


@lru_cache(maxsize=1)
def rank_history():
    """{隊伍 id: [第 1 週排名, 第 2 週排名, …]}，畫排名走勢圖用。"""
    season = load_season()
    reg = season.league["regular_season_weeks"]
    hist = {t: [] for t in season.teams}
    for w in range(1, reg + 1):
        for row in standings_after(w):
            hist[row["team_id"]].append(row["rank"])
    return hist


def team_story(team_id):
    """排名走勢的文字摘要（全部由 Python 算，不經過 LLM）。"""
    season = load_season()
    hist = rank_history()[team_id]
    reg = len(hist)
    cut = season.league["playoff_team_count"]
    final = next(r for r in standings_after(reg) if r["team_id"] == team_id)
    moves = [(hist[i] - hist[i + 1], i + 2) for i in range(reg - 1)]          # 正數 = 排名往上爬
    up = max(moves)
    down = min(moves)
    best, worst = min(hist), max(hist)
    # 最長連續待在季後賽區的週數
    streak = longest = 0
    for r in hist:
        streak = streak + 1 if r <= cut else 0
        longest = max(longest, streak)
    t = season.teams[team_id]
    lines = [f"**{season.team_name(team_id)}**：例行賽第 {final['rank']} 名（{final['wins']}-{final['losses']}-{final['ties']}，"
             f"總得分 {final['points_for']:g}），季後賽最終第 {t['final_rank']} 名。",
             f"- 最高第 {best} 名（第 {hist.index(best) + 1} 週）、最低第 {worst} 名（第 {hist.index(worst) + 1} 週）",
             f"- {sum(r <= cut for r in hist)}/{reg} 週在季後賽區（前 {cut} 名），最長連續 {longest} 週"]
    if up[0] > 0:
        lines.append(f"- 單週爬升最多：第 {up[1]} 週，往上 {up[0]} 名（第 {hist[up[1] - 2]} → 第 {hist[up[1] - 1]}）")
    if down[0] < 0:
        lines.append(f"- 單週掉落最多：第 {down[1]} 週，往下 {-down[0]} 名（第 {hist[down[1] - 2]} → 第 {hist[down[1] - 1]}）")
    return "\n".join(lines)


def final_table_markdown(highlight_id=None):
    rows = standings_after(len(next(iter(rank_history().values()))))
    out = ["| 排名 | 隊伍 | 勝-敗-和 | 總得分 |", "|---|---|---|---|"]
    for r in rows:
        name = f"**{r['team']}**" if r["team_id"] == highlight_id else r["team"]
        out.append(f"| {r['rank']} | {name} | {r['wins']}-{r['losses']}-{r['ties']} | {r['points_for']:g} |")
    return "\n".join(out)
