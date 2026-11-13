"""競標選秀的互動圖（Plotly）：價格 vs 整季分數。
- 全聯盟模式：276 位都是小點（滑鼠移上去看是誰），選定隊伍用藍色，最超值／最虧各 5 位標名字。
- 單隊模式：只放這隊 23 位的圓形頭像，背景保留全聯盟淡灰點與趨勢線當參考。
X 軸用對數刻度：$1～$10 擠了將近三分之二的球員。"""
import math

import numpy as np
import plotly.graph_objects as go

from .charts import ME, no_emoji
from .data import load_season
from .draft import headshot_data_uri, picks, trend

FONT = "Noto Sans CJK TC, Microsoft JhengHei, PingFang TC, sans-serif"
HOVER = ("<b>%{customdata[0]}</b>（%{customdata[1]}）<br>成交價 $%{customdata[5]}<br>整季 %{y:g} 分（這價錢預期 %{customdata[2]:g}）"
         "<br>超值 %{customdata[3]:+g}<br>替原隊先發拿 %{customdata[4]:g} 分<extra></extra>")


def _custom(rows):
    return [[p["player"], no_emoji(p["team_name"]), p["expected_points"], p["value"], p["points_for_team"], p["price"]] for p in rows]


def _dodge(rows, dx=0.11, dy=80):
    """頭像位置太近就左右錯開（對數刻度上的 x）。dy 要含頭像下方的名字標籤，不然標籤會被下一個頭像蓋住。"""
    placed, out = [], {}
    for p in sorted(rows, key=lambda p: (-p["season_points"], p["price"])):
        x, y = math.log10(p["price"]), p["season_points"]
        step = 0
        while any(abs(x - px) < dx and abs(y - py) < dy for px, py in placed):
            step += 1
            x = math.log10(p["price"]) + (dx if step % 2 else -dx) * ((step + 1) // 2)
        placed.append((x, y))
        out[p["player"]] = x
    return out


def draft_scatter(team_id=None, mode="league"):
    season = load_season()
    rows = picks()
    t = trend()
    fig = go.Figure()
    xs = np.geomspace(1, max(p["price"] for p in rows) * 1.1, 80)
    fig.add_trace(go.Scatter(x=xs, y=t["a"] + t["b"] * np.sqrt(xs), mode="lines", line=dict(color="#999", dash="dash", width=1.5),
                             name=f"這個價錢的預期分數（R²={t['r2']}）", hoverinfo="skip"))
    others = [p for p in rows if p["team"] != team_id]
    mine = [p for p in rows if p["team"] == team_id]
    faint = mode == "team"
    fig.add_trace(go.Scatter(x=[p["price"] for p in others], y=[p["season_points"] for p in others], mode="markers",
                             marker=dict(size=6 if faint else 8, color="#d0d0d0" if faint else "#bdbdbd",
                                         line=dict(color="white", width=1)),
                             customdata=_custom(others), hovertemplate=HOVER, name="其他隊" if team_id else "全聯盟"))
    if team_id and mode == "league":
        fig.add_trace(go.Scatter(x=[p["price"] for p in mine], y=[p["season_points"] for p in mine], mode="markers",
                                 marker=dict(size=11, color=ME, line=dict(color="white", width=1.5)),
                                 customdata=_custom(mine), hovertemplate=HOVER, name=no_emoji(season.team_name(team_id))))
    if mode == "league":                               # 全聯盟最超值／最虧各 5 位標名字
        ranked = sorted(rows, key=lambda p: -p["value"])
        for p in ranked[:5] + ranked[-5:]:
            fig.add_annotation(x=math.log10(p["price"]), y=p["season_points"], text=f"{p['player']} ${p['price']}",
                               showarrow=True, arrowhead=0, arrowcolor="#bbb", ax=28, ay=-18 if p["value"] > 0 else 18,
                               font=dict(size=10, color="#333"))
    if mode == "team" and team_id:
        pos = _dodge(mine)
        fig.add_trace(go.Scatter(x=[10 ** pos[p["player"]] for p in mine], y=[p["season_points"] for p in mine], mode="markers+text",
                                 marker=dict(size=34, color="rgba(0,0,0,0)"), text=[f"{p['player'].split()[-1]} ${p['price']}" for p in mine],
                                 textposition="bottom center", textfont=dict(size=10, color="#222"),
                                 customdata=_custom(mine), hovertemplate=HOVER, showlegend=False))
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", marker=dict(size=11, color=ME),
                                 name=f"{no_emoji(season.team_name(team_id))}（頭像）"))
        for p in mine:
            if p["mlb_id"]:
                fig.add_layout_image(source=headshot_data_uri(p["mlb_id"]), x=pos[p["player"]], y=p["season_points"],
                                     xref="x", yref="y", sizex=0.13, sizey=60, xanchor="center", yanchor="middle",
                                     sizing="contain", layer="above")
    title = "競標選秀：成交價 vs 整季分數（虛線以上 = 超值，以下 = 買貴）"
    if team_id:
        title = f"{no_emoji(season.team_name(team_id))}｜" + title
    fig.update_layout(title=dict(text=title, x=0.01), template="plotly_white", height=640,
                      font=dict(family=FONT, size=13), legend=dict(orientation="h", y=-0.12),
                      xaxis=dict(title="成交價（美元，對數刻度）", type="log", tickvals=[1, 2, 5, 10, 20, 50, 100],
                                 ticktext=["$1", "$2", "$5", "$10", "$20", "$50", "$100"]),
                      yaxis=dict(title="整季 Fantasy 分數（聯盟規則）",
                                 range=[-60, max(p["season_points"] for p in rows) * 1.08]),
                      margin=dict(l=70, r=30, t=60, b=80))
    return fig


SOURCE_COLORS = {"競標": "#2a78d6", "撿人": "#eb6834", "交易": "#1baf7a"}   # dataviz 驗證過的分類色前三格（全配對通過色盲檢查）


def _draft_ranks():
    """競標排名（超值分數合計由高到低）。"""
    agg = {}
    for p in picks():
        agg[p["team"]] = agg.get(p["team"], 0) + p["value"]
    order = sorted(agg, key=lambda t: -agg[t])
    return {t: i for i, t in enumerate(order, 1)}, agg


def draft_vs_final_slope(team_id=None):
    """翻身圖：左 = 競標排名、右 = 最終名次，每隊一條線。選定隊伍上色。"""
    season = load_season()
    ranks, agg = _draft_ranks()
    n = len(ranks)
    fig = go.Figure()
    for t, r in sorted(ranks.items(), key=lambda kv: kv[0] == team_id):    # 選定的畫在最上層
        me = t == team_id
        final = season.teams[t]["final_rank"]
        name = no_emoji(season.team_name(t))
        fig.add_trace(go.Scatter(
            x=[0, 1], y=[r, final], mode="lines+markers", line=dict(color=ME if me else "#c4c4c4", width=4 if me else 1.6),
            marker=dict(size=11 if me else 7, color=ME if me else "#b5b5b5", line=dict(color="white", width=1.5)),
            hovertemplate=f"<b>{name}</b><br>競標第 {r}（超值 {agg[t]:+.0f}）→ 最終第 {final}<extra></extra>", showlegend=False))
        style = dict(size=13 if me else 11, color="#222" if me else "#777")
        fig.add_annotation(x=0, y=r, text=f"{name}  第{r}", xanchor="right", showarrow=False, xshift=-10,
                           font=style)
        fig.add_annotation(x=1, y=final, text=f"第{final}  {name}", xanchor="left", showarrow=False, xshift=10, font=style)
    fig.update_layout(title=dict(text="競標做得好，最後就會贏嗎？（左：競標排名　右：最終名次）", x=0.01),
                      template="plotly_white", height=560, font=dict(family=FONT, size=13), showlegend=False,
                      xaxis=dict(range=[-0.75, 1.75], tickvals=[0, 1], ticktext=["競標排名（超值分數）", "最終名次（含季後賽）"],
                                 showgrid=False, zeroline=False),
                      yaxis=dict(range=[n + 0.7, 0.3], showticklabels=False, showgrid=False, zeroline=False),
                      margin=dict(l=20, r=20, t=60, b=40))
    return fig


def score_sources_bar(team_id=None):
    """分數從哪裡來：每隊例行賽先發分數，依球員來源拆成競標／撿人／交易（百分比堆疊），隊伍依最終名次排列。"""
    from .draft import score_sources
    season = load_season()
    src = score_sources()
    order = sorted(src, key=lambda t: season.teams[t]["final_rank"])
    labels = [(f"<b>第{season.teams[t]['final_rank']} {no_emoji(season.team_name(t))}</b>" if t == team_id
               else f"第{season.teams[t]['final_rank']} {no_emoji(season.team_name(t))}") for t in order]
    fig = go.Figure()
    for kind, color in SOURCE_COLORS.items():
        pts = [src[t][kind] for t in order]
        share = [100 * src[t][kind] / sum(src[t].values()) for t in order]
        fig.add_trace(go.Bar(
            y=labels, x=share, orientation="h", name=kind, marker=dict(color=color, line=dict(color="white", width=2)),
            text=[f"{s:.0f}%" if s >= 5 else "" for s in share], textposition="inside", insidetextanchor="middle",
            textfont=dict(color="white", size=12), customdata=pts,
            hovertemplate=f"%{{y}}<br>{kind}：%{{customdata:,.1f}} 分（%{{x:.0f}}%）<extra></extra>"))
    fig.update_layout(barmode="stack", title=dict(text="分數從哪裡來：例行賽先發分數依球員來源拆解（依最終名次排列）", x=0.01),
                      template="plotly_white", height=560, font=dict(family=FONT, size=13),
                      xaxis=dict(title="占該隊例行賽總分的比例（%）", range=[0, 100], ticksuffix="%"),
                      yaxis=dict(autorange="reversed"), legend=dict(orientation="h", y=-0.15, traceorder="normal"),
                      margin=dict(l=210, r=20, t=60, b=80))
    return fig


KIND_COLORS = {"打者": "#2a78d6", "投手": "#eb6834"}


def price_tier_strip(team_id=None):
    """錢該花在哪裡：各價位 × 打者／投手的整季分數分佈（每位一點，左右散開）、中位數線、地雷／大爆發參考線與比例。"""
    from .draft import BOOM, BUST, TIERS, tier_stats
    rows = picks()
    stats = {(r["tier"], r["kind"]): r for r in tier_stats()}
    rng = np.random.default_rng(7)                       # 固定亂數種子：每次畫出來的位置都一樣
    fig = go.Figure()
    cols = [(label, kind) for _, _, label in TIERS for kind in ("打者", "投手")]
    for i, (label, kind) in enumerate(cols):
        lo, hi = next((a, b) for a, b, lab in TIERS if lab == label)
        g = [p for p in rows if lo <= p["price"] <= hi and p["pitcher"] is (kind == "投手")]
        x = i + rng.uniform(-0.28, 0.28, len(g))
        mine = [p["team"] == team_id for p in g]
        fig.add_trace(go.Scatter(
            x=x, y=[p["season_points"] for p in g], mode="markers", name=kind, legendgroup=kind, showlegend=i < 2,
            marker=dict(color=KIND_COLORS[kind], size=[11 if m else 7 for m in mine], opacity=0.75,
                        line=dict(color=["#111" if m else "white" for m in mine], width=[2 if m else 1 for m in mine])),
            customdata=_custom(g), hovertemplate=HOVER))
        st = stats[(label, kind)]
        fig.add_shape(type="line", x0=i - 0.35, x1=i + 0.35, y0=st["median"], y1=st["median"], line=dict(color="#222", width=2.5))
        fig.add_annotation(x=i, y=1.0, yref="paper", yanchor="bottom", showarrow=False, align="center",
                           text=f"地雷 {st['bust_rate']:.0%}<br>爆發 {st['boom_rate']:.0%}<br>n={st['n']}", font=dict(size=11, color="#444"))
    for y, text in ((BUST, f"地雷線 {BUST} 分"), (BOOM, f"大爆發 {BOOM} 分")):
        fig.add_hline(y=y, line=dict(color="#999", dash="dot", width=1), annotation_text=text,
                      annotation_position="right", annotation_font=dict(size=10, color="#777"))
    if team_id:
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=f"{no_emoji(load_season().team_name(team_id))} 的球員（黑框）",
                                 marker=dict(size=11, color="white", line=dict(color="#111", width=2))))
    fig.add_trace(go.Scatter(x=[None], y=[None], mode="lines", name="中位數", line=dict(color="#222", width=2.5)))
    for k in range(1, len(TIERS)):
        fig.add_vline(x=2 * k - 0.5, line=dict(color="#e5e5e5", width=1))
    fig.update_layout(title=dict(text="錢該花在哪裡？各價位的整季分數分佈（每點一位球員）", x=0.01, y=0.98),
                      template="plotly_white", height=640, font=dict(family=FONT, size=13),
                      xaxis=dict(tickvals=list(range(len(cols))), ticktext=[f"{lab}<br>{k}" for lab, k in cols], range=[-0.6, len(cols) - 0.4],
                                 showgrid=False, zeroline=False),
                      yaxis=dict(title="整季 Fantasy 分數（聯盟規則）", range=[-40, max(p["season_points"] for p in rows) * 1.05]),
                      legend=dict(orientation="h", y=-0.14), margin=dict(l=70, r=110, t=120, b=90))
    return fig
