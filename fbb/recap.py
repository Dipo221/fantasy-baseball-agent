"""③ 對戰戰報：Python 整理事實 → LLM 寫手 → Reflection（程式核對＋LLM 查核＋查核意見再驗證）→ 修改 → 簡轉繁。

跟可行性 demo 相比，修正了試跑時發現的問題：
1. 寫手自己加總算錯 → 戰報會提到的合計（例如最後一天前幾名合計）都由 Python 先算好放進事實。
2. 查核 LLM 的修改意見也是自己算的 → 意見裡的數字必須出現在事實裡，否則程式把那條意見丟掉。
3. 板凳分數被誤寫成「提供補足」→ 聯盟規則直接寫進事實。
4. 偶爾冒出簡體字 → 定稿一律用 OpenCC 轉成台灣繁體（程式保證，不靠 prompt）。
"""
import datetime as dt
import difflib
import json
import re

from opencc import OpenCC

from . import llm
from .constants import GAMES

RECAP_VERSION = "v16"          # v16：中立視角、風格選項（聯盟版）；「對手領先擴大」這種主詞是對手的寫法不再誤報          # 改了戰報流程或檢查就加一號；批次程式會重跑舊版本產生的週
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
                                                     (21, "打點"), (10, "保送"), (23, "盜壘"), (24, "盜壘失敗"),
                                                     (27, "三振"), (72, "守備失誤")) if g(k)]
        if g(30):
            parts.append("完全打擊")
        return "、".join(parts)
    return "沒有出賽"


def to_traditional(text):
    """簡轉繁：逐字轉換。OpenCC 整段轉換會用詞組比對，把已經是繁體的「投手表現」裡的「手表」改成「手錶」。"""
    return "".join(_s2tw.convert(c) for c in text)


def day_label(i, date):
    d = dt.date.fromisoformat(date)
    return f"第 {i} 天（{d.month}/{d.day} 週{WEEKDAY[d.weekday()]}）"


def day_summary(mine, theirs):
    """寫好的事實句，分清楚「得分」和「淨勝」，避免寫手把淨勝分寫成得分。"""
    diff = round(mine - theirs, 1)
    tail = f"我方單日淨勝 {diff:g} 分" if diff > 0 else f"對手單日淨勝 {-diff:g} 分" if diff < 0 else "單日打平"
    return f"我方單日得 {mine:g} 分、對手單日得 {theirs:g} 分，{tail}"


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


def neutral_situation(prev, cum, team_a, team_b):
    """中立視角的當天局勢：主詞寫領先的那一隊（prev、cum 仍是 team_a − team_b）。例：「hong 領先擴大：從領先 30 分變成領先 89 分」。"""
    if cum == 0:
        return "兩隊追平" if prev else "兩隊平手"
    lead, sign = (team_a, 1) if cum > 0 else (team_b, -1)
    return f"{lead} {situation(prev * sign, cum * sign)}"


def stage_of(season, week, match):
    """例行賽／季後賽哪一輪。最後一週用雙方最終名次判斷是第幾名決定戰（例如第 3、4 名 → 季軍戰）。"""
    if week <= season.league["regular_season_weeks"]:
        return "例行賽"
    tier = match.get("tier", "NONE")
    rounds = [w for w in season.weeks if w > season.league["regular_season_weeks"]]
    if week == rounds[-1] and match["away"] is not None:
        ranks = sorted(season.teams[t]["final_rank"] for t in (match["home"], match["away"]))
        if ranks[1] == ranks[0] + 1 and ranks[0] % 2 == 1:
            return {1: "冠軍戰", 3: "季軍戰（第 3 名決定戰）"}.get(ranks[0], f"第 {ranks[0]} 名決定戰")
    if tier == "WINNERS_BRACKET":
        return {0: "季後賽首輪", len(rounds) - 1: "冠軍戰"}.get(rounds.index(week), "季後賽準決賽")
    return "季後賽排名賽" if tier == "WINNERS_CONSOLATION_LADDER" else "排名賽（未進季後賽的隊伍）"


def previous_meetings(season, week, tid, opp):
    """本季先前和同一個對手的交手紀錄（ESPN 記分板分數）。"""
    out = []
    for m in season.league["schedule"]:
        if m["week"] < week and {m["home"], m["away"]} == {tid, opp}:
            me, op = ("home", "away") if m["home"] == tid else ("away", "home")
            a, b = m[f"{me}_points"], m[f"{op}_points"]
            out.append({"week": m["week"], "my": a, "opp": b,
                        "result": "我方勝" if a > b else "我方敗" if a < b else "平手"})
    return out


def build_facts(season, week, tid):
    opp, match = season.matchup(week, tid)
    if opp is None:
        raise ValueError(f"第 {week} 週 {season.team_name(tid)} 輪空，沒有對手，不寫戰報。")
    sps = [sp for sp in season.weeks[week]["scoring_periods"] if sp in season.days]
    rows, cum, per_player = [], 0.0, {tid: {}, opp: {}}
    big, bench, bench_opp, negative, player_days = [], [], [], [], []
    for i, sp in enumerate(sps, 1):
        label = day_label(i, season.days[sp]["date"])
        pts, tops = {}, {}
        for t in (tid, opp):
            ros = season.roster(sp, t)
            starters = [r for r in ros if r["starter"]]
            pts[t] = round(sum(r["points"] for r in starters), 1)
            tops[t] = max((r for r in starters if r["points"] > 0), key=lambda r: r["points"], default=None)  # 0 分不算最佳
            side = "我方" if t == tid else "對手"
            for r in starters:
                if r["stats"] or r["points"]:
                    player_days.append({"team": side, "day": label, "name": r["name"], "points": r["points"],
                                        "stats": r["stats"]})
                acc = per_player[t].setdefault(r["name"], {"name": r["name"], "points": 0.0, "games_played": 0})
                acc["points"] = round(acc["points"] + r["points"], 1)
                acc["games_played"] += bool(r["stats"])           # 出賽天數，不是「第幾天」
                if r["points"] >= 20:
                    big.append({"team": side, "day": label, "name": r["name"], "points": r["points"],
                                "line": stat_line(r["stats"])})
                if r["points"] <= -5:
                    negative.append({"team": side, "day": label, "name": r["name"], "points": r["points"],
                                     "line": stat_line(r["stats"])})
            (bench if t == tid else bench_opp).extend(
                {"day": label, "name": r["name"], "points": r["points"], "line": stat_line(r["stats"])}
                for r in ros if not r["starter"] and r["points"] > 0)
        prev, cum = cum, round(cum + pts[tid] - pts[opp], 1)
        best_both = max((tops[t] for t in (tid, opp) if tops[t]), key=lambda r: r["points"], default=None)
        rows.append({"day": label, "my_points": pts[tid], "opp_points": pts[opp],
                     "day_margin": round(pts[tid] - pts[opp], 1), "cumulative_margin": cum,
                     "leader_after_day": "我方" if cum > 0 else "對手" if cum < 0 else "平手",
                     "situation": situation(prev, cum),
                     "day_summary": day_summary(pts[tid], pts[opp]),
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
        "season_records": {"my_team": rec(tid), "opponent": rec(opp), "note": "整季例行賽最終戰績，不是當週當下的戰績"},
        "previous_meetings_this_season": previous_meetings(season, week, tid, opp),
        **({"final_standings": {"my_team": season.teams[tid]["final_rank"], "opponent": season.teams[opp]["final_rank"],
                                "note": "球季最終名次（季後賽打完後）"}}
           if week > season.league["regular_season_weeks"] else {}),
        "final_score": {"my": my_total, "opp": opp_total, "margin": round(my_total - opp_total, 1),
                        "result": "我方勝" if my_total > opp_total else "我方敗" if my_total < opp_total else "平手"},
        "official_scoreboard": _official(match, tid, my_total, opp_total),
        "daily": rows,
        "lead_changes": {"count": len(changes), "days": changes},
        "largest_deficit": {"points": -worst["cumulative_margin"], "after": worst["day"]} if worst["cumulative_margin"] < 0 else None,
        "largest_lead": {"points": best["cumulative_margin"], "after": best["day"]} if best["cumulative_margin"] > 0 else None,
        "my_top3_week": weekly[tid][:3], "opp_top3_week": weekly[opp][:3],
        "final_day": {"day": rows[-1]["day"], "my_points": rows[-1]["my_points"], "opp_points": rows[-1]["opp_points"],
                      "my_top": [{"name": r["name"], "points": r["points"], "line": stat_line(r["stats"])} for r in final_top],
                      "my_top_combined": {"players": [r["name"] for r in final_top],
                                          "points": round(sum(r["points"] for r in final_top), 1),
                                          "note": f"這是上面 {len(final_top)} 位球員的合計，提到合計時要把這幾位都列出來"}},
        "highlights": highlights(rows, weekly, tid, opp, player_days),
        "drag": {"note": "扯後腿：負分、吞三振、投手大爆炸。數字都是 Python 算好的。",
                 "我方": drag(player_days, "我方", weekly[tid], season.scoring),
                 "對手": drag(player_days, "對手", weekly[opp], season.scoring)},
        "single_day_at_least_20_points": big,
        "single_day_minus_5_or_worse": negative,
        "bench_points_not_counted": {"total": round(sum(b["points"] for b in bench), 1), "items": bench},
        "opp_bench_points_not_counted": {"total": round(sum(b["points"] for b in bench_opp), 1), "items": bench_opp},
        "roster_names": sorted({r["name"] for sp in sps for t in (tid, opp) for r in season.roster(sp, t)}),
        "player_week_points": {p["name"]: p["points"] for t in (tid, opp) for p in weekly[t]},
    }


def highlights(rows, weekly, tid, opp, player_days):
    """「最大、首次、最佳」這類比較，全部由 Python 先算好；寫手只能引用這裡的。"""
    wins = [r for r in rows if r["day_margin"] > 0]
    top = max(player_days, key=lambda p: p["points"])
    return {
        "note": "戰報裡「最大、最多、首次、最佳、最慘、唯一、MVP」這類比較，只能用這裡和 drag 裡的內容",
        "week_mvp": {"我方": weekly[tid][0], "對手": weekly[opp][0]},
        "my_biggest_single_day_margin": {"day": max(rows, key=lambda r: r["day_margin"])["day"],
                                         "margin": max(r["day_margin"] for r in rows)},
        "opp_biggest_single_day_margin": {"day": min(rows, key=lambda r: r["day_margin"])["day"],
                                          "margin": -min(r["day_margin"] for r in rows)},
        "first_day_my_team_won_the_day": wins[0]["day"] if wins else None,
        "days_my_team_won": len(wins), "days_opp_won": sum(r["day_margin"] < 0 for r in rows),
        "best_single_player_day": {k: top[k] for k in ("team", "day", "name", "points")} | {"line": stat_line(top["stats"])},
        "my_best_single_player_day": _best_day(player_days, "我方"),
        "opp_best_single_player_day": _best_day(player_days, "對手"),
    }


def _best_day(player_days, side):
    p = max((p for p in player_days if p["team"] == side), key=lambda p: p["points"])
    return {"day": p["day"], "name": p["name"], "points": p["points"], "line": stat_line(p["stats"])}


def drag(player_days, side, weekly_side, scoring):
    """扯後腿：負分總和、最慘單日、吞三振（打者）、大爆炸（投手）。"""
    mine = [p for p in player_days if p["team"] == side]
    neg = sorted((p for p in mine if p["points"] < 0), key=lambda p: p["points"])
    is_pitcher = lambda st: bool(st.get(34) or st.get(35))
    ks = {}
    for p in mine:
        if not is_pitcher(p["stats"]) and p["stats"].get(27):
            ks[p["name"]] = ks.get(p["name"], 0) + int(p["stats"][27])
    k_pts = scoring.get(27, 0)
    blowups = sorted((p for p in mine if is_pitcher(p["stats"]) and p["stats"].get(45, 0) >= 4),
                     key=lambda p: (-p["stats"].get(45, 0), p["points"]))
    return {
        "negative_points_total": round(sum(p["points"] for p in neg), 1),
        "negative_games": {"count": len(neg), "note": "先發球員負分出賽的次數（一位球員一天算一次），不是天數"},
        "worst_single_days": [{"day": p["day"], "name": p["name"], "points": p["points"], "line": stat_line(p["stats"]),
                               "summary": f"{p['name']} {p['day']}：{stat_line(p['stats'])}，得 {p['points']:g} 分"}
                              for p in neg[:3]],
        "strikeout_leaders": [{"name": n, "strikeouts": k, "points_lost_to_strikeouts": round(k * k_pts, 1),
                               "summary": f"{n} 整週被三振 {k} 次，三振被扣 {abs(round(k * k_pts, 1)):g} 分"}
                              for n, k in sorted(ks.items(), key=lambda x: -x[1])[:2] if k >= 4],
        "pitcher_blowups_4_or_more_earned_runs": [
            {"day": p["day"], "name": p["name"], "earned_runs": int(p["stats"][45]), "points": p["points"],
             "line": stat_line(p["stats"]),
             "summary": f"{p['name']} {p['day']}：{stat_line(p['stats'])}，得 {p['points']:g} 分"} for p in blowups[:3]],
        "lowest_week_total": weekly_side[-1],
    }


def is_heading(sent):
    """小標（例如「**本週 MVP**」）不是敘述句，不檢查。"""
    t = sent.strip().strip("#").strip()
    return (t.startswith("**") and t.endswith("**")) or len(t) <= 10


SUPERLATIVE_RE = re.compile(r"最大|最多|首次|第一次|最佳|最慘|最低|最差|唯一|MVP|最強")


def superlative_errors(text, facts):
    """「最大、首次、最佳…」這類比較：句子裡至少要有一個依據（highlights／drag／最大落後等事實裡的人、日、數字）。"""
    anchor = json.dumps({k: facts[k] for k in ("highlights", "drag", "largest_deficit", "largest_lead",
                                                "lead_changes", "my_top3_week", "opp_top3_week")}, ensure_ascii=False)
    anchor += json.dumps([d["best_player_both_teams"] for d in facts["daily"]], ensure_ascii=False)
    day_src = json.dumps({k: facts[k] for k in ("highlights", "largest_deficit", "largest_lead", "lead_changes")},
                         ensure_ascii=False)
    anchor_days = set(re.findall(r"第 \d+ 天", day_src))          # 日期依據只看 highlights 和最大落後／領先
    anchor += json.dumps([[d["my_best_player"], d["opp_best_player"]] for d in facts["daily"]], ensure_ascii=False)
    anchor_names = {n for n in re.findall(r'"name": "([^"]+)"', anchor)}
    anchor_nums = {float(x) for x in NUMBER_RE.findall(anchor)} - {float(i) for i in range(11)}
    errors = []
    for sent, nums in sentences_with_days(text):
        days = [f"第 {n} 天" for n in nums]
        words = SUPERLATIVE_RE.findall(sent)
        if not words or is_heading(sent):
            continue
        nums = {float(x) for x in NUMBER_RE.findall(sent)}
        if any(n in sent or (len(n.split()[-1]) >= 4 and n.split()[-1] in sent) for n in anchor_names) \
                or set(days) & anchor_days or nums & anchor_nums:           # 只寫姓（例如 Devers）也算
            continue
        errors.append(f"「{sent}」用了「{words[0]}」，但事實的 highlights／drag 裡沒有這個比較，請刪掉或改用事實裡的")
    return errors


def _official(match, tid, my_total, opp_total):
    side, other = ("home", "away") if match["home"] == tid else ("away", "home")
    off = {"my": match[f"{side}_points"], "opp": match[f"{other}_points"]}
    if abs(off["my"] - my_total) < 0.01 and abs(off["opp"] - opp_total) < 0.01:
        return {"same_as_final_score": True}
    return {**off, "same_as_final_score": False,
            "note": "ESPN 記分板和球員成績加總有小差異（推測是 MLB 賽後更正成績），勝負相同；戰報以球員成績加總為準"}


# ---------- 2. LLM：寫手與查核 ----------
# 風格（聯盟版可以選）：(顯示名稱, 寫手的語氣規則)。數字、檢查都一樣，只換語氣。
STYLES = {
    "news": ("體育新聞", "用第三人稱的體育記者口吻，像新聞稿一樣有起伏。"),
    "broadcast": ("熱血轉播", "用球評實況轉播的口吻：熱血、節奏快、有現場感，可以用驚嘆句；但每個數字都照事實，不要誇大成事實沒有的紀錄。"),
    "roast": ("輕鬆吐槽", "用輕鬆幽默、愛吐槽的口吻。只酸數據不酸人：可以笑三振、笑投手被打爆的成績，"
                       "但不要嘲笑或貶低玩家本人、隊名，不用粗話或人身攻擊。"),
}

WRITER = """你是台灣的運動記者，替一個 Fantasy Baseball（H2H 積分制）聯盟寫每週對戰戰報，讀者是聯盟裡的玩家。
下一則訊息是 Python 整理好的事實（JSON），其中 rules 是聯盟規則，一定要遵守。寫作規則：
1. 比分、分差、日期、球員、成績只能用事實裡有的；不要自己加總、相減或換算出新的數字。需要合計時，只能用事實裡已經算好的欄位。
2. 球員名字保留英文原名，不要翻譯。
3. 用「我方」稱呼 my_team，用隊名稱呼對手。提到某一天時照 day 欄位寫（例如「第 3 天（9/9 週三）」），不要自己換算日期。
4. 要有標題，篇幅約 500～600 字，像新聞稿一樣有起伏：第一段就寫出最終比分與勝負；接著挑 2～3 個關鍵日（局勢轉變最大的日子）寫開局、落後與追趕、轉捩點、結局，不要逐日流水帳；
   寫出本週雙方 MVP（highlights.week_mvp）；倒數第二段寫「扯後腿」：用 drag 寫雙方誰在扯後腿（負分、吞三振、投手大爆炸），語氣可以幽默吐槽，但數字照事實；
   最後一段寫「板凳上的遺憾」，bench_points_not_counted 沒有內容就不要寫這段。對手隊名照 opponent 完整寫出。
   「最大、最多、首次、最佳、最慘、唯一、MVP」這類比較，只能用 highlights 和 drag 裡已經算好的。
5. 描述每天局勢時依 daily 裡的 situation（擴大／縮小／反超）和 day_summary（得分與淨勝分），用自然的句子改寫，不要加引號照抄；
   「得分」和「淨勝分」不要混用；「翻盤、逆轉、反超」只能用在 situation 寫「反超」的那天。
   說「全場最高」只能用 best_player_both_teams。
6. 不要寫出 JSON 的英文欄位名稱；不要加入事實沒有的評論（例如「本週唯一」）。用第三人稱的記者口吻。
7. 使用台灣繁體中文。不用表格、不用 LaTeX。"""

NEUTRAL_RULES = ("3. 立場中立：兩隊都用隊名稱呼（team_a、team_b 的完整隊名），不要用「我方」「對手」，不偏向任何一隊，兩隊的表現都要寫到。"
                 "提到某一天時照 day 欄位寫（例如「第 3 天（9/9 週三）」），不要自己換算日期。",
                 "最後一段寫「板凳上的遺憾」（兩隊的 bench_points_not_counted），兩隊都沒有內容就不要寫這段。兩隊隊名都要照 team_a、team_b 完整寫出至少一次。")


def writer_prompt(neutral=False, style="news"):
    """寫手的 system prompt：預設（隊伍視角、體育新聞）就是 WRITER 原文；中立視角換掉稱呼規則，風格換掉語氣規則。"""
    p = WRITER
    if neutral:
        p = p.replace("3. 用「我方」稱呼 my_team，用隊名稱呼對手。提到某一天時照 day 欄位寫（例如「第 3 天（9/9 週三）」），不要自己換算日期。",
                      NEUTRAL_RULES[0])
        p = p.replace("最後一段寫「板凳上的遺憾」，bench_points_not_counted 沒有內容就不要寫這段。對手隊名照 opponent 完整寫出。",
                      NEUTRAL_RULES[1])
    if style != "news":
        p = p.replace("用第三人稱的記者口吻。", STYLES[style][1])
    return p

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


LEAD_WORDS = ("翻盤", "逆轉", "逆襲", "反超", "超前", "反攻", "拿回領先", "重新領先")
TREND_WORDS = ("領先擴大", "領先縮小", "落後擴大", "落後縮小")
DAY_RE = re.compile(r"第\s*(\d+)\s*天")
DAY_LIST_RE = re.compile(r"第\s*(\d+)((?:\s*(?:、|,|，|與|和|及|至|到|~|～|-|–|—)\s*第?\s*\d+)*)\s*天")


def days_in(sent):
    """句子提到的第幾天，看得懂「第 5、6 天」「第 5 至 7 天」「第 5 天與第 6 天」。"""
    out = []
    for m in DAY_LIST_RE.finditer(sent):
        nums = [int(m.group(1))] + [int(x) for x in re.findall(r"\d+", m.group(2))]
        if re.search(r"至|到|~|～|-|–|—", m.group(2)) and len(nums) == 2:
            nums = list(range(nums[0], nums[1] + 1))
        out += nums
    return out


NEGATION_RE = re.compile(r"(?:未|沒|沒有|無法|未能|難以|不)(?:能)?$")


def lead_words_in(sent):
    """句子裡用到的逆轉類詞（「雖未翻盤」「無法逆轉」這種否定說法不算）。"""
    return [w for w in LEAD_WORDS for m in re.finditer(w, sent) if not NEGATION_RE.search(sent[max(0, m.start() - 3):m.start()])]


def sentences(text):
    return [x.strip() for x in re.split(r"(?<=[。！？；\n])", text) if x.strip()]


def sentences_with_days(text):
    """逐句回傳 (句子, 提到的第幾天)。句子沒寫第幾天時沿用同一段前面最近提到的那天；換段落就重新開始。"""
    out = []
    for para in re.split(r"\n\s*\n", text):
        current = []
        for sent in sentences(para):
            days = days_in(sent) or current
            current = days
            out.append((sent, days))
    return out


def lead_claim_errors(text, facts, neutral=False):
    """程式核對「誰領先」：句子裡同時有「翻盤／逆轉／反超…」和「第 N 天」時，那天結束後領先的一方必須真的換人。"""
    leaders = ["平手"] + [d["leader_after_day"] for d in facts["daily"]]
    errors = []
    for sent, nums in sentences_with_days(text):          # 句子沒寫第幾天，就沿用同一段前面提到的那天
        words = lead_words_in(sent)
        days = [n for n in nums if 1 <= n < len(leaders)]
        if not words or not days:
            continue
        changed = [d for d in days if leaders[d] not in (leaders[d - 1], "平手")]
        n = days[-1]
        before, after = leaders[n - 1], leaders[n]
        if not changed:                           # 一句提到好幾天時，其中任何一天真的換人領先就算對
            errors.append(f"「{sent}」用了「{words[0]}」，但第 {n} 天結束後領先的是{after}（前一天是{before}），沒有換人領先")
    # 整週都沒有換人領先：全文（包括標題）都不能出現逆轉類的詞
    if not any("反超" in d["situation"] for d in facts["daily"]):
        used = sorted({w for sn in sentences(text) for w in lead_words_in(sn)})
        if used:
            errors.append(f"本週沒有任何一天換人領先，不能用「{'、'.join(used)}」（標題也一樣）")
    # 「領先擴大／落後縮小」要和當天的 situation 一致。situation 是我方的角度：
    # 同一個子句裡主詞是「對手」（「對手領先擴大」＝我方落後擴大）就反過來比；子句沒有主詞時，
    # 隊伍視角照慣例當成我方；中立視角分不出是哪隊，兩個方向都算對（擴大／縮小還是要對）。
    # （只看同一個子句：「我方僅得 3 分，對手輕取 57.5 分，…，最終落後擴大」的主詞是我方，不能看到前面的「對手」就反過來）
    for sent, nums in sentences_with_days(text):
        days = [n for n in nums if 1 <= n <= len(facts["daily"])]
        for w in TREND_WORDS:
            for m in re.finditer(w, sent):
                clause = re.split(r"[，,、；;：:]", sent[:m.start()])[-1]
                if clause.rfind("對手") > clause.rfind("我方"):
                    wants = {TREND_FLIP[w]}
                elif "我方" in clause or not neutral:
                    wants = {w}
                else:
                    wants = {w, TREND_FLIP[w]}
                if days and not any(facts["daily"][n - 1]["situation"].startswith(x) for n in days for x in wants):
                    errors.append(f"「{sent}」說「{w}」，但第 {days[-1]} 天的局勢是：{facts['daily'][days[-1] - 1]['situation']}")
    return errors


TREND_FLIP = {"領先擴大": "落後擴大", "落後擴大": "領先擴大", "領先縮小": "落後縮小", "落後縮小": "領先縮小"}


FROM_TO_RE = re.compile(r"從\D{0,6}?(\d+(?:\.\d+)?)\s*分\D{0,10}?(?:縮|擴|變|推|拉|升|降|追|回)\D{0,8}?(\d+(?:\.\d+)?)\s*分")


def from_to_errors(text, facts):
    """「從 X 分縮小到 Y 分」：X、Y 要是那天開始前和結束後的累計分差（取絕對值）。"""
    cum = [0.0] + [d["cumulative_margin"] for d in facts["daily"]]
    errors = []
    for sent, nums in sentences_with_days(text):
        days = [n for n in nums if 1 <= n <= len(facts["daily"])]
        if not days:
            continue
        wants = {n: (abs(cum[n - 1]), abs(cum[n])) for n in days}     # 前句同時提到好幾天時，符合其中一天就算對
        for m in FROM_TO_RE.finditer(sent):
            got = (float(m.group(1)), float(m.group(2)))
            if got not in wants.values():
                n = days[-1]
                errors.append(f"「{sent}」寫從 {got[0]:g} 分變成 {got[1]:g} 分，但第 {n} 天是從 {wants[n][0]:g} 分變成 {wants[n][1]:g} 分")
    return errors


GROUP_TOTAL_WORDS = re.compile(r"合計|加總|[兩二三四五]人共|[兩二三四五]人合|共同|聯手|一起")   # 多人合計
SOLO_TOTAL_WORDS = re.compile(r"總計|累計|共計|一共|共吞|共扣")                             # 也可以是一個人的累計


def allowed_totals(facts, group_only=False):
    """Python 已經算好的「總和」。group_only=True 時只算團隊／多人的總和（比分、負分總計、四人合計…），
    不包括單一球員的累計（例如某人整週三振被扣 13.5 分），避免「兩人合計 13.5」剛好借用到別人的數字。"""
    vals = {facts["final_score"]["my"], facts["final_score"]["opp"], abs(facts["final_score"]["margin"]),
            facts["final_day"]["my_top_combined"]["points"], facts["bench_points_not_counted"]["total"],
            facts.get("opp_bench_points_not_counted", {}).get("total", 0)}
    for d in facts["daily"]:
        vals |= {d["my_points"], d["opp_points"], abs(d["cumulative_margin"])}   # 單日分差是「差距」不是「合計」，不列入
    for side in ("我方", "對手"):
        dr = facts["drag"][side]
        vals |= {abs(dr["negative_points_total"]), dr["negative_games"]["count"]}
    if facts["largest_deficit"]:
        vals.add(facts["largest_deficit"]["points"])
    if facts["largest_lead"]:
        vals.add(facts["largest_lead"]["points"])
    if not group_only:
        for side in ("我方", "對手"):
            dr = facts["drag"][side]
            vals |= {abs(k["points_lost_to_strikeouts"]) for k in dr["strikeout_leaders"]}
            vals |= {k["strikeouts"] for k in dr["strikeout_leaders"]}
        for k in ("my_top3_week", "opp_top3_week"):
            vals |= {p["points"] for p in facts[k]}
        vals |= {p["points"] for p in facts["highlights"]["week_mvp"].values()}
    return {round(abs(v), 1) for v in vals}


def total_errors(text, facts):
    """有「合計、累計…」的句子，數字必須是 Python 算好的總和（防止寫手自己加總，或剛好借用事實裡別處的數字）。"""
    group, solo, errors = allowed_totals(facts, group_only=True), allowed_totals(facts), []
    for sent in sentences(text):
        for regex, allowed in ((GROUP_TOTAL_WORDS, group), (SOLO_TOTAL_WORDS, solo)):
            for m in regex.finditer(sent):
                tail = sent[m.end():m.end() + 16]              # 只看「合計」後面緊接著的數字
                num = NUMBER_RE.search(tail)
                if num and round(abs(float(num.group())), 1) not in allowed:
                    errors.append(f"「{sent}」的「{m.group()}{tail[:num.end()]}」不是 Python 算好的總和，可能是自己加總；請改用事實裡的合計欄位或刪掉")
    return errors


SCORED_RE = re.compile(r"(?:單日|當天|當日|全隊|我方|對手)\D{0,4}?(?:貢獻|得到|拿下|拿到|狂砍|攻下|砍下|進帳|得分|得)\D{0,3}?(\d+(?:\.\d+)?)\s*分")


def margin_as_score_errors(text, facts):
    """「單日貢獻 48 分」：48 是淨勝分，不是得分。數字等於當天淨勝、卻不等於任何一隊或球員當天的得分 → 錯。"""
    errors = []
    for sent, nums in sentences_with_days(text):
        days = [n for n in nums if 1 <= n <= len(facts["daily"])]
        if not days:
            continue
        d = facts["daily"][days[-1] - 1]
        scores = {d["my_points"], d["opp_points"]} | {p["points"] for k in ("my_best_player", "opp_best_player")
                                                      if (p := d[k])}
        for m in SCORED_RE.finditer(sent):
            x = float(m.group(1))
            after = sent[m.end():m.end() + 8]                 # 「30.5 分的領先」「54.5 分的差距」本來就是在講淨勝，不算錯
            if re.match(r"的?[^，。；、]{0,4}?(?:領先|差距|分差|優勢)", after) or "淨勝" in sent[max(0, m.start() - 4):m.end()]:
                continue
            if x == abs(d["day_margin"]) and x not in scores:
                errors.append(f"「{sent}」的 {x:g} 分是當天的淨勝分，不是得分（{d['day_summary']}）")
    return errors


TEAM_WORDS_RE = re.compile(r"我方|對手|全隊|全場|雙方|兩隊|球隊|隊伍|打線|投手群|先發群")


def player_team_total_errors(text, facts):
    """把團隊得分算到球員頭上（例如「Zack Wheeler 爆發，單日斬獲 101.0 分」，101 是全隊當天的得分）：
    數字比本週任何一位球員的單日最高分還大，而且前面最近提到的是某位球員（不是我方／對手／隊名），就是錯的。"""
    cap = max(facts["highlights"]["my_best_single_player_day"]["points"],
              facts["highlights"]["opp_best_single_player_day"]["points"])
    names = set(facts["roster_names"])
    teams = {facts["my_team"], facts["opponent"]}
    errors = []
    for sent in sentences(text):
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*分", sent):
            x = float(m.group(1))
            if x <= cap:
                continue
            before = sent[:m.start()]
            last_player = max((before.rfind(n), n) for n in names if n in before) if any(n in before for n in names) else (-1, None)
            last_team = max([before.rfind(t) for t in teams] + [mm.start() for mm in TEAM_WORDS_RE.finditer(before)] + [-1])
            if not last_player[1] or last_player[0] < last_team:
                continue
            between = sent[last_player[0] + len(last_player[1]):m.start()]
            if NUMBER_RE.search(between) or re.search(r"淨勝|領先|落後|差距|分差|合計|累計|共", between):
                continue                                  # 球員自己的分數已經寫過了，後面的數字是在講球隊或分差
            if abs(x - facts["player_week_points"].get(last_player[1], -1)) < 0.05:
                continue                                  # 整週總分（例如 MVP 47 分）
            if True:
                errors.append(f"「{sent}」把 {x:g} 分算到 {last_player[1]} 頭上，但本週球員單日最高只有 {cap:g} 分；{x:g} 應該是全隊的分數")
    return errors


def team_name_errors(text, facts):
    """對手的完整隊名至少要出現一次（表情符號可以省略），不能拆開或改寫。"""
    strip = lambda t: re.sub(r"[\U00010000-\U0010FFFF\u2600-\u27BF\uFE0F\s]", "", t)
    if strip(facts["opponent"]) not in strip(text):
        return [f"對手隊名要完整寫出「{facts['opponent']}」至少一次，不要拆開或改寫"]
    return []


def field_names_in(text):
    """程式核對：戰報裡不能出現程式的英文欄位名稱（例如 lead_changes）。"""
    snake = set(re.findall(r"\b[a-z]+(?:_[a-z0-9]+)+\b", text))
    plain = {w for w in re.findall(r"[A-Za-z]+", text) if w.lower() in FIELD_WORDS}
    return sorted(snake | plain)


# 事實 JSON 的英文欄位名（不含底線的），出現在戰報裡就是把欄位名稱寫出來了
FIELD_WORDS = {"highlights", "drag", "situation", "facts", "json", "rules", "daily", "summary", "note", "stage"}


def best_player_errors(text, facts):
    """「全場最高／全場最佳」前面最近的球員名字，必須是當天 best_player_both_teams。"""
    names = {d["day"].split("（")[0].replace(" ", ""): d["best_player_both_teams"]["name"]
             for d in facts["daily"] if d["best_player_both_teams"]}
    all_names = {p["name"] for d in facts["daily"] for k in ("my_best_player", "opp_best_player") if (p := d[k])}
    all_names |= {p["name"] for k in ("my_top3_week", "opp_top3_week") for p in facts[k]}
    all_names |= set(facts["final_day"]["my_top_combined"]["players"])
    errors = []
    for sent, nums in sentences_with_days(text):          # 句子沒寫第幾天，就沿用同一段前面提到的那天
        days = [str(n) for n in nums]
        for m in re.finditer(r"全場最(?:高|佳)", sent):
            if not days:
                continue
            before = sent[:m.start()]
            near = max(((before.rfind(n), n) for n in all_names if n in before), default=(-1, None))[1]
            wants = {d: names.get(f"第{d}天") for d in days if names.get(f"第{d}天")}
            if near and wants and near not in wants.values():      # 提到好幾天時，符合其中一天就算對
                d = days[-1] if days[-1] in wants else next(iter(wants))
                errors.append(f"「{sent}」說 {near} 是全場最高，但第 {d} 天全場最高是 {wants[d]}")
    return errors


def week_high_errors(text, facts):
    """「本週單日最高」只能是 highlights 裡雙方各自的單日最高球員。"""
    h = facts["highlights"]
    ok = {h["my_best_single_player_day"]["name"], h["opp_best_single_player_day"]["name"]}
    names = {p["name"] for p in [h["my_best_single_player_day"], h["opp_best_single_player_day"]]}
    names |= {d[k]["name"] for d in facts["daily"] for k in ("my_best_player", "opp_best_player") if d[k]}
    errors = []
    for sent in sentences(text):
        if "本週" in sent and re.search(r"單日最高|最高單日", sent):
            named = [n for n in names if n in sent]
            if named and not set(named) & ok:
                errors.append(f"「{sent}」：本週我方單日最高是 {h['my_best_single_player_day']['name']}"
                              f"（{h['my_best_single_player_day']['points']:g} 分），對手是 {h['opp_best_single_player_day']['name']}"
                              f"（{h['opp_best_single_player_day']['points']:g} 分）")
    return errors


def coverage_errors(text, facts):
    """必寫的內容：最終比分；提到前幾名合計時，要把那幾位都寫出來。"""
    fs, errors = facts["final_score"], []
    for x in (fs["my"], fs["opp"]):
        if not re.search(rf"(?<![\d.]){x:g}(?:\.0)?(?![\d])", text):
            errors.append(f"戰報沒有寫出最終比分 {fs['my']:g} : {fs['opp']:g}")
            break
    for side in ("我方", "對手"):
        d = facts["drag"][side]
        if d["strikeout_leaders"]:
            k = d["strikeout_leaders"][0]
            if not any(k["name"] in sn and re.search(rf"(?<!\d){k['strikeouts']}\s*次", sn) for sn in sentences(text)):
                errors.append(f"扯後腿要寫到{side}的吞 K 王：{k['summary']}（名字和三振次數寫在同一句）")
        if d["pitcher_blowups_4_or_more_earned_runs"]:
            b = d["pitcher_blowups_4_or_more_earned_runs"][0]
            if b["name"] not in text:
                errors.append(f"扯後腿要寫到{side}的投手大爆炸 {b['name']}（{b['day']} {b['line']}）")
    combo = facts["final_day"]["my_top_combined"]
    for sent in sentences(text):
        if re.search(rf"(?<![\d.]){combo['points']:g}(?:\.0)?\s*分", sent) and re.search(r"合計|共同|共|聯手|加起來|總計", sent):
            missing = [n for n in combo["players"] if n not in sent]
            if missing:
                errors.append(f"「{sent}」的合計 {combo['points']:g} 分是 {'、'.join(combo['players'])} 的合計，少寫了 {'、'.join(missing)}")
    return errors


def clean(text):
    """LLM 偶爾輸出特殊空白（U+202F 窄不換行空白等）或零寬字元，看起來一樣但字串比對會失敗，先統一。"""
    text = re.sub(r"[\u00a0\u2000-\u200a\u202f\u205f]", " ", text)
    return re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", text)


NAME_RE = re.compile(r"[A-Z][A-Za-z.'\-]+(?:\s+(?:[A-Z][A-Za-z.'\-]+|de|del|la|van|von))+")


def known_names(facts):
    return set(facts["roster_names"]) | {facts["my_team"], facts["opponent"]}


def fix_names(text, facts):
    """球員名字拼錯（例如 Kyle Stovers）：和本週雙方名單比對，很接近就由程式改成正確的寫法。"""
    known, fixed = known_names(facts), []
    for cand in sorted(set(NAME_RE.findall(text)), key=len, reverse=True):
        if cand in known or any(cand in k for k in known):
            continue
        match = difflib.get_close_matches(cand, known, n=1, cutoff=0.85)
        if match:
            text = re.sub(rf"(?<![A-Za-z]){re.escape(cand)}(?![A-Za-z])", match[0], text)
            fixed.append((cand, match[0]))
    return text, fixed


def unknown_name_errors(text, facts):
    known = known_names(facts)
    return [f"「{c}」不是本週雙方名單裡的球員，請確認名字或刪掉" for c in sorted(set(NAME_RE.findall(text)))
            if c not in known and not any(c in k for k in known)]


INSULT_RE = re.compile(r"白癡|白痴|智障|廢物|垃圾隊|爛隊|笨蛋|蠢|腦殘|去死|滾|菜雞|雜魚")


def insult_errors(text):
    """吐槽風格也只能酸數據、不能酸人：出現罵人的字就要改。"""
    return [f"「{sn}」有罵人的字（{m.group()}），只能吐槽數據，不能貶低玩家或隊伍" for sn in sentences(text)
            if (m := INSULT_RE.search(sn))]


def program_checks(text, facts, neutral=False):
    text = clean(text)
    notes = []
    for x in numbers_not_in_facts(text, facts):
        where = next((sn for sn in sentences(text) if x in numbers_not_in_facts(sn, facts)), "")
        notes.append(f"「{where}」裡的數字 {x:g} 不在事實裡（可能是自己加總或配錯人），請改用事實裡的數字或刪掉這句")
    notes += lead_claim_errors(text, facts, neutral)
    notes += best_player_errors(text, facts)
    notes += superlative_errors(text, facts)
    notes += week_high_errors(text, facts)
    notes += unknown_name_errors(text, facts)
    notes += from_to_errors(text, facts)
    notes += total_errors(text, facts)
    notes += margin_as_score_errors(text, facts)
    notes += player_team_total_errors(text, facts)
    notes += team_name_errors(text, facts)
    notes += coverage_errors(text, facts)
    notes += [f"不要出現程式欄位名稱「{f}」，改用中文描述" for f in field_names_in(text)]
    notes += insult_errors(text)
    return notes


# ---------- 中立視角：寫手看的是兩隊隊名；核對時把隊名換回我方／對手，沿用上面所有的程式核對 ----------
EMOJI_RE = re.compile(r"[\U00010000-\U0010FFFF\u2600-\u27BF\uFE0F]")


def _name_forms(name):
    """隊名的寫法：原名、拿掉表情符號（寫手常省略「🚧in TSGH」的🚧）。長的先換。"""
    return sorted({name, EMOJI_RE.sub("", name).strip()} - {""}, key=len, reverse=True)


def to_team_view(text, facts):
    """中立戰報 → 我方（team_a）／對手（team_b）的寫法，給既有的程式核對用。"""
    for name, word in ((facts["my_team"], "我方"), (facts["opponent"], "對手")):
        for form in _name_forms(name):
            text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(form)}(?![A-Za-z0-9])", word, text)
    return text


def from_team_view(note, facts):
    """核對意見 → 換回兩隊隊名，給中立視角的寫手修改。"""
    return note.replace("我方", facts["my_team"]).replace("對手", facts["opponent"])


def neutral_checks(text, facts):
    text = clean(text)
    notes = [from_team_view(n, facts) for n in program_checks(to_team_view(text, facts), facts, neutral=True)
             if not n.startswith("對手隊名要完整寫出")]          # 換成「對手」後一定找不到隊名，改成下面兩隊都檢查
    strip = lambda t: re.sub(r"\s", "", EMOJI_RE.sub("", t))
    notes += [f"兩隊隊名都要完整寫出至少一次：「{n}」" for n in (facts["my_team"], facts["opponent"]) if strip(n) not in strip(text)]
    if "我方" in text:
        notes.append("中立視角不要用「我方」，兩隊都用隊名稱呼")
    return notes


def neutral_view(facts):
    """中立視角寫手看的事實（JSON 字串）：欄位改成 team_a／team_b，「我方／對手」換成隊名，局勢的主詞改成領先的那一隊。"""
    a, b = facts["my_team"], facts["opponent"]
    v = llm_view(facts, neutral=True)
    cum = [0.0] + [d["cumulative_margin"] for d in facts["daily"]]
    v["daily"] = [{**d, "situation": neutral_situation(cum[i], cum[i + 1], a, b)} for i, d in enumerate(v["daily"])]
    v["largest_lead_by_team"] = {a: v.pop("largest_lead"), b: v.pop("largest_deficit")}
    v["rules"] = [r.replace("situation 是 Python 判斷好的當天局勢", "situation 是 Python 判斷好的當天局勢（主詞是當天結束後領先的隊伍）")
                  for r in v["rules"]]
    s = json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    for old, new in (("my_team", "team_a"), ("days_opp_won", "days_team_b_won"), ('"bench_points_not_counted"', '"team_a_bench_points_not_counted"'),
                     ('"my_', '"team_a_'), ('"opp_', '"team_b_'), ('"my"', '"team_a"'), ('"opp"', '"team_b"'), ('"opponent"', '"team_b"')):
        s = s.replace(old, new)
    return s.replace("我方", a).replace("對手", b)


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


def llm_view(facts, neutral=False):
    """送給 LLM 的精簡版事實：拿掉只有程式核對才用得到的欄位、和別處重複的資料，省 token。
    隊伍視角照舊只送我方的板凳（板凳段落寫的是我方的遺憾）；中立視角兩隊都送。"""
    v = {k: x for k, x in facts.items()
         if k not in ("single_day_minus_5_or_worse", "single_day_at_least_20_points", "roster_names",
                       "player_week_points") + (() if neutral else ("opp_bench_points_not_counted",))}
    v["daily"] = [{k: x for k, x in d.items() if k not in ("leader_after_day",)} | 
                  {"best_player_both_teams": d["best_player_both_teams"] and d["best_player_both_teams"]["name"]}
                  for d in facts["daily"]]
    if facts["official_scoreboard"].get("same_as_final_score"):
        v.pop("official_scoreboard")
    for side in ("我方", "對手"):
        d = dict(facts["drag"][side])
        for k in ("worst_single_days", "pitcher_blowups_4_or_more_earned_runs"):   # summary 已經包含成績，line 不重複送
            d[k] = [{kk: vv for kk, vv in x.items() if kk != "line"} for x in d[k]]
        worst = {x["name"] for x in d["worst_single_days"]}
        if d["lowest_week_total"]["name"] in worst:            # 整週最低常常就是最慘單日那位，重複就不送
            d.pop("lowest_week_total")
        v["drag"] = {**v["drag"], side: d}
    return v


def postprocess(draft, facts, neutral=False):
    """每次 LLM 寫完都先做的程式處理：清特殊空白、沒有板凳分數就刪掉板凳段落。"""
    draft = clean(draft)
    cum = [0.0] + [d["cumulative_margin"] for d in facts["daily"]]
    for i, d in enumerate(facts["daily"]):                         # 局勢標籤被加引號照抄：拿掉引號
        draft = draft.replace(f"「{d['situation']}」", d["situation"])
        n = neutral_situation(cum[i], cum[i + 1], facts["my_team"], facts["opponent"])
        draft = draft.replace(f"「{n}」", n)
    draft = re.sub(r"「(領先擴大|領先縮小|落後擴大|落後縮小|取得領先|開始落後|被反超|反超|追平|平手)」", r"\1", draft)
    draft, _ = fix_names(draft, facts)
    draft = re.sub(r"(倒扣|扣了|扣掉|被扣|扣除|共扣)\s*-\s*(?=\d)", r"\1 ", draft)   # 「倒扣 -42.5 分」負號重複
    benches = facts["bench_points_not_counted"]["items"] + (facts["opp_bench_points_not_counted"]["items"] if neutral else [])
    if not benches:                                                # 沒有板凳分數：提到板凳的段落整段刪掉
        paras = re.split(r"\n\s*\n", draft)
        keep = []
        for i, para in enumerate(paras):
            if "板凳" in para:
                if keep and re.fullmatch(r"[#*\s]*[^\n]{0,12}[*\s]*", keep[-1]) and "板凳" in keep[-1]:
                    keep.pop()
                continue
            keep.append(para)
        draft = "\n\n".join(keep).strip()
    return draft


REVISE = WRITER + "\n8. 這是修改稿：只改正下面列出的問題，其餘保持原樣。"


def drop_unsupported_sentences(text, facts):
    """最後防線：LLM 改了還是有「事實裡沒有的數字」，就由程式把那幾句刪掉，保證定稿不會有編造的數字。"""
    removed = []
    for sent in sentences(text):
        if numbers_not_in_facts(sent, facts):
            removed.append(sent)
    for sent in removed:
        text = text.replace(sent, "", 1)
    return re.sub(r"[ \t]+\n", "\n", text).strip(), removed


def write_recap(season, week, tid, max_program_fixes=2, log=print, neutral=False, style="news"):
    """寫手 → 程式核對＋LLM 查核（只做一次）→ 修改 → 之後只用程式核對（不花 token），還有問題才再改。
    neutral=True：中立視角（tid 只是決定事實裡哪隊是 team_a）；style：STYLES 的 key（體育新聞／熱血轉播／輕鬆吐槽）。"""
    facts = build_facts(season, week, tid)
    facts_json = neutral_view(facts) if neutral else json.dumps(llm_view(facts), ensure_ascii=False, separators=(",", ":"))
    writer = writer_prompt(neutral, style)
    revise_prompt = writer + "\n8. 這是修改稿：只改正下面列出的問題，其餘保持原樣。"
    checks = (lambda t: neutral_checks(t, facts)) if neutral else (lambda t: program_checks(t, facts))
    post = lambda d: postprocess(d, facts, neutral)
    from .session import current
    usage = current().usage
    start = dict(usage)
    history = []
    revise = lambda draft, notes: post(llm.chat(
        revise_prompt, f"事實：\n{facts_json}\n\n原稿：\n{draft}\n\n要改的地方：\n" + "\n".join(notes), temperature=0.3))

    draft = post(llm.chat(writer, facts_json, temperature=0.7))
    py_notes = checks(draft)
    raw = llm.chat(CHECKER, f"事實：\n{facts_json}\n\n戰報：\n{draft}\n\n程式核對已發現的問題：{py_notes or '無'}", 0.0)
    kept, dropped = verify_checker(parse_json(raw) or {"ok": False, "problems": []}, draft, facts)
    history.append({"step": "程式核對＋LLM 查核", "draft": draft, "program_notes": py_notes, "problems": kept, "dropped": dropped})
    log(f"Reflection：程式核對 {len(py_notes)} 條｜LLM 查核 {len(kept)} 條（程式驗證後丟掉 {len(dropped)} 條）")
    if py_notes or kept:
        draft = revise(draft, py_notes + [f"「{p.get('quote', '')}」：{p.get('issue', '')} → {p.get('fix', '')}" for p in kept])
        for n in range(1, max_program_fixes + 1):
            py_notes = checks(draft)
            history.append({"step": f"修改後程式核對 {n}", "draft": draft, "program_notes": py_notes})
            log(f"修改後程式核對 {n}：{len(py_notes)} 條")
            if not py_notes or n == max_program_fixes:
                break
            draft = revise(draft, py_notes)
    draft, removed = drop_unsupported_sentences(draft, facts)
    insults = [sn for sn in sentences(draft) if INSULT_RE.search(sn)]       # 改了還在罵人：程式直接刪句
    for sn in insults:
        draft = draft.replace(sn, "", 1)
    removed += insults
    if removed:
        history.append({"step": "最後防線：程式刪掉含有編造數字的句子", "removed": removed})
        log(f"最後防線：程式刪掉 {len(removed)} 句含有事實外數字的句子")
    final = clean(to_traditional(draft))                             # 簡轉繁、統一特殊空白
    return {"version": RECAP_VERSION, "facts": facts, "final": final, "perspective": "neutral" if neutral else tid,
            "style": style, "final_program_notes": checks(final), "history": history,
            "calls": usage["calls"] - start["calls"], "tokens": usage["tokens"] - start["tokens"]}
