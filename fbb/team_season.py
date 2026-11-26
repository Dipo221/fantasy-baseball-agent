"""隊伍整季回顧（agent 工具 team_season）：全部由 Python 算，資料和「排名」「運氣」分頁同一份。

2026-11-27 模擬聯盟成員第一次用（25 題，Flash-Lite）：「我最終排第幾名」「我為什麼沒進季後賽」「我是不是很衰」
「我跟 hong 對戰幾勝幾敗」「我整季總分跟聯盟平均比」都答不出來——資料都算好了（排名、運氣分頁），只是 agent 沒有工具。
"""
from .data import load_season
from .luck import bad_beats_and_steals, luck_table, schedule_swap
from .session import my_team
from .standings import standings_after, team_story, weekly_results

CLOSE = 10          # 差距 10 分以內算「一點點」：輸掉的叫「差一點」、贏的叫「驚險」

ROUND = {("WINNERS_BRACKET", 23): "季後賽首輪", ("WINNERS_BRACKET", 24): "準決賽", ("WINNERS_BRACKET", 25): "冠軍戰",
         "WINNERS_CONSOLATION_LADDER": "名次賽（季後賽隊伍）", "LOSERS_CONSOLATION_LADDER": "排名賽（沒進季後賽的隊伍）"}


def _name(t):
    return load_season().team_name(t) + ("（你）" if t == my_team() else "")


def _playoff_games(t):
    """季後賽那幾週（第 23～25 週）這隊的每一場（含首輪輪空、名次賽）。"""
    season = load_season()
    out = []
    for m in season.league["schedule"]:
        if m["week"] <= season.league["regular_season_weeks"] or t not in (m["home"], m["away"]):
            continue
        tier = m.get("tier", "")
        label = ROUND.get((tier, m["week"])) or ROUND.get(tier, "季後賽")
        if tier == "WINNERS_CONSOLATION_LADDER" and m["week"] == season.league["schedule"][-1]["week"] and m["away"] is not None:
            best = min(season.teams[m["home"]]["final_rank"], season.teams[m["away"]]["final_rank"])
            label = "季軍戰" if best == 3 else f"第 {best} 名爭奪戰"
        if m["away"] is None:
            out.append({"week": m["week"], "round": label, "result": "首輪輪空（種子前 2 名直接晉級）"})
            continue
        me_home = m["home"] == t
        pf, pa = (m["home_points"], m["away_points"]) if me_home else (m["away_points"], m["home_points"])
        o = m["away"] if me_home else m["home"]
        out.append({"week": m["week"], "round": label, "opponent": _name(o), "score": f"{pf:g} : {pa:g}",
                    "result": "勝" if pf > pa else "敗" if pf < pa else "和"})
    return out


def _league_table():
    season = load_season()
    reg = season.league["regular_season_weeks"]
    rows = standings_after(reg)
    return [{"rank": r["rank"], "team": _name(r["team_id"]), "record": f"{r['wins']}-{r['losses']}-{r['ties']}",
             "points_for": r["points_for"], "final_rank": season.teams[r["team_id"]]["final_rank"]} for r in rows]


def team_season(team=None, opponent=None):
    """某一隊的整季：例行賽名次與戰績、總得分和聯盟平均比較、有沒有進季後賽（差多少）、季後賽每一場、最終名次、
    排名走勢、賽程運氣（期望勝場、惜敗、險勝、換賽程）、差一點輸掉的比賽；有 opponent 就加兩隊對戰紀錄。
    team="all" → 全聯盟最終排名表。"""
    from .moves import _team_id
    season = load_season()
    if str(team).strip().lower() in ("all", "league", "全聯盟"):
        reg = season.league["regular_season_weeks"]
        cut = season.league["playoff_team_count"]
        rows = standings_after(reg)
        last_in, first_out = rows[cut - 1], rows[cut]
        rec = lambda r: f"{r['wins']}-{r['losses']}-{r['ties']}"
        return {"ok": True, "league_table": _league_table(),
                "playoff_cutoff": (f"前 {cut} 名進季後賽：最後一張門票是第 {cut} 名 {_name(last_in['team_id'])} {rec(last_in)}，"
                                   f"第 {cut + 1} 名 {_name(first_out['team_id'])} {rec(first_out)} 沒進"),
                "note": "rank 是例行賽名次（前 6 名進季後賽）、final_rank 是季後賽打完的最終名次；冠軍是 final_rank 第 1 名。"
                        "季後賽門檻照 playoff_cutoff 寫"}
    t = _team_id(team)
    reg = season.league["regular_season_weeks"]
    cut = season.league["playoff_team_count"]
    table = standings_after(reg)
    row = next(r for r in table if r["team_id"] == t)
    games = [g for g in weekly_results() if g[1] == t]
    pf_rank = sorted((r["points_for"] for r in table), reverse=True).index(row["points_for"]) + 1
    avg_pf = round(sum(r["points_for"] for r in table) / len(table), 1)
    pa = round(sum(g[4] for g in games), 1)
    all_pa = sorted((round(sum(g[4] for g in weekly_results() if g[1] == r["team_id"]), 1) for r in table), reverse=True)
    pa_rank = all_pa.index(pa) + 1
    made = row["rank"] <= cut
    last_in = table[cut - 1]
    out = {"ok": True, "team": _name(t),
           "regular_season": {
               "rank": row["rank"], "teams": len(table), "record": f"{row['wins']}-{row['losses']}-{row['ties']}",
               "points_for": row["points_for"], "points_for_rank": pf_rank, "league_avg_points_for": avg_pf,
               "vs_league_avg": round(row["points_for"] - avg_pf, 1), "points_against": pa,
               "summary": (f"例行賽第 {row['rank']} 名（{row['wins']}-{row['losses']}-{row['ties']}）；總得分 {row['points_for']:g}"
                           f"（{'全聯盟最低' if pf_rank == len(table) else f'全聯盟第 {pf_rank} 高'}），"
                           f"比聯盟平均 {avg_pf:g} {'多' if row['points_for'] >= avg_pf else '少'} "
                           f"{abs(round(row['points_for'] - avg_pf, 1)):g} 分"),
               "points_against_summary": f"總失分（對手在這隊身上拿的分數）{pa:g}，全聯盟第 {pa_rank} 多"},
           "playoffs": {"made_playoffs": made, "seed": row["rank"] if made else None,
                        "final_rank": season.teams[t]["final_rank"], "games": _playoff_games(t)},
           "rank_path": team_story(t).replace("**", "")}
    if not made:
        gap = (last_in["wins"] + 0.5 * last_in["ties"]) - (row["wins"] + 0.5 * row["ties"])
        out["playoffs"]["missed_by"] = (f"前 {cut} 名進季後賽；第 {cut} 名 {_name(last_in['team_id'])} "
                                        f"{last_in['wins']}-{last_in['losses']}-{last_in['ties']}，"
                                        + (f"比你多 {gap:g} 勝" if gap > 0 else "勝場一樣，輸在同勝率的比較（彼此對戰、總得分）"))

    lk = {r["team_id"]: r for r in luck_table()}[t]
    luck_rank = [r["team_id"] for r in luck_table()].index(t) + 1
    swap = schedule_swap()
    best_b = max(season.teams, key=lambda b: swap[(t, b)])
    beats, steals = bad_beats_and_steals()
    out["luck"] = {
        "actual_wins": lk["actual_wins"], "expected_wins": lk["expected_wins"], "luck_wins": lk["luck"],
        "luck_rank": f"全聯盟運氣第 {luck_rank} 好（共 {len(season.teams)} 隊）",
        "opponents_extra_points_vs_this_team": lk["opp_extra_vs_you"],
        "bad_beats": [f"第 {b['week']} 週 {b['points']:g} 分（全聯盟第 {b['rank']} 高）輸給 {b['opponent']} {b['opp_points']:g} 分"
                      for b in beats if b["team_id"] == t],
        "lucky_wins": [f"第 {s['week']} 週 {s['points']:g} 分（全聯盟倒數第 {len(season.teams) + 1 - s['rank']} 低）贏 {s['opponent']}"
                       for s in steals if s["team_id"] == t],
        "best_schedule_swap": f"換成 {_name(best_b)} 的賽程會是 {swap[(t, best_b)]:g} 勝（自己的賽程 {swap[(t, t)]:g} 勝）",
        "note": ("期望勝場＝每週分數跟全聯盟另外 11 隊比，贏幾隊算幾分之幾場；實際勝場 − 期望勝場＝賽程運氣（正＝運氣好）。"
                 "惜敗＝分數全聯盟前 3 卻輸；險勝＝分數全聯盟倒數 3 卻贏。")}
    close_l = [g for g in games if g[5] == "L" and g[4] - g[3] <= CLOSE]
    close_w = [g for g in games if g[5] == "W" and g[3] - g[4] <= CLOSE]
    out["close_games"] = {
        "lost_by_10_or_less": [f"第 {g[0]} 週 {g[3]:g} : {g[4]:g} 輸 {_name(g[2])}（差 {g[4] - g[3]:g} 分）" for g in close_l],
        "won_by_10_or_less": [f"第 {g[0]} 週 {g[3]:g} : {g[4]:g} 贏 {_name(g[2])}（差 {g[3] - g[4]:g} 分）" for g in close_w]}
    out["weekly_results"] = [f"第 {g[0]} 週 {'勝' if g[5] == 'W' else '敗' if g[5] == 'L' else '和'} {_name(g[2])} {g[3]:g} : {g[4]:g}"
                             for g in sorted(games)]
    if opponent not in (None, ""):
        o = _team_id(opponent)
        h2h = [g for g in games if g[2] == o]
        po = [g for g in _playoff_games(t) if g.get("opponent") == _name(o)]
        w = sum(g[5] == "W" for g in h2h)
        lo = sum(g[5] == "L" for g in h2h)
        ti = sum(g[5] == "T" for g in h2h)
        out["head_to_head"] = {
            "opponent": _name(o), "regular_season_record": f"{w}-{lo}-{ti}",
            "games": [f"第 {g[0]} 週 {g[3]:g} : {g[4]:g} {'勝' if g[5] == 'W' else '敗' if g[5] == 'L' else '和'}" for g in h2h],
            "playoff_games": [f"第 {g['week']} 週{g['round']} {g['score']} {g['result']}" for g in po],
            "summary": f"例行賽對 {_name(o)} {w} 勝 {lo} 敗" + (f" {ti} 和" if ti else "")
                       + (f"；季後賽又碰過 {len(po)} 次" if po else "")}
    return out
