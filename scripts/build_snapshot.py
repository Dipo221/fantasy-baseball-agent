"""把 2026 整季聯盟資料抓下來，存成精簡快照 data/season2026/（之後 Colab 只讀快照，不用登入 ESPN）。

用法：.venv/bin/python scripts/build_snapshot.py [起始週 結束週]
"""
import gzip
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fbb.constants import BATTING, FIELDING, GAMES, PITCHING, SEASON  # noqa: E402
from fbb.espn import GAME, PROJ, Espn  # noqa: E402

OUT = PROJ / "data" / f"season{SEASON}"
OUT.mkdir(parents=True, exist_ok=True)
espn = Espn()

# ---------- 聯盟設定、隊伍、全季賽程 ----------
ov = espn.get(["mSettings", "mTeam", "mMatchupScore", "mStatus"], cache_name="league_overview")
s = ov["settings"]
scoring = {it["statId"]: it["points"] for it in s["scoringSettings"]["scoringItems"]}
KEEP = set(BATTING) | set(PITCHING) | set(FIELDING) | set(scoring)
teams = [{"id": t["id"], "name": (t.get("name") or "").strip(), "abbrev": t.get("abbrev"),
          "playoff_seed": t.get("playoffSeed"), "final_rank": t.get("rankCalculatedFinal"),
          "wins": t["record"]["overall"]["wins"], "losses": t["record"]["overall"]["losses"],
          "ties": t["record"]["overall"]["ties"], "points_for": t["record"]["overall"]["pointsFor"],
          "points_against": t["record"]["overall"]["pointsAgainst"]} for t in ov["teams"]]
schedule, week_sps = [], {}
for m in ov["schedule"]:
    h, a = m["home"], m.get("away")
    sps = set(map(int, h.get("pointsByScoringPeriod", {}))) | set(map(int, (a or {}).get("pointsByScoringPeriod", {})))
    week_sps.setdefault(m["matchupPeriodId"], set()).update(sps)
    schedule.append({"week": m["matchupPeriodId"], "tier": m.get("playoffTierType", "NONE"), "winner": m.get("winner"),
                     "home": h["teamId"], "home_points": h.get("totalPoints"),
                     "away": a["teamId"] if a else None, "away_points": a.get("totalPoints") if a else None})

# ---------- scoringPeriodId → 日期（用 MLB 各隊賽程對照） ----------
g = espn.get(["proTeamSchedules_wl"], url=GAME, cache_name="pro_schedules")
sp_dates = {}
for pt in g["settings"]["proTeams"]:
    for sp, games in (pt.get("proGamesByScoringPeriod") or {}).items():
        for game in games:
            d = datetime.fromtimestamp(game["date"] / 1000, tz=timezone(timedelta(hours=-5))).date()
            sp_dates.setdefault(int(sp), set()).add(d)
# 一個 scoringPeriod 就是一天：取最常見的日期；沒比賽的日子（明星賽）用前後推算
sp_date = {sp: min(ds) for sp, ds in sp_dates.items()}
base = {sp: d - timedelta(days=sp) for sp, d in sp_date.items()}
offset = max(set(base.values()), key=list(base.values()).count)
odd = {sp: str(d) for sp, d in sp_date.items() if d - timedelta(days=sp) != offset}
all_sps = sorted(set().union(*week_sps.values()))
sp_date = {sp: str(offset + timedelta(days=sp)) for sp in all_sps}
print("scoringPeriod 換算日期：sp1 =", sp_date[min(all_sps)], "｜不符合『一天一期』的：", odd or "無")

league = {"season": SEASON, "name": s["name"], "size": s["size"], "scoring": scoring,
          "lineup_slot_counts": s["rosterSettings"]["lineupSlotCounts"],
          "playoff_team_count": s["scheduleSettings"]["playoffTeamCount"],
          "regular_season_weeks": s["scheduleSettings"]["matchupPeriodCount"],
          "teams": teams, "schedule": schedule,
          "weeks": {w: {"scoring_periods": sorted(v), "start": sp_date[min(v)], "end": sp_date[max(v)]}
                    for w, v in sorted(week_sps.items())},
          "sp_date": sp_date}
(OUT / "league.json").write_text(json.dumps(league, ensure_ascii=False, indent=1), encoding="utf-8")

# ---------- 每一天、每一隊、每位球員的成績與得分 ----------
w0, w1 = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (1, max(week_sps))
days_path = OUT / "days.json.gz"
store = json.loads(gzip.decompress(days_path.read_bytes())) if days_path.exists() and (w0, w1) != (1, max(week_sps)) \
    else {"players": {}, "days": {}}
players, days = store["players"], store["days"]
mismatch, n_entries = 0, 0
for week in range(w0, w1 + 1):
    for sp in sorted(week_sps[week]):
        d = espn.get(["mBoxscore", "mMatchupScore"], params={"scoringPeriodId": sp},
                     filt={"schedule": {"filterMatchupPeriodIds": {"value": [week]}}}, cache_name=f"box_w{week}_sp{sp}")
        day = {"week": week, "date": sp_date[sp], "teams": {}}
        for m in d["schedule"]:
            for side in ("home", "away"):
                t = m.get(side)
                if not t or "rosterForCurrentScoringPeriod" not in t:
                    continue
                rows = []
                for e in t["rosterForCurrentScoringPeriod"]["entries"]:
                    pe, pl = e["playerPoolEntry"], e["playerPoolEntry"]["player"]
                    players[str(pl["id"])] = {"name": pl["fullName"], "pos": pl.get("defaultPositionId"),
                                              "pro_team": pl.get("proTeamId"), "eligible": pl.get("eligibleSlots")}
                    # 雙重賽：同一天會有兩筆（每場一筆），要加起來。只留計數型數據（打數、安打…），比率型（打擊率）加總沒有意義
                    games = [x for x in pl.get("stats", []) if x.get("scoringPeriodId") == sp
                             and x.get("statSourceId") == 0 and x.get("statSplitTypeId") == 5 and x.get("stats")]
                    stats = {}
                    for x in games:
                        for k, v in x["stats"].items():
                            if int(k) in KEEP and v:
                                stats[int(k)] = round(stats.get(int(k), 0) + v, 4)
                    if len(games) > 1:
                        stats[GAMES] = len(games)
                    calc = sum(scoring.get(k, 0) * v for k, v in stats.items())
                    applied = round(pe.get("appliedStatTotal", 0), 2)
                    mismatch += abs(calc - applied) > 0.01
                    n_entries += 1
                    rows.append([pl["id"], e["lineupSlotId"], applied, stats])
                day["teams"][str(t["teamId"])] = rows
        days[str(sp)] = day
    print(f"第 {week} 週完成（{league['weeks'][week]['start']} ~ {league['weeks'][week]['end']}）", flush=True)

days_path.write_bytes(gzip.compress(json.dumps(store, ensure_ascii=False, separators=(",", ":")).encode()))
print(f"共 {len(days)} 天、{len(players)} 位球員、本次 {n_entries} 筆球員日；"
      f"依聯盟規則重算與 ESPN 不一致：{mismatch} 筆；檔案 {days_path.stat().st_size / 1e6:.1f} MB")
