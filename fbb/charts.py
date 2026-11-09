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
