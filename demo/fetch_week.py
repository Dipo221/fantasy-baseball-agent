"""抓某一個對戰週每天的 box score（每位球員每天的得分、是否上場），存成精簡 JSON。
用法：python fetch_week.py <matchupPeriodId> [teamId=2]"""
import json
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from espn_probe_lib import BASE, PROJ, SEASON, load_cookies  # noqa: E402

week = int(sys.argv[1])
my_id = int(sys.argv[2]) if len(sys.argv) > 2 else 2
cookies = load_cookies()
raw_dir = PROJ / "cache_raw"
overview = json.loads((raw_dir / "league_2026_overview.json").read_text(encoding="utf-8"))
periods = overview["settings"]["scheduleSettings"]["matchupPeriods"][str(week)]
teams = {t["id"]: (t.get("name") or "").strip() for t in overview["teams"]}

# 計分項目：statId → 每單位幾分（用來驗證 ESPN 給的 appliedTotal）
scoring = {it["statId"]: it["points"] for it in overview["settings"]["scoringSettings"]["scoringItems"]}

# scoringPeriodId → 日期（用 MLB 各隊賽程對照）
g = httpx.get(f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/flb/seasons/{SEASON}",
              params={"view": "proTeamSchedules_wl"}, timeout=60).json()
sp_date = {}
for pt in g["settings"]["proTeams"]:
    for sp, games in (pt.get("proGamesByScoringPeriod") or {}).items():
        for game in games:
            day = datetime.fromtimestamp(game["date"] / 1000, tz=timezone(timedelta(hours=-5))).date()
            sp_date.setdefault(int(sp), set()).add(str(day))

match_sps = []
for m in overview["schedule"]:
    if m["matchupPeriodId"] == week and my_id in (m["home"].get("teamId"), m.get("away", {}).get("teamId")):
        match_sps = sorted(int(k) for k in m["home"]["pointsByScoringPeriod"])
        opp_id = m["away"]["teamId"] if m["home"]["teamId"] == my_id else m["home"]["teamId"]
print("對戰週", week, "scoringPeriods", match_sps, "對手", opp_id)

out = {"week": week, "teams": {str(my_id): teams[my_id], str(opp_id): teams[opp_id]}, "days": []}
mismatch = 0
for sp in match_sps:
    r = httpx.get(BASE, params=[("view", "mBoxscore"), ("view", "mMatchupScore"), ("scoringPeriodId", sp)],
                  headers={"x-fantasy-filter": json.dumps({"schedule": {"filterMatchupPeriodIds": {"value": [week]}}})},
                  cookies=cookies, timeout=60)
    r.raise_for_status()
    d = r.json()
    (raw_dir / f"box_w{week}_sp{sp}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    day = {"scoringPeriodId": sp, "dates": sorted(sp_date.get(sp, [])), "teams": {}}
    for m in d["schedule"]:
        for side in ("home", "away"):
            t = m.get(side) or {}
            if t.get("teamId") not in (my_id, opp_id):
                continue
            players = []
            for e in t.get("rosterForCurrentScoringPeriod", {}).get("entries", []):
                pe = e["playerPoolEntry"]
                pl = pe["player"]
                stat = next((s for s in pl.get("stats", []) if s.get("scoringPeriodId") == sp
                             and s.get("statSourceId") == 0 and s.get("statSplitTypeId") == 5), None)
                raw_stats = {int(k): v for k, v in (stat or {}).get("stats", {}).items()}
                calc = sum(scoring.get(k, 0) * v for k, v in raw_stats.items())
                applied = pe.get("appliedStatTotal", 0)
                if stat and abs(calc - applied) > 0.01:
                    mismatch += 1
                players.append({"name": pl["fullName"], "slot": e["lineupSlotId"],
                                "points": applied, "stats": raw_stats})
            day["teams"][str(t["teamId"])] = players
    out["days"].append(day)
    time.sleep(0.5)

(raw_dir / f"week{week}_compact.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("計分規則重算與 ESPN appliedTotal 不一致的球員日：", mismatch)
for day in out["days"]:
    line = [f"sp{day['scoringPeriodId']} {','.join(day['dates'][:1])}"]
    for tid, ps in day["teams"].items():
        active = [p for p in ps if p["slot"] not in (16, 17)]
        bench = [p for p in ps if p["slot"] in (16, 17)]
        top = max(active, key=lambda p: p["points"], default=None)
        line.append(f"{'我' if int(tid) == my_id else '對手'} 先發{sum(p['points'] for p in active):.1f} 板凳{sum(p['points'] for p in bench):.1f}"
                    f" 最高 {top['name']} {top['points']}" if top else "")
    print(" | ".join(line))
