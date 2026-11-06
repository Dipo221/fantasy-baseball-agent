"""③ 對戰戰報：Python 整理事實 → LLM 寫手 → Reflection（程式核對＋LLM 查核＋查核意見再驗證）→ 修改 → 簡轉繁。

跟可行性 demo 相比，修正了試跑時發現的問題：
1. 寫手自己加總算錯 → 戰報會提到的合計（例如最後一天前幾名合計）都由 Python 先算好放進事實。
2. 查核 LLM 的修改意見也是自己算的 → 意見裡的數字必須出現在事實裡，否則程式把那條意見丟掉。
3. 板凳分數被誤寫成「提供補足」→ 聯盟規則直接寫進事實。
4. 偶爾冒出簡體字 → 定稿一律用 OpenCC 轉成台灣繁體（程式保證，不靠 prompt）。
"""
import datetime as dt
import json
import re

from opencc import OpenCC

from . import llm
from .constants import GAMES

WEEKDAY = "一二三四五六日"
_s2tw = OpenCC("s2tw")


# ---------- 1. Python：事實 ----------
def stat_line(s):
    prefix = "雙重賽合計：" if s.get(GAMES, 1) > 1 else ""
    return prefix + _stat_line(s)


def _stat_line(s):
    g = lambda k: int(s.get(k, 0))
    if g(34) or g(35):                                   # 投手：有出局數或面對打者
        outs = g(34)
        ip = f"{outs // 3}.{outs % 3} 局" if outs % 3 else f"{outs // 3} 局"
        parts = [ip, f"{g(37)} 安", f"{g(45)} 責失", f"{g(39)} 保送", f"{g(48)} K"]
        parts += [label for k, label in ((53, "勝投"), (54, "敗投"), (57, "救援成功"), (58, "救援失敗"),
                                         (60, "中繼成功"), (63, "優質先發"), (62, "完投")) if g(k)]
        return "、".join(parts)
    if g(16):                                            # 打者：有打席
        parts = [f"{g(0)} 打數 {g(1)} 安"]
        parts += [f"{g(k)} {label}" for k, label in ((5, "全壘打"), (4, "三壘安打"), (3, "二壘安打"), (20, "得分"),
                                                     (21, "打點"), (10, "保送"), (23, "盜壘"), (27, "三振")) if g(k)]
        return "、".join(parts)
    return "沒有出賽"


def day_label(i, date):
    d = dt.date.fromisoformat(date)
    return f"第 {i} 天（{d.month}/{d.day} 週{WEEKDAY[d.weekday()]}）"


def situation(prev, cum):
    """Python 先判斷當天局勢，寫手照著用詞，不用自己推論。prev、cum：前一天與當天結束後的累計分差（我方 − 對手）。"""
    f = lambda x: f"{abs(x):g}"
    if prev <= 0 < cum and prev < 0:
        return f"反超：從落後 {f(prev)} 分變成領先 {f(cum)} 分"
    if prev >= 0 > cum and prev > 0:
        return f"被反超：從領先 {f(prev)} 分變成落後 {f(cum)} 分"
    if cum == 0:
        return "追平" if prev else "平手"
    side = "領先" if cum > 0 else "落後"
    if prev == 0:
        return f"{'取得領先' if cum > 0 else '開始落後'} {f(cum)} 分"
    trend = "擴大" if abs(cum) > abs(prev) else "縮小" if abs(cum) < abs(prev) else "不變"
    return f"{side}{trend}：從{side} {f(prev)} 分變成{side} {f(cum)} 分"


def stage_of(season, week, match):
    if week <= season.league["regular_season_weeks"]:
        return "例行賽"
    tier = match.get("tier", "NONE")
    if tier != "WINNERS_BRACKET":
        return "排名賽（非冠軍路線）"
    rounds = [w for w in season.weeks if w > season.league["regular_season_weeks"]]
    names = {0: "季後賽首輪", len(rounds) - 1: "冠軍戰"}
    return names.get(rounds.index(week), "季後賽準決賽")


def build_facts(season, week, tid):
    opp, match = season.matchup(week, tid)
    if opp is None:
        raise ValueError(f"第 {week} 週 {season.team_name(tid)} 輪空，沒有對手，不寫戰報。")
    sps = [sp for sp in season.weeks[week]["scoring_periods"] if sp in season.days]
    rows, cum, per_player = [], 0.0, {tid: {}, opp: {}}
    big, bench, negative = [], [], []
    for i, sp in enumerate(sps, 1):
        label = day_label(i, season.days[sp]["date"])
        pts, tops = {}, {}
        for t in (tid, opp):
            ros = season.roster(sp, t)
            starters = [r for r in ros if r["starter"]]
            pts[t] = round(sum(r["points"] for r in starters), 1)
            tops[t] = max(starters, key=lambda r: r["points"], default=None)
            side = "我方" if t == tid else "對手"
            for r in starters:
                acc = per_player[t].setdefault(r["name"], {"name": r["name"], "points": 0.0, "days": 0})
                acc["points"] = round(acc["points"] + r["points"], 1)
                acc["days"] += bool(r["stats"])
                if r["points"] >= 20:
                    big.append({"team": side, "day": label, "name": r["name"], "points": r["points"],
                                "line": stat_line(r["stats"])})
                if r["points"] <= -5:
                    negative.append({"team": side, "day": label, "name": r["name"], "points": r["points"],
                                     "line": stat_line(r["stats"])})
            if t == tid:
                bench += [{"day": label, "name": r["name"], "points": r["points"], "line": stat_line(r["stats"])}
                          for r in ros if not r["starter"] and r["points"] > 0]
        prev, cum = cum, round(cum + pts[tid] - pts[opp], 1)
        best_both = max((tops[t] for t in (tid, opp) if tops[t]), key=lambda r: r["points"], default=None)
        rows.append({"day": label, "my_points": pts[tid], "opp_points": pts[opp],
                     "day_margin": round(pts[tid] - pts[opp], 1), "cumulative_margin": cum,
                     "leader_after_day": "我方" if cum > 0 else "對手" if cum < 0 else "平手",
                     "situation": situation(prev, cum),
                     "my_best_player": tops[tid] and {"name": tops[tid]["name"], "points": tops[tid]["points"]},
                     "opp_best_player": tops[opp] and {"name": tops[opp]["name"], "points": tops[opp]["points"]},
                     "best_player_both_teams": best_both and {"name": best_both["name"], "points": best_both["points"],
                                                              "team": "我方" if best_both in tops.values() and best_both is tops[tid] else "對手"}})

    leaders = [r["leader_after_day"] for r in rows]
    changes = [rows[i]["day"] for i in range(1, len(rows))
               if leaders[i] != "平手" and leaders[i - 1] != "平手" and leaders[i] != leaders[i - 1]]
    worst = min(rows, key=lambda r: r["cumulative_margin"])
    best = max(rows, key=lambda r: r["cumulative_margin"])
    weekly = {t: sorted(per_player[t].values(), key=lambda x: -x["points"]) for t in (tid, opp)}
    my_total, opp_total = round(sum(r["my_points"] for r in rows), 1), round(sum(r["opp_points"] for r in rows), 1)
    last = sps[-1]
    final_top = sorted((r for r in season.roster(last, tid) if r["starter"] and r["points"]), key=lambda r: -r["points"])[:4]
    rec = lambda t: f"{season.teams[t]['wins']}-{season.teams[t]['losses']}-{season.teams[t]['ties']}"
    return {
        "rules": ["H2H 積分制：一週內先發球員的得分加總，總分高的贏。",
                  "只有先發球員的得分計入比分；板凳（BE）和傷兵名單（IL）上的球員得分不算，所以 bench_points_not_counted 是『白白浪費的分數』。",
                  "cumulative_margin 是我方減對手的累計分差，正數代表我方領先。",
                  "situation 是 Python 判斷好的當天局勢（領先或落後、擴大或縮小、反超），描述局勢時照它寫。"],
        "week": week, "stage": stage_of(season, week, match),
        "dates": f"{season.weeks[week]['start']} ~ {season.weeks[week]['end']}",
        "my_team": season.team_name(tid), "opponent": season.team_name(opp),
        "season_records": {"my_team": rec(tid), "opponent": rec(opp), "note": "整季最終戰績，不是當週當下的戰績"},
        "final_score": {"my": my_total, "opp": opp_total, "margin": round(my_total - opp_total, 1),
                        "result": "我方勝" if my_total > opp_total else "我方敗" if my_total < opp_total else "平手"},
        "official_scoreboard": _official(match, tid, my_total, opp_total),
        "daily": rows,
        "lead_changes": {"count": len(changes), "days": changes},
        "largest_deficit": {"points": -worst["cumulative_margin"], "after": worst["day"]} if worst["cumulative_margin"] < 0 else None,
        "largest_lead": {"points": best["cumulative_margin"], "after": best["day"]} if best["cumulative_margin"] > 0 else None,
        "my_top3_week": weekly[tid][:3], "opp_top3_week": weekly[opp][:3],
        "my_lowest_week": weekly[tid][-1], "opp_lowest_week": weekly[opp][-1],
        "final_day": {"day": rows[-1]["day"], "my_points": rows[-1]["my_points"], "opp_points": rows[-1]["opp_points"],
                      "my_top": [{"name": r["name"], "points": r["points"], "line": stat_line(r["stats"])} for r in final_top],
                      "my_top_combined": {"players": [r["name"] for r in final_top],
                                          "points": round(sum(r["points"] for r in final_top), 1),
                                          "note": f"這是上面 {len(final_top)} 位球員的合計，提到合計時要把這幾位都列出來"}},
        "single_day_at_least_20_points": big,
        "single_day_minus_5_or_worse": negative,
        "bench_points_not_counted": {"total": round(sum(b["points"] for b in bench), 1), "items": bench},
    }


def _official(match, tid, my_total, opp_total):
    side, other = ("home", "away") if match["home"] == tid else ("away", "home")
    off = {"my": match[f"{side}_points"], "opp": match[f"{other}_points"]}
    if abs(off["my"] - my_total) < 0.01 and abs(off["opp"] - opp_total) < 0.01:
        return {"same_as_final_score": True}
    return {**off, "same_as_final_score": False,
            "note": "ESPN 記分板和球員成績加總有小差異（推測是 MLB 賽後更正成績），勝負相同；戰報以球員成績加總為準"}


# ---------- 2. LLM：寫手與查核 ----------
WRITER = """你是台灣的運動記者，替一個 Fantasy Baseball（H2H 積分制）聯盟寫每週對戰戰報，讀者是聯盟裡的玩家。
下一則訊息是 Python 整理好的事實（JSON），其中 rules 是聯盟規則，一定要遵守。寫作規則：
1. 比分、分差、日期、球員、成績只能用事實裡有的；不要自己加總、相減或換算出新的數字。需要合計時，只能用事實裡已經算好的欄位。
2. 球員名字保留英文原名，不要翻譯。
3. 用「我方」稱呼 my_team，用隊名稱呼對手。提到某一天時照 day 欄位寫（例如「第 3 天（9/9 週三）」），不要自己換算日期。
4. 要有標題，篇幅約 400～500 字，像新聞稿一樣有起伏：第一段就寫出最終比分與勝負；接著挑 2～3 個關鍵日（局勢轉變最大的日子）寫開局、落後與追趕、轉捩點、結局，不要逐日流水帳；
   寫出本週雙方表現最好的球員；最後一段寫「板凳上的遺憾」（若 bench_points_not_counted 有內容）。對手隊名照 opponent 完整寫出。
5. 描述每天局勢時照 daily 裡的 situation 寫（擴大／縮小／反超）；「翻盤、逆轉、反超」只能用在 situation 寫「反超」的那天。
   說「全場最高」只能用 best_player_both_teams。
6. 不要寫出 JSON 的英文欄位名稱；不要加入事實沒有的評論（例如「本週唯一」）。用第三人稱的記者口吻。
7. 使用台灣繁體中文。不用表格、不用 LaTeX。"""

CHECKER = """你是戰報的查核編輯。對照事實 JSON（含 rules 聯盟規則），逐句檢查戰報：
- 比分、分差、日期、球員名字、成績、誰贏誰輸、誰領先，有沒有和事實不符？
- 有沒有違反聯盟規則（例如把板凳分數當成有計入比分）？
- 有沒有事實裡沒有的數字或說法？
只根據事實判斷；欄位定義照字面（例如 at_least_20 包含剛好 20 分）。沒有把握是錯的就不要列。
用正數描述分差（例如「落後 62.5 分」）是正確寫法，不算錯；用詞風格不算錯。
fix 裡如果需要數字，只能用事實 JSON 裡已有的數字，不要自己計算。
只輸出 JSON：{"ok": true/false, "problems": [{"quote": "戰報原句（照抄）", "issue": "哪裡不對", "fix": "應該怎麼改"}]}"""

NUMBER_RE = re.compile(r"(?<![A-Za-z\d.])\d+(?:\.\d+)?")


def _known_numbers(facts):
    return {float(x) for x in NUMBER_RE.findall(json.dumps(facts, ensure_ascii=False))}


def numbers_not_in_facts(text, facts):
    """程式核對：戰報裡的數字一定要出現在事實裡（容許 0.05 的四捨五入）。
    10 以下的整數通常是「第 3 天」「兩人」這種，跳過；但後面接「分」的仍要檢查。"""
    known, flagged = _known_numbers(facts), set()
    for m in NUMBER_RE.finditer(text):
        x = float(m.group())
        followed_by_points = text[m.end():m.end() + 2].lstrip().startswith("分")
        if x.is_integer() and x <= 10 and not followed_by_points:
            continue
        if not any(abs(x - k) <= 0.051 for k in known):
            flagged.add(x)
    return sorted(flagged)


LEAD_WORDS = ("翻盤", "逆轉", "反超", "超前", "取得領先", "拿回領先", "重新領先")
DAY_RE = re.compile(r"第\s*(\d+)\s*天")


def sentences(text):
    return [x.strip() for x in re.split(r"(?<=[。！？；\n])", text) if x.strip()]


def lead_claim_errors(text, facts):
    """程式核對「誰領先」：句子裡同時有「翻盤／逆轉／反超…」和「第 N 天」時，那天結束後領先的一方必須真的換人。"""
    leaders = ["平手"] + [d["leader_after_day"] for d in facts["daily"]]
    errors = []
    for sent in sentences(text):
        words = [w for w in LEAD_WORDS if w in sent]
        days = [int(n) for n in DAY_RE.findall(sent) if 1 <= int(n) < len(leaders)]
        if not words or not days:
            continue
        n = days[-1]                              # 一句提到好幾天時，以最後提到的那天為準
        before, after = leaders[n - 1], leaders[n]
        if after == before or after == "平手":
            errors.append(f"「{sent}」用了「{words[0]}」，但第 {n} 天結束後領先的是{after}（前一天是{before}），沒有換人領先")
    return errors


def field_names_in(text):
    """程式核對：戰報裡不能出現程式的英文欄位名稱（例如 lead_changes）。"""
    return sorted(set(re.findall(r"\b[a-z]+(?:_[a-z0-9]+)+\b", text)))


def best_player_errors(text, facts):
    """「全場最高／全場最佳」前面最近的球員名字，必須是當天 best_player_both_teams。"""
    names = {d["day"].split("（")[0].replace(" ", ""): d["best_player_both_teams"]["name"]
             for d in facts["daily"] if d["best_player_both_teams"]}
    all_names = {p["name"] for d in facts["daily"] for k in ("my_best_player", "opp_best_player") if (p := d[k])}
    all_names |= {p["name"] for k in ("my_top3_week", "opp_top3_week") for p in facts[k]}
    all_names |= set(facts["final_day"]["my_top_combined"]["players"])
    errors, current = [], []
    for sent in sentences(text):
        days = DAY_RE.findall(sent) or current        # 句子沒寫第幾天，就沿用前面最近提到的那天
        current = days
        for m in re.finditer(r"全場最(?:高|佳)", sent):
            if not days:
                continue
            before = sent[:m.start()]
            near = max(((before.rfind(n), n) for n in all_names if n in before), default=(-1, None))[1]
            want = names.get(f"第{days[0]}天")
            if near and want and near != want:
                errors.append(f"「{sent}」說 {near} 是全場最高，但第 {days[0]} 天全場最高是 {want}")
    return errors


def coverage_errors(text, facts):
    """必寫的內容：最終比分；提到前幾名合計時，要把那幾位都寫出來。"""
    fs, errors = facts["final_score"], []
    for x in (fs["my"], fs["opp"]):
        if not re.search(rf"(?<![\d.]){x:g}(?:\.0)?(?![\d])", text):
            errors.append(f"戰報沒有寫出最終比分 {fs['my']:g} : {fs['opp']:g}")
            break
    combo = facts["final_day"]["my_top_combined"]
    for sent in sentences(text):
        if re.search(rf"(?<![\d.]){combo['points']:g}(?:\.0)?\s*分", sent) and "合計" in sent:
            missing = [n for n in combo["players"] if n not in sent]
            if missing:
                errors.append(f"「{sent}」的合計 {combo['points']:g} 分是 {'、'.join(combo['players'])} 的合計，少寫了 {'、'.join(missing)}")
    return errors


def program_checks(text, facts):
    notes = [f"數字 {x} 不在事實裡，請改用事實裡的數字或刪掉" for x in numbers_not_in_facts(text, facts)]
    notes += lead_claim_errors(text, facts)
    notes += best_player_errors(text, facts)
    notes += coverage_errors(text, facts)
    notes += [f"不要出現程式欄位名稱「{f}」，改用中文描述" for f in field_names_in(text)]
    return notes


def verify_checker(check, draft, facts):
    """查核意見也要經過程式驗證：引用的句子要真的在戰報裡、修改用的數字要在事實裡，否則丟掉。"""
    kept, dropped = [], []
    for p in check.get("problems", []):
        quote = (p.get("quote") or "").strip()
        quote_ok = not quote or quote[:12] in draft
        bad_nums = numbers_not_in_facts(p.get("fix", ""), facts)
        (kept if quote_ok and not bad_nums else dropped).append(
            p if quote_ok and not bad_nums else {**p, "dropped_because": "引用不在戰報裡" if not quote_ok else f"修改意見用了事實裡沒有的數字 {bad_nums}"})
    return kept, dropped


def parse_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group()) if m else None
    except json.JSONDecodeError:
        return None


def write_recap(season, week, tid, max_rounds=2, log=print):
    facts = build_facts(season, week, tid)
    facts_json = json.dumps(facts, ensure_ascii=False, separators=(",", ":"))
    start_tokens = llm.USAGE["tokens"]
    history = []
    draft = llm.chat(WRITER, facts_json, temperature=0.7)
    for rnd in range(1, max_rounds + 1):
        py_notes = program_checks(draft, facts)
        raw = llm.chat(CHECKER, f"事實：\n{facts_json}\n\n戰報：\n{draft}\n\n程式核對已發現的問題：{py_notes or '無'}", 0.0)
        check = parse_json(raw) or {"ok": False, "problems": []}
        kept, dropped = verify_checker(check, draft, facts)
        history.append({"round": rnd, "draft": draft, "program_notes": py_notes, "problems": kept, "dropped": dropped})
        log(f"第 {rnd} 輪 Reflection：程式核對 {len(py_notes)} 條｜LLM 查核 {len(kept)} 條（丟掉 {len(dropped)} 條）")
        if not py_notes and not kept:
            break
        notes = py_notes + [f"「{p.get('quote', '')}」：{p.get('issue', '')} → {p.get('fix', '')}" for p in kept]
        draft = llm.chat(WRITER + "\n8. 這是修改稿：只改正下面列出的問題，其餘保持原樣。",
                         f"事實：\n{facts_json}\n\n原稿：\n{draft}\n\n要改的地方：\n" + "\n".join(notes), temperature=0.3)
    final = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", _s2tw.convert(draft))   # 簡轉繁、去掉看不見的零寬字元
    return {"facts": facts, "final": final, "final_program_notes": program_checks(final, facts),
            "history": history, "tokens": llm.USAGE["tokens"] - start_tokens}
