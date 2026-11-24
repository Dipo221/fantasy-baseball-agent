"""圖表：對戰週每日得分與累計分差。數字全部來自 Python 事實，不經過 LLM。"""
import functools
import re
import threading

import sys

import matplotlib

if "ipykernel" not in sys.modules:          # 伺服器（Gradio）／腳本不需要顯示視窗；notebook 裡要保留 inline 顯示，不能強制 Agg
    matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

ME, OPP, FILL = "#2b6cb0", "#c05621", "#f6e3da"


_PLOT_LOCK = threading.RLock()


def figure(fn):
    """網站版會有好幾個人同時畫圖：matplotlib 的 pyplot 不能多執行緒同時用，所以一次只畫一張（鎖住）；
    畫完從 pyplot 的清單移除（plt.close），不然伺服器開久了記憶體會一直長。關掉後 Gradio 一樣能把圖存成圖片顯示。
    在 Jupyter／Colab 裡不關，讓圖照常顯示在格子下方。"""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with _PLOT_LOCK:
            fig = fn(*args, **kwargs)
            if isinstance(fig, Figure) and "ipykernel" not in sys.modules:
                plt.close(fig)
        return fig
    return wrapper


def save_png(fig, path, dpi=130):
    """存成 PNG（網站的下載按鈕用）。存圖也會用到 matplotlib 的共用字型快取，一樣要鎖住。"""
    with _PLOT_LOCK:
        fig.savefig(path, dpi=dpi, bbox_inches="tight")
    return path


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


@figure
def matchup_chart(facts, path=None, neutral=False):
    use_cjk_font()
    facts = {**facts, "my_team": no_emoji(facts["my_team"]), "opponent": no_emoji(facts["opponent"])}
    rows = facts["daily"]
    x = range(len(rows))
    labels = [r["day"].replace("（", "\n").replace("）", "").replace("第 ", "第").replace(" 天", "天") for r in rows]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 8), sharex=True, gridspec_kw={"height_ratios": [1, 1.1]})
    w = 0.38
    b1 = a1.bar([i - w / 2 for i in x], [r["my_points"] for r in rows], w, color=ME, label=facts['my_team'] if neutral else f"{facts['my_team']}（我方）")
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
    a2.set_ylabel(f"累計分差（{facts['my_team']} − {facts['opponent']}）" if neutral else "累計分差（我方 − 對手）")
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


@figure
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


SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]      # dataviz 驗證過的分類色前 4 格（固定順序，跟著球員走）


def _weekly_grid(series):
    """多位球員對齊到同一組週一日期。series：[(名字, [(週一, 分數)])] → (週一清單, {名字: [分數或 None]})。"""
    import datetime as dt
    all_days = sorted({d for _, w in series for d, _ in w})
    first, last = dt.date.fromisoformat(all_days[0]), dt.date.fromisoformat(all_days[-1])
    mondays = [str(first + dt.timedelta(weeks=i)) for i in range((last - first).days // 7 + 1)]
    return mondays, {n: [dict(w).get(d) for d in mondays] for n, w in series}


def rolling_played(pts, k=4):
    """近 k 個「有出賽」週的平均；沒出賽的週回傳 None（線會斷開，不當成 0 分）。"""
    out, seen = [], []
    for v in pts:
        if v is not None:
            seen.append(v)
        out.append(round(sum(seen[-k:]) / len(seen[-k:]), 1) if v is not None else None)
    return out


@figure
def compare_trend_chart(series, path=None, note=""):
    """2～4 位球員的得分比較：上＝累計總分（看誰在什麼時候超前），下＝近 4 個出賽週平均（看誰手感熱）。
    沒出賽的週：累計線持平、平均線斷開。series：[(名字, [(週一, 分數)])]。"""
    use_cjk_font()
    mondays, grid = _weekly_grid(series)
    labels = [f"{int(d[5:7])}/{int(d[8:])}" for d in mondays]
    xs = list(range(len(mondays)))
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7.2), sharex=True, gridspec_kw={"height_ratios": [1.15, 1]})
    ends = []                                                     # 線尾直接標名字＋總分（顏色以外的辨識方式）
    for i, (name, _) in enumerate(series):
        color, short = SERIES[i], no_emoji(name)
        cum, total = [], 0.0
        for v in grid[name]:
            total += v or 0
            cum.append(total)
        ax1.plot(xs, cum, color=color, lw=2, label=short)
        ends.append([cum[-1], cum[-1], f"{short} {total:g}"])
        avg = rolling_played(grid[name])
        ax2.plot(xs, [float("nan") if a is None else a for a in avg], color=color, lw=2, marker="o", ms=4, label=short)
    top = max(e[0] for e in ends) or 1
    gap = top * 0.06                                              # 名字太近就往上下推開，避免重疊
    ends.sort(key=lambda e: e[0])
    for a, b in zip(ends, ends[1:]):
        if b[1] - a[1] < gap:
            b[1] = a[1] + gap
    for y, ylab, text in ends:
        ax1.annotate(text, (xs[-1], y), xytext=(xs[-1] + 0.4, ylab), textcoords="data", va="center", fontsize=9,
                     color="#333", annotation_clip=False)
    ax1.set_title("累計 Fantasy 分數（線持平＝那週沒出賽）", fontsize=11, loc="left")
    ax2.set_title("近 4 個出賽週的平均分數（看手感；線斷開＝那週沒出賽）", fontsize=11, loc="left")
    for ax in (ax1, ax2):
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", color="#e6e6e6", lw=0.8)
        ax.set_axisbelow(True)
    ax2.axhline(0, color="#999", lw=0.8)
    ax1.legend(frameon=False, loc="upper left")
    step = max(1, len(labels) // 13)
    ax2.set_xticks(range(0, len(labels), step), labels[::step], fontsize=9)
    ax1.margins(x=0.02)
    fig.subplots_adjust(right=0.86)
    names = "、".join(no_emoji(n) for n, _ in series)
    fig.suptitle(f"{names}：每週 Fantasy 分數比較（週一開始的那週）", fontsize=13)
    foot = "資料：MLB Stats API 逐場紀錄，依聯盟計分規則以 Python 計算" + (f"｜{note}" if note else "")
    fig.text(0.99, 0.005, foot, ha="right", fontsize=8, color="#777")
    fig.tight_layout(rect=(0, 0.02, 0.93, 1))
    if path:
        fig.savefig(path, dpi=130)
    return fig


@figure
def standings_bump_chart(highlight_id, path=None):
    """聯盟排名走勢（例行賽每週排名）。選到的隊伍用強調色，其他隊灰色；前 6 名區域淡色底＋門檻線。
    排名規則照 ESPN 這個聯盟的設定（勝率 → 彼此對戰成績 → 總得分），見 fbb/standings.py。"""
    from .data import load_season
    from .standings import rank_history, standings_after
    use_cjk_font()
    season = load_season()
    hist = rank_history()
    weeks = list(range(1, len(next(iter(hist.values()))) + 1))
    n_teams = len(hist)
    cut = season.league["playoff_team_count"]
    fig, ax = plt.subplots(figsize=(12, 6.6))
    ax.axhspan(0.5, cut + 0.5, color="#eef5ee", zorder=0)
    ax.axhline(cut + 0.5, color="#8aa98a", lw=1, ls="--", zorder=1)
    ax.text(weeks[0] - 0.3, cut + 0.5, f"季後賽門檻（前 {cut} 名）", va="bottom", ha="left", fontsize=9, color="#5c7a5c")
    final = {r["team_id"]: r for r in standings_after(weeks[-1])}
    for tid, ranks in hist.items():
        if tid == highlight_id:
            continue
        ax.plot(weeks, ranks, color="#c4c4c4", lw=1.2, zorder=2)
        ax.text(weeks[-1] + 0.25, ranks[-1], no_emoji(season.team_name(tid)), va="center", fontsize=8.5, color="#8a8a8a")
    ranks = hist[highlight_id]
    ax.plot(weeks, ranks, color=ME, lw=2.6, marker="o", ms=5, zorder=4)
    # 標籤位置避開線條：第 1 週放左邊；最高排名放上方、最低排名放下方；最後一週併進右邊的隊名
    best_i, worst_i = ranks.index(min(ranks)), ranks.index(max(ranks))
    labels = {0: ("left", f"第{ranks[0]}")}
    if best_i not in (0, len(ranks) - 1):
        labels[best_i] = ("above", f"最高第{ranks[best_i]}")
    if worst_i not in (0, len(ranks) - 1):
        labels[worst_i] = ("below", f"最低第{ranks[worst_i]}")
    offsets = {"left": ((-9, 0), "right", "center"), "above": ((0, 9), "center", "bottom"), "below": ((0, -9), "center", "top")}
    for i, (where, text) in labels.items():
        (dx, dy), ha, va = offsets[where]
        ax.annotate(text, (weeks[i], ranks[i]), textcoords="offset points", xytext=(dx, dy), ha=ha, va=va,
                    fontsize=9, color="#222", zorder=5)
    r = final[highlight_id]
    ax.text(weeks[-1] + 0.25, ranks[-1], f"第{ranks[-1]} {no_emoji(season.team_name(highlight_id))}（{r['wins']}-{r['losses']}-{r['ties']}）",
            va="center", fontsize=10, fontweight="bold", color="#222")
    ax.set_ylim(n_teams + 0.6, 0.4)
    ax.set_yticks(range(1, n_teams + 1), [f"第 {i} 名" for i in range(1, n_teams + 1)], fontsize=9)
    ax.set_xlim(weeks[0] - 0.4, weeks[-1] + 4.2)
    ax.set_xticks(weeks, [f"{w}" for w in weeks], fontsize=9)
    ax.set_xlabel("例行賽第幾週（每週結束後的排名）")
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    playoff_weeks = sum(x <= cut for x in ranks)
    ax.set_title(f"{no_emoji(season.team_name(highlight_id))}：{season.league['season']} 例行賽排名走勢"
                 f"｜最高第 {min(ranks)}、最低第 {max(ranks)}、{playoff_weeks}/{len(ranks)} 週在季後賽區", fontsize=13)
    ax.set_xlim(weeks[0] - 1.1, weeks[-1] + 4.6)
    fig.text(0.01, 0.01, "排名：勝率 → 彼此對戰 → 總得分（ESPN 設定），最終與 ESPN 種子一致", ha="left", fontsize=8, color="#777")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    if path:
        fig.savefig(path, dpi=130)
    return fig


@figure
def standings_animation(highlight_id, path, frames_per_week=6, dpi=90, hold_frames=24):
    """排名走勢動畫（GIF）：線條逐週往右延伸，隊名跟著線頭上下滑動（週與週之間補過渡畫面），左上角大字顯示第幾週。
    選到的隊伍用強調色，其他隊灰色。回傳 GIF 路徑。"""
    from matplotlib.animation import FuncAnimation, PillowWriter

    from .data import load_season
    from .standings import rank_history, standings_after
    use_cjk_font()
    season = load_season()
    hist = rank_history()
    n_weeks = len(next(iter(hist.values())))
    n_teams = len(hist)
    cut = season.league["playoff_team_count"]
    records = {w: {r["team_id"]: r for r in standings_after(w)} for w in range(1, n_weeks + 1)}
    order = [t for t in hist if t != highlight_id] + [highlight_id]          # 選到的隊伍畫在最上層

    fig, ax = plt.subplots(figsize=(12, 6.6))
    ax.axhspan(0.5, cut + 0.5, color="#eef5ee", zorder=0)
    ax.axhline(cut + 0.5, color="#8aa98a", lw=1, ls="--", zorder=1)
    ax.text(0.2, cut + 0.5, f"季後賽門檻（前 {cut} 名）", va="bottom", ha="left", fontsize=9, color="#5c7a5c")
    ax.set_ylim(n_teams + 0.6, 0.4)
    ax.set_yticks(range(1, n_teams + 1), [f"第 {i} 名" for i in range(1, n_teams + 1)], fontsize=9)
    ax.set_xlim(0.6, n_weeks + 5.2)
    ax.set_xticks(range(1, n_weeks + 1), [str(w) for w in range(1, n_weeks + 1)], fontsize=9)
    ax.set_xlabel("例行賽第幾週")
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.set_title(f"{season.league['season']} 例行賽排名走勢（{no_emoji(season.team_name(highlight_id))} 以藍色標示）",
                 fontsize=13, loc="left")
    week_text = fig.text(0.985, 0.955, "", ha="right", va="center", fontsize=20, color="#888888", fontweight="bold")
    lines, heads, names = {}, {}, {}
    for t in order:
        me = t == highlight_id
        lines[t], = ax.plot([], [], color=ME if me else "#c4c4c4", lw=2.6 if me else 1.2, zorder=4 if me else 2)
        heads[t], = ax.plot([], [], "o", color=ME if me else "#b0b0b0", ms=6 if me else 3.5, zorder=5 if me else 3)
        names[t] = ax.text(0, 0, "", va="center", fontsize=10 if me else 8.5, color="#222" if me else "#8a8a8a",
                           fontweight="bold" if me else None, zorder=6)
    fig.text(0.01, 0.01, "排名：勝率 → 彼此對戰 → 總得分（ESPN 設定）", ha="left", fontsize=8, color="#777")
    fig.tight_layout(rect=(0, 0.02, 1, 0.97))

    total = (n_weeks - 1) * frames_per_week + 1

    def draw(frame):
        f = min(frame, total - 1)
        pos = 1 + f / frames_per_week                                      # 目前畫到第幾週（可以是小數，代表過渡中）
        w0 = int(pos)
        frac = pos - w0
        for t in order:
            ranks = hist[t]
            xs = list(range(1, w0 + 1))
            ys = ranks[:w0]
            if frac > 0 and w0 < n_weeks:                                    # 過渡：線頭在兩週之間
                y = ranks[w0 - 1] + (ranks[w0] - ranks[w0 - 1]) * frac
                xs, ys = xs + [pos], ys + [y]
            lines[t].set_data(xs, ys)
            heads[t].set_data([xs[-1]], [ys[-1]])
            shown = min(n_weeks, w0 + (1 if frac >= 0.5 else 0))
            r = records[shown][t]
            label = no_emoji(season.team_name(t))
            if t == highlight_id:
                label = f"第{ranks[shown - 1]} {label}（{r['wins']}-{r['losses']}-{r['ties']}）"
            names[t].set_position((xs[-1] + 0.25, ys[-1]))
            names[t].set_text(label)
        week_text.set_text(f"第 {min(n_weeks, round(pos))} 週")
        return list(lines.values()) + list(heads.values()) + list(names.values()) + [week_text]

    anim = FuncAnimation(fig, draw, frames=total + hold_frames, blit=False)
    anim.save(path, writer=PillowWriter(fps=12), dpi=dpi)
    plt.close(fig)
    return path


@figure
def luck_scatter(highlight_id, path=None):
    """運氣 vs 實力：X = 期望勝場（實力），Y = 實際 − 期望（運氣）。0 以上運氣好、以下被賽程坑。
    （原本畫「實際 vs 期望」加 45 度線，但運氣只差 ±1～3 場，點都黏在線上看不出差別，改畫差值。）"""
    from .luck import luck_table
    use_cjk_font()
    rows = luck_table()
    fig, ax = plt.subplots(figsize=(10, 6.2))
    span = max(abs(r["luck"]) for r in rows) * 1.35
    x_hi = max(r["expected_wins"] for r in rows) + 2.5
    ax.axhspan(0, span, color="#eef5ee", zorder=0)
    ax.axhspan(-span, 0, color="#f6ece7", zorder=0)
    ax.axhline(0, color="#999", lw=1, zorder=1)
    ax.text(0.3, span * 0.93, "運氣好：實際贏得比實力多", fontsize=9, color="#5c7a5c", va="top")
    ax.text(0.3, -span * 0.93, "被賽程坑：實際贏得比實力少", fontsize=9, color="#8a6a5c", va="bottom")
    placed = []                                             # 標籤避免重疊：太近就往下錯開
    for r in sorted(rows, key=lambda r: (-r["luck"], r["expected_wins"])):
        me = r["team_id"] == highlight_id
        x, y = r["expected_wins"], r["luck"]
        ax.plot(x, y, "o", ms=11 if me else 7, color=ME if me else "#b5b5b5", markeredgecolor="white",
                markeredgewidth=2, zorder=4 if me else 3)
        text = f"{no_emoji(r['team'])}（{r['luck']:+.1f}）"
        ty = y
        while any(abs(ty - py) < span * 0.07 and abs(x - px) < 3.2 for px, py in placed):
            ty -= span * 0.07
        placed.append((x, ty))
        ax.annotate(text, (x, y), xytext=(x + 0.25, ty), textcoords="data", va="center",
                    fontsize=10 if me else 8.5, color="#222" if me else "#666", fontweight="bold" if me else None,
                    arrowprops=dict(arrowstyle="-", color="#bbb", lw=0.6) if abs(ty - y) > 1e-9 else None, zorder=5)
    ax.set_xlim(0, x_hi)
    ax.set_ylim(-span, span)
    ax.set_xlabel("期望勝場（每週跟全聯盟 11 隊比分數，代表實力）")
    ax.set_ylabel("運氣（實際勝場 − 期望勝場，場）")
    ax.set_title("例行賽運氣 vs 實力（和局算半勝）", fontsize=12)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    return fig


@figure
def schedule_swap_heatmap(highlight_id, path=None):
    """換賽程矩陣：第 A 列第 B 欄 = A 隊分數不變、改打 B 隊的賽程會贏幾場。對角線（框起來）= 實際戰績。"""
    import numpy as np
    from .data import load_season
    from .luck import schedule_swap
    use_cjk_font()
    season = load_season()
    order = sorted(season.teams, key=lambda t: season.teams[t]["playoff_seed"])
    swap = schedule_swap()
    m = np.array([[swap[(a, b)] for b in order] for a in order])
    fig, ax = plt.subplots(figsize=(11, 8.2))
    im = ax.imshow(m, cmap="Blues", vmin=m.min() - 2, vmax=m.max())
    for i in range(len(order)):
        for j in range(len(order)):
            v = m[i, j]
            dark = (v - (m.min() - 2)) / (m.max() - m.min() + 2) > 0.6
            ax.text(j, i, f"{v:g}", ha="center", va="center", fontsize=8.5, color="white" if dark else "#222",
                    fontweight="bold" if i == j else None)
        ax.add_patch(plt.Rectangle((i - 0.5, i - 0.5), 1, 1, fill=False, ec="#222", lw=1.2))
    hi = order.index(highlight_id)
    ax.add_patch(plt.Rectangle((-0.5, hi - 0.5), len(order), 1, fill=False, ec=OPP, lw=2.2))
    names = [no_emoji(season.team_name(t)) for t in order]
    ax.set_xticks(range(len(order)), names, rotation=40, ha="right", fontsize=8.5)
    ax.set_yticks(range(len(order)), names, fontsize=8.5)
    ax.get_yticklabels()[hi].set_fontweight("bold")
    ax.set_xlabel("改打這一隊的賽程")
    ax.set_ylabel("這一隊（每週分數不變）")
    ax.set_title("換賽程矩陣：如果改打別隊的賽程，會贏幾場？（黑框 = 實際戰績，橘框 = 選定隊伍）", fontsize=12)
    fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02, label="勝場（和局算半勝）")
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    return fig


@figure
def running_luck_chart(team_id, path=None):
    """逐週累計運氣（實際勝場 − 期望勝場）。▲ 惜敗（分數全聯盟前 3 卻輸）、▼ 險勝（分數倒數 3 卻贏）。"""
    from .data import load_season
    from .luck import running_luck
    use_cjk_font()
    season = load_season()
    data = running_luck(team_id)
    weeks = [d[0] for d in data]
    cum = [d[1] for d in data]
    n = len(season.teams)
    fig, ax = plt.subplots(figsize=(11, 4.2))
    ax.axhline(0, color="#999", lw=1)
    ax.fill_between(weeks, cum, 0, where=[c >= 0 for c in cum], color="#e3efe3", interpolate=True)
    ax.fill_between(weeks, cum, 0, where=[c < 0 for c in cum], color="#f3e6e0", interpolate=True)
    ax.plot(weeks, cum, color=ME, lw=2.2, marker="o", ms=4)
    for wk, c, rank, res in data:
        if rank <= 3 and res == "敗":
            ax.plot(wk, c, "^", ms=11, color=OPP, markeredgecolor="white", zorder=5)
            ax.annotate(f"惜敗：第 {rank} 高分還是輸", (wk, c), textcoords="offset points", xytext=(-8, -14), ha="right", fontsize=8.5)
        if rank > n - 3 and res == "勝":
            ax.plot(wk, c, "v", ms=11, color="#2f855a", markeredgecolor="white", zorder=5)
            ax.annotate(f"險勝：倒數第 {n - rank + 1} 也贏", (wk, c), textcoords="offset points", xytext=(-8, 12), ha="right", fontsize=8.5)
    ax.set_xticks(weeks, [str(w) for w in weeks], fontsize=9)
    ax.set_xlabel("例行賽第幾週")
    ax.set_ylabel("累計運氣（場）")
    ax.set_title(f"{no_emoji(season.team_name(team_id))}：逐週累計運氣（正 = 贏得比實力多）", fontsize=12)
    ax.spines[["top", "right"]].set_visible(False)
    span = max(1.0, max(abs(c) for c in cum)) * 1.4
    ax.set_ylim(-span, span)
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    return fig
