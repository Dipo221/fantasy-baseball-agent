"""把主要球員的 MLB 逐場紀錄存成快照 data/season2026/mlb_logs.json.gz（期末 Colab 不用連網路也能做球員分析）。

球員來源：
1. ESPN 快照裡出現過的球員（聯盟 12 隊名單）：用名字搜尋 MLB，同名的候選人逐一算分，和 ESPN 每日分數比對，選一致率最高的。
2. Statcast 排行榜的規定打席打者、規定局數投手：CSV 本身就有 MLB 球員編號，直接用。

用法：python scripts/build_mlb_snapshot.py
"""
import gzip
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fbb.constants import SEASON  # noqa: E402
from fbb.data import DATA, load_season  # noqa: E402
from fbb.mlb import _get, game_logs  # noqa: E402
from fbb.names import norm  # noqa: E402
from fbb.scoring import player_points  # noqa: E402
from fbb.statcast import expected_stats  # noqa: E402

season = load_season()
PITCHER_POS = {1, 11}                                    # ESPN 守位：1 = SP、11 = RP

# ESPN 每位球員每天的分數（只取有出賽的日子）
espn_days = {}
for d in season.days.values():
    for rows in d["teams"].values():
        for pid, slot, pts, st in rows:
            if st:
                espn_days.setdefault(pid, {})[d["date"]] = pts


def candidates(name):
    res = _get("people/search", {"names": name, "sportIds": 1}, cache_name=f"search_{norm(name)}")
    people = res.get("people", [])
    if not people:                                       # 搜不到就用正規化後的姓名再試一次（例如去掉 Jr.）
        short = " ".join(w for w in name.split() if w.rstrip(".").lower() not in ("jr", "sr", "ii", "iii"))
        if short != name:
            people = _get("people/search", {"names": short, "sportIds": 1}, cache_name=f"search_{norm(short)}").get("people", [])
    return people


def match_rate(mlb_id, days):
    logs = game_logs(mlb_id, SEASON)
    ok = sum(abs(player_points(logs.get(date, {}), season.scoring) - pts) < 0.01 for date, pts in days.items())
    return ok / len(days), logs


mapping, logs_by_id, report = {}, {}, {"ok": 0, "low": [], "missing": [], "no_games": []}
# 所有在聯盟名單上出現過的球員（包括一整季都在傷兵名單、沒有出賽的人，例如 Quinn Priester——他們一樣會被交易）
on_rosters = {pid for d in season.days.values() for rows in d["teams"].values() for pid, *_ in rows}
espn_ids = sorted(on_rosters)
for i, pid in enumerate(espn_ids, 1):
    name, days = season.player_name(pid), espn_days.get(pid, {})
    is_pitcher = season.players[pid]["pos"] in PITCHER_POS
    best = (-1, None, None)
    for c in candidates(name)[:6]:
        pos = c.get("primaryPosition", {}).get("abbreviation")
        if is_pitcher != (pos == "P") and pos != "TWP":    # 投手只比投手、打者只比打者（大谷是 TWP）
            continue
        if not days:                                        # 沒有出賽紀錄可比對：取第一位同類型、現役的候選人
            best = (None, c, game_logs(c["id"], SEASON))
            report["no_games"].append(name)
            break
        rate, logs = match_rate(c["id"], days)
        if rate > best[0]:
            best = (rate, c, logs)
        if rate >= 0.99:
            break
    rate, c, logs = best
    if c is None:
        report["missing"].append(name)
    else:
        mapping[str(pid)] = {"mlb_id": c["id"], "match_rate": round(rate, 3) if rate is not None else None}
        logs_by_id[c["id"]] = {"name": c["fullName"], "espn_name": name, "pitcher": is_pitcher, "logs": logs}
        if rate is None or rate >= 0.95:
            report["ok"] += 1
        else:
            report["low"].append((name, c["fullName"], round(rate, 3), len(days)))
    if i % 50 == 0:
        print(f"ESPN 球員 {i}/{len(espn_ids)}", flush=True)
    time.sleep(0.05)

# Statcast 規定打席／局數的球員：直接用 MLB 編號
added = 0
for kind in ("batter", "pitcher"):
    df = expected_stats(SEASON, kind)
    for _, row in df.iterrows():
        mid = int(row["player_id"])
        if mid in logs_by_id:
            continue
        logs_by_id[mid] = {"name": row["name"], "espn_name": None, "pitcher": kind == "pitcher",
                           "logs": game_logs(mid, SEASON)}
        added += 1
        time.sleep(0.05)

out = {"season": SEASON, "espn_to_mlb": mapping,
       "players": {str(k): {**v, "logs": {d: {str(s): x for s, x in st.items()} for d, st in v["logs"].items()}}
                   for k, v in logs_by_id.items()}}
path = DATA / "mlb_logs.json.gz"
path.write_bytes(gzip.compress(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode()))
print(f"ESPN 球員 {len(espn_ids)} 位：一致率 ≥ 95% 的 {report['ok']} 位、偏低 {len(report['low'])} 位、找不到 {len(report['missing'])} 位")
print("偏低：", report["low"][:20])
print("找不到：", report["missing"][:20])
print("沒有出賽紀錄、直接取同名同類型的：", report["no_games"])
print(f"另外加入 Statcast 球員 {added} 位；共 {len(logs_by_id)} 位，檔案 {path.stat().st_size / 1e6:.1f} MB")
