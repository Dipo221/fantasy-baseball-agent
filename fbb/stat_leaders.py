"""MLB 真實數據排行（agent 工具 stat_leaders）：打擊率、OPS、ERA、WHIP、全壘打…，球員或聯盟各隊。全部由 Python 算。

2026-11-27 其他模型扮演聯盟成員想的問題：「這季誰的 OPS 最高」「我隊的打擊率排名在聯盟第幾」「哪隊的防守失誤最多」
「xERA 跟 ERA 落差最大的是誰」——以前只有聯盟積分，這些都答不出來。

- 球員：MLB 逐場紀錄快照（data/season2026/mlb_logs.json.gz，聯盟出現過的球員＋Statcast 規定打席／局數的球員，共 730 位），
  比率類（打擊率、ERA…）要達到門檻才排（打者 300 打席、投手 100 局；後援看救援、中繼不設門檻）。
- 隊伍：只算「放在先發欄位那天」的成績（板凳、傷兵名單不算），和比分一樣；12 隊都列出來。
- Statcast（wOBA、xwOBA、xBA、xSLG、xERA）：Baseball Savant 排行榜 CSV，只有達到 Savant 門檻的球員；可以比 2025 → 2026 進步多少。
  Barrel%、擊球初速這類沒有存。
"""
from functools import lru_cache

from .constants import BENCH_SLOTS
from .data import load_season
from .session import my_team

MIN_PA, MIN_OUTS = 300, 300            # 比率類門檻：打者 300 打席、投手 100 局（300 個出局數）

# 名稱 → (中文, 打者／投手, 怎麼算, 越高越好?, 是不是比率)
H = lambda s, k: s.get(k, 0)


def _ab(s): return H(s, 0)
def _tb(s): return H(s, 1) + H(s, 3) + 2 * H(s, 4) + 3 * H(s, 5)
def _obp_den(s): return H(s, 0) + H(s, 10) + H(s, 1001) + H(s, 1002)
def _ip(s): return H(s, 34) / 3


STATS = {
    "AVG": ("打擊率", "打者", lambda s: H(s, 1) / _ab(s) if _ab(s) else None, True, True),
    "OBP": ("上壘率", "打者", lambda s: (H(s, 1) + H(s, 10) + H(s, 1001)) / _obp_den(s) if _obp_den(s) else None, True, True),
    "SLG": ("長打率", "打者", lambda s: _tb(s) / _ab(s) if _ab(s) else None, True, True),
    "OPS": ("整體攻擊指數 OPS", "打者", lambda s: ((H(s, 1) + H(s, 10) + H(s, 1001)) / _obp_den(s) + _tb(s) / _ab(s))
            if _ab(s) and _obp_den(s) else None, True, True),
    "HR": ("全壘打", "打者", lambda s: H(s, 5), True, False),
    "RBI": ("打點", "打者", lambda s: H(s, 21), True, False),
    "R": ("得分", "打者", lambda s: H(s, 20), True, False),
    "H": ("安打", "打者", lambda s: H(s, 1), True, False),
    "BB": ("保送", "打者", lambda s: H(s, 10), True, False),
    "SB": ("盜壘", "打者", lambda s: H(s, 23), True, False),
    "SO": ("打者被三振", "打者", lambda s: H(s, 27), True, False),
    "E": ("守備失誤", "打者", lambda s: H(s, 72), True, False),
    "ERA": ("防禦率", "投手", lambda s: 9 * H(s, 45) / _ip(s) if H(s, 34) else None, False, True),
    "WHIP": ("每局被上壘率 WHIP", "投手", lambda s: (H(s, 37) + H(s, 39)) / _ip(s) if H(s, 34) else None, False, True),
    "K9": ("每九局三振", "投手", lambda s: 9 * H(s, 48) / _ip(s) if H(s, 34) else None, True, True),
    "K": ("投手三振", "投手", lambda s: H(s, 48), True, False),
    "W": ("勝投", "投手", lambda s: H(s, 53), True, False),
    "SV": ("救援成功", "投手", lambda s: H(s, 57), True, False),
    "HLD": ("中繼成功", "投手", lambda s: H(s, 60), True, False),
    "QS": ("優質先發", "投手", lambda s: H(s, 63), True, False),
    "IP": ("投球局數", "投手", lambda s: _ip(s), True, False),
    "HRA": ("被全壘打", "投手", lambda s: H(s, 46), True, False),
}
ALIASES = {"打擊率": "AVG", "ba": "AVG", "上壘率": "OBP", "長打率": "SLG", "全壘打": "HR", "打點": "RBI", "得分": "R", "安打": "H",
           "保送": "BB", "盜壘": "SB", "三振（打者）": "SO", "打者三振": "SO", "被三振": "SO", "失誤": "E", "守備失誤": "E",
           "防禦率": "ERA", "whip": "WHIP", "每九局三振": "K9", "k/9": "K9", "三振": "K", "投手三振": "K", "勝投": "W", "勝場": "W",
           "救援": "SV", "救援成功": "SV", "中繼": "HLD", "中繼成功": "HLD", "優質先發": "QS", "局數": "IP", "投球局數": "IP",
           "被全壘打": "HRA"}
# Statcast（Savant 排行榜 CSV 的欄位）：(中文, 打者／投手, 欄位, 越高越好?)
STATCAST = {"WOBA": ("wOBA（加權上壘率）", "打者", "woba", True), "XWOBA": ("xwOBA（預期加權上壘率）", "打者", "est_woba", True),
            "XBA": ("xBA（預期打擊率）", "打者", "est_ba", True), "XSLG": ("xSLG（預期長打率）", "打者", "est_slg", True),
            "XERA": ("xERA（預期防禦率）", "投手", "xera", False),
            "ERA-XERA": ("ERA 減 xERA（正＝實際比預期差、運氣不好）", "投手", "era_minus_xera", True),
            "WOBA-XWOBA": ("wOBA 減 xwOBA（打者：負＝實際比預期差、運氣不好）", "打者", "woba_minus_xwoba", True)}
NOT_STORED = ("barrel", "barrel%", "強擊球", "擊球初速", "exit velocity", "launch angle", "仰角", "轉速", "spin", "sprint", "衝刺")


def _key(stat):
    s = str(stat).strip()
    low = s.lower().replace(" ", "")
    if low.upper() in STATS:
        return "mlb", low.upper()
    if s in ALIASES or low in ALIASES:
        return "mlb", ALIASES.get(s) or ALIASES[low]
    up = low.upper().replace("−", "-").replace("–", "-")
    if up in STATCAST:
        return "statcast", up
    if up in ("XERA-ERA",):
        return "statcast", "ERA-XERA"
    return None, None


def _fmt(key, v):
    if v is None:
        return "—"
    if key in ("AVG", "OBP", "SLG", "OPS"):
        return f"{v:.3f}".lstrip("0") if v < 1 else f"{v:.3f}"
    if key in ("ERA", "WHIP", "K9"):
        return f"{v:.2f}"
    if key == "IP":
        whole = int(v + 1e-9)
        return f"{whole}.{round((v - whole) * 3)}"
    return f"{v:g}"


def _add(total, stats):
    for k, v in stats.items():
        total[k] = total.get(k, 0) + v


@lru_cache(maxsize=1)
def _player_totals():
    from .players import _snapshot
    players, _ = _snapshot()
    out = {}
    for mid, p in players.items():
        t = {}
        for st in p["logs"].values():
            _add(t, st)
        out[mid] = t
    return out


@lru_cache(maxsize=1)
def _team_totals():
    """{隊伍: {"打者": 合計, "投手": 合計}}：只算放在先發欄位那天的 MLB 成績（和比分一樣）。"""
    from .players import _snapshot
    season = load_season()
    players, e2m = _snapshot()
    out = {t: {"打者": {}, "投手": {}} for t in season.teams}
    for sp, d in season.days.items():
        for tid, rows in d["teams"].items():
            for row in rows:
                mid = e2m.get(row[0])
                if row[1] in BENCH_SLOTS or mid not in players:
                    continue
                st = players[mid]["logs"].get(d["date"])
                if st:
                    _add(out[tid]["投手" if row[1] in (13, 14, 15) else "打者"], st)
    return out


def _owner(mid):
    from .players import _owner_map
    return _owner_map().get(mid, "自由球員")


def stat_leaders(stat, scope="players", order=None, year=2026, top=10):
    """stat：AVG、OBP、SLG、OPS、HR、ERA、WHIP、K…（中文也可以）或 Statcast 的 wOBA、xwOBA、xBA、xSLG、xERA、ERA-xERA、wOBA-xwOBA。
    scope：players（MLB 球員排行）或 teams（聯盟 12 隊，只算放先發那天）。order：high／low（預設照這項數據「好」的方向）。
    Statcast 可以填 year=2025 或 2026；scope="improvement" → 2025 到 2026 進步最多。"""
    if any(w in str(stat).lower() for w in NOT_STORED):
        return {"ok": False, "error": f"沒有「{stat}」的資料（Barrel%、擊球初速、仰角、轉速、衝刺速度這類沒有存）；"
                                      "有的是：打擊率、上壘率、長打率、OPS、全壘打、打點、盜壘、守備失誤、防禦率、WHIP、三振、救援、中繼，"
                                      "以及 Statcast 的 wOBA、xwOBA、xBA、xSLG、xERA"}
    src, key = _key(stat)
    if src is None:
        return {"ok": False, "error": f"看不懂數據「{stat}」。可以用：{'、'.join(STATS)}；Statcast：{'、'.join(STATCAST)}"}
    if src == "statcast":
        return _statcast(key, scope, order, year, top)
    name, kind, fn, high_good, rate = STATS[key]
    desc = order == "high" if order in ("high", "low") else high_good
    season = load_season()
    if scope == "teams":
        rows = []
        for tid, tot in _team_totals().items():
            v = fn(tot[kind])
            rows.append((v, tid))
        rows.sort(key=lambda r: (r[0] is None, -(r[0] or 0) if desc else (r[0] or 0)))
        me = my_team()
        lines = [f"第 {i} 名 {season.team_name(t)}{'（你）' if t == me else ''}：{name} {_fmt(key, v)}" for i, (v, t) in enumerate(rows, 1)]
        my_rank = next(i for i, (_, t) in enumerate(rows, 1) if t == me)
        return {"ok": True, "stat": name, "scope": "聯盟 12 隊", "ranking_lines": lines,
                "your_team": f"你的隊伍（{season.team_name(me)}）{name} {_fmt(key, rows[my_rank - 1][0])}，全聯盟第 {my_rank}"
                             + ("（排序：越高越前面）" if desc else "（排序：越低越前面）"),
                "note": f"只算球員放在先發欄位那天的 MLB 實際成績（板凳、傷兵名單不算），範圍是整個 Fantasy 球季（含季後賽那幾週）。"
                        f"{'守備失誤只算打者（ESPN 只扣打者的失誤）。' if key == 'E' else ''}"}
    from .players import _snapshot
    players, _ = _snapshot()
    rows = []
    for mid, tot in _player_totals().items():
        if (kind == "投手") != bool(players[mid]["pitcher"]):
            continue
        if rate and (tot.get(16, 0) < MIN_PA if kind == "打者" else tot.get(34, 0) < MIN_OUTS):
            continue
        v = fn(tot)
        if v is None or (not rate and v == 0):
            continue
        rows.append((v, mid, tot))
    rows.sort(key=lambda r: -r[0] if desc else r[0])
    lines = []
    for i, (v, mid, tot) in enumerate(rows[:top], 1):
        extra = f"{tot.get(16, 0)} 打席" if kind == "打者" else f"{_fmt('IP', _ip(tot))} 局"
        lines.append(f"第 {i} 名 {players[mid]['name']}：{name} {_fmt(key, v)}（{extra}），{_owner(mid)}")
    return {"ok": True, "stat": name, "scope": f"MLB 球員（{kind}）", "ranking_lines": lines,
            "qualified_note": (f"比率類只排達到門檻的球員（打者 {MIN_PA} 打席、投手 {MIN_OUTS // 3} 局），共 {len(rows)} 位" if rate
                               else f"共 {len(rows)} 位有紀錄"),
            "note": "2026 MLB 實際比賽（例行賽）。範圍：2026 有被聯盟任一隊放進名單過的球員＋Statcast 規定打席／局數的球員；"
                    "球員後面是球季結束時在聯盟哪一隊。排序是" + ("越高越前面" if desc else "越低越前面")}


def _statcast(key, scope, order, year, top):
    from .statcast import expected_stats
    name, kind, col, high_good = STATCAST[key]
    desc = order == "high" if order in ("high", "low") else high_good
    who = "batter" if kind == "打者" else "pitcher"

    def table(y):
        if int(y) not in (2025, 2026):
            raise ValueError("Statcast 只有 2025、2026 兩年")
        df = expected_stats(int(y), who).copy()
        df["era_minus_xera"] = df["era"].astype(float) - df["xera"].astype(float) if "xera" in df else None
        df["woba_minus_xwoba"] = df["woba"].astype(float) - df["est_woba"].astype(float)
        return df

    label = lambda r: r["name"]

    fmtv = (lambda v: f"{v:+.2f}" if key == "ERA-XERA" else f"{v:.2f}") if kind == "投手" and key in ("XERA", "ERA-XERA") \
        else (lambda v: f"{v:+.3f}" if "-" in key else f"{v:.3f}")
    if scope == "improvement":
        a, b = table(2025), table(2026)
        m = b.merge(a[["player_id", col]], on="player_id", suffixes=("", "_2025"))
        m["change"] = m[col].astype(float) - m[f"{col}_2025"].astype(float)
        better_up = high_good
        m = m.sort_values("change", ascending=not (better_up if order is None else order == "high"))
        lines = [f"第 {i} 名 {label(r)}：{name} 2025 {fmtv(float(r[f'{col}_2025']))} → 2026 {fmtv(float(r[col]))}"
                 f"（{'+' if r['change'] >= 0 else ''}{r['change']:.3f}）" for i, (_, r) in enumerate(m.head(top).iterrows(), 1)]
        return {"ok": True, "stat": name, "scope": "2025 → 2026 變化（兩年都達到 Savant 門檻的球員）", "ranking_lines": lines,
                "note": f"共 {len(m)} 位兩年都有資料；" + ("數字越高越好" if high_good else "數字越低越好") + "，排序是「變好最多」在前"}
    df = table(year).sort_values(col, ascending=not desc)
    lines = [f"第 {i} 名 {label(r)}：{name} {fmtv(float(r[col]))}（{int(r['pa'])} 打席／對戰人次）"
             for i, (_, r) in enumerate(df.head(top).iterrows(), 1)]
    return {"ok": True, "stat": name, "scope": f"{year} Statcast（{kind}，達到 Savant 門檻）", "ranking_lines": lines,
            "note": f"Baseball Savant 排行榜，共 {len(df)} 位。排序是" + ("越高越前面" if desc else "越低越前面")}
