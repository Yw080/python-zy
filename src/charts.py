"""图表层：九个 plotly 图表的构造函数。

约定
----
- 每个函数只接收"已算好的 DataFrame/统计量"，返回 go.Figure，不读文件、不做筛选；
- 所有图统一标题、单位、配色与字体，保证仪表板视觉一致；
- 数据为空时返回带提示文字的空白图，而不是抛异常（筛选到极端条件时不崩）。
"""

from __future__ import annotations

import json
import pickle
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.config import (
    COLOR_ACCENT,
    COLOR_POINT,
    COLOR_MARK,
    COLOR_TREND,
    COLOR_DANGER,
    COLOR_GRID,
    COLOR_MUTED,
    COLOR_OK,
    COLOR_PRIMARY,
    CURRENCY,
    FONT_FAMILY,
    RFM_SEGMENTS,
)
from src.i18n import is_en, zh_country
from src.sku_zh import zh_sku, zh_word

LAYOUT_BASE = dict(
    template="plotly_white",
    font=dict(family=FONT_FAMILY, size=12.5, color="#33414F"),
    margin=dict(l=8, r=8, t=58, b=8),
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    # 悬停提示统一成「白底 + 深墨字」：球面热力图底色浅，浅色字压在上面几乎看不清
    hoverlabel=dict(bgcolor="#FFFFFF", bordercolor="#C9D2E6",
                    font=dict(family=FONT_FAMILY, size=13, color="#111827")),
)
TITLE_STYLE = dict(x=0.008, xanchor="left", font=dict(size=15.5, color=COLOR_PRIMARY))


def _empty(message: str = "当前筛选条件下没有数据") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=message, x=0.5, y=0.5, xref="paper", yref="paper",
                       showarrow=False, font=dict(size=14, color=COLOR_MUTED))
    fig.update_layout(**LAYOUT_BASE, title=dict(text=" ", **TITLE_STYLE),
                      xaxis=dict(visible=False), yaxis=dict(visible=False))
    return fig


def _finish(fig: go.Figure, title: str, subtitle: str = "") -> go.Figure:
    """统一收尾：标题、网格、图例位置，以及"拖动平移"的交互口径。"""
    head = title if not subtitle else f"{title}<br><span style='font-size:11.5px;color:{COLOR_MUTED}'>{subtitle}</span>"
    fig.update_layout(**LAYOUT_BASE, title=dict(text=head, **TITLE_STYLE),
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=1, xanchor="right"),
                      # 拖拽 = 平移查看；不再画框放大（长按/拖框放大一并取消）
                      dragmode="pan")
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor="#DCE2EA")
    fig.update_yaxes(showgrid=True, gridcolor=COLOR_GRID, zeroline=False)
    return fig


# ---------------------------------------------------------------- G1 时间型
def monthly_trend_fig(trend: pd.DataFrame) -> go.Figure:
    """月度销售额（面积线）+ 订单量（次轴折线）+ 3 月移动平均。"""
    if trend.empty:
        return _empty()

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Scatter(
            x=trend["MonthLabel"], y=trend["Revenue"], name=f"销售额（{CURRENCY}）",
            mode="lines", fill="tozeroy", line=dict(color=COLOR_PRIMARY, width=2.6, shape="spline"),
            fillcolor="rgba(31,58,95,0.12)",
            hovertemplate="%{x}<br>销售额 " + CURRENCY + "%{y:,.0f}<extra></extra>",
        ),
        secondary_y=False,
    )
    if len(trend) >= 3:
        ma = trend["Revenue"].rolling(3, min_periods=2).mean()
        fig.add_trace(
            go.Scatter(x=trend["MonthLabel"], y=ma, name="3 月移动平均", mode="lines",
                       line=dict(color=COLOR_MUTED, width=1.6, dash="dash"),
                       hovertemplate="%{x}<br>移动平均 " + CURRENCY + "%{y:,.0f}<extra></extra>"),
            secondary_y=False,
        )
    fig.add_trace(
        go.Scatter(
            x=trend["MonthLabel"], y=trend["Orders"], name="订单数（单）", mode="lines+markers",
            line=dict(color=COLOR_ACCENT, width=2.2), marker=dict(size=6, color=COLOR_ACCENT),
            hovertemplate="%{x}<br>订单 %{y:,.0f} 单<extra></extra>",
        ),
        secondary_y=True,
    )

    fig.update_yaxes(title_text=f"销售额（{CURRENCY}）", secondary_y=False, tickformat=",.0f")
    fig.update_yaxes(title_text="订单数（单）", secondary_y=True, showgrid=False, tickformat=",.0f")
    fig.update_xaxes(tickangle=-45)

    # 标记不完整月份：末月只覆盖几天，下探不是经营下滑
    partial = trend[trend["IsPartial"]] if "IsPartial" in trend.columns else trend.iloc[:0]
    for _, row in partial.iterrows():
        fig.add_vline(x=row["MonthLabel"], line=dict(color=COLOR_MUTED, width=1.2, dash="dot"))
        fig.add_annotation(
            x=row["MonthLabel"], y=1.0, yref="paper", showarrow=False, yshift=6,
            text=f"{row['MonthLabel']} 仅 {row['Coverage']:.0%} 天",
            font=dict(size=10.5, color=COLOR_MUTED),
        )

    subtitle = "实线=销售额，橙线=订单数（右轴）"
    return _finish(fig, "月度销售额与订单量", subtitle)


# ---------------------------------------------------------------- G2 比较型
def country_bar_fig(top: pd.DataFrame, highlight: str | None = None) -> go.Figure:
    """Top N 国家销售额横向条形，条形内标注份额。"""
    if top.empty:
        return _empty()

    df = top.iloc[::-1].reset_index(drop=True)   # 横向条形：最大值放最上面
    # y 轴保留英文原值（点击事件靠它回传国家），刻度文字换成中文
    raw_countries = df["CountryClean"].astype(str).tolist()
    colors = [
        COLOR_ACCENT if highlight and c == highlight else
        (COLOR_MUTED if str(c).startswith("其他国家") else COLOR_PRIMARY)
        for c in raw_countries
    ]
    fig = go.Figure(
        go.Bar(
            x=df["Revenue"], y=raw_countries, orientation="h",
            marker=dict(color=colors, line=dict(width=0)),
            text=[f"{s:.1%}" for s in df["Share"]],
            textposition="outside", cliponaxis=False,
            textfont=dict(size=11.5, color="#4A5768"),
            customdata=np.stack([df["Share"], df["Orders"], df["AOV"],
                                 [zh_country(c) for c in raw_countries]], axis=-1),
            hovertemplate=("<b>%{customdata[3]}</b><br>销售额 " + CURRENCY + "%{x:,.0f}"
                           "<br>占比 %{customdata[0]:.1%}<br>订单 %{customdata[1]:,.0f} 单"
                           "<br>客单价 " + CURRENCY + "%{customdata[2]:,.0f}<extra></extra>"),
        )
    )
    fig.update_xaxes(title_text=f"销售额（{CURRENCY}）", tickformat=",.0f",
                     range=[0, df["Revenue"].max() * 1.16])
    fig.update_yaxes(showgrid=False, tickfont=dict(size=12), type="category",
                     tickmode="array", tickvals=raw_countries,
                     ticktext=[zh_country(c) for c in raw_countries])
    # 只有几个国家时（如单日视图），条形会被拉成砖块，加大间距压回正常粗细
    fig.update_layout(bargap=0.55 if len(df) <= 5 else 0.32)
    return _finish(fig, "国家 / 地区销售额 Top 10", "条形右侧数字为该国家销售额占比；点击条形可下钻")


# ---------------------------------------------------------------- G3 比较 + 比例
def category_bar_fig(stats: pd.DataFrame) -> go.Figure:
    """品类销售额横向条形，颜色与全站品类配色绑定。"""
    if stats.empty:
        return _empty()

    order = stats.sort_values("Revenue", ascending=True).reset_index(drop=True)
    # 排名比较用单一主色；未归类部分用中性灰，"其他"由此一眼可辨
    colors = ["#AEBACB" if c == "其他" else COLOR_PRIMARY for c in order["Category"]]
    fig = go.Figure(
        go.Bar(
            x=order["Revenue"], y=order["Category"], orientation="h",
            marker=dict(color=colors, line=dict(width=0)),
            text=[f"{s:.1%}" for s in order["Share"]], textposition="outside",
            cliponaxis=False, textfont=dict(size=11.5, color="#4A5768"),
            customdata=np.stack([order["Share"], order["Skus"], order["ASP"]], axis=-1),
            hovertemplate=("<b>%{y}</b><br>销售额 " + CURRENCY + "%{x:,.0f}<br>占比 %{customdata[0]:.1%}"
                           "<br>SKU %{customdata[1]:,.0f} 个<br>件单价 " + CURRENCY + "%{customdata[2]:,.2f}<extra></extra>"),
        )
    )
    fig.update_xaxes(title_text=f"销售额（{CURRENCY}）", tickformat=",.0f",
                     range=[0, order["Revenue"].max() * 1.16])
    fig.update_yaxes(showgrid=False, tickfont=dict(size=12))
    fig.update_layout(bargap=0.3)
    return _finish(fig, "一级品类销售额", "品类由商品描述关键词映射，未命中归入「其他」")


# ---------------------------------------------------------------- G4 分布型
def order_amount_fig(amounts: pd.Series) -> go.Figure:
    """订单金额分布：上为对数直方图，下为箱线图，共用对数横轴。

    性能（v1.10.1）：直方图在服务端分箱，箱线图改成"先算五分位、再画形状"。
    原来把 3.9 万个订单金额（直方图 x + customdata + 箱线图 x）整包发给浏览器，
    这张图单独占 1.2 MB，每次重跑都要重新解析、重画；现在只发 45 根柱和几个
    分位点，体积降到几 KB，读图口径完全没变（还是对数横轴 + 中位数/均值参考线）。
    """
    if amounts.empty:
        return _empty()

    logs = np.log10(amounts.clip(lower=1))
    counts, edges = np.histogram(logs.to_numpy(), bins=45)
    centers = (edges[:-1] + edges[1:]) / 2.0
    bar_width = float(edges[1] - edges[0]) * 0.92

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                        row_heights=[0.74, 0.26])
    fig.add_trace(
        go.Bar(x=centers, y=counts, width=bar_width,
               marker=dict(color=COLOR_PRIMARY), name="订单数",
               hovertemplate="金额约 " + CURRENCY + "%{customdata:,.0f}<br>订单 %{y} 笔<extra></extra>",
               customdata=10 ** centers),
        row=1, col=1,
    )

    q1, q2, q3 = np.percentile(logs.to_numpy(), [25, 50, 75])
    lo, hi = np.percentile(logs.to_numpy(), [2, 98])
    fig.add_shape(type="line", x0=lo, x1=hi, y0=0, y1=0,
                  line=dict(color=COLOR_ACCENT, width=1.2), row=2, col=1)
    fig.add_shape(type="rect", x0=q1, x1=q3, y0=-0.34, y1=0.34,
                  line=dict(color=COLOR_ACCENT, width=1),
                  fillcolor="rgba(245,158,11,0.16)", row=2, col=1)
    fig.add_shape(type="line", x0=q2, x1=q2, y0=-0.34, y1=0.34,
                  line=dict(color=COLOR_ACCENT, width=2.4), row=2, col=1)
    fig.add_trace(
        go.Scatter(x=[q2], y=[0], mode="markers", showlegend=False,
                   marker=dict(color="rgba(0,0,0,0)", size=28),
                   customdata=[10 ** q2],
                   hovertemplate="中位数 " + CURRENCY + "%{customdata:,.0f}<extra></extra>"),
        row=2, col=1,
    )

    median, mean = float(amounts.median()), float(amounts.mean())
    for value, color in ((median, COLOR_OK), (mean, COLOR_DANGER)):
        fig.add_vline(x=np.log10(max(value, 1)), line=dict(color=color, width=1.6, dash="dash"),
                      row=1, col=1)

    ticks = [0, 1, 2, 3, 4, 5]
    fig.update_xaxes(tickvals=ticks, ticktext=[f"{CURRENCY}{10 ** t:,.0f}" for t in ticks],
                     title_text=f"订单金额（对数刻度，{CURRENCY}）", row=2, col=1)
    fig.update_yaxes(title_text="订单数", row=1, col=1)
    fig.update_yaxes(showticklabels=False, showgrid=False, range=[-0.6, 0.6], row=2, col=1)
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=True, gridcolor=COLOR_GRID, row=1, col=1)
    fig.update_layout(showlegend=False)
    return _finish(fig, "订单金额分布（长尾结构）",
                   "绿=中位数，红=均值；横轴为对数刻度")


# ---------------------------------------------------------------- G5 关联型
def price_volume_fig(sku: pd.DataFrame, corr: dict) -> go.Figure:
    """SKU 单价—销量散点（双对数）：只讲一件事——贵的是不是卖得少。

    为了"一眼看懂"，这张图只保留两个视觉通道（单价、销量），其余信息降级：
    退货率与销售额放进 hover，不再用颜色和气泡大小去表达——几千个点上再叠一层
    色阶和大小，读者只会看到一团彩色云，反而读不出趋势。
    辅助阅读靠三条线：趋势线、中位单价、中位销量，把画面切成四个象限。
    """
    if sku.empty:
        return _empty()

    d = sku[(sku["Units"] > 0) & (sku["AvgPrice"] > 0)]
    # 用 Scattergl（WebGL）而不是 SVG 散点：全周期近 5,000 个 SKU 时，
    # SVG 每个点都是一个 DOM 节点，拖动平移要重排几千个节点，肉眼就是"卡"。
    # 换成 canvas 渲染后同样的数据量拖动仍跟手；视觉与交互（hover、拖拽平移）不变。
    # 颜色只承担"这是一类点"：统一用紫色，与橙色的 Top 8、朱红的趋势线
    # 形成强对比；深浅不靠换色，而靠低透明度叠点——疏处浅、密处饱和。
    # hover 用的 customdata 单独建 object 数组并把数值先四舍五入：
    # 直接 np.stack 会把 float 的完整精度写进 JSON（1234.5600000000001 这种），
    # 近 5000 个点白白多出 200 KB 下发量，页面反而更卡。
    hover_cd = np.empty((len(d), 4), dtype=object)
    hover_cd[:, 0] = [zh_sku(c, t) for c, t in zip(d["StockCode"], d["Desc"])]
    hover_cd[:, 1] = d["Revenue"].to_numpy(dtype=float).round(0)
    hover_cd[:, 2] = d["Orders"].to_numpy(dtype=float).round(0)
    hover_cd[:, 3] = d["ReturnRate"].to_numpy(dtype=float).round(3)
    fig = go.Figure(
        go.Scattergl(
            x=d["AvgPrice"].to_numpy(dtype=float).round(3),
            y=d["Units"].to_numpy(dtype=float).round(0),
            mode="markers",
            marker=dict(size=3.8, color=COLOR_POINT, opacity=0.5, line=dict(width=0)),
            customdata=hover_cd,
            hovertemplate=("<b>%{customdata[0]}</b><br>均价 " + CURRENCY + "%{x:,.2f}"
                           "<br>销量 %{y:,.0f} 件<br>销售额 " + CURRENCY + "%{customdata[1]:,.0f}"
                           "<br>订单 %{customdata[2]:,.0f} 单<br>退货率 %{customdata[3]:.1%}"
                           "<extra></extra>"),
            name=f"全部 SKU（{len(d):,}）",
        )
    )

    # 销售额 Top 8 用橙色菱形单独标出来：给读者几个能叫得出名字的地标。
    # 图已占满整行，但仍不给 8 个商品名加文字标签——挤在一起会互相压字，
    # 名称放悬停（右边 G11a 也有全名）。
    top = d.nlargest(min(8, len(d)), "Revenue")
    fig.add_trace(
        go.Scatter(
            x=top["AvgPrice"], y=top["Units"], mode="markers",
            marker=dict(size=9, color=COLOR_MARK, symbol="diamond",
                        line=dict(color="white", width=1.2)),
            text=[zh_sku(c, t) for c, t in zip(top["StockCode"], top["Desc"])],
            customdata=np.stack([top["Revenue"], top["ReturnRate"]], axis=-1),
            hovertemplate=("<b>%{text}</b><br>均价 " + CURRENCY + "%{x:,.2f}"
                           "<br>销量 %{y:,.0f} 件<br>销售额 " + CURRENCY + "%{customdata[0]:,.0f}"
                           "<br>退货率 %{customdata[1]:.1%}<extra></extra>"),
            name="销售额 Top 8",
        )
    )

    # 对数空间的最小二乘拟合，仅用于示意趋势
    lx, ly = np.log10(d["AvgPrice"]), np.log10(d["Units"])
    if len(d) > 5:
        b, a = np.polyfit(lx, ly, 1)
        xs = np.linspace(lx.min(), lx.max(), 50)
        fig.add_trace(
            go.Scatter(x=10 ** xs, y=10 ** (a + b * xs), mode="lines", name="趋势线",
                       line=dict(color=COLOR_TREND, width=2.2, dash="dash"),
                       hoverinfo="skip")
        )

    # 中位数十字线：把画面切成"便宜/贵 × 卖得少/卖得多"四块，比无参照的散点好读
    med_x, med_y = float(d["AvgPrice"].median()), float(d["Units"].median())
    med_line = dict(color=COLOR_MUTED, width=1.2, dash="dash")
    fig.add_vline(x=med_x, line=med_line, opacity=0.85)
    fig.add_hline(y=med_y, line=med_line, opacity=0.85)

    rho = corr.get("spearman", float("nan"))
    if not np.isnan(rho):
        # 系数写进副标题即可；图内再加浮层会压住散点
        pass

    fig.update_xaxes(type="log", tickmode="array",
                     tickvals=[0.1, 1, 10, 100, 1000],
                     ticktext=[f"{CURRENCY}0.1", f"{CURRENCY}1", f"{CURRENCY}10",
                               f"{CURRENCY}100", f"{CURRENCY}1,000"],
                     title_text=f"SKU 平均单价（对数刻度，{CURRENCY}）",
                     showgrid=True, gridcolor=COLOR_GRID)
    fig.update_yaxes(type="log", tickmode="array",
                     tickvals=[1, 10, 100, 1000, 10000, 100000],
                     ticktext=["1", "10", "100", "1,000", "10,000", "100,000"],
                     title_text="销量（对数刻度，件）", showgrid=True, gridcolor=COLOR_GRID)

    # 四个象限的读法提示：字号小、颜色淡，只做路标不抢戏
    quad = dict(showarrow=False, xref="paper", yref="paper", font=dict(size=9, color=COLOR_MUTED))
    fig.add_annotation(x=0.015, y=0.965, text="便宜 · 走量", xanchor="left", **quad)
    fig.add_annotation(x=0.985, y=0.965, text="贵 · 但仍走量", xanchor="right", **quad)
    fig.add_annotation(x=0.015, y=0.03, text="便宜 · 却滞销", xanchor="left", **quad)
    fig.add_annotation(x=0.985, y=0.03, text="贵 · 且卖得少", xanchor="right", **quad)

    subtitle = f"中位单价 {CURRENCY}{med_x:,.2f} × 中位销量 {med_y:,.0f} 件；橙色菱形=销售额 Top 8"
    if not np.isnan(rho):
        subtitle = f"Spearman ρ = {rho:.2f}（{corr.get('n', len(d)):,} 个 SKU，负相关）· " + subtitle
    # 图例交给卡片下方的 HTML 图例（ui.scatter_legend）：半屏宽的卡片里，
    # plotly 内置图例要占掉一整块右上角，反而挤掉散点。
    fig.update_layout(showlegend=False)
    return _finish(fig, "单价与销量的关系", subtitle)


# ---------------------------------------------------------------- G6 比例型
def rfm_fig(summary: pd.DataFrame, matrix: pd.DataFrame) -> go.Figure:
    """左：客群人数占比环形图；右：R×F 客户分布热力矩阵。"""
    if summary.empty:
        return _empty()

    fig = make_subplots(rows=1, cols=2, specs=[[{"type": "domain"}, {"type": "xy"}]],
                        column_widths=[0.46, 0.54], horizontal_spacing=0.10)
    labels = list(summary["Segment"])
    colors = [RFM_SEGMENTS.get(s, (COLOR_MUTED,))[0] for s in labels]
    fig.add_trace(
        go.Pie(
            labels=labels, values=summary["Customers"], hole=0.56, sort=False,
            marker=dict(colors=colors, line=dict(color="white", width=1.6)),
            # 占比太小的扇区不写字，避免标签互相压住（明细见下方表格）
            text=[f"{v:.1%}" if v >= 0.06 else "" for v in summary["Share"]],
            textinfo="text", textposition="inside", insidetextorientation="horizontal",
            textfont=dict(size=11),
            hovertemplate="<b>%{label}</b><br>客户 %{value:,} 人<br>占全部客户 %{percent}<extra></extra>",
            name="",
        ),
        row=1, col=1,
    )
    fig.add_annotation(text=f"<b>{int(summary['Customers'].sum()):,}</b><br>有 ID 客户",
                       x=0.225, y=0.5, xref="paper", yref="paper", showarrow=False,
                       font=dict(size=11, color=COLOR_MUTED))

    if not matrix.empty:
        fig.add_trace(
            go.Heatmap(
                z=matrix.to_numpy(), x=[f"R{i}" for i in matrix.columns],
                y=[f"F{i}" for i in matrix.index],
                colorscale=[[0, "#F4F7FA"], [1, COLOR_PRIMARY]], showscale=False,
                text=matrix.to_numpy(), texttemplate="%{text}",
                textfont=dict(size=10, color="#22303F"),
                hovertemplate="R 分 %{x} · F 分 %{y}<br>客户 %{z:,} 人<extra></extra>",
            ),
            row=1, col=2,
        )
        fig.update_xaxes(title_text="R 分（越大越近，5=最近买过）", row=1, col=2, side="top")
        fig.update_yaxes(title_text="F 分（5=下单最多）", row=1, col=2, autorange="reversed")

    out = _finish(fig, "RFM 客群结构", "左：八类客群占比；右：R 分 × F 分分布")
    # 八项图例铺在底部，避免和标题、副标题抢位置
    out.update_layout(legend=dict(orientation="h", yanchor="top", y=0.0, x=0, xanchor="left",
                                  font=dict(size=10.5)),
                      margin=dict(l=8, r=8, t=58, b=76))
    return out


# ---------------------------------------------------------------- G7 帕累托
def pareto_fig(pareto: pd.DataFrame, cuts: list[dict]) -> go.Figure:
    """客户贡献帕累托：百分位分桶柱 + 累计占比线 + 80% 参考线。"""
    if pareto.empty:
        return _empty()

    n_bins = 100
    pareto = pareto.copy()
    pareto["Bucket"] = np.minimum((pareto["Rank"] - 1) * n_bins // len(pareto) + 1, n_bins)
    bucketed = pareto.groupby("Bucket").agg(Revenue=("Revenue", "sum")).reset_index()
    # 累计占比按桶的右边界对齐
    cum = pareto.groupby("Bucket")["RevenueShare"].max().reset_index()

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(x=bucketed["Bucket"], y=bucketed["Revenue"], name="该百分位客户销售额",
               marker=dict(color="rgba(31,58,95,0.55)", line=dict(width=0)),
               hovertemplate="客户第 %{x} 百分位<br>销售额 " + CURRENCY + "%{y:,.0f}<extra></extra>"),
        secondary_y=False,
    )
    cum["Pct"] = cum["Bucket"]
    fig.add_trace(
        go.Scatter(x=cum["Pct"], y=cum["RevenueShare"] * 100, name="累计销售额占比",
                   mode="lines", line=dict(color=COLOR_ACCENT, width=2.8),
                   hovertemplate="前 %{x}% 客户<br>累计贡献 %{y:.1f}%<extra></extra>"),
        secondary_y=True,
    )
    fig.add_hline(y=80, line=dict(color=COLOR_MUTED, width=1.2, dash="dot"), secondary_y=True)
    fig.add_annotation(x=99, y=80, secondary_y=True, text="80% 参考线", showarrow=False,
                       xanchor="right", yanchor="bottom", font=dict(size=11, color=COLOR_MUTED))

    subtitle = "柱子按客户百分位分桶；虚线=累计 80% 参考线"
    if cuts:
        c10 = next((c for c in cuts if abs(c["cust_share"] - 0.10) < 1e-9), None)
        if c10:
            subtitle = f"前 10% 客户贡献 {c10['revenue_share']:.1%} 的客户销售额"

    fig.update_xaxes(title_text="客户累计占比（%，按销售额降序）", range=[0, 100])
    fig.update_yaxes(title_text=f"销售额（{CURRENCY}）", secondary_y=False, tickformat=",.0f")
    fig.update_yaxes(title_text="累计占比（%）", secondary_y=True, range=[0, 102],
                     showgrid=False, ticksuffix="%")
    return _finish(fig, "客户贡献帕累托", subtitle)


# ---------------------------------------------------------------- G8 退货异常
def returns_heatmap_fig(matrix: pd.DataFrame) -> go.Figure:
    """月 × 国家 退货率热力图，直接暴露异常格。样本不足的格子显示"—"。"""
    if matrix.empty:
        return _empty("当前筛选下退货样本不足，无法计算退货率")

    values = matrix.to_numpy(dtype=float) * 100
    text = np.where(np.isnan(values), "—", np.round(values, 1).astype(str) + "%")
    valid = values[np.isfinite(values)]
    # 色阶上限取 95 分位：避免个别小基数格（如某国当月仅 3 单）把整张图压成一片浅色
    cap = max(float(np.percentile(valid, 95)) if valid.size else 1.0, 5.0)
    height = max(360, 26 * len(matrix) + 130)
    raw_cols = [str(c) for c in matrix.columns]   # x 保留英文原值，点击事件靠它回传国家
    zh_cols = [zh_country(c) for c in raw_cols]
    hover_names = np.tile(np.array(zh_cols, dtype=object), (len(matrix), 1))

    fig = go.Figure(
        go.Heatmap(
            z=values, x=raw_cols, y=list(matrix.index),
            colorscale=[[0, "#F8F9FE"], [0.35, "#FBD9DD"], [0.7, "#EE8A90"], [1, COLOR_DANGER]],
            zmin=0, zmax=cap,
            text=text, texttemplate="%{text}", textfont=dict(size=10),
            customdata=hover_names,
            hovertemplate="<b>%{y}</b> · %{customdata}<br>退货率 %{z:.1f}%<extra></extra>",
            colorbar=dict(title=dict(text="退货率", font=dict(size=11)), thickness=10,
                          len=0.75, ticksuffix="%"),
            xgap=2, ygap=2,
        )
    )

    # plotly 的热力图本身不支持"点选"，Streamlit 的 on_select 收不到它的点击。
    # 所以叠一层几乎透明的方形散点当"点击热区"：位置落在每个格子中心，点选回传的
    # x / y 就是该格的国家与月份，视觉上完全看不见（透明度 0.001）。
    months = [str(m) for m in matrix.index]
    cx, cy, cz, czh = [], [], [], []
    for i, month in enumerate(months):
        for j, col in enumerate(raw_cols):
            val = values[i][j]
            cx.append(col)
            cy.append(month)
            cz.append("—" if not np.isfinite(val) else f"{val:.1f}%")
            czh.append(zh_cols[j])
    fig.add_trace(go.Scatter(
        x=cx, y=cy, mode="markers", name="",
        marker=dict(symbol="square", size=30, color="rgba(0,0,0,0.001)",
                    line=dict(width=0)),
        customdata=list(zip(czh, cz)),
        hovertemplate="<b>%{y}</b> · %{customdata[0]}<br>退货率 %{customdata[1]}<extra></extra>",
        showlegend=False,
    ))
    fig.update_layout(height=height)
    fig.update_xaxes(title_text="国家 / 地区", tickangle=-25, showgrid=False, type="category",
                     tickmode="array", tickvals=raw_cols, ticktext=zh_cols)
    fig.update_yaxes(title_text="月份", showgrid=False, tickmode="array", type="category",
                     tickvals=list(matrix.index), tickfont=dict(size=10.5))
    return _finish(fig, "月 × 国家退货率",
                   "「—」=该国当月销售额低于 £5,000，样本不足不计算；色阶上限取 95 分位")


# ---------------------------------------------------------------- G9 地理空间
# 分级设色的六档金额区间（£，下界含、上界不含），最后一段开区间
MAP_BINS = [0, 5_000, 20_000, 60_000, 200_000, 1_000_000, float("inf")]
MAP_LABELS = ["< £5K", "£5–20K", "£20–60K", "£60–200K", "£200K–1M", "≥ £1M"]
# 六档配色：紫罗兰单色相、明度等距（218/187/152/105/65/30），
# 浅档在白卡上仍看得见，深档与浅档拉开到"一眼分档"；刻意避开蓝色。
MAP_COLORS = ["#DCCBFA", "#BE9BF4", "#9E6BEA", "#7840CE", "#511E9E", "#2A0B5E"]
# 每档一个"看得懂"的代表国家（全周期销售额口径），用于图下注脚
MAP_EXAMPLE_COUNTRIES = ["加拿大", "美国", "日本", "澳大利亚", "爱尔兰", "英国"]
# 地球上一眼要看到国名的国家个数：只标销售额前 N，多了会糊，其余靠悬停
LABEL_TOP_N = 10

# 国家 / 地区质心坐标（纬度, 经度）：把 choropleth 换成可旋转的 3D 地球时用来定位立柱。
# 只覆盖数据里出现的 42 个市场（Unspecified 不入图）；个别地区取代表性坐标
# （Channel Islands 取海峡群岛、European Community 取布鲁塞尔、West Indies 取波多黎各）。
COUNTRY_LATLON = {
    "United Kingdom": (54.0, -2.0), "Ireland": (53.4, -8.0), "Netherlands": (52.2, 5.3),
    "Germany": (51.2, 10.4), "France": (46.6, 2.4), "Australia": (-25.0, 134.0),
    "Spain": (40.2, -3.7), "Switzerland": (46.8, 8.2), "Sweden": (62.0, 15.0),
    "Denmark": (56.0, 10.0), "Belgium": (50.6, 4.6), "Portugal": (39.6, -8.0),
    "Japan": (36.2, 138.2), "Channel Islands": (49.45, -2.58), "Norway": (61.5, 9.0),
    "Italy": (42.8, 12.8), "Finland": (63.0, 26.0), "Cyprus": (35.1, 33.2),
    "Austria": (47.6, 14.1), "Greece": (39.0, 22.0), "Hong Kong": (22.35, 114.15),
    "Singapore": (1.35, 103.82), "Israel": (31.4, 35.0), "Poland": (52.1, 19.4),
    "United Arab Emirates": (24.0, 54.0), "United States": (39.8, -98.6),
    "Lithuania": (55.2, 23.9), "Iceland": (64.9, -18.6), "Malta": (35.9, 14.4),
    "Canada": (56.1, -106.3), "South Africa": (-29.0, 24.0), "Bahrain": (26.0, 50.55),
    "Thailand": (15.1, 101.0), "Lebanon": (33.85, 35.9), "Brazil": (-10.0, -52.0),
    "Bermuda": (32.3, -64.78), "European Community": (50.85, 4.35),
    "South Korea": (36.5, 127.8), "Czech Republic": (49.8, 15.5),
    "West Indies": (18.2, -66.4), "Saudi Arabia": (24.0, 45.0), "Nigeria": (9.1, 8.7),
}


def map_example_caption() -> str:
    """图下注脚：把 6 个档位各配一个代表国家，方便对照色阶。"""
    pairs = [f"{lab} {country}" for lab, country in zip(MAP_LABELS, MAP_EXAMPLE_COUNTRIES)]
    return "各档代表（全周期）：" + " · ".join(pairs) + "。"


def _stepped_scale(colors: list[str]) -> list[list]:
    """把 N 个颜色变成"硬边"色阶：每个颜色占 1/N 段，相邻段之间不渐变。"""
    n = len(colors)
    scale: list[list] = []
    for i, c in enumerate(colors):
        scale.append([i / n, c])
        scale.append([(i + 1) / n, c])
    return scale


def _globe_xyz(lat: float, lon: float, r: float = 1.0) -> tuple[float, float, float]:
    """经纬度 → 单位球直角坐标（z 轴指向北极）。"""
    la, lo = np.radians(lat), np.radians(lon)
    return (r * np.cos(la) * np.cos(lo), r * np.cos(la) * np.sin(lo), r * np.sin(la))


def _globe_surface() -> go.Surface:
    """球面底色：给球面一个"地面"，也让背面自然被遮住，读起来像一颗地球。

    悬停必须彻底改成一句人话：球面盖住整个地球，只要它还是默认悬停，鼠标滑到海洋、
    或者滑到"没有销售额的国家"时就会弹出一串 x / y / z 坐标数字，看起来像没有国名的乱码。
    所以这里给它一个固定文案——有销售的国家由上面的填色层接管，剩下的区域明确说"无销售记录"。
    """
    lats = np.linspace(-90, 90, 37)
    lons = np.linspace(-180, 180, 73)
    lon_g, lat_g = np.meshgrid(lons, lats)
    la, lo = np.radians(lat_g), np.radians(lon_g)
    return go.Surface(
        x=np.cos(la) * np.cos(lo), y=np.cos(la) * np.sin(lo), z=np.sin(la),
        surfacecolor=np.zeros_like(la),
        colorscale=[[0, "#F7F4FE"], [1, "#F7F4FE"]],
        showscale=False, opacity=1.0, hoverinfo="text",
        hovertemplate="<span style='color:#4B5563'>该区域无销售记录</span><extra></extra>",
        lighting=dict(ambient=0.96, diffuse=0.1, specular=0.02, roughness=0.95),
        contours=dict(x=dict(show=False), y=dict(show=False), z=dict(show=False)),
    )


def _graticule() -> go.Scatter3d:
    """经纬网：每 30° 一条经线、30° 一条纬线，采样步长 10°。

    10° 一段在 420px 的球面上是 10 像素左右，视觉上仍是一条直线（球面曲率在
    这个尺度上看不出来），但点数只有 5° 采样的一半，省下约 150 KB 的下发量。
    """
    xs: list[float | None] = []
    ys: list[float | None] = []
    zs: list[float | None] = []
    for lon in range(-180, 180, 30):
        for lat in range(-90, 91, 10):
            x, y, z = _globe_xyz(lat, lon, 1.004)
            xs.append(round(x, 4)); ys.append(round(y, 4)); zs.append(round(z, 4))
        xs.append(None); ys.append(None); zs.append(None)
    for lat in range(-60, 61, 30):
        for lon in range(-180, 181, 10):
            x, y, z = _globe_xyz(lat, lon, 1.004)
            xs.append(round(x, 4)); ys.append(round(y, 4)); zs.append(round(z, 4))
        xs.append(None); ys.append(None); zs.append(None)
    return go.Scatter3d(x=xs, y=ys, z=zs, mode="lines",
                        line=dict(color="#E4DFF2", width=1.2),
                        hoverinfo="none", showlegend=False)


WORLD_GEO_JSON = Path(__file__).resolve().parent.parent / "data" / "world_countries.json"


@lru_cache(maxsize=1)
def _world_outlines() -> tuple[tuple, tuple, tuple]:
    """世界国界 → 球面上的 3D 折线（用 None 断开每一条闭合环）。

    轮廓来自 `scripts/build_world_geo.py` 预处理的 110m 数据（离线、无外部依赖）。
    只做"陆地形状"参照，不参与配色：颜色留给销售额分档，避免两个编码打架。
    """
    if not WORLD_GEO_JSON.exists():
        return ((), (), ())
    rows = json.loads(WORLD_GEO_JSON.read_text(encoding="utf-8"))
    xs: list[float | None] = []
    ys: list[float | None] = []
    zs: list[float | None] = []
    for row in rows:
        for ring in row["p"]:
            # 长环隔点取样：轮廓只做"这里有一块陆地"的参照，1 px 宽线在 420 px 的球上
            # 看不出缺的那几个点，但点数减半、下发体积也减半。
            step = 3 if len(ring) <= 120 else 4
            for i in range(0, len(ring), step):
                lon, lat = ring[i]
                x, y, z = _globe_xyz(lat, lon, 1.006)
                xs.append(round(x, 3)); ys.append(round(y, 3)); zs.append(round(z, 3))
            xs.append(None); ys.append(None); zs.append(None)
    return tuple(xs), tuple(ys), tuple(zs)


def _outline_trace() -> go.Scatter3d:
    """陆地轮廓（浅紫细线），让球面读起来是"地球"而不是一个光球。"""
    xs, ys, zs = _world_outlines()
    return go.Scatter3d(x=list(xs), y=list(ys), z=list(zs), mode="lines",
                        line=dict(color="#A99AD6", width=1.3),
                        hoverinfo="none", showlegend=False)


# 地球填色的栅格步长（度）。1.0° 在 560px 高的球上约 1.2 像素，边界仍然看着连续，
# 但顶点数只有 0.5° 的四分之一（约 6 千个），浏览器解析与 GPU 绘制的开销都降下来——
# 这是"同时开几个标签页就发卡"的主要来源。更小的国家（塞浦路斯、黎巴嫩这类）
# 落不到一个整格时会自动退回下面的小圆点，仍然看得见、悬停有数。
PATCH_STEP = 0.75
PATCH_R = 1.004          # 填色层半径：略高于球面，压在轮廓线下面
# 数据里的国家名 ↔ world-atlas 的国家名（只差几个别称）
GEO_ALIAS = {"Czech Republic": "Czechia", "United States": "United States of America"}


@lru_cache(maxsize=1)
def _country_rings() -> dict[str, list[list[list[float]]]]:
    """读世界国界：`{国名: [[[lon, lat], ...], ...]}`（每个国家可能有多个环/岛）。"""
    if not WORLD_GEO_JSON.exists():
        return {}
    rows = json.loads(WORLD_GEO_JSON.read_text(encoding="utf-8"))
    return {row["name"]: row["p"] for row in rows}


def _ring_inside(px: np.ndarray, py: np.ndarray, ring: np.ndarray) -> np.ndarray:
    """射线法判断点是否落在环内（向量化：点 × 边 一次算完）。"""
    x1, y1 = ring[:, 0][None, :], ring[:, 1][None, :]
    x2, y2 = np.roll(ring[:, 0], -1)[None, :], np.roll(ring[:, 1], -1)[None, :]
    px2, py2 = px[:, None], py[:, None]
    cond = (y1 > py2) != (y2 > py2)
    with np.errstate(divide="ignore", invalid="ignore"):
        xint = (x2 - x1) * (py2 - y1) / (y2 - y1) + x1
    return ((cond & (px2 < xint)).sum(axis=1) % 2).astype(bool)


def _compute_patch(geo_name: str):
    """按国名轮廓算色块网格（首次算，之后写盘复用）。"""
    rings = _country_rings().get(geo_name)
    if not rings:
        return None

    cells: set[tuple[float, float]] = set()
    for raw in rings:
        ring = np.asarray(raw, dtype=float)
        if len(ring) < 4:
            continue
        if ring[:, 0].max() - ring[:, 0].min() > 180:      # 跨 180° 经线的环（如阿留申）
            ring = ring.copy()
            ring[:, 0] = np.where(ring[:, 0] < 0, ring[:, 0] + 360, ring[:, 0])
        lons = np.arange(np.floor(ring[:, 0].min() / PATCH_STEP) * PATCH_STEP,
                         ring[:, 0].max() + PATCH_STEP, PATCH_STEP)
        lats = np.arange(np.floor(ring[:, 1].min() / PATCH_STEP) * PATCH_STEP,
                         ring[:, 1].max() + PATCH_STEP, PATCH_STEP)
        if lons.size == 0 or lats.size == 0:
            continue
        lo, la = np.meshgrid(lons, lats)
        mask = _ring_inside(lo.ravel(), la.ravel(), ring).reshape(lo.shape)
        for i, j in zip(*np.nonzero(mask)):
            cells.add((round(float(lo[i, j]), 3), round(float(la[i, j]), 3)))
    if not cells:
        return None

    half = PATCH_STEP / 2.0
    index: dict[tuple[float, float], int] = {}
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    ii: list[int] = []
    jj: list[int] = []
    kk: list[int] = []

    def vertex(lon: float, lat: float) -> int:
        key = (round(lon, 3), round(lat, 3))
        got = index.get(key)
        if got is not None:
            return got
        lon_wrapped = ((key[0] + 180.0) % 360.0) - 180.0     # 还原到 [-180, 180)
        x, y, z = _globe_xyz(key[1], lon_wrapped, PATCH_R)
        index[key] = len(xs)
        xs.append(round(x, 4)); ys.append(round(y, 4)); zs.append(round(z, 4))
        return index[key]

    for lon, lat in cells:
        a = vertex(lon - half, lat - half)
        b = vertex(lon + half, lat - half)
        c = vertex(lon + half, lat + half)
        d = vertex(lon - half, lat + half)
        ii += [a, a]
        jj += [b, c]
        kk += [c, d]
    # 返回 numpy 数组而不是 list：一来省掉 plotly 把 list 逐个校验/转换的开销（0.5 s → 0.1 s），
    # 二来 float32 在球面上完全够用（误差 1e-7 个半径），JSON 也小一半
    return (np.asarray(xs, dtype="float32"), np.asarray(ys, dtype="float32"),
            np.asarray(zs, dtype="float32"), np.asarray(ii, dtype="int32"),
            np.asarray(jj, dtype="int32"), np.asarray(kk, dtype="int32"))


# 色块网格只跟"国界文件 + 栅格步长"有关，跟筛选无关：第一次算完存到 data/cache，
# 之后每次启动直接读盘（约 20 ms），不必再对 38 个国家做一遍射线法（首屏能省 3 秒）。
_PATCH_DISK = Path(__file__).resolve().parent.parent / "data" / "cache" / "globe_patches.pkl"
_PATCH_STATE: dict = {"loaded": False, "key": None, "meshes": {}, "dirty": False}


def _patch_key() -> dict:
    try:
        mtime = round(WORLD_GEO_JSON.stat().st_mtime, 3)
    except OSError:
        mtime = 0.0
    return {"mtime": mtime, "step": PATCH_STEP, "r": PATCH_R, "v": 4}


def _patch_store() -> dict:
    state = _PATCH_STATE
    key = _patch_key()
    if not state["loaded"]:
        state["loaded"] = True
        state["key"] = key
        if _PATCH_DISK.exists():
            try:
                blob = pickle.loads(_PATCH_DISK.read_bytes())
                if blob.get("key") == key:
                    state["meshes"] = dict(blob.get("meshes") or {})
            except Exception:      # 缓存坏了就当没有，重新算
                state["meshes"] = {}
    if state["key"] != key:        # 国界文件或步长变了，旧缓存作废
        state["key"] = key
        state["meshes"] = {}
    return state["meshes"]


def _patch_flush() -> None:
    state = _PATCH_STATE
    if not state["dirty"]:
        return
    try:
        _PATCH_DISK.parent.mkdir(parents=True, exist_ok=True)
        _PATCH_DISK.write_bytes(pickle.dumps(
            {"key": state["key"], "meshes": state["meshes"]}, protocol=4))
        state["dirty"] = False
    except OSError:                # 写不了盘就只留内存缓存，功能不受影响
        pass


def _patch_mesh(name: str):
    """取某个国家的色块网格：内存/磁盘命中就用，没有才算。"""
    geo = GEO_ALIAS.get(name, name)
    meshes = _patch_store()
    if geo in meshes:
        return meshes[geo]
    mesh = _compute_patch(geo)
    meshes[geo] = mesh
    _PATCH_STATE["dirty"] = True
    return mesh


def country_map_fig(sales: pd.DataFrame) -> go.Figure:
    """全球销售分布：**可旋转的 3D 地球 + 国家填色**（球面热力图）。

    配色仍是固定的 6 档金额区间（档不随筛选变，窗口之间可比），只是把"颜色"
    直接涂在国家的球面轮廓上，而不是立成柱子——柱子在小尺度上像一根根针，
    近距离国家会互相遮挡；填色读起来就是一张世界热力图，还能拖动旋转看背面。
    交互：拖动 = 旋转，Ctrl + 滚轮 = 缩放，双击 = 复位，悬停看金额与占比。
    """
    if sales.empty:
        return _empty()

    g = (sales.groupby("CountryClean", observed=True)["Revenue"].sum()
         .reset_index())
    g = g[(~g["CountryClean"].isin(["Unspecified"]))
          & (g["CountryClean"].isin(COUNTRY_LATLON))].copy()
    if g.empty:
        return _empty("当前筛选下没有可落到地球上的市场")

    g = g.sort_values("Revenue", ascending=False)
    total = float(g["Revenue"].sum()) or 1.0
    edges = np.array(MAP_BINS[:-1], dtype=float)
    g["Bin"] = np.digitize(g["Revenue"].to_numpy(), edges[1:])   # 0..5

    fig = go.Figure()
    fig.add_trace(_globe_surface())
    fig.add_trace(_outline_trace())
    fig.add_trace(_graticule())

    # 国家填色：有国界的按轮廓铺色块，没有国界的小市场（新加坡、香港等）退回一个小圆点
    dots: list[tuple[str, float, float]] = []
    for _, row in g.iterrows():
        name = str(row["CountryClean"])
        bin_id = int(row["Bin"])
        mesh = _patch_mesh(name)
        hover = ("<b>" + zh_country(name) + "</b><br>销售额 " + CURRENCY
                 + f"{float(row['Revenue']):,.0f}<br>占比 {float(row['Revenue']) / total:.2%}"
                 + "<extra></extra>")
        if mesh is None:
            dots.append((name, float(row["Revenue"]), bin_id))
            continue
        xs, ys, zs, ii, jj, kk = mesh
        fig.add_trace(go.Mesh3d(
            x=xs, y=ys, z=zs, i=ii, j=jj, k=kk,
            color=MAP_COLORS[bin_id], opacity=1.0, flatshading=True,
            lighting=dict(ambient=1.0, diffuse=0.0, specular=0.0, roughness=1.0),
            hovertemplate=hover, showlegend=False, name=zh_country(name),
        ))

    if dots:
        # customdata 用 object 数组：np.stack 会把国名和金额一起转成字符串，
        # 之后的 `:,.0f` 就套不上数字格式，悬停会显出未格式化的长串数字
        dot_cd = np.empty((len(dots), 3), dtype=object)
        for k, (n, rev, _b) in enumerate(dots):
            dot_cd[k, 0] = zh_country(n)
            dot_cd[k, 1] = float(rev)
            dot_cd[k, 2] = float(rev) / total
        fig.add_trace(go.Scatter3d(
            x=[_globe_xyz(*COUNTRY_LATLON[n], PATCH_R + 0.004)[0] for n, _, _ in dots],
            y=[_globe_xyz(*COUNTRY_LATLON[n], PATCH_R + 0.004)[1] for n, _, _ in dots],
            z=[_globe_xyz(*COUNTRY_LATLON[n], PATCH_R + 0.004)[2] for n, _, _ in dots],
            mode="markers",
            marker=dict(size=4, color=[MAP_COLORS[b] for _, _, b in dots],
                        line=dict(color="#FFFFFF", width=0.5)),
            customdata=dot_cd,
            hovertemplate="<b>%{customdata[0]}</b><br>销售额 " + CURRENCY
                          + "%{customdata[1]:,.0f}<br>占比 %{customdata[2]:.2%}<extra></extra>",
            hoverinfo="text", showlegend=False,
        ))

    _patch_flush()      # 这次新算的网格顺手存盘，下次启动直接读

    fig.update_layout(
        height=560,
        scene=dict(
            bgcolor="rgba(0,0,0,0)",
            dragmode="orbit",
            aspectmode="data",
            camera=dict(eye=dict(x=1.02, y=0.82, z=0.55)),
            xaxis=dict(visible=False, showaxeslabels=False),
            yaxis=dict(visible=False, showaxeslabels=False),
            zaxis=dict(visible=False, showaxeslabels=False),
        ),
    )
    return _finish(fig, "全球销售分布",
                   "3D 地球：国家按 6 档紫罗兰深浅填色；拖动可旋转，Ctrl + 滚轮缩放")


def map_country_rank(sales: pd.DataFrame, n: int = LABEL_TOP_N):
    """地球卡下方的国家速查：Top N 的（中文名, 金额, 占比, 档位序号）。

    为什么不直接在图里写国名：这套数据 85% 的销售额压在英伦三岛，英/爱/荷/德/法
    的柱子在球面上本就挤在一片，文字标注会互相压字。球上靠悬停看名字，球下按金额
    排一张带档位色点的名单，两种读法都不丢。
    """
    g = sales.groupby("CountryClean", observed=True)["Revenue"].sum().reset_index()
    g = g[(~g["CountryClean"].isin(["Unspecified"]))
          & (g["CountryClean"].isin(COUNTRY_LATLON))].copy()
    if g.empty:
        return []
    g = g.sort_values("Revenue", ascending=False)
    total = float(g["Revenue"].sum()) or 1.0
    edges = np.array(MAP_BINS[:-1], dtype=float)
    rows = []
    for _, r in g.head(n).iterrows():
        b = int(np.digitize(float(r["Revenue"]), edges[1:]))
        rows.append((zh_country(r["CountryClean"]), float(r["Revenue"]),
                     float(r["Revenue"]) / total, b))
    return rows


# ---------------------------------------------------------------- 辅图：周内def weekday_fig(profile: pd.DataFrame) -> go.Figure:
    """周内销售额分布：用于排班与投放节奏。"""
    if profile.empty:
        return _empty()
    share = profile["Revenue"] / profile["Revenue"].sum()
    labels = [("<1%" if s < 0.005 else f"{s:.0%}") for s in share]
    fig = go.Figure(
        go.Bar(x=profile["Weekday"], y=profile["Revenue"],
               marker=dict(color=COLOR_PRIMARY, line=dict(width=0)),
               text=labels, textposition="outside", cliponaxis=False,
               textfont=dict(size=11, color="#4A5768"),
               hovertemplate="%{x}<br>销售额 " + CURRENCY + "%{y:,.0f}<extra></extra>")
    )
    fig.update_yaxes(title_text=f"销售额（{CURRENCY}）", tickformat=",.0f",
                     range=[0, profile["Revenue"].max() * 1.15])
    fig.update_layout(bargap=0.42)
    return _finish(fig, "周内销售额分布", "数字为该天占全周销售额的比重")


# ---------------------------------------------------------------- G1' 自适应趋势
GRAN_TEXT = {"hourly": ("小时", "时段（小时）"), "daily": ("日", "日期（日）"),
             "weekly": ("周", "周起始日"), "monthly": ("月", "月份")}


def trend_fig(trend: pd.DataFrame, gran: str = "monthly") -> go.Figure:
    """自适应粒度的销售额 + 订单数趋势（窗口短就看日/周，长就看月）。"""
    if trend.empty:
        return _empty()

    unit_cn, x_title = GRAN_TEXT.get(gran, ("月", "月份"))
    labels = trend["PeriodLabel"].tolist()

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Scatter(
            x=labels, y=trend["Revenue"], name=f"销售额（{CURRENCY}）", mode="lines",
            fill="tozeroy", line=dict(color=COLOR_PRIMARY, width=2.6, shape="linear"),
            fillcolor="rgba(31,58,95,0.12)",
            hovertemplate="%{x}<br>销售额 " + CURRENCY + "%{y:,.0f}<extra></extra>",
        ),
        secondary_y=False,
    )
    if len(trend) >= 4:
        ma = trend["Revenue"].rolling(3, min_periods=2).mean()
        fig.add_trace(
            go.Scatter(x=labels, y=ma, name=f"3 {unit_cn}移动平均", mode="lines",
                       line=dict(color=COLOR_MUTED, width=1.6, dash="dash"),
                       hovertemplate="%{x}<br>移动平均 " + CURRENCY + "%{y:,.0f}<extra></extra>"),
            secondary_y=False,
        )
    fig.add_trace(
        go.Scatter(
            x=labels, y=trend["Orders"], name="订单数（单）", mode="lines+markers",
            line=dict(color=COLOR_ACCENT, width=2.2), marker=dict(size=5.5, color=COLOR_ACCENT),
            hovertemplate="%{x}<br>订单 %{y:,.0f} 单<extra></extra>",
        ),
        secondary_y=True,
    )

    fig.update_yaxes(title_text=f"销售额（{CURRENCY}）", secondary_y=False, tickformat=",.0f")
    fig.update_yaxes(title_text="订单数（单）", secondary_y=True, showgrid=False, tickformat=",.0f")
    fig.update_xaxes(title_text=x_title, type="category", tickangle=-45)
    if len(labels) > 12:
        step = max(1, len(labels) // 10)
        fig.update_xaxes(tickmode="array", tickvals=labels[::step])

    # 首尾桶覆盖不足：用点线切开并标注，避免把"数据没覆盖到"读成业务下滑
    partial = trend[trend["IsPartial"]] if "IsPartial" in trend.columns else trend.iloc[0:0]
    for _, row in partial.iterrows():
        fig.add_vline(x=row["PeriodLabel"], line=dict(color=COLOR_MUTED, width=1.2, dash="dot"))
        fig.add_annotation(x=row["PeriodLabel"], y=1.0, yref="paper", showarrow=False, yshift=6,
                           text=f"{row['PeriodLabel']} 覆盖 {row['Coverage']:.0%}",
                           font=dict(size=10.5, color=COLOR_MUTED))

    subtitle = f"按{unit_cn}汇总；实线=销售额，橙线=订单数（右轴）"
    return _finish(fig, f"销售额与订单量的{unit_cn}度趋势", subtitle)


# ---------------------------------------------------------------- G4' 周内×小时
def hour_heatmap_fig(matrix: pd.DataFrame, peak: dict) -> go.Figure:
    """周一~周日 × 营业时段 的订单密度热力图。"""
    if matrix.empty:
        return _empty("当前筛选下没有可用于时段分析的数据")

    # 全零行（窗口内没有成交的星期）不画：单日视图只会剩下一行，正好当「当日时段条」看
    matrix = matrix.loc[matrix.sum(axis=1) > 0]
    if matrix.empty:
        return _empty("当前筛选下没有可用于时段分析的数据")

    values = matrix.to_numpy()
    fig = go.Figure(
        go.Heatmap(
            z=values, x=[f"{c}:00" for c in matrix.columns], y=list(matrix.index),
            colorscale=[[0, "#F2F5F9"], [0.55, "#9DB7D2"], [1, COLOR_PRIMARY]],
            showscale=True, colorbar=dict(title=dict(text="订单数", side="top"), thickness=8,
                                          len=0.8, tickfont=dict(size=9)),
            hovertemplate="%{y} %{x}<br>订单 %{z:,.0f} 单<extra></extra>",
            xgap=1.5, ygap=1.5,
        )
    )
    # 格子太窄放不下数字：只把峰值圈出来，数值写在副标题和悬停里
    if peak:
        fig.add_trace(
            go.Scatter(
                x=[f"{peak['hour']}:00"], y=[peak["weekday"]], mode="markers",
                marker=dict(size=17, color="rgba(255,255,255,0)", line=dict(color="white", width=2.2)),
                hoverinfo="skip", showlegend=False,
            )
        )
    fig.update_xaxes(title_text="时段（小时）", side="bottom", showgrid=False,
                     tickfont=dict(size=9.5))
    fig.update_yaxes(autorange="reversed", title_text="", showgrid=False, tickfont=dict(size=10.5))
    # 单日视图只有一行，默认高度会把格子拉成竖条
    fig.update_layout(height=150 if len(matrix) <= 1 else max(220, 34 * len(matrix) + 120))
    subtitle = "格子=该时段订单数；颜色越深越忙"
    if peak:
        subtitle = f"峰值 {peak['label']} · {peak['orders']:,} 单"
        if len(matrix) > 1:      # 单日视图只有一行，周末占比没有意义
            subtitle += f"；周末仅占 {peak['weekend_share']:.1%}"
    return _finish(fig, "周内 × 小时的成交密度", subtitle)


# ---------------------------------------------------------------- G9 商品语义
def keyword_fig(words: pd.DataFrame) -> go.Figure:
    """商品描述高频词：字号与颜色深浅同时编码该词覆盖的销售额。"""
    if words.empty:
        return _empty("当前筛选下没有足够的商品描述")

    per_row = 4
    xs, ys, sizes, colors, texts, hover = [], [], [], [], [], []
    palette = ["#4F46E5", "#7C3AED", "#0EA5E9", "#F59E0B"]
    used: dict[str, int] = {}  # 两个英文词译成同一个中文时（如 SPOT / SPOTTY），后者带上原词区分
    for i, row in words.reset_index(drop=True).iterrows():
        col = i % per_row
        line = i // per_row
        raw = str(row["Word"])
        if is_en():                      # 英文界面直接显示原始英文词，不做二次译
            label = raw
        else:
            label = zh_word(raw)
            used[label] = used.get(label, 0) + 1
            if used[label] > 1:          # 两个英文词译成同一个中文时，带上原词区分
                label = f"{label}（{raw}）"
        xs.append(col)
        ys.append(-line)
        # 中文标签的字宽随字数变化：给每格留出固定像素预算，避免长词相互压字
        base_size = 13 + 17 * float(row["Weight"])
        sizes.append(min(base_size, 92 / max(len(label), 1)))
        colors.append(palette[min(int((1 - row["Weight"]) * len(palette)), len(palette) - 1)])
        texts.append(label)
        if is_en():
            hover.append(f"<b>{raw}</b><br>Sales covered {CURRENCY}{row['Revenue']:,.0f}"
                         f"<br>{int(row['Skus'])} SKUs<extra></extra>")
        else:
            hover.append(f"<b>{label}</b>（{raw}）<br>覆盖销售额 {CURRENCY}{row['Revenue']:,.0f}"
                         f"<br>{int(row['Skus'])} 个 SKU<extra></extra>")

    fig = go.Figure(go.Scatter(
        x=xs, y=ys, mode="text", text=texts,
        textfont=dict(size=sizes, color=colors, family=FONT_FAMILY),
        hovertemplate=hover, hoverlabel=dict(bgcolor="white"),
    ))
    rows = max(1, (len(words) + per_row - 1) // per_row)
    fig.update_xaxes(visible=False, range=[-0.6, per_row - 0.4])
    fig.update_yaxes(visible=False, range=[-rows + 0.4, 0.6])
    fig.update_layout(height=110 + 62 * rows, hovermode="closest")
    return _finish(fig, "商品语义：这家店在卖什么",
                   "字号/颜色=该词覆盖的销售额；词按 SKU 去重后累加")


# ---------------------------------------------------------------- 单品走势
def sku_trend_fig(trend: pd.DataFrame, gran: str = "monthly") -> go.Figure:
    """单个 SKU 在窗口内的销售额走势（下钻用的小图，粒度跟随全局）。"""
    if trend is None or trend.empty:
        return _empty("该商品在当前窗口没有销售记录")

    unit_cn, _ = GRAN_TEXT.get(gran, ("月", "月份"))
    label_col = "PeriodLabel" if "PeriodLabel" in trend.columns else "YearMonth"
    fig = go.Figure(
        go.Scatter(
            x=trend[label_col].astype(str), y=trend["Revenue"], mode="lines+markers",
            line=dict(color=COLOR_PRIMARY, width=2.2), marker=dict(size=5, color=COLOR_PRIMARY),
            fill="tozeroy", fillcolor="rgba(31,58,95,0.10)",
            hovertemplate="%{x}<br>销售额 " + CURRENCY + "%{y:,.0f}<extra></extra>",
        )
    )
    fig.update_xaxes(title_text=f"按{unit_cn}", type="category")
    fig.update_yaxes(title_text=f"销售额（{CURRENCY}）", tickformat=",.0f")
    fig.update_layout(height=250)
    return _finish(fig, "该商品的销售额走势", f"按{unit_cn}汇总")

