"""拍賣選秀的互動圖（Plotly）：價格 vs 整季分數。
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
    title = "拍賣選秀：成交價 vs 整季分數（虛線以上 = 超值，以下 = 買貴）"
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
