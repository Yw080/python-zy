"""步骤 02：用 pyecharts 生成可离线打开的静态分析报告。

报告与驾驶舱共用同一套分析层数据，图形由 Python 端 pyecharts 生成，
ECharts runtime 直接内联，双击 HTML 即可查看，不需要启动服务。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pyecharts import options as opts  # noqa: E402
from pyecharts.charts import Bar, Calendar, HeatMap, Line, Scatter  # noqa: E402
from pyecharts.charts.base import Base  # noqa: E402
from pyecharts.commons.utils import JsCode  # noqa: E402

from src.analytics import ReturnAnalytics  # noqa: E402
from src.config import COLORS, REPORT_HTML  # noqa: E402

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def _extract_body(html: str) -> str:
    """只保留 pyecharts 图表 div 与初始化脚本，去掉它自带的完整 HTML 外壳。"""
    matched = re.search(r"<body[^>]*>(.*)</body>", html, re.S)
    body = matched.group(1) if matched else html
    body = re.sub(r'<script[^>]+src="[^"]*"[^>]*>\s*</script>', "", body)
    return body.strip()


# render_embed() 默认返回完整文档并引用 CDN；统一改成"片段 + 本地 runtime"。
_original_render_embed = Base.render_embed


def _render_embed_body(self):
    return _extract_body(_original_render_embed(self))


Base.render_embed = _render_embed_body


def _axis_style() -> opts.AxisOpts:
    return opts.AxisOpts(
        axisline_opts=opts.LineStyleOpts(color=COLORS["line"]),
        axistick_opts=opts.AxisTickOpts(is_show=False),
        axislabel_opts=opts.LabelOpts(color=COLORS["muted"], font_size=10),
    )


def _value_axis(name: str = "") -> opts.AxisOpts:
    return opts.AxisOpts(
        name=name,
        type_="value",
        axisline_opts=opts.LineStyleOpts(is_show=False),
        axistick_opts=opts.AxisTickOpts(is_show=False),
        axislabel_opts=opts.LabelOpts(color=COLORS["muted"], font_size=10),
        splitline_opts=opts.SplitLineOpts(is_show=True, linestyle_opts=opts.LineStyleOpts(color=COLORS["line"], type_="dashed")),
    )


def _base() -> dict:
    return {
        "legend_opts": opts.LegendOpts(pos_top="0%", pos_right="0%", item_width=9, item_height=9,
                                       textstyle_opts=opts.TextStyleOpts(font_size=10, color=COLORS["muted"])),
        "tooltip_opts": opts.TooltipOpts(trigger="axis", background_color="#fff", border_color=COLORS["line"],
                                         textstyle_opts=opts.TextStyleOpts(font_size=11, color=COLORS["ink"])),
    }


def chart_trend(data: dict) -> str:
    rows = data["trend"]["rows"]
    labels = [row["label"] for row in rows]
    bar = (
        Bar(init_opts=opts.InitOpts(width="100%", height="330px", bg_color="transparent"))
        .add_xaxis(labels)
        .add_yaxis("净销售额", [round(row["net_revenue"], 2) for row in rows], stack="rev",
                   itemstyle_opts=opts.ItemStyleOpts(color=COLORS["blue_pale"], border_radius=[0, 0, 0, 0]),
                   label_opts=opts.LabelOpts(is_show=False))
        .add_yaxis("退货额", [round(row["return_amount"], 2) for row in rows], stack="rev",
                   itemstyle_opts=opts.ItemStyleOpts(color=COLORS["amber"], border_radius=[3, 3, 0, 0]),
                   label_opts=opts.LabelOpts(is_show=False))
        .extend_axis(yaxis=opts.AxisOpts(type_="value", name="退货率", axislabel_opts=opts.LabelOpts(formatter="{value}%", font_size=10, color=COLORS["muted"]),
                                        splitline_opts=opts.SplitLineOpts(is_show=False)))
        .set_global_opts(
            xaxis_opts=_axis_style(),
            yaxis_opts=_value_axis("金额"),
            **_base(),
        )
    )
    line = (
        Line()
        .add_xaxis(labels)
        .add_yaxis("退货率", [row["return_rate"] for row in rows], yaxis_index=1, is_smooth=True,
                   is_connect_nones=True, symbol="circle", symbol_size=5, z=10,
                   linestyle_opts=opts.LineStyleOpts(width=2, color=COLORS["blue900"]),
                   itemstyle_opts=opts.ItemStyleOpts(color=COLORS["blue900"]),
                   label_opts=opts.LabelOpts(is_show=False))
    )
    return bar.overlap(line).render_embed()


def chart_composition(data: dict) -> str:
    block = data["composition"]
    labels = [label[5:] if len(label) == 10 else label for label in block["labels"]]
    chart = Bar(init_opts=opts.InitOpts(width="100%", height="330px", bg_color="transparent"))
    chart.add_xaxis(labels)
    colors = [COLORS["blue900"], COLORS["blue500"], COLORS["amber"]]
    for index, series in enumerate(block["series"]):
        chart.add_yaxis(series["name"], series["values"], stack="kind",
                        itemstyle_opts=opts.ItemStyleOpts(color=colors[index]),
                        label_opts=opts.LabelOpts(is_show=False))
    return chart.set_global_opts(
        xaxis_opts=_axis_style(),
        yaxis_opts=_value_axis("退货额"),
        **_base(),
    ).render_embed()


def chart_calendar(data: dict) -> str:
    cells = data["calendar"]["cells"]
    values = sorted(cell["return_amount"] for cell in cells)
    p95 = values[int(len(values) * 0.95)] if values else 1
    chart = (
        Calendar(init_opts=opts.InitOpts(width="100%", height="190px", bg_color="transparent"))
        .add(
            series_name="退货额",
            yaxis_data=[[cell["date"], cell["return_amount"]] for cell in cells],
            calendar_opts=opts.CalendarOpts(
                range_=[data["calendar"]["start"], data["calendar"]["end"]],
                pos_top="30px", pos_left="56px", pos_right="20px",
                cell_size=["auto", 15],
                daylabel_opts=opts.CalendarDayLabelOpts(name_map="ZH", first_day=1, label_font_size=9, label_color=COLORS["muted"]),
                monthlabel_opts=opts.CalendarMonthLabelOpts(name_map="ZH", label_font_size=9, label_color=COLORS["muted"]),
                yearlabel_opts=opts.CalendarYearLabelOpts(is_show=False),
            ),
            label_opts=opts.LabelOpts(is_show=False),
        )
        .set_global_opts(
            visualmap_opts=opts.VisualMapOpts(
                min_=0, max_=max(1, p95), orient="horizontal", pos_bottom="0%", pos_left="center",
                item_width=10, item_height=70, is_calculable=False,
                range_text=["高", "低"],
                range_color=["#F3F7FD", "#D7E5F4", "#9BB9DA", "#3D78BD", "#0D2F5C"],
                textstyle_opts=opts.TextStyleOpts(font_size=9, color=COLORS["muted"]),
            ),
            tooltip_opts=opts.TooltipOpts(trigger="item"),
        )
    )
    return chart.render_embed()


def chart_heatmap(data: dict) -> str:
    block = data["heatmap"]
    hours = list(range(6, 22))
    points = []
    for weekday in range(7):
        for hour in hours:
            points.append([hours.index(hour), weekday, block["matrix"][weekday][hour]])
    chart = (
        HeatMap(init_opts=opts.InitOpts(width="100%", height="300px", bg_color="transparent"))
        .add_xaxis([f"{hour:02d}" for hour in hours])
        .add_yaxis("退货额", WEEKDAYS, points, label_opts=opts.LabelOpts(is_show=False))
        .set_global_opts(
            xaxis_opts=_axis_style(),
            yaxis_opts=opts.AxisOpts(type_="category", is_inverse=True,
                                      axisline_opts=opts.LineStyleOpts(is_show=False),
                                      axistick_opts=opts.AxisTickOpts(is_show=False),
                                      axislabel_opts=opts.LabelOpts(font_size=10, color=COLORS["muted"])),
            visualmap_opts=opts.VisualMapOpts(
                min_=0, max_=max(1, sorted(point[2] for point in points)[int(len(points) * 0.95)]),
                orient="horizontal", pos_bottom="0%", pos_left="center",
                is_calculable=False, range_text=["高", "低"],
                range_color=["#F5F8FD", "#DCE8F6", "#9BB9DA", "#3D78BD", "#0D2F5C"],
            ),
            tooltip_opts=opts.TooltipOpts(trigger="item"),
        )
    )
    return chart.render_embed()


def chart_countries(data: dict) -> str:
    rows = list(reversed(data["countries"]["rows"]))
    chart = (
        Bar(init_opts=opts.InitOpts(width="100%", height="320px", bg_color="transparent"))
        .add_xaxis([row["label"] for row in rows])
        .add_yaxis("退货额", [row["return_amount"] for row in rows],
                   category_gap="42%",
                   itemstyle_opts=opts.ItemStyleOpts(color=COLORS["blue"]),
                   label_opts=opts.LabelOpts(is_show=True, position="right", font_size=9,
                                             color=COLORS["muted"], formatter=JsCode("function(p){return p.dataIndex>=0 ? '' : '';}")))
        .reversal_axis()
        .set_global_opts(
            xaxis_opts=_value_axis("退货额"),
            yaxis_opts=opts.AxisOpts(type_="category", axisline_opts=opts.LineStyleOpts(is_show=False),
                                      axistick_opts=opts.AxisTickOpts(is_show=False),
                                      axislabel_opts=opts.LabelOpts(font_size=10, color=COLORS["muted"])),
            **_base(),
        )
    )
    return chart.render_embed()


def chart_pareto(data: dict) -> str:
    block = data["pareto"]
    # 与前端一致：用 20 个等量分位，避免上千根细柱糊成一片。
    buckets = block.get("buckets") or []
    labels = [bucket["label"] for bucket in buckets]
    bar = (
        Bar(init_opts=opts.InitOpts(width="100%", height="320px", bg_color="transparent"))
        .add_xaxis(labels)
        .add_yaxis("分位退货额", [bucket["return_amount"] for bucket in buckets],
                   itemstyle_opts=opts.ItemStyleOpts(color=COLORS["blue500"]),
                   label_opts=opts.LabelOpts(is_show=False))
        .extend_axis(yaxis=opts.AxisOpts(type_="value", name="累计占比", max_=100,
                                        axislabel_opts=opts.LabelOpts(formatter="{value}%", font_size=10, color=COLORS["muted"]),
                                        splitline_opts=opts.SplitLineOpts(is_show=False)))
        .set_global_opts(
            xaxis_opts=opts.AxisOpts(type_="category",
                                     axisline_opts=opts.LineStyleOpts(color=COLORS["line"]),
                                     axislabel_opts=opts.LabelOpts(font_size=9, color=COLORS["muted"], rotate=30)),
            yaxis_opts=_value_axis("退货额"), **_base())
    )
    line = (
        Line()
        .add_xaxis(labels)
        .add_yaxis("累计占比", [bucket["cum_share"] for bucket in buckets], yaxis_index=1,
                   is_smooth=True, is_symbol_show=False,
                   linestyle_opts=opts.LineStyleOpts(width=2, color=COLORS["amber"]),
                   label_opts=opts.LabelOpts(is_show=False))
    )
    return bar.overlap(line).render_embed()


def chart_price(data: dict) -> str:
    rows = data["price_band"]["rows"]
    labels = [row["band"].replace("低价带 ", "").replace("高价带 ", "") for row in rows]
    bar = (
        Bar(init_opts=opts.InitOpts(width="100%", height="300px", bg_color="transparent"))
        .add_xaxis(labels)
        .add_yaxis("销售额", [row["revenue"] for row in rows],
                   itemstyle_opts=opts.ItemStyleOpts(color=COLORS["blue100"]),
                   label_opts=opts.LabelOpts(is_show=False))
        .extend_axis(yaxis=opts.AxisOpts(type_="value", name="退货率",
                                        axislabel_opts=opts.LabelOpts(formatter="{value}%", font_size=10, color=COLORS["muted"]),
                                        splitline_opts=opts.SplitLineOpts(is_show=False)))
        .set_global_opts(xaxis_opts=_axis_style(), yaxis_opts=_value_axis("销售额"), **_base())
    )
    line = (
        Line()
        .add_xaxis(labels)
        .add_yaxis("退货率", [row["return_rate"] for row in rows], yaxis_index=1, is_smooth=True,
                   symbol="circle", symbol_size=6,
                   linestyle_opts=opts.LineStyleOpts(width=2, color=COLORS["rust"]),
                   itemstyle_opts=opts.ItemStyleOpts(color=COLORS["rust"]),
                   label_opts=opts.LabelOpts(is_show=False))
    )
    return bar.overlap(line).render_embed()


def chart_risk(data: dict) -> str:
    points = data["risk"]["points"]
    groups = [("低风险", COLORS["blue300"]), ("中风险", COLORS["amber"]), ("高风险", COLORS["rust"])]
    chart = Scatter(init_opts=opts.InitOpts(width="100%", height="330px", bg_color="transparent"))
    chart.add_xaxis([point["units"] for point in points])
    for name, color in groups:
        subset = [point for point in points if point["risk"] == name]
        chart.add_yaxis(
            name,
            [[point["units"], point["return_rate"]] for point in subset],
            symbol_size=JsCode("function (data) { return Math.max(7, Math.min(38, Math.sqrt(data[2] || 10) * 0.55)); }"),
            itemstyle_opts=opts.ItemStyleOpts(color=color, opacity=0.78),
            label_opts=opts.LabelOpts(is_show=False),
        )
    return chart.set_global_opts(
        xaxis_opts=opts.AxisOpts(type_="log", name="销量（件，对数）",
                                  axisline_opts=opts.LineStyleOpts(color=COLORS["line"]),
                                  axislabel_opts=opts.LabelOpts(font_size=9, color=COLORS["muted"]),
                                  splitline_opts=opts.SplitLineOpts(is_show=True, linestyle_opts=opts.LineStyleOpts(color=COLORS["line"], type_="dashed"))),
        yaxis_opts=opts.AxisOpts(type_="value", name="退货率",
                                  axislabel_opts=opts.LabelOpts(formatter="{value}%", font_size=9, color=COLORS["muted"]),
                                  splitline_opts=opts.SplitLineOpts(is_show=True, linestyle_opts=opts.LineStyleOpts(color=COLORS["line"], type_="dashed"))),
        tooltip_opts=opts.TooltipOpts(trigger="item", background_color="#fff", border_color=COLORS["line"]),
        legend_opts=opts.LegendOpts(pos_top="0%", pos_right="0%", item_width=9, item_height=9,
                                     textstyle_opts=opts.TextStyleOpts(font_size=10, color=COLORS["muted"])),
    ).render_embed()


def chart_rfm(data: dict) -> str:
    rows = sorted(data["rfm"]["rows"], key=lambda row: row["return_rate"])
    # 金额堆叠会被大客群的销售额淹没，静态报告改看"哪类客群退货率最高"。
    chart = (
        Bar(init_opts=opts.InitOpts(width="100%", height="330px", bg_color="transparent"))
        .add_xaxis([row["segment"] for row in rows])
        .add_yaxis(
            "退货率",
            [row["return_rate"] for row in rows],
            category_gap="46%",
            itemstyle_opts=opts.ItemStyleOpts(color=COLORS["blue500"]),
            label_opts=opts.LabelOpts(is_show=True, position="right", font_size=9,
                                      color=COLORS["muted"], formatter="{c}%"),
        )
        .reversal_axis()
        .set_global_opts(
            xaxis_opts=_value_axis("退货率 %"),
            yaxis_opts=opts.AxisOpts(type_="category", axisline_opts=opts.LineStyleOpts(is_show=False),
                                      axistick_opts=opts.AxisTickOpts(is_show=False),
                                      axislabel_opts=opts.LabelOpts(font_size=10, color=COLORS["muted"])),
            **_base(),
        )
    )
    chart.options["grid"] = {"left": "92px", "right": "64px", "top": "18px", "bottom": "28px"}
    return chart.render_embed()


def chart_products(data: dict) -> str:
    rows = list(reversed(data["products"]["rows"][:10]))
    chart = (
        Bar(init_opts=opts.InitOpts(width="100%", height="360px", bg_color="transparent"))
        .add_xaxis([row["description"][:24] for row in rows])
        .add_yaxis("退货额", [row["return_amount"] for row in rows], category_gap="38%",
                   itemstyle_opts=opts.ItemStyleOpts(color=COLORS["rust"]),
                   label_opts=opts.LabelOpts(is_show=False))
        .reversal_axis()
        .set_global_opts(
            xaxis_opts=_value_axis("退货额"),
            yaxis_opts=opts.AxisOpts(type_="category", axisline_opts=opts.LineStyleOpts(is_show=False),
                                      axistick_opts=opts.AxisTickOpts(is_show=False),
                                      axislabel_opts=opts.LabelOpts(font_size=9, color=COLORS["muted"])),
            **_base(),
        )
    )
    chart.options["grid"] = {"left": "196px", "right": "56px", "top": "18px", "bottom": "28px"}
    return chart.render_embed()


REPORT_CSS = """
:root{--ink:#101b2d;--muted:#5f7089;--muted2:#8a99ad;--line:#e3e9f2;--blue:#1f5aa6;--bg:#f5f7fb;}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:"Inter","Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;line-height:1.7}
.page{max-width:1180px;margin:0 auto;padding:48px 32px 64px}
.eyebrow{font-family:Consolas,monospace;font-size:10px;letter-spacing:.16em;color:var(--blue);text-transform:uppercase}
h1{font-size:46px;line-height:1.1;letter-spacing:-.03em;margin:14px 0 12px}
h1 span{color:var(--blue)}
.lede{color:var(--muted);font-size:13px;max-width:760px}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:1px;background:var(--line);border:1px solid var(--line);border-radius:14px;overflow:hidden;margin:28px 0 8px}
.kpis div{background:#fff;padding:14px 16px}
.kpis span{display:block;font-size:10px;color:var(--muted2)}
.kpis strong{font-size:19px;font-weight:600;font-variant-numeric:tabular-nums}
.section{background:#fff;border:1px solid var(--line);border-radius:16px;padding:22px 24px 12px;margin-top:16px;box-shadow:0 8px 26px rgba(16,27,45,.04)}
.section h2{font-size:16px;margin:0 0 4px}
.section p.note{font-size:11px;color:var(--muted2);margin:0 0 12px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.conclusion{background:linear-gradient(155deg,#0d2f5c,#17497f);color:#eaf2fc;border-radius:18px;padding:30px;margin-top:22px}
.conclusion h2{font-size:22px;margin:0 0 12px}
.conclusion ol{margin:0;padding-left:18px}
.conclusion li{font-size:12px;line-height:1.9;color:rgba(234,242,252,.82)}
.footer{display:flex;justify-content:space-between;font-size:10px;color:var(--muted2);border-top:1px solid var(--line);margin-top:28px;padding-top:14px}
@media(max-width:900px){.kpis{grid-template-columns:repeat(3,1fr)}.grid2{grid-template-columns:1fr}}
"""


def build_body(data: dict, quality: dict) -> str:
    kpis = data["kpis"]
    meta = data["meta"]
    insights = "".join(
        f"<li><b>{item['title']}：</b>{item['text']}</li>" for item in data["insights"][:5]
    )
    return f"""
<div class="page">
  <p class="eyebrow">EXHIBIT 02 · RETURN &amp; FULFILMENT RISK · {quality['cleaning']['date_start'][:10]} — {quality['cleaning']['date_end'][:10]}</p>
  <h1>退货不是噪声，<br><span>是利润的漏点。</span></h1>
  <p class="lede">本报告由 Python（pandas + pyecharts）从 399,654 行交易明细生成，口径与交互式驾驶舱完全一致：
  默认剔除单笔 ≥1000 件的大额交易，单独观察结构性退货；取消单与负数量调整分账统计。
  当前观察窗 {meta['start']} 至 {meta['end']}，共 {meta['days']} 天。</p>

  <div class="kpis">
    <div><span>销售额</span><strong>£{kpis['revenue']['value']:,.0f}</strong></div>
    <div><span>净销售额</span><strong>£{kpis['net_revenue']['value']:,.0f}</strong></div>
    <div><span>退货额</span><strong>£{kpis['return_amount']['value']:,.0f}</strong></div>
    <div><span>退货率</span><strong>{kpis['return_rate']['value']:.2f}%</strong></div>
    <div><span>高风险 SKU</span><strong>{kpis['risk_sku']['value']:.0f}</strong></div>
    <div><span>活跃客户</span><strong>{kpis['customers']['value']:,.0f}</strong></div>
  </div>

  <section class="section">
    <h2>01 退货与净销售走势</h2>
    <p class="note">堆叠柱把销售额拆成"净销售 + 退货"，折线是退货率；这样不会用两条独立柱制造"退货在增长"的误读。</p>
    {chart_trend(data)}
  </section>

  <div class="grid2">
    <section class="section">
      <h2>02 退货构成</h2>
      <p class="note">取消单按发票行数拆成单行 / 小单 / 批量，回答"退货是零散撤销，还是整单批量撤销"。</p>
      {chart_composition(data)}
    </section>
    <section class="section">
      <h2>07 价格带风险</h2>
      <p class="note">销售额与退货率双轴；右轴不从 0 开始会误导，因此这里固定从 0 起。</p>
      {chart_price(data)}
    </section>
  </div>

  <section class="section">
    <h2>03 退货日历</h2>
    <p class="note">每个格子是一天；颜色按 95 分位截断，避免单笔异常单把整年颜色压平。</p>
    {chart_calendar(data)}
  </section>

  <div class="grid2">
    <section class="section">
      <h2>04 周内节律</h2>
      <p class="note">星期 × 小时的退货额热力图，用于排班与客服资源安排。</p>
      {chart_heatmap(data)}
    </section>
    <section class="section">
      <h2>06 退货集中度</h2>
      <p class="note">帕累托曲线：前 20% 的 SKU 贡献了 {data['pareto']['top20_share']:.1f}% 的退货额。</p>
      {chart_pareto(data)}
    </section>
  </div>

  <section class="section">
    <h2>05 市场对比</h2>
    <p class="note">按退货额排序；英国本土占比高是市场结构，不是"英国人更爱退货"。</p>
    {chart_countries(data)}
  </section>

  <section class="section">
    <h2>08 风险矩阵</h2>
    <p class="note">横轴销量（对数）、纵轴退货率、气泡大小是退货额；红点表示退货率 ≥10% 且退货额 ≥£100。</p>
    {chart_risk(data)}
  </section>

  <div class="grid2">
    <section class="section">
      <h2>09 客群退货</h2>
      <p class="note">按退货率排序：先看"最该优先挽回"的客群，而不是销售额最大的客群。</p>
      {chart_rfm(data)}
    </section>
    <section class="section">
      <h2>10 商品退货榜</h2>
      <p class="note">退货额 TOP10；单看退货率会误伤低价高销量商品，所以同时看金额。</p>
      {chart_products(data)}
    </section>
  </div>

  <section class="conclusion">
    <h2>把图表，翻译成下一步。</h2>
    <ol>{insights}</ol>
  </section>

  <div class="footer">
    <span>退货与履约风险驾驶舱 · 静态报告 v1.0.0</span>
    <span>数据：UCI Online Retail · CC BY 4.0 · 图形：pyecharts</span>
  </div>
</div>
"""


def main() -> int:
    analytics = ReturnAnalytics()
    data = analytics.dashboard({})
    quality = json.loads((ROOT / "data" / "processed" / "data_quality.json").read_text(encoding="utf-8"))
    runtime = (ROOT / "dashboard" / "assets" / "vendor" / "echarts.min.js").read_text(encoding="utf-8")
    runtime = runtime.replace("</script", "<\\/script")

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>退货与履约风险 · 静态分析报告</title>
<style>{REPORT_CSS}</style>
<script>{runtime}</script>
</head>
<body>
{build_body(data, quality)}
</body>
</html>"""

    REPORT_HTML.parent.mkdir(parents=True, exist_ok=True)
    REPORT_HTML.write_text(html, encoding="utf-8")
    print(f"静态报告已生成：{REPORT_HTML}")
    print(f"文件大小：{REPORT_HTML.stat().st_size / 1024 / 1024:.2f} MB（含内联 ECharts，可离线打开）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())





