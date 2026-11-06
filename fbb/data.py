"""讀取資料快照（data/season2026/）。這裡完全不連網路，Colab 上可以直接「全部執行」。"""
import gzip
import json
from functools import lru_cache
from pathlib import Path

from .constants import BENCH_SLOTS, POSITIONS, SEASON, SLOTS

DATA = Path(__file__).resolve().parent.parent / "data" / f"season{SEASON}"


class Season:
    def __init__(self, folder=DATA):
        folder = Path(folder)
        self.league = json.loads((folder / "league.json").read_text(encoding="utf-8"))
        store = json.loads(gzip.decompress((folder / "days.json.gz").read_bytes()))
        self.players = {int(k): v for k, v in store["players"].items()}
        self.days = {int(sp): d for sp, d in store["days"].items()}
        for d in self.days.values():                      # JSON 存檔後 key 變字串，這裡轉回整數
            d["teams"] = {int(t): [[pid, slot, pts, {int(k): v for k, v in st.items()}]
                                   for pid, slot, pts, st in rows] for t, rows in d["teams"].items()}
        self.scoring = {int(k): v for k, v in self.league["scoring"].items()}
        self.teams = {t["id"]: t for t in self.league["teams"]}
        self.weeks = {int(w): v for w, v in self.league["weeks"].items()}

    # ---------- 基本查詢 ----------
    def team_name(self, tid):
        return self.teams[tid]["name"]

    def player_name(self, pid):
        return self.players[pid]["name"]

    def position(self, pid):
        return POSITIONS.get(self.players[pid]["pos"], "?")

    def matchup(self, week, tid):
        """回傳 (對手 id 或 None, 這場的賽程資料)。"""
        for m in self.league["schedule"]:
            if m["week"] == week and tid in (m["home"], m["away"]):
                return (m["away"] if m["home"] == tid else m["home"]), m
        raise KeyError(f"第 {week} 週找不到隊伍 {tid} 的對戰")

    def roster(self, sp, tid):
        """某一天某隊的名單：[{pid, name, slot, slot_name, starter, points, stats}]。"""
        return [{"pid": pid, "name": self.player_name(pid), "slot": slot, "slot_name": SLOTS.get(slot, str(slot)),
                 "starter": slot not in BENCH_SLOTS, "points": pts, "stats": st}
                for pid, slot, pts, st in self.days[sp]["teams"].get(tid, [])]


@lru_cache(maxsize=1)
def load_season():
    return Season()
