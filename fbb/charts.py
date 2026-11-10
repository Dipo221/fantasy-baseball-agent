"""圖表：對戰週每日得分與累計分差。數字全部來自 Python 事實，不經過 LLM。"""
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

ME, OPP, FILL = "#2b6cb0", "#c05621", "#f6e3da"


def use_cjk_font():
    for name in ("Noto Sans CJK TC", "Noto Sans TC", "Noto Sans CJK JP", "Microsoft JhengHei", "PingFang TC"):
        if any(name == f.name for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False


def fmt(x):
    return f"{x:g}"


def no_emoji(name):
    """圖表字型沒有表情符號（例如隊名「🚧in TSGH」），圖上先拿掉；戰報文字保留原名。"""
    return re.sub(r"[\U00010000-\U0010FFFF\u2600-\u27BF\uFE0F]", "", name).strip()


def matchup_chart(facts, path=None):
    use_cjk_font()
    facts = {**facts, "my_team": no_emoji(facts["my_team"]), "opponent": no_emoji(facts["opponent"])}
    rows = facts["daily"]
    x = range(len(rows))
    labels = [r["day"].replace("（", "\n").replace("）", "").replace("第 ", "第").replace(" 天", "天") for r in rows]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 8), sharex=True, gridspec_kw={"height_ratios": [1, 1.1]})
    w = 0.38
    b1 = a1.bar([i - w / 2 for i in x], [r["my_points"] for r in rows], w, color=ME, label=f"{facts['my_team']}（我方）")
    b2 = a1.bar([i + w / 2 for i in x], [r["opp_points"] for r in rows], w, color=OPP, label=facts["opponent"])
    for bars in (b1, b2):
        a1.bar_label(bars, labels=[fmt(b.get_height()) for b in bars], fontsize=9, padding=2)
    a1.set_ylabel("單日得分")
    a1.legend(frameon=False, loc="upper left")
    a1.set_ylim(min(0, min(r["my_points"] for r in rows), min(r["opp_points"] for r in rows)) * 1.15,
                max(max(r["my_points"] for r in rows), max(r["opp_points"] for r in rows)) * 1.15)

    cum = [r["cumulative_margin"] for r in rows]
    a2.axhline(0, color="#555", lw=1)
    a2.fill_between(x, cum, 0, color=FILL)
    a2.plot(x, cum, color=ME, lw=2.2, marker="o")
    span = max(10, max(abs(c) for c in cum))
    for i, c in enumerate(cum):
        a2.annotate(("+" if c > 0 else "") + fmt(c), (i, c), textcoords="offset points",
                    xytext=(0, 10 if c >= 0 else -18), ha="center", fontsize=10,
                    fontweight="bold" if i == len(cum) - 1 else None)
    a2.set_ylim(-span * 1.35, span * 1.35)
    a2.set_ylabel("累計分差（我方 − 對手）")
    a2.set_xticks(list(x), labels, fontsize=9)
    for a in (a1, a2):
        a.spines[["top", "right"]].set_visible(False)
    fs = facts["final_score"]
    fig.suptitle(f"第 {facts['week']} 週（{facts['stage']}）每日得分與累計分差｜最終 {fmt(fs['my'])} : {fmt(fs['opp'])}",
                 fontsize=14)
    fig.text(0.99, 0.005, "資料：ESPN Fantasy API（依聯盟計分規則以 Python 重算）", ha="right", fontsize=8, color="#777")
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    return fig


def player_trend_chart(name, weekly, path=None):
    """球員每週 Fantasy 分數（長條）＋ 近 4 個有出賽週的平均（折線）。沒出賽的週也留位置並標「未出賽」，
    不然受傷缺陣的那幾週會被擠掉，看起來像連續出賽。weekly：[(週一日期, 分數)]。"""
    import datetime as dt
    use_cjk_font()
    if not weekly:
        return None
    got = dict(weekly)
    first, last = dt.date.fromisoformat(weekly[0][0]), dt.date.fromisoformat(weekly[-1][0])
    mondays = [str(first + dt.timedelta(weeks=i)) for i in range((last - first).days // 7 + 1)]
    labels = [f"{int(d[5:7])}/{int(d[8:])}" for d in mondays]
    pts = [got.get(d) for d in mondays]
    played = [v for v in pts if v is not None]
    avg, seen = [], []
    for v in pts:
        if v is not None:
            seen.append(v)
        avg.append(sum(seen[-4:]) / len(seen[-4:]) if seen and v is not None else None)
    fig, ax = plt.subplots(figsize=(11, 4.2))
    xs = [i for i, v in enumerate(pts) if v is not None]
    ax.bar(xs, [pts[i] for i in xs], color=[ME if pts[i] >= 0 else OPP for i in xs], alpha=0.85, label="單週分數")
    ax.plot(xs, [avg[i] for i in xs], color="#222", lw=2, label="近 4 個出賽週平均")
    top = max(played) if played else 1
    for i, v in enumerate(pts):
        if v is None:
            ax.text(i, top * 0.04, "未出賽", ha="center", va="bottom", rotation=90, fontsize=8, color="#999")
    ax.axhline(0, color="#555", lw=0.8)
    step = max(1, len(labels) // 13)
    ax.set_xticks(range(0, len(labels), step), labels[::step], fontsize=9)
    ax.set_ylabel("Fantasy 分數（聯盟規則）")
    ax.set_title(f"{no_emoji(name)}：每週 Fantasy 分數（週一開始的那週）", fontsize=13)
    ax.legend(frameon=False, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    fig.text(0.99, 0.01, "資料：MLB Stats API 逐場紀錄，依聯盟計分規則以 Python 計算", ha="right", fontsize=8, color="#777")
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    return fig
