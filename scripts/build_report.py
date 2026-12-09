"""生成自包含静态报告：一个 HTML 文件，双击就能看，不需要启动服务。

用法::

    python scripts/build_report.py               # 全周期
    python scripts/build_report.py --start 2011-09-11 --end 2011-12-09

为什么要有它：
1. 答辩现场可能断网、可能服务起不来，静态报告是兜底交付；
2. 报告把"结论 + 证据图 + 口径"放在一份文件里，老师不必在页面上来回点；
3. 生成的 HTML 内联了 plotly 运行时，拷走即可打开，不依赖任何 CDN。

视觉与在线仪表板同源：版面组件全部来自 ``src/ui.py``，这里只补一段"无 Streamlit"
的页面级样式（背景、卡片容器、表格），因此两个版本的配色、编号与卡片结构保持一致。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import analysis as an  # noqa: E402
from src import charts as ch  # noqa: E402
from src import i18n  # noqa: E402
from src import ui  # noqa: E402
from src.config import (  # noqa: E402
    CURRENCY,
    QUALITY_JSON,
    RETURNS_PARQUET,
    RFM_SEGMENTS,
    ROOT_DIR,
    SALES_PARQUET,
)
from src.data_clean import build_rfm  # noqa: E402
from src.sku_zh import sku_name  # noqa: E402

REPORT_PATH = ROOT_DIR / "reports" / "retail_insight_report.html"
REPORT_PATH_EN = ROOT_DIR / "reports" / "retail_insight_report_en.html"
VERSION = "v1.10.2"

# 页面级补充样式：ui.CSS 里有部分选择器是 Streamlit 专用的，这里补上静态页需要的容器
EXTRA_CSS = """
<style>
body { margin:0; color:var(--ink); font-family:var(--sans); -webkit-font-smoothing:antialiased;
  background:
    radial-gradient(1200px 620px at 10% -12%, #E7EBFF 0%, rgba(231,235,255,0) 58%),
    radial-gradient(940px 540px at 96% -6%, #F3ECFF 0%, rgba(243,236,255,0) 55%),
    var(--paper); }
.wrap { position:relative; z-index:1; max-width:1320px; margin:0 auto; padding:22px 26px 40px; }
.card { background:var(--card); border:1px solid #EDF0F7;
  border-radius:var(--radius); padding:8px 18px 14px; margin:0 0 18px;
  box-shadow:0 12px 28px rgba(23,31,56,.055); }
.grid2 { display:grid; grid-template-columns:1fr 1fr; gap:16px; }
table.tbl { width:100%; border-collapse:collapse; font-size:12px; margin-top:8px; }
table.tbl th { text-align:left; font-weight:600; color:#98A1B6; font-size:11px;
  letter-spacing:.04em; padding:6px 10px; border-bottom:1px solid var(--line-2); }
table.tbl td { padding:7px 10px; border-top:1px solid #F2F4FB; color:#525C74; }
table.tbl td.num, table.tbl th.num { text-align:right; font-variant-numeric:tabular-nums; }
.note { font-size:11.5px; color:#8A93A8; line-height:1.85; margin:6px 0 0; }
.offline { display:inline-flex; align-items:center; gap:6px; padding:3px 10px; border-radius:999px;
  border:1px solid #DFE3FF; background:#EEF0FF; color:#4F46E5; font-size:11.5px; }
@media (max-width: 900px) { .grid2 { grid-template-columns:1fr; } }
</style>
"""


def E(zh: str, en: str) -> str:
    """报告中数字夹在句中的动态句子：整句翻译表对不上，就在生成处直接分语言。"""
    return en if i18n.is_en() else zh


def _money(value: float) -> str:
    if value is None or pd.isna(value):
        return "—"
    if abs(value) >= 1_000_000:
        return f"{CURRENCY}{value / 1_000_000:.2f}M"
    if abs(value) >= 1_000:
        return f"{CURRENCY}{value / 1_000:.1f}K"
    if abs(value) >= 100:
        return f"{CURRENCY}{value:,.0f}"
    return f"{CURRENCY}{value:,.2f}"


def _num(value: float) -> str:
    return f"{value:,.0f}" if value is not None and not pd.isna(value) else "—"


def _fig_html(fig, first: bool) -> str:
    """第一个图内联 plotly 运行时，其余复用，保证单文件离线可看。

    图内标题由卡片头承担，这里用 ``ui.in_card`` 统一去掉，避免重复。
    """
    return ui.in_card(i18n.fig_en(fig)).to_html(
        full_html=False,
        include_plotlyjs="inline" if first else False,
        config={
            "displayModeBar": False, "responsive": True, "scrollZoom": True,
            "displaylogo": False, "doubleClick": "reset",
        },
        default_height=430,
    )


def _card(index: str, title: str, subtitle: str, chart_type: str, tip: str,
          body: str, stat: str = "", stat_label: str = "", foot: str = "") -> str:
    """静态页的图表卡：结构与在线版 chart_card 完全一致，只是用 div 代替 st.container。"""
    return (
        '<section class="card">'
        + ui.card_head(index, title, subtitle, stat, stat_label, tip)
        + (ui.type_strip(chart_type) if chart_type else "")
        + body
        + (ui.card_foot(foot) if foot else "")
        + "</section>"
    )


def _table(headers: list[tuple[str, bool]], rows: list[list[str]]) -> str:
    """简单表格：headers = (列名, 是否右对齐)。"""
    head = "".join(f'<th class="{"num" if right else ""}">{ui.esc(i18n.tr(name))}</th>'
                   for name, right in headers)
    body = "".join(
        "<tr>" + "".join(
            f'<td class="{"num" if right else ""}">{ui.esc(i18n.tr(str(cell)))}</td>'
            for cell, (_, right) in zip(row, headers)
        ) + "</tr>"
        for row in rows
    )
    return f'<table class="tbl"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _lang_switch(lang: str) -> str:
    """报告版语言开关：中文版与英文版互相跳转（各是一份自包含文件）。"""
    def a(href: str, text: str, on: bool) -> str:
        return f'<a href="{href}"{" class=\"on\"" if on else ""}>{text}</a>'
    return ('<span class="langsw">' + a("retail_insight_report.html", "中文", lang == "zh")
            + "<i></i>" + a("retail_insight_report_en.html", "EN", lang == "en") + "</span>")


def build(start: date | None, end: date | None, lang: str = "zh") -> Path:
    i18n.set_lang(lang)
    sales = pd.read_parquet(SALES_PARQUET)
    returns = pd.read_parquet(RETURNS_PARQUET)
    meta = json.loads(QUALITY_JSON.read_text(encoding="utf-8")) if QUALITY_JSON.exists() else {}

    view = an.filter_sales(sales, start, end)
    view_ret = an.filter_returns(returns, start, end)
    if view.empty:
        raise SystemExit("该窗口没有销售数据，请检查日期参数。")

    k = an.kpis(view, view_ret)
    trend, gran = an.trend_series(view)
    country_top = an.country_top(view, n=10)
    cat_stats = an.category_stats(view)
    amounts = an.invoice_amounts(view)
    stats = an.amount_stats(view)
    sku = an.sku_price_volume(view, view_ret)
    corr = an.price_volume_corr(sku)
    pareto = an.pareto_customers(view)
    cuts = an.pareto_cut_points(view)
    rfm, snapshot = build_rfm(view)
    seg = an.rfm_segment_summary(rfm)
    matrix = an.rfm_type_matrix(rfm)
    heat, _ = an.returns_by_country_month(view, view_ret, top_n=8)
    words = an.keywords(view, n=12)
    hours, peak = an.hour_heatmap(view)
    insights = an.build_insights(k, cuts, stats, corr, seg, trend, gran)

    # 观察窗卡里的月度柱：与在线版一致，取最近 12 个月
    months = (view.groupby("YearMonth", observed=True)["Revenue"].sum()
              .sort_index().tail(12).tolist())
    total_rev = float(view["Revenue"].sum()) or 1.0
    uk_share = float(view.loc[view["CountryClean"] == "United Kingdom", "Revenue"].sum() / total_rev)

    start_lbl = (start or view["InvoiceDate"].min().date()).isoformat()
    end_lbl = (end or view["InvoiceDate"].max().date()).isoformat()
    span_days = (pd.Timestamp(end_lbl) - pd.Timestamp(start_lbl)).days + 1
    gran_cn = an.granularity_label(gran)
    raw_rows = meta.get("source", {}).get("raw_rows", 1_067_371)

    # ---------------------------------------------------------- 顶部：品牌条 / 英雄区 / 筛选条
    top_html = (
        ui.brand_bar("电商销售与用户行为洞察", "RETAIL INSIGHT · 经营简报",
                     "UCI ONLINE RETAIL II · OFFLINE REPORT", switch=_lang_switch(lang))
        + ui.hero_block(
            "EXHIBIT 01", "RETAIL INTELLIGENCE / 2009.12—2011.12",
            "把 106.7 万行真实交易，<br><em>拆成能行动的经营信号。</em>",
            "一家英国线上礼品批发商的 25 个月发票流水：谁在贡献营收、什么时候卖得动、"
            "什么在漏水、谁快走了。这里不堆图表，每张图只回答一个问题。",
            [(_num(len(view)), "有效销售行"), (_num(k["customers"]), "可识别客户"),
             (_num(k["countries"]), "市场 / 国家"), (_num(k["skus"]), "在售 SKU")],
            ui.window_card(
                pd.Timestamp(start_lbl).strftime("%m.%d"), pd.Timestamp(end_lbl).strftime("%m.%d"),
                f"{pd.Timestamp(start_lbl).year}—{pd.Timestamp(end_lbl).year} · "
                f"{span_days} 天 · 按{gran_cn}汇总",
                months, f"数据截止 {end_lbl}", f"{CURRENCY} · 有效销售口径",
            ),
        )
        + ui.filter_bar([
            ("窗口", f"{start_lbl} ~ {end_lbl}（{span_days} 天）", ""),
            ("国家", f"全部 {k['countries']} 个", ""),
            ("品类", "全部品类", ""),
            ("大额单", "保留", ""),
            ("形态", "离线快照（不含交互筛选）", "warn"),
        ])
    )

    # ---------------------------------------------------------- KPI
    spark_rev = ui.spark_svg(trend["Revenue"]) if len(trend) >= 2 else ""
    spark_ord = ui.spark_svg(trend["Orders"], color=ui.AMBER_2) if len(trend) >= 2 else ""
    kpi_html = ui.kpi_row([
        ui.kpi("01", "销售额", _money(k["revenue"]), "GBP", spark=spark_rev,
               hint=f"{_num(k['orders'])} 单"),
        ui.kpi("02", "订单数", _num(k["orders"]), "ORDERS", spark=spark_ord,
               hint=f"客单价 {_money(k['aov'])}"),
        ui.kpi("03", "有 ID 客户数", _num(k["customers"]), "CUSTOMERS",
               hint=f'另有 {k["anonymous_revenue_share"]:.1%} 销售额来自匿名客户'),
        ui.kpi("04", "客单价", _money(k["aov"]), "AOV", hint=f"件单价 {_money(k['asp'])}"),
        ui.kpi("05", "退货率", f'{k["return_rate"]:.2%}', "RETURN", risk=True,
               hint=f'退货额 {_money(k["return_amount"])} / {_num(k["return_orders"])} 单'),
    ]) + ui.kpi_caption("退货率 = 退货额 ÷ 销售额，越低越好；客户类指标只统计有 CustomerID 的交易。")

    # ---------------------------------------------------------- 信号面板
    actions = [
        ("客户分层运营", "把「重要挽留 + 重要保持」导出成召回名单，30/60/90 天阶梯触达；"
                     "前 10% 客户配专属对接。"),
        ("旺季提前备货", "峰值集中在 Q4，按峰值月的品类结构提前 6–8 周备货，"
                     "优先保障厨房与餐具、家居装饰。"),
        ("退货先查市场", "先复核热力图上颜色最深的「月份 × 国家」格对应的商品页与包装，"
                     "再考虑收紧退换政策。"),
        ("定价看弹性", "单价与销量负相关是共变关系；调价前做同品类对照测试，不直接外推。"),
    ]
    signal_html = ui.signal_panel(
        "把图表，翻译成下一步。",
        "以下判断由本窗口数据实时计算，数字可在在线仪表板中逐项复算；"
        "它们是运营讨论的起点，而不是终点。",
        insights, actions,
    )

    # ---------------------------------------------------------- 图表卡
    peak_rev = float(trend["Revenue"].max()) if len(trend) else 0.0
    peak_label = ""
    if len(trend):
        row = trend.loc[trend["Revenue"].idxmax()]
        peak_label = str(row.get("PeriodLabel", row.get("YearMonth", "")))

    top_country = country_top.iloc[0] if not country_top.empty else None
    cat_top = cat_stats.sort_values("Revenue", ascending=False).iloc[0] if not cat_stats.empty else None
    top_seg = seg.sort_values("Revenue", ascending=False).iloc[0] if not seg.empty else None
    top_word = words.iloc[0] if not words.empty else None
    cut5 = next((c for c in cuts if abs(c["cust_share"] - 0.05) < 1e-9), None)
    top_sku = sku.sort_values("Revenue", ascending=False).head(15)

    blocks: list[str] = [
        _card(
            "G01", f"销售趋势（按{gran_cn}汇总）",
            "销售额（面积）与订单数（橙线，右轴）；窗口变短自动切到更细的粒度",
            f"时间型 · 双轴折线 / 按{gran_cn}自适应",
            "时间是连续量，用折线表达趋势与拐点；销售额与订单数量纲差 3 个数量级，必须双轴。"
            "窗口 ≤31 天按日、≤210 天按周、更长按月；首尾覆盖不足的桶用虚点线标注。",
            _fig_html(ch.trend_fig(trend, gran), True),
            _money(peak_rev), f"峰值{gran_cn}销售额 · {peak_label}",
            f"当前按<b>{gran_cn}</b>汇总，共 {len(trend)} 个点；"
            "点线标注的是覆盖不足的桶（数据截断，不是经营下滑）。",
        ),
        _card(
            "G02", "哪些市场在贡献销售额",
            "Top 10 国家 / 地区；条形数字为该国销售额占比",
            "比较型 · 横向条形",
            "国家名较长、只比大小，横向条形的长度编码最准确；"
            "英国占比过高，饼图会退化成一个整圆加一圈细线。",
            ui.share_track("英国本土占比", uk_share,
                           "单一市场依赖是本作品最重要的风险结论：海外长尾合计不足 15%。")
            + _fig_html(ch.country_bar_fig(country_top), False),
            _money(float(top_country["Revenue"])) if top_country is not None else "—",
            f"第一市场 · {top_country['CountryClean'] if top_country is not None else '—'}",
            "在线版可点击条形下钻该国；离线报告为固定快照。",
        ),
        _card(
            "G10", "周内 × 小时订单密度",
            "7 天 × 14 个营业时段的订单数；白色圆环是峰值格",
            "分布型 · 热力图",
            "两个离散维度交叉 + 计数型指标，热力图最紧凑；"
            "格子太小放不下数字，所以只在峰值格画圆环，数值进副标题与悬停。",
            _fig_html(ch.hour_heatmap_fig(hours, peak), False),
            f"{peak['orders']:,} 单" if peak else "—",
            f"峰值 · {peak['label']}" if peak else "峰值",
            (f"营业时段 07:00–20:00；周末两天订单占 {peak['weekend_share']:.1%}。"
             if peak and "weekend_share" in peak else "营业时段 07:00–20:00。"),
        ),
        _card(
            "G03", "品类结构",
            "11 个一级品类（关键词映射）+「其他」；条内标注份额",
            "比较 + 比例 · 横向条形",
            "品类是可排序类别，份额用文字标注比再画一个饼图更省版面；"
            "堆叠柱会把 12 个品类压成一条色带，难以比较。",
            _fig_html(ch.category_bar_fig(cat_stats), False),
            f"{cat_top['Share']:.1%}" if cat_top is not None and "Share" in cat_top else "—",
            f"{cat_top['Category']} 占比" if cat_top is not None else "第一品类",
            "映射表 data/category_map.csv 公开可评审；未命中归「其他」并公开占比。",
        ),
        _card(
            "G04", "订单金额分布",
            "对数直方图 + 箱线图；参考线为中位数与均值",
            "分布型 · 对数直方 + 箱线",
            "金额强右偏（最大 £168,470 vs 中位 £303），线性横轴会把 95% 的数据挤成一根柱；"
            "箱线补中位数与离群点。",
            _fig_html(ch.order_amount_fig(amounts), False),
            _money(stats["median"]) if stats else "—", "中位数",
            (f"均值 {_money(stats['mean'])} · P95 {_money(stats['p95'])} · "
             f"P99 {_money(stats['p99'])} · 最大 {_money(stats['max'])}；"
             f"前 1% 订单贡献 {stats['top1pct_share']:.1%} 销售额。") if stats else "",
        ),
        _card(
            "G05", "价格与销量的关系",
            "每点一个 SKU；虚线为中位单价与中位销量，橙色菱形为销售额 Top 8",
            "关联型 · 双对数散点",
            "两个连续变量看关系用散点；双对数同时处理长尾与近似弹性。"
            "这张图只留两个通道（单价、销量），退货率与销售额放进悬停，避免几千个点上叠色阶和大小。",
            _fig_html(ch.price_volume_fig(sku, corr), False)
            + ui.scatter_legend(),
            f"{corr.get('spearman', float('nan')):.2f}" if corr else "—",
            f"Spearman ρ · {corr.get('n', 0):,} 个 SKU",
            "相关系数只说明共变方向：单价越高的 SKU 卖得越少，"
            "不能解释成「涨价导致销量下降」。",
        ),
        _card(
            "G07", "客户贡献帕累托",
            "按销售额百分位分桶 + 累计占比线；80% 参考线标出「关键少数」",
            "进阶比较 · 分桶柱 + 累计线",
            "数千个客户直接画柱会糊成一片，按百分位分桶后才可读；"
            "累计线才能回答「前 x% 客户贡献多少」。",
            _fig_html(ch.pareto_fig(pareto, cuts), False)
            + ui.stat_row([
                (f"前 {c['cust_share']:.0%} 客户", f"{c['revenue_share']:.1%}",
                 f"贡献 {c['revenue_share']:.1%} 的客户销售额，{c['customers']:,} 人，"
                 f"{CURRENCY}{c['revenue']:,.0f}")
                for c in cuts
            ]),
            f"{cut5['revenue_share']:.1%}" if cut5 else "—", "前 5% 客户贡献",
            "切点金额为累计口径；随筛选窗口重算，不是写死的快照。",
        ),
        _card(
            "G06", "RFM 客群结构",
            "环形看占比，R×F 矩阵看二维关系",
            "比例 + 关联 · 环形图 / 热力矩阵",
            "环形讲结构（八类占比），矩阵讲二维关系（最近买但不常买的是谁）；"
            "单纯饼图给不出第二层信息。",
            _fig_html(ch.rfm_fig(seg, matrix), False)
            + _table(
                [("客群", False), ("人数", True), ("人数占比", True), ("贡献销售额", True),
                 ("销售额占比", True), ("平均最近购买", True), ("平均订单数", True),
                 ("平均消费", True), ("运营含义", False)],
                [[str(r["Segment"]), _num(r["Customers"]), f"{r['Share']:.1%}",
                  f"{CURRENCY}{r['Revenue']:,.0f}", f"{r['RevenueShare']:.1%}",
                  f"{r['AvgRecency']:.0f} 天前", f"{r['AvgFrequency']:.1f}",
                  f"{CURRENCY}{r['AvgMonetary']:,.0f}",
                  RFM_SEGMENTS.get(str(r["Segment"]), ("", ""))[1]]
                 for _, r in seg.iterrows()],
            ),
            f"{top_seg['RevenueShare']:.1%}" if top_seg is not None else "—",
            f"{top_seg['Segment']} 贡献" if top_seg is not None else "客群",
            E(f"RFM 快照日 {snapshot or '—'}；R/F/M 各按分位打 1–5 分，4–5 分记为「高」，"
              "因此八类各约占 1/8。在线版可点环形图下钻该客群客户名单。",
              f"RFM snapshot {snapshot or '—'}; R, F and M are each scored 1–5 by quantile, "
              "4–5 counts as high, so the eight segments hold about 1/8 each. In the live "
              "dashboard the ring can be clicked to drill into that segment's customer list."),
        ),
        _card(
            "G08", "退货异常定位",
            "月 × 国家退货率热力图；样本不足的格子显示「—」",
            "进阶关联 · 热力图",
            "两个维度交叉 + 连续值，热力图能一眼定位异常格；"
            "折线图在 8 条国家线交叉时会变成「意大利面」。",
            _fig_html(ch.returns_heatmap_fig(heat), False),
            f'{k["return_rate"]:.2%}', "窗口退货率",
            "小基数市场（当月销售额过低）不计算比率，色阶上限取 95 分位，避免假异常。"
            "退货没有原订单号，只能做集合口径归因。",
        ),
        _card(
            "G11a", "商品引擎：销售额 Top 8",
            "排名条 + 退货率徽标；完整 Top 15 见下方表格",
            "比较型 · 排名条列表",
            "SKU 名称长、条目多，排名 + 比例条比柱状图更适合阅读；"
            "右侧徽标提示退货率，避免「卖得多所以退得多」的误读。",
            ui.ranked_list(
                [(sku_name(r["StockCode"], r["Desc"]), float(r["Revenue"]),
                  i18n.ret_badge(r["ReturnRate"]))
                 for _, r in top_sku.head(8).iterrows()], CURRENCY)
            + _table(
                [("编码", False), ("商品", False), ("品类", False), ("均价", True),
                 ("销量", True), ("销售额", True), ("退货率", True)],
                [[str(r["StockCode"]), sku_name(r["StockCode"], r["Desc"]), str(r["Category"]),
                  f"{CURRENCY}{r['AvgPrice']:,.2f}", _num(r["Units"]),
                  f"{CURRENCY}{r['Revenue']:,.0f}", f"{r['ReturnRate']:.1%}"]
                 for _, r in top_sku.iterrows()],
            ),
            f"{float(top_sku.head(8)['Revenue'].sum() / max(float(sku['Revenue'].sum()), 1.0)):.1%}",
            "Top 8 集中度",
            "退货率 = 该 SKU 退货额 ÷ 其销售额；在线版可下钻单个 SKU 的走势与最近订单。",
        ),
        _card(
            "G11", "商品语义",
            "从商品描述分词，按覆盖的销售额加权；回答「这家店到底在卖什么」",
            "文本型 · 关键词标签",
            "11 个品类是人工映射的桶，答不了「卖什么」；从描述里抽词能让数据自己说话，"
            "也解释了为什么装饰与餐具占大头。",
            _fig_html(ch.keyword_fig(words), False),
            _money(float(top_word["Revenue"])) if top_word is not None else "—",
            f"第一主题词 · {top_word['Word']}" if top_word is not None else "主题词",
            "规则分词 + 停用词表（未做词形还原）；颜色词仍会靠前，"
            "因为颜色确实是这家店的核心卖点。",
        ),
        _card(
            "G09", "全球销售分布（3D 地球）",
            "球面热力图：国家按 6 档紫罗兰深浅填色，档位不随筛选变；可拖动旋转查看任意半球，图下按金额列出 Top 10 国家",
            "地理空间型 · 3D 地球填色",
            "平面地图只能涂色、不能转；这里保留 3D 可旋转，但去掉「高度」这个通道，"
            "直接用颜色铺满国家轮廓——近处的国家不会被柱子挡住，读起来就是一张世界热力图。"
            "球面上不写字（英/爱/荷/德/法挤成一片会互相压字），国家名单放在图下。",
            _fig_html(ch.country_map_fig(view), False)
            + ui.bin_legend(ch.MAP_LABELS, ch.MAP_COLORS)
            + ui.country_chips(ch.map_country_rank(view), _money, ch.MAP_COLORS),
            _money(total_rev), "窗口销售额",
            ch.map_example_caption() + "未落在地球上的国家仍可在国家榜中找到。",
        ),
    ]

    # ---------------------------------------------------------- 口径与清洗漏斗
    funnel_rows = [
        [str(f["step"]), _num(f["removed"]), _num(f["left"]), str(f["note"])]
        for f in meta.get("funnel", [])
    ]
    spec_html = (
        '<section class="card">'
        + ui.section("口径说明与已知局限", "写清楚口径，结论才可被复核")
        + '<p class="note">'
        + E(
            "有效销售：Quantity&gt;0、单价&gt;0、非取消单；退货：InvoiceNo 以 C 开头的取消单，"
            "退货额=|Quantity|×单价；客户类指标只统计有 CustomerID 的交易（缺失约 22.8%）；"
            f"品类由商品描述关键词映射（命中率 {meta.get('sales', {}).get('category_matched_rate', 0):.2%}）。"
            "局限：单一 B2B 零售商样本、无成本与毛利、无流量与曝光、退货无原订单号，结论不外推到一般电商。",
            "Valid sales: Quantity &gt; 0, UnitPrice &gt; 0, not a cancellation; returns: "
            "cancellations whose InvoiceNo starts with C, returned amount = |Quantity| × UnitPrice; "
            "customer metrics count only rows with a CustomerID (about 22.8% missing); categories "
            "come from a keyword map over descriptions "
            f"(match rate {meta.get('sales', {}).get('category_matched_rate', 0):.2%}). "
            "Limits: one B2B retailer, no cost or margin, no traffic or impressions, returns carry "
            "no original invoice — findings do not generalise to e-commerce at large.",
        )
        + "</p>"
        + (ui.section("清洗漏斗", "每一步剔除多少行、为什么剔除")
           + _table([("步骤", False), ("剔除", True), ("剩余", True), ("理由", False)], funnel_rows)
           if funnel_rows else "")
        + "</section>"
    )

    method_html = ui.method_strip(
        E(f"从 {raw_rows / 10_000:.1f} 万行原始交易，到 {len(view) / 10_000:.1f} 万行有效销售明细。",
          f"From {raw_rows / 1_000_000:.2f}M raw transactions to {len(view) / 1_000_000:.2f}M valid sales lines."),
        "数据源为 UCI Online Retail II 官方双工作表；完成去重、非商品行剔除、零价与取消单拆分、"
        "品类关键词映射、RFM 分层与质量审计。所有图表由 pandas 聚合、plotly 渲染，"
        "同一套分析与图表代码同时驱动在线仪表板与本离线报告。",
        [("2009.12—2011.12", "数据覆盖"), ("11 图 · 5 维", "分析维度"),
         ("Python + Streamlit", "技术栈")],
    )
    foot_html = ui.footer(
        E(f"Retail Insight · {VERSION} · 离线快照", f"Retail Insight · {VERSION} · offline snapshot"),
        "数据：UCI Machine Learning Repository #502 Online Retail II（CC BY 4.0）· 代码：MIT",
        E(f"由 scripts/build_report.py 生成 · 观测窗 {start_lbl} ~ {end_lbl}",
          f"Generated by scripts/build_report.py · window {start_lbl} ~ {end_lbl}"),
    )

    doc = f"""<!DOCTYPE html>
<html lang="{"en" if lang == "en" else "zh-CN"}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{i18n.tr("电商销售与用户行为洞察 · 离线报告")}</title>
{ui.CSS}
{EXTRA_CSS}
</head>
<body><div class="wrap">
{top_html}
{kpi_html}
{signal_html}
{''.join(blocks)}
{spec_html}
{method_html}
{foot_html}
</div>{ui.WHEEL_GATE_HTML}</body></html>
"""

    out = REPORT_PATH_EN if lang == "en" else REPORT_PATH
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="生成自包含静态报告")
    parser.add_argument("--start", type=date.fromisoformat, default=None)
    parser.add_argument("--end", type=date.fromisoformat, default=None)
    parser.add_argument("--lang", choices=["zh", "en", "both"], default="both",
                        help="zh=只出中文版，en=只出英文版，both=两份都出（默认）")
    args = parser.parse_args()

    langs = ["zh", "en"] if args.lang == "both" else [args.lang]
    for lang in langs:
        path = build(args.start, args.end, lang)
        size_mb = path.stat().st_size / 1024 / 1024
        print(f"静态报告已生成：{path}")
        print(f"  体积 {size_mb:.1f} MB（内联 plotly，可离线打开）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
