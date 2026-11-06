"""可行性 demo：Fantasy H2H 積分對戰戰報。Python 算事實 → LLM 寫戰報 → Reflection（程式核對數字＋LLM 查核）→ 修改。"""
import json
import os
import re
import sys
from pathlib import Path

from groq import Groq

P = Path("/home/iclab/AI_class/期末專案_FantasyBaseball/cache_raw")
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("recap_out.json")
week = int(sys.argv[1]) if len(sys.argv) > 1 else 23
MY = "2"
wk = json.loads((P / f"week{week}_compact.json").read_text(encoding="utf-8"))
ov = json.loads((P / "league_2026_overview.json").read_text(encoding="utf-8"))
OPP = next(t for t in wk["teams"] if t != MY)
BENCH = {16, 17}


# ---------- 1. Python：把原始數據整理成事實 ----------
def stat_line(s):
    """ESPN statId → 中文成績（對照 MLB 官方 box score 驗證過）。"""
    s = {int(k): v for k, v in s.items()}                 # JSON 存檔後 key 會變字串
    g = lambda k: int(s.get(k, 0))
    if g(34) or g(35):                                   # 投手：出局數或面對打者
        outs = g(34)
        parts = [f"{outs // 3}.{outs % 3} 局" if outs % 3 else f"{outs // 3} 局", f"{g(37)} 安", f"{g(45)} 責失",
                 f"{g(39)} 保送", f"{g(48)} K"]
        for k, label in ((53, "勝投"), (54, "敗投"), (57, "救援成功"), (60, "中繼成功"), (63, "優質先發")):
            if g(k):
                parts.append(label)
        return "、".join(parts)
    if g(16):                                            # 打者：有打席
        parts = [f"{g(0)} 打數 {g(1)} 安"]
        for k, label in ((5, "全壘打"), (4, "三壘安打"), (3, "二壘安打"), (20, "得分"), (21, "打點"),
                         (10, "保送"), (23, "盜壘"), (27, "三振")):
            if g(k):
                parts.append(f"{g(k)} {label}")
        return "、".join(parts)
    return "沒有出賽"


days, cum, rows = wk["days"], 0.0, []
for i, d in enumerate(days, 1):
    pts = {t: sum(p["points"] for p in d["teams"][t] if p["slot"] not in BENCH) for t in (MY, OPP)}
    cum += pts[MY] - pts[OPP]
    date = d["dates"][0] if d["dates"] else ""
    label = f"第 {i} 天（{int(date[5:7])}/{int(date[8:])} 週{'一二三四五六日'[__import__('datetime').date.fromisoformat(date).weekday()]}）"
    rows.append({"day": i, "label": label, "date": date, "my_points": pts[MY],
                 "opp_points": pts[OPP], "cumulative_diff": round(cum, 1)})
leader = [1 if r["cumulative_diff"] > 0 else -1 if r["cumulative_diff"] < 0 else 0 for r in rows]
lead_changes = sum(1 for a, b in zip(leader, leader[1:]) if a and b and a != b)
worst = min(rows, key=lambda r: r["cumulative_diff"])
best_day = max(rows, key=lambda r: r["my_points"] - r["opp_points"])


def weekly(team):
    tot = {}
    for d in days:
        for p in d["teams"][team]:
            if p["slot"] not in BENCH:
                tot[p["name"]] = tot.get(p["name"], 0) + p["points"]
    return sorted(({"name": k, "points": v} for k, v in tot.items()), key=lambda x: -x["points"])


def day_top(day, team, n):
    ps = [p for p in day["teams"][team] if p["slot"] not in BENCH and p["points"]]
    return [{"name": p["name"], "points": p["points"], "line": stat_line(p["stats"])}
            for p in sorted(ps, key=lambda p: -p["points"])[:n]]


big = [{"team": "我方" if t == MY else "對手", "day": rows[i]["label"], "name": p["name"], "points": p["points"],
        "line": stat_line(p["stats"])}
       for i, d in enumerate(days) for t in (MY, OPP) for p in d["teams"][t]
       if p["slot"] not in BENCH and p["points"] >= 20]
bench = [{"day": rows[i]["label"], "name": p["name"], "points": p["points"]}
         for i, d in enumerate(days) for p in d["teams"][MY] if p["slot"] in BENCH and p["points"] > 0]
tier = next((m.get("playoffTierType") for m in ov["schedule"] if m["matchupPeriodId"] == week
             and int(MY) in (m["home"].get("teamId"), m.get("away", {}).get("teamId"))), "NONE")
my_w, opp_w = weekly(MY), weekly(OPP)
facts = {
    "week": week,
    "stage": "季後賽首輪" if tier == "WINNERS_BRACKET" and week == 23 else ("季後賽" if tier != "NONE" else "例行賽"),
    "dates": f"{rows[0]['date']} ~ {rows[-1]['date']}",
    "my_team": wk["teams"][MY], "opponent": wk["teams"][OPP],
    "final_score": {"my": sum(r["my_points"] for r in rows), "opp": sum(r["opp_points"] for r in rows)},
    "daily": rows,
    "lead_changes": lead_changes,
    "largest_deficit": {"points": -worst["cumulative_diff"], "after": worst["label"]}
    if worst["cumulative_diff"] < 0 else None,
    "best_day": {"day": best_day["label"],
                 "margin": best_day["my_points"] - best_day["opp_points"]},
    "my_top3_week": my_w[:3], "opp_top3_week": opp_w[:3],
    "my_lowest_week": my_w[-1], "opp_lowest_week": opp_w[-1],
    "final_day": {"day": rows[-1]["label"], "my_points": rows[-1]["my_points"], "opp_points": rows[-1]["opp_points"],
                  "my_top": day_top(days[-1], MY, 4), "opp_top": day_top(days[-1], OPP, 2)},
    "single_day_at_least_20_points": big,
    "my_bench_points": bench,
}

# ---------- 2. LLM：寫戰報 ----------
client = Groq(api_key=os.environ["GROQ_API_KEY"])
usage = {"calls": 0, "tokens": 0}


def llm(system, user, temperature=0.7):
    r = client.chat.completions.create(model="openai/gpt-oss-120b", reasoning_effort="low",
                                       max_completion_tokens=4000, temperature=temperature,
                                       messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    usage["calls"] += 1
    usage["tokens"] += r.usage.total_tokens
    return r.choices[0].message.content.strip()


WRITER = """你是台灣的運動記者，替一個 Fantasy Baseball（H2H 積分制）聯盟寫每週對戰戰報，讀者是聯盟裡的玩家。
下一則訊息是 Python 整理好的事實（JSON）。規則：
1. 比分、日期、球員、成績只能用事實裡有的，不能自己編，也不要自己加總或換算新的數字。
2. 球員名字保留英文原名，不要翻譯。
3. 用「我方」稱呼 my_team，用隊名稱呼對手。提到某一天時照 label 寫（例如「第 3 天（9/9 週三）」），不要自己換算日期。
4. 要有標題，篇幅約 400～500 字，像新聞稿一樣有起伏：開局、中段的落後與拉鋸、轉捩點、結局。
5. 不用表格、不用 LaTeX。"""

CHECKER = """你是戰報的查核編輯。對照事實 JSON，逐句檢查戰報：
- 比分、分差、日期、球員名字、成績、誰贏誰輸，有沒有和事實不符？
- 有沒有事實裡沒有的數字或說法（自己編的）？
只根據事實判斷；事實裡的欄位定義照字面（例如 at_least_20 包含剛好 20 分）。沒有把握是錯的就不要列。
只輸出 JSON：{"ok": true/false, "problems": [{"quote": "戰報原句", "issue": "哪裡不對", "fix": "應該怎麼改"}]}"""

NUMBER_RE = re.compile(r"(?<![A-Za-z\d.])\d+(?:\.\d+)?")


def numbers_not_in_facts(text):
    known = {float(x) for x in NUMBER_RE.findall(json.dumps(facts, ensure_ascii=False))}
    flagged = []
    for x in map(float, NUMBER_RE.findall(text)):
        if x.is_integer() and x <= 10:
            continue
        if not any(abs(x - k) <= 0.051 for k in known):
            flagged.append(x)
    return sorted(set(flagged))


facts_json = json.dumps(facts, ensure_ascii=False, indent=1)
draft = llm(WRITER, facts_json)
py_flags = numbers_not_in_facts(draft)
check_raw = llm(CHECKER, f"事實：\n{facts_json}\n\n戰報：\n{draft}\n\n程式核對發現事實裡沒有的數字：{py_flags or '無'}", 0.0)
m = re.search(r"\{.*\}", check_raw, re.S)
check = json.loads(m.group()) if m else {"ok": False, "problems": [{"issue": "查核輸出不是 JSON", "quote": check_raw[:200]}]}
final = draft
if not check.get("ok", False) or py_flags:
    final = llm(WRITER + "\n6. 這是修改稿：照查核意見改正，其餘保持原樣。",
                f"事實：\n{facts_json}\n\n原稿：\n{draft}\n\n查核意見：\n{json.dumps(check, ensure_ascii=False)}\n"
                f"程式核對發現事實裡沒有的數字：{py_flags or '無'}")
final_flags = numbers_not_in_facts(final)

OUT.write_text(json.dumps({"facts": facts, "draft": draft, "draft_number_flags": py_flags, "check": check,
                           "final": final, "final_number_flags": final_flags, "usage": usage},
                          ensure_ascii=False, indent=1), encoding="utf-8")
print("=== Python 整理的事實（節錄）")
print(json.dumps({k: facts[k] for k in ("stage", "dates", "final_score", "lead_changes", "largest_deficit", "best_day")},
                 ensure_ascii=False))
print("每日：", [(r["day"], r["my_points"], r["opp_points"], r["cumulative_diff"]) for r in rows])
print("最後一天我方前四：", facts["final_day"]["my_top"])
print("\n=== 初稿\n" + draft)
print("\n=== Reflection：程式核對可疑數字", py_flags, "｜LLM 查核", json.dumps(check, ensure_ascii=False)[:1500])
print("\n=== 定稿\n" + final)
print("\n定稿可疑數字：", final_flags, "｜用量", usage)
