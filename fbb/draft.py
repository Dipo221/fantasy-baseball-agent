"""競標選秀回顧（這個聯盟是 AUCTION，每隊 $280）。全部由 Python 計算。

- 預期分數：用全聯盟 276 筆成交，擬合「分數 = a + b × √價格」（比過直線、log，√價格的 R² 最高，但也只有 0.13：
  成交價只能解釋一成多的分數差異，受傷、爆發讓競標很像在賭）。
- 超值分數 = 整季實際分數 − 這個價錢的預期分數。
- 替原隊拿的分數：球員留在「買下他的隊伍」、而且放先發欄位時拿的分數（看有沒有留得住、用得好）。
- 頭像：MLB 官方圖片，執行時下載、裁成圓形，暫存在 cache_raw/headshots/（不上傳 GitHub）。
"""
import base64
import io
import json
from functools import lru_cache

import numpy as np

from .constants import BENCH_SLOTS
from .data import DATA, load_season
from .moves import _daily_points
from .players import _snapshot


@lru_cache(maxsize=1)
def picks():
    season = load_season()
    players, e2m = _snapshot()
    pts = _daily_points()
    raw = json.loads((DATA / "draft.json").read_text(encoding="utf-8"))
    # 每位被選的球員，從開季起連續待在買下他的隊伍幾天、放先發拿了幾分
    out = []
    for d in raw:
        mid = e2m.get(d["espn_id"])
        season_pts = round(sum(pts[mid].values()), 1) if mid in pts else 0.0
        games = len(pts[mid]) if mid in pts else 0
        kept, counted, sp = 0, 0.0, min(season.days)
        while sp in season.days:
            row = next((r for r in season.days[sp]["teams"].get(d["team"], []) if r[0] == d["espn_id"]), None)
            if row is None:
                break
            kept += 1
            if row[1] not in BENCH_SLOTS:
                counted += row[2]
            sp += 1
        out.append({**d, "team_name": season.team_name(d["team"]), "mlb_id": mid,
                    "pitcher": players[mid]["pitcher"] if mid in players else None,
                    "season_points": season_pts, "games": games, "days_kept": kept,
                    "kept_all_season": sp > max(season.days), "points_for_team": round(counted, 1)})
    a, b = _fit(out)
    for p in out:
        p["expected_points"] = round(float(a + b * np.sqrt(p["price"])), 1)
        p["value"] = round(float(p["season_points"] - p["expected_points"]), 1)
    return out


def _fit(rows):
    x = np.sqrt([r["price"] for r in rows])
    y = np.array([r["season_points"] for r in rows])
    b, a = np.polyfit(x, y, 1)
    return float(a), float(b)


def trend():
    """趨勢線參數與解釋力。"""
    rows = picks()
    a, b = _fit(rows)
    y = np.array([r["season_points"] for r in rows])
    pred = np.array([r["expected_points"] for r in rows])
    r2 = 1 - ((y - pred) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    return {"a": a, "b": b, "r2": round(float(r2), 3)}


def team_summary(team_id):
    """一隊的競標成績（Python 寫好的摘要）。"""
    season = load_season()
    mine = [p for p in picks() if p["team"] == team_id]
    league = {}
    for p in picks():
        league[p["team"]] = league.get(p["team"], 0) + p["value"]
    rank = sorted(league, key=lambda t: -league[t]).index(team_id) + 1
    best = max(mine, key=lambda p: p["value"])
    worst = min(mine, key=lambda p: p["value"])
    kept = sum(p["kept_all_season"] for p in mine)
    fmt = lambda x: f"{x:g}"
    return "\n".join([
        f"**{season.team_name(team_id)}**：花 ${sum(p['price'] for p in mine)} 買 {len(mine)} 位，整季合計 {fmt(round(sum(p['season_points'] for p in mine), 1))} 分，"
        f"超值分數合計 {round(league[team_id], 1):+g}（全聯盟第 {rank}）。",
        f"- 最超值：{best['player']}（${best['price']}，{fmt(best['season_points'])} 分，比這價錢的預期 {best['value']:+g}）",
        f"- 最虧：{worst['player']}（${worst['price']}，{fmt(worst['season_points'])} 分，比預期 {worst['value']:+g}）",
        f"- 留到球季結束的有 {kept}/{len(mine)} 位；選來的人留在隊上、放先發時替這隊拿了 {fmt(round(sum(p['points_for_team'] for p in mine), 1))} 分",
    ])


HEADSHOT_URL = ("https://img.mlbstatic.com/mlb-photos/image/upload/d_people:generic:headshot:67:current.png/"
                "w_120,q_auto:best/v1/people/{}/headshot/67/current")


def headshot_data_uri(mlb_id, size=120):
    """MLB 官方頭像 → 裁成圓形 → data URI（Plotly 可以直接放）。下載過的暫存在 cache_raw/headshots/。"""
    import httpx
    from PIL import Image, ImageDraw
    cache = DATA.parent.parent / "cache_raw" / "headshots"
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f"{mlb_id}_circle.png"
    if not path.exists():
        r = httpx.get(HEADSHOT_URL.format(mlb_id), timeout=20, follow_redirects=True)
        r.raise_for_status()
        img = Image.open(io.BytesIO(r.content)).convert("RGBA")
        side = min(img.size)
        img = img.crop(((img.width - side) // 2, 0, (img.width + side) // 2, side)).resize((size, size))
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        img.putalpha(mask)
        ring = ImageDraw.Draw(img)
        ring.ellipse((1, 1, size - 2, size - 2), outline=(255, 255, 255, 255), width=4)
        img.save(path)
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def draft_board_markdown(team_id):
    """選秀板：這隊 23 位，依成交價排序。"""
    rows = sorted((p for p in picks() if p["team"] == team_id), key=lambda p: -p["price"])
    out = ["| 成交價 | 球員 | 整季分數 | 這價錢預期 | 超值 | 留在隊上 | 替這隊先發拿 |", "|---|---|---|---|---|---|---|"]
    for p in rows:
        kept = "整季" if p["kept_all_season"] else f"{p['days_kept']} 天"
        out.append(f"| ${p['price']} | {p['player']} | {p['season_points']:g} | {p['expected_points']:g} | {p['value']:+g} | {kept} | {p['points_for_team']:g} |")
    return "\n".join(out)


def league_draft_table_markdown():
    """各隊競標成績：超值分數合計，和最終名次並列（看競標做得好是不是真的會贏）。"""
    season = load_season()
    agg = {}
    for p in picks():
        a = agg.setdefault(p["team"], {"value": 0.0, "points": 0.0, "for_team": 0.0})
        a["value"] += p["value"]
        a["points"] += p["season_points"]
        a["for_team"] += p["points_for_team"]
    out = ["| 競標排名 | 隊伍 | 超值分數合計 | 選來的人整季合計 | 替原隊先發拿 | 最終名次 |", "|---|---|---|---|---|---|"]
    for i, (t, a) in enumerate(sorted(agg.items(), key=lambda kv: -kv[1]["value"]), 1):
        out.append(f"| {i} | {season.team_name(t)} | {a['value']:+.1f} | {a['points']:.1f} | {a['for_team']:.1f} | 第 {season.teams[t]['final_rank']} |")
    return "\n".join(out)


@lru_cache(maxsize=1)
def score_sources():
    """每隊例行賽先發分數，依「這位球員是怎麼來的」拆成：競標、撿人（自由球員／waiver）、交易。
    一位球員每次加入一隊算一段「待在隊上的期間」：開季第一天就在、而且是這隊競標買的 → 競標；
    加入那天剛好是一筆交易的生效日、他在交易裡被換到這隊 → 交易；其他 → 撿人。
    回傳 {隊伍 id: {"競標": 分, "撿人": 分, "交易": 分}}。"""
    from .moves import league_trades
    season = load_season()
    reg_weeks = season.league["regular_season_weeks"]
    reg_sps = sorted(sp for sp, d in season.days.items() if d["week"] <= reg_weeks)
    first = reg_sps[0]
    drafted = {(p["team"], p["espn_id"]) for p in picks()}
    traded_in = set()
    for t in league_trades():
        sp = next(sp for sp, d in season.days.items() if d["date"] == t["date"])
        for name in t["a_got"]:
            traded_in.add((t["team_a"], name, sp))
        for name in t["a_gave"]:
            traded_in.add((t["team_b"], name, sp))
    out = {t: {"競標": 0.0, "撿人": 0.0, "交易": 0.0} for t in season.teams}
    source = {}                                           # (隊伍, 球員) → 目前這段期間的來源
    prev = {}
    for sp in reg_sps:
        for tid, rows in season.days[sp]["teams"].items():
            ids = {r[0] for r in rows}
            for pid, slot, pts, st in rows:
                if pid not in prev.get(tid, set()):          # 這一天才加入（或開季第一天）
                    name = season.player_name(pid)
                    if sp == first and (tid, pid) in drafted:
                        source[(tid, pid)] = "競標"
                    elif (tid, name, sp) in traded_in:
                        source[(tid, pid)] = "交易"
                    else:
                        source[(tid, pid)] = "撿人"
                if slot not in BENCH_SLOTS:
                    out[tid][source[(tid, pid)]] += pts
            prev[tid] = ids
    return {t: {k: round(v, 1) for k, v in s.items()} for t, s in out.items()}


def comeback_summary(team_id):
    """翻身摘要：競標排名 → 最終名次、分數來源比例（全部由 Python 算）。"""
    season = load_season()
    agg = {}
    for p in picks():
        agg[p["team"]] = agg.get(p["team"], 0) + p["value"]
    draft_rank = {t: i for i, t in enumerate(sorted(agg, key=lambda t: -agg[t]), 1)}
    jump = {t: draft_rank[t] - season.teams[t]["final_rank"] for t in season.teams}     # 正 = 往上翻身
    jump_rank = sorted(jump, key=lambda t: -jump[t]).index(team_id) + 1
    src = score_sources()
    share = {t: {k: v / sum(s.values()) for k, v in s.items()} for t, s in src.items()}
    rank_of = lambda kind: sorted(share, key=lambda t: -share[t][kind]).index(team_id) + 1
    j = jump[team_id]
    move = f"往上翻身 {j} 名" if j > 0 else f"往下掉 {-j} 名" if j < 0 else "名次不變"
    s = share[team_id]
    return "\n".join([
        f"**{season.team_name(team_id)}**：競標第 {draft_rank[team_id]} → 最終第 {season.teams[team_id]['final_rank']}（{move}，翻身幅度全聯盟第 {jump_rank}）。",
        f"- 例行賽先發分數來源：競標 {s['競標']:.0%}（全聯盟第 {rank_of('競標')} 高）、撿人 {s['撿人']:.0%}（第 {rank_of('撿人')} 高）、"
        f"交易 {s['交易']:.0%}（第 {rank_of('交易')} 高）",
    ])


TIERS = ((1, 1, "$1"), (2, 9, "$2～9"), (10, 29, "$10～29"), (30, 10 ** 6, "$30 以上"))
BUST, BOOM = 150, 400                     # 地雷：整季 < 150 分；大爆發：≥ 400 分


def tier_stats():
    """各價位 × 打者／投手：人數、中位數、地雷率、大爆發率、超值比例。"""
    out = []
    for lo, hi, label in TIERS:
        for kind, is_p in (("打者", False), ("投手", True)):
            g = [p for p in picks() if lo <= p["price"] <= hi and p["pitcher"] is is_p]
            if not g:
                continue
            pts = sorted(p["season_points"] for p in g)
            out.append({"tier": label, "kind": kind, "n": len(g), "median": float(np.median(pts)),
                        "bust_rate": sum(x < BUST for x in pts) / len(g), "boom_rate": sum(x >= BOOM for x in pts) / len(g),
                        "beat_expected": sum(p["value"] > 0 for p in g) / len(g)})
    return out


def tier_takeaways():
    """「錢該花在哪裡」：由數據挑出最明顯的幾點（Python 寫好的句子）。"""
    s = {(r["tier"], r["kind"]): r for r in tier_stats()}
    top = TIERS[-1][2]
    lines = []
    tp, th = s.get((top, "投手")), s.get((top, "打者"))
    if tp:
        lines.append(f"- **頂級投手最值得花大錢**：{top}的投手 {tp['boom_rate']:.0%} 拿到 {BOOM} 分以上、"
                     f"{tp['beat_expected']:.0%} 超出這價錢的預期")
    cheap_p = [r for r in tier_stats() if r["kind"] == "投手" and r["tier"] in ("$1", "$2～9")]
    if cheap_p:
        n = sum(r["n"] for r in cheap_p)
        bust = sum(r["bust_rate"] * r["n"] for r in cheap_p) / n
        lines.append(f"- **便宜投手是地雷區**：$9 以下的投手 {bust:.0%} 整季拿不到 {BUST} 分")
    if th:
        lines.append(f"- **貴的打者很穩但少超值**：{top}的打者地雷率 {th['bust_rate']:.0%}，但只有 {th['beat_expected']:.0%} 超出預期")
    best_h = max((r for r in tier_stats() if r["kind"] == "打者"), key=lambda r: r["beat_expected"])
    lines.append(f"- **打者的甜蜜點在 {best_h['tier']}**：{best_h['beat_expected']:.0%} 超出這價錢的預期（打者各價位最高）")
    return "\n".join(lines)


def _pick_line(p):
    """一位球員的競標結果（Python 寫好的一句）。"""
    kind = "投手" if p["pitcher"] else "打者" if p["pitcher"] is False else "球員"
    verdict = (f"比這價錢的預期多 {p['value']:g} 分（超值）" if p["value"] > 0 else f"比這價錢的預期少 {-p['value']:g} 分")
    stay = "留到球季結束" if p["kept_all_season"] else f"只待了 {p['days_kept']} 天"
    return (f"{p['player']}（{kind}）${p['price']}：整季 {p['season_points']:g} 分，這價錢預期 {p['expected_points']:g} 分，{verdict}；"
            f"{stay}，替 {p['team_name']} 拿了 {p['points_for_team']:g} 分")


def draft_review(team=None):
    """agent 工具：競標選秀回顧。team=None → 使用者的隊；team="all" → 全聯盟（最超值、最虧、最貴、各隊競標排名、價位結論）。
    11-27 模擬聯盟成員：「我選秀花最多錢的那個盤子是誰」「標最貴的前三隻盤不盤」「選秀最虧的一隻」都答不出來。"""
    from .moves import _team_id
    season = load_season()
    rows = picks()
    agg = {}
    for p in rows:
        agg[p["team"]] = agg.get(p["team"], 0) + p["value"]
    draft_rank = {t: i for i, t in enumerate(sorted(agg, key=lambda t: -agg[t]), 1)}
    tr = trend()
    note = (f"這個聯盟是競標選秀（每隊 ${season.league.get('auction_budget', 280)}）。預期分數＝用全聯盟 {len(rows)} 筆成交擬合「分數 = a + b × √價格」；"
            f"超值分數＝整季實際分數 − 這價錢的預期分數（正＝超值、負＝虧）。成交價只能解釋 {tr['r2']:.0%} 的分數差異，受傷、爆發讓競標很像在賭。"
            "整季分數是球員在 MLB 實際比賽依聯盟規則算的（不管在哪隊、有沒有放先發）")
    if str(team).strip().lower() in ("all", "league", "全聯盟"):
        by_value = sorted(rows, key=lambda p: -p["value"])
        return {"ok": True, "note": note,
                "best_values": [_pick_line(p) for p in by_value[:5]],
                "worst_values": [_pick_line(p) for p in by_value[-5:][::-1]],
                "most_expensive": [_pick_line(p) for p in sorted(rows, key=lambda p: -p["price"])[:5]],
                "team_draft_ranking": [f"第 {draft_rank[t]} 名 {season.team_name(t)}：超值分數合計 {agg[t]:+.1f}，"
                                       f"最終名次第 {season.teams[t]['final_rank']} 名" for t in sorted(agg, key=lambda t: draft_rank[t])],
                "price_tier_takeaways": tier_takeaways().replace("**", "").replace("- ", "").splitlines()}
    t = _team_id(team)
    mine = [p for p in rows if p["team"] == t]
    by_value = sorted(mine, key=lambda p: -p["value"])
    return {"ok": True, "team": season.team_name(t), "note": note,
            "summary": team_summary(t).replace("**", ""),
            "draft_rank_vs_final": comeback_summary(t).replace("**", ""),
            "most_expensive_3": [_pick_line(p) for p in sorted(mine, key=lambda p: -p["price"])[:3]],
            "best_values_3": [_pick_line(p) for p in by_value[:3]],
            "worst_values_3": [_pick_line(p) for p in by_value[-3:][::-1]],
            "all_picks_by_price": [f"{p['player']} ${p['price']}：{p['season_points']:g} 分（{p['value']:+g}）"
                                   for p in sorted(mine, key=lambda p: -p["price"])]}
