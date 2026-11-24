"""競標選秀的互動圖（Plotly）：價格 vs 整季分數。
- 全聯盟模式：276 位都是小點（滑鼠移上去看是誰），選定隊伍用藍色，最超值／最虧各 5 位標名字。
- 單隊模式：只放這隊 23 位的圓形頭像，背景保留全聯盟淡灰點與趨勢線當參考。
X 軸用對數刻度：$1～$10 擠了將近三分之二的球員。

mobile=True（聯盟版網站，大多用手機看，畫布約 350px 寬）：不放圖標題（網站上用文字標題）、軸標題縮短、
隊名截短、圖例放上下方、少標幾個名字，避免文字被切掉或疊在一起。課程版（預設 False）維持原樣。"""
import math

import numpy as np
import plotly.graph_objects as go

from .charts import ME, no_emoji
from .data import load_season
from .draft import headshot_data_uri, picks, trend

FONT = "Noto Sans CJK TC, Microsoft JhengHei, PingFang TC, sans-serif"
HOVER = ("<b>%{customdata[0]}</b>（%{customdata[1]}）<br>成交價 $%{customdata[5]}<br>整季 %{y:g} 分（這價錢預期 %{customdata[2]:g}）"
         "<br>超值 %{customdata[3]:+g}<br>替原隊先發拿 %{customdata[4]:g} 分<extra></extra>")


def _short(name, n=7):
    """手機上放不下長隊名（「富邦總冠軍看來下半季烙賽了」）→ 截短加「…」。"""
    return name if len(name) <= n else name[:n] + "…"


def _phone(fig):
    """手機：關掉拖曳縮放（不然手指一滑是在縮放圖，頁面捲不動），工具列只留「存成圖片」。"""
    fig.update_layout(dragmode=False, modebar=dict(remove=["zoom", "pan", "select", "lasso", "zoomIn", "zoomOut",
                                                           "autoScale", "resetScale"]))
    fig.update_xaxes(fixedrange=True)
    fig.update_yaxes(fixedrange=True)
    return fig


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


def _jitter(rows):
    """同價錢的球員左右散開（手機版）：$1 就有 77 位、$2 有 25 位，不散開會疊成一條直線。
    散開寬度依「到下一個價錢的距離」（對數刻度上 $1～$2 很寬、$20～$21 很窄），不會跑進隔壁價錢；固定亂數種子，每次位置一樣。"""
    rng = np.random.default_rng(11)
    out = {}
    for p in sorted(rows, key=lambda p: (p["price"], p["player"])):
        w = 0.4 * math.log10((p["price"] + 1) / p["price"])
        out[p["player"]] = p["price"] * 10 ** rng.uniform(-w, w)
    return out


def draft_scatter(team_id=None, mode="league", mobile=False):
    season = load_season()
    rows = picks()
    t = trend()
    fig = go.Figure()
    jx = _jitter(rows) if mobile else {p["player"]: p["price"] for p in rows}      # 畫在哪裡（滑過去顯示的還是實際價錢）
    xs = np.geomspace(1, max(p["price"] for p in rows) * 1.1, 80)
    fig.add_trace(go.Scatter(x=xs, y=t["a"] + t["b"] * np.sqrt(xs), mode="lines", line=dict(color="#999", dash="dash", width=1.5),
                             name=f"這個價錢的預期分數（R²={t['r2']}）", hoverinfo="skip"))
    others = [p for p in rows if p["team"] != team_id]
    mine = [p for p in rows if p["team"] == team_id]
    faint = mode == "team"
    fig.add_trace(go.Scatter(x=[jx[p["player"]] for p in others], y=[p["season_points"] for p in others], mode="markers",
                             marker=dict(size=6 if faint or mobile else 8, color="#d0d0d0" if faint else "#bdbdbd",
                                         opacity=0.75 if mobile else 1, line=dict(color="white", width=0.5 if mobile else 1)),
                             customdata=_custom(others), hovertemplate=HOVER, name="其他隊" if team_id else "全聯盟"))
    if team_id and mode == "league":
        fig.add_trace(go.Scatter(x=[jx[p["player"]] for p in mine], y=[p["season_points"] for p in mine], mode="markers",
                                 marker=dict(size=10 if mobile else 11, color=ME, line=dict(color="white", width=1.5)),
                                 customdata=_custom(mine), hovertemplate=HOVER, name=no_emoji(season.team_name(team_id))))
    if mode == "league":                               # 全聯盟最超值／最虧各 5 位標名字
        ranked = sorted(rows, key=lambda p: -p["value"])
        n = 3 if mobile else 5                         # 手機上標 5 位名字會疊在一起
        for k, p in enumerate(ranked[:n] + ranked[-n:]):
            step = 18 + (14 * (k % n) if mobile else 0)    # 手機上一個比一個往外拉，靠很近的兩位才不會疊字
            fig.add_annotation(x=math.log10(jx[p["player"]]), y=p["season_points"],
                               text=f"{p['player'].split()[-1] if mobile else p['player']} ${p['price']}",
                               showarrow=True, arrowhead=0, arrowcolor="#bbb", ax=28, ay=-step if p["value"] > 0 else step,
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
    fig.update_layout(title=None if mobile else dict(text=title, x=0.01), template="plotly_white", height=620 if mobile else 640,
                      font=dict(family=FONT, size=12 if mobile else 13),
                      legend=dict(orientation="h", y=-0.2 if mobile else -0.12, x=0),
                      xaxis=dict(title="成交價（對數刻度）" if mobile else "成交價（美元，對數刻度）", type="log",
                                 tickvals=[1, 2, 5, 10, 20, 50, 100], ticktext=["$1", "$2", "$5", "$10", "$20", "$50", "$100"]),
                      yaxis=dict(title="整季分數" if mobile else "整季 Fantasy 分數（聯盟規則）",
                                 range=[-160 if mobile else -60, max(p["season_points"] for p in rows) * 1.08],   # 手機：0 分以下留位置給「最虧」的名字，不然壓到 X 軸刻度
                                 tickvals=list(range(0, 800, 100)) if mobile else None),                           # 不顯示 -100（沒有人負分）
                      margin=dict(l=50, r=10, t=20, b=120) if mobile else dict(l=70, r=30, t=60, b=80))
    return _phone(fig) if mobile else fig


SOURCE_COLORS = {"競標": "#2a78d6", "撿人": "#eb6834", "交易": "#1baf7a"}   # dataviz 驗證過的分類色前三格（全配對通過色盲檢查）


def _draft_ranks():
    """競標排名（超值分數合計由高到低）。"""
    agg = {}
    for p in picks():
        agg[p["team"]] = agg.get(p["team"], 0) + p["value"]
    order = sorted(agg, key=lambda t: -agg[t])
    return {t: i for i, t in enumerate(order, 1)}, agg


def draft_vs_final_slope(team_id=None, mobile=False):
    """翻身圖：左 = 競標排名、右 = 最終名次，每隊一條線。選定隊伍上色。
    手機版：左邊只寫名次（隊名寫在右邊一次、截短），不然兩邊隊名都會被切掉。"""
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
        if me:
            style["weight"] = "bold"
        fig.add_annotation(x=0, y=r, text=f"第{r}" if mobile else f"{name}  第{r}", xanchor="right", showarrow=False,
                           xshift=-8, font=style)
        fig.add_annotation(x=1, y=final, text=f"第{final} {_short(name, 8)}" if mobile else f"第{final}  {name}",
                           xanchor="left", showarrow=False, xshift=8, font=style)
    fig.update_layout(title=None if mobile else dict(text="競標做得好，最後就會贏嗎？（左：競標排名　右：最終名次）", x=0.01),
                      template="plotly_white", height=520 if mobile else 560, font=dict(family=FONT, size=12 if mobile else 13),
                      showlegend=False,
                      xaxis=dict(range=[-0.35, 2.3] if mobile else [-0.75, 1.75], tickvals=[0, 1],
                                 ticktext=["競標排名", "最終名次"] if mobile else ["競標排名（超值分數）", "最終名次（含季後賽）"],
                                 showgrid=False, zeroline=False, side="top" if mobile else "bottom"),
                      yaxis=dict(range=[n + 0.7, 0.3], showticklabels=False, showgrid=False, zeroline=False),
                      margin=dict(l=10, r=10, t=40, b=10) if mobile else dict(l=20, r=20, t=60, b=40))
    return _phone(fig) if mobile else fig


def score_sources_bar(team_id=None, mobile=False):
    """分數從哪裡來：每隊例行賽先發分數，依球員來源拆成競標／撿人／交易（百分比堆疊），隊伍依最終名次排列。"""
    from .draft import score_sources
    season = load_season()
    src = score_sources()
    order = sorted(src, key=lambda t: season.teams[t]["final_rank"])
    nm = (lambda t: _short(no_emoji(season.team_name(t)), 6)) if mobile else (lambda t: no_emoji(season.team_name(t)))
    labels = [(f"<b>第{season.teams[t]['final_rank']} {nm(t)}</b>" if t == team_id
               else f"第{season.teams[t]['final_rank']} {nm(t)}") for t in order]
    fig = go.Figure()
    for kind, color in SOURCE_COLORS.items():
        pts = [src[t][kind] for t in order]
        share = [100 * src[t][kind] / sum(src[t].values()) for t in order]
        fig.add_trace(go.Bar(
            y=labels, x=share, orientation="h", name=kind, marker=dict(color=color, line=dict(color="white", width=2)),
            text=[f"{s:.0f}%" if s >= 5 else "" for s in share], textposition="inside", insidetextanchor="middle",
            textfont=dict(color="white", size=10 if mobile else 12), customdata=pts,
            hovertemplate=f"%{{y}}<br>{kind}：%{{customdata:,.1f}} 分（%{{x:.0f}}%）<extra></extra>"))
    fig.update_layout(barmode="stack",
                      title=None if mobile else dict(text="分數從哪裡來：例行賽先發分數依球員來源拆解（依最終名次排列）", x=0.01),
                      template="plotly_white", height=500 if mobile else 560, font=dict(family=FONT, size=11 if mobile else 13),
                      xaxis=dict(title=None if mobile else "占該隊例行賽總分的比例（%）", range=[0, 100], ticksuffix="%"),
                      yaxis=dict(autorange="reversed"),
                      legend=dict(orientation="h", y=-0.08 if mobile else -0.15, x=0, traceorder="normal"),
                      margin=dict(l=10, r=10, t=20, b=60) if mobile else dict(l=210, r=20, t=60, b=80))
    if mobile:
        fig.update_yaxes(automargin=True)
    return _phone(fig) if mobile else fig


KIND_COLORS = {"打者": "#2a78d6", "投手": "#eb6834"}


def price_tier_strip(team_id=None, mobile=False):
    """錢該花在哪裡：各價位 × 打者／投手的整季分數分佈（每位一點，左右散開）、中位數線、地雷／大爆發參考線與比例。
    手機版：8 欄上方的比例文字放不下（會疊成一團）→ 不放（結論已寫在圖上方的文字）；X 軸只標 4 個價位（打者／投手看顏色）。"""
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
        if not mobile:
            fig.add_annotation(x=i, y=1.0, yref="paper", yanchor="bottom", showarrow=False, align="center",
                               text=f"地雷 {st['bust_rate']:.0%}<br>爆發 {st['boom_rate']:.0%}<br>n={st['n']}", font=dict(size=11, color="#444"))
    for y, text in ((BUST, f"地雷線 {BUST} 分"), (BOOM, f"大爆發 {BOOM} 分")):
        fig.add_hline(y=y, line=dict(color="#999", dash="dot", width=1), annotation_text=text,
                      annotation_position="top left" if mobile else "right", annotation_font=dict(size=10, color="#777"))
    if team_id:
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=f"{no_emoji(load_season().team_name(team_id))} 的球員（黑框）",
                                 marker=dict(size=11, color="white", line=dict(color="#111", width=2))))
    fig.add_trace(go.Scatter(x=[None], y=[None], mode="lines", name="中位數", line=dict(color="#222", width=2.5)))
    for k in range(1, len(TIERS)):
        fig.add_vline(x=2 * k - 0.5, line=dict(color="#e5e5e5", width=1))
    ticks = (dict(tickvals=[2 * k + 0.5 for k in range(len(TIERS))], ticktext=[lab for _, _, lab in TIERS], tickangle=0) if mobile
             else dict(tickvals=list(range(len(cols))), ticktext=[f"{lab}<br>{k}" for lab, k in cols]))
    fig.update_layout(title=None if mobile else dict(text="錢該花在哪裡？各價位的整季分數分佈（每點一位球員）", x=0.01, y=0.98),
                      template="plotly_white", height=560 if mobile else 640, font=dict(family=FONT, size=12 if mobile else 13),
                      xaxis=dict(**ticks, range=[-0.6, len(cols) - 0.4], showgrid=False, zeroline=False),
                      yaxis=dict(title="整季分數" if mobile else "整季 Fantasy 分數（聯盟規則）",
                                 range=[-40, max(p["season_points"] for p in rows) * 1.05]),
                      legend=dict(orientation="h", y=-0.12 if mobile else -0.14, x=0),
                      margin=dict(l=50, r=10, t=20, b=100) if mobile else dict(l=70, r=110, t=120, b=90))
    return _phone(fig) if mobile else fig
