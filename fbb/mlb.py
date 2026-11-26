"""MLB Stats API（官方、免費、不用登入）：球員搜尋與逐場紀錄，轉成 ESPN 的 statId 後就能用聯盟規則算分。

為什麼需要：ESPN 快照只有「被聯盟 12 隊放在名單上」的球員；自由球員（撿人評估要用）只能從這裡算。
對照（2026-11-09 用快照裡 ESPN 的分數逐筆驗證，見 tests/test_mlb.py）：
  打擊 0 AB、1 H、3 2B、4 3B、5 HR、6 長打數、10 BB、16 PA、20 R、21 RBI、23 SB、24 CS、27 K、30 完全打擊
  守備 72 失誤（只算打者；投手的失誤 ESPN 不扣分）
  投球 34 出局數、35 面對打者、37 被安打、39 保送、45 自責分、46 被全壘打、48 K、53 W、54 L、57 SV、58 BS、60 HLD、
       62 完投、63 優質先發（先發、至少 6 局、自責分 ≤ 3）
"""
import json
import time
from pathlib import Path

import httpx

from .names import norm

API = "https://statsapi.mlb.com/api/v1"
CACHE = Path(__file__).resolve().parent.parent / "cache_raw" / "mlb"


def _get(path, params, cache_name=None, max_age_hours=None):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{cache_name}.json" if cache_name else None
    if f and f.exists() and (max_age_hours is None or time.time() - f.stat().st_mtime < max_age_hours * 3600):
        return json.loads(f.read_text(encoding="utf-8"))
    for attempt in range(3):
        try:
            r = httpx.get(f"{API}/{path}", params=params, timeout=30)
            r.raise_for_status()
            break
        except httpx.HTTPError:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    data = r.json()
    if f:
        f.write_text(json.dumps(data), encoding="utf-8")
    return data


def find_player(name):
    """用名字找 MLB 球員 id；名字寫法不同（重音、Jr.）也找得到。找不到回傳 None。"""
    res = _get("people/search", {"names": name, "sportIds": 1}, cache_name=f"search_{norm(name)}")
    people = res.get("people", [])
    exact = [p for p in people if norm(p["fullName"]) == norm(name)]
    p = (exact or people or [None])[0]
    return p and {"id": p["id"], "name": p["fullName"], "position": p.get("primaryPosition", {}).get("abbreviation")}


def game_logs(mlb_id, season, max_age_hours=None):
    """回傳 {日期: {statId: 數量}}，同一天打兩場（雙重賽）會加總，另記 999 = 場數。"""
    days = {}
    for group in ("hitting", "pitching", "fielding"):
        data = _get(f"people/{mlb_id}/stats", {"stats": "gameLog", "season": season, "group": group},
                    cache_name=f"log_{mlb_id}_{season}_{group}", max_age_hours=max_age_hours)
        for split in (data.get("stats") or [{}])[0].get("splits", []):
            st, day = split["stat"], days.setdefault(split["date"], {"_games": set()})
            day["_games"].add(split["game"]["gamePk"])
            for k, v in _convert(group, st).items():
                day[k] = day.get(k, 0) + v
    out = {}
    for date, day in sorted(days.items()):
        games = day.pop("_games")
        if not day.get(16):                       # ESPN 只扣打者的守備失誤；當天沒有打擊（投手）就不算
            day.pop(72, None)
        out[date] = {k: v for k, v in day.items() if v}
        if len(games) > 1:
            out[date][999] = len(games)
    return out


def _convert(group, s):
    g = lambda k: int(s.get(k) or 0)
    if group == "hitting":
        singles = g("hits") - g("doubles") - g("triples") - g("homeRuns")
        cycle = int(singles > 0 and g("doubles") > 0 and g("triples") > 0 and g("homeRuns") > 0)
        return {0: g("atBats"), 1: g("hits"), 3: g("doubles"), 4: g("triples"), 5: g("homeRuns"),
                6: g("doubles") + g("triples") + g("homeRuns"), 10: g("baseOnBalls"), 16: g("plateAppearances"),
                20: g("runs"), 21: g("rbi"), 23: g("stolenBases"), 24: g("caughtStealing"), 27: g("strikeOuts"),
                30: cycle, 1001: g("hitByPitch"), 1002: g("sacFlies")}      # 1001、1002 是自訂代碼（算 OBP 用，不計分）
    if group == "pitching":
        qs = int(g("gamesStarted") > 0 and g("outs") >= 18 and g("earnedRuns") <= 3)
        return {33: g("gamesStarted"), 34: g("outs"), 35: g("battersFaced"), 37: g("hits"), 39: g("baseOnBalls"), 45: g("earnedRuns"),
                46: g("homeRuns"), 48: g("strikeOuts"), 53: g("wins"), 54: g("losses"), 57: g("saves"),
                58: g("blownSaves"), 60: g("holds"), 62: g("completeGames"), 63: qs}
    if group == "fielding":
        return {72: g("errors")}
    return {}
