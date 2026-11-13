"""抓整季 ESPN 正式異動紀錄（交易、撿人、釋出）存成快照 data/season2026/transactions.json。需要 .espn_cookies。

為什麼不用「名單變化」推交易：6/22 Robert Gasser 被釋出、同一天被別隊撿走，名單上看起來像交易，其實不是；
而且正式紀錄才看得到交易時順便釋出了誰（例如 4/21 換來 2 人，同時釋出 Colt Keith、Javier Assad）。
注意：這個接口只看得到「自己參與」的交易細節；全聯盟的交易由 fbb/moves.py 的 league_trades 用名單快照偵測。
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fbb.data import DATA, load_season  # noqa: E402
from fbb.espn import Espn  # noqa: E402

season = load_season()
TAIPEI = timezone(timedelta(hours=8))
espn = Espn()
out, seen = [], set()
for sp in range(1, max(season.days) + 2):
    d = espn.get(["mTransactions2"], params={"scoringPeriodId": sp}, cache_name=f"tx_sp{sp}")
    for t in d.get("transactions", []):
        if t.get("status") != "EXECUTED" or t["type"] not in ("TRADE_ACCEPT", "FREEAGENT", "WAIVER") or t["id"] in seen:
            continue
        seen.add(t["id"])
        eff = t.get("scoringPeriodId", sp)
        processed = datetime.fromtimestamp(t["processDate"] / 1000, TAIPEI).strftime("%Y-%m-%d %H:%M") if t.get("processDate") else None
        out.append({"id": t["id"], "type": {"TRADE_ACCEPT": "trade", "FREEAGENT": "free_agent", "WAIVER": "waiver"}[t["type"]],
                    "effective_date": season.days[eff]["date"] if eff in season.days else None,   # 從哪一天開始計分（ESPN 美國日期）
                    "processed_taipei": processed, "after_season": eff not in season.days, "scoring_period": eff,
                    "items": [{"player": season.players.get(it["playerId"], {}).get("name", str(it["playerId"])),
                               "espn_id": it["playerId"], "move": it["type"], "from": it.get("fromTeamId"), "to": it.get("toTeamId")}
                              for it in t.get("items", [])]})
    if sp % 30 == 0:
        print("scoringPeriod", sp, "累計", len(out), flush=True)
out.sort(key=lambda t: (t["scoring_period"], t["id"]))

# 競標選秀（這個聯盟是 AUCTION，每隊 $280）：bidAmount 是成交價、overallPickNumber 是第幾個被提名
draft = {}
for sp in range(1, max(season.days) + 2):
    for t in espn.get(["mTransactions2"], params={"scoringPeriodId": sp}, cache_name=f"tx_sp{sp}").get("transactions", []):
        if t["type"] == "DRAFT" and t.get("status") == "EXECUTED":
            for i in t["items"]:
                draft[i["playerId"]] = {"espn_id": i["playerId"], "player": season.players.get(i["playerId"], {}).get("name", str(i["playerId"])),
                                        "team": i["toTeamId"], "price": t["bidAmount"], "nomination": i["overallPickNumber"],
                                        "keeper": i["isKeeper"]}
draft = sorted(draft.values(), key=lambda d: d["nomination"])
(DATA / "draft.json").write_text(json.dumps(draft, ensure_ascii=False, indent=0), encoding="utf-8")
print(f"競標選秀 {len(draft)} 位，總成交 ${sum(d['price'] for d in draft)}")
(DATA / "transactions.json").write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
trades = [t for t in out if t["type"] == "trade"]
print(f"共 {len(out)} 筆異動，其中交易 {len(trades)} 筆")
for t in trades:
    if any(2 in (i["from"], i["to"]) for i in t["items"]):
        print(t["effective_date"], t["processed_taipei"], "季後" if t["after_season"] else "", [(i["player"], i["move"], i["from"], i["to"]) for i in t["items"]])
