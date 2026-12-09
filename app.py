"""《数据可视化技术》课程作品 · 电商销售与用户行为洞察

运行::

    streamlit run app.py

页面结构：品牌条 → 英雄区（结论 + 观察窗卡）→ 筛选摘要 → KPI → 五个分页
        → 信号面板 → 方法条 → 页脚。
联动：点国家条形 → 全页下钻该国；点客群环形图（或下拉选客群）→ 看该客群 Top 50 客户名单；
      点退货热力格 → 看该月该国的退货明细；筛选状态写进 URL，可分享、可复现。
视觉：统一由 src/ui.py 提供（浅紫渐变底 + 白色圆角卡 + 靛蓝主色的现代 SaaS 风格），
      本文件只描述"放什么"。
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode

import pandas as pd
import streamlit as st

from src import analysis as an
from src import charts as ch
from src import i18n
from src import ui
from src.i18n import en_country, tr, zh_country
from src.sku_zh import sku_name, word_name
from src.config import (
    CURRENCY,
    QUALITY_JSON,
    RETURNS_PARQUET,
    RFM_SEGMENTS,
    ROOT_DIR,
    SALES_PARQUET,
)
from src.data_clean import build_rfm
from src.runtime import load_frames, mode_by

REPORT_HTML = ROOT_DIR / "reports" / "retail_insight_report.html"
REPORT_HTML_EN = ROOT_DIR / "reports" / "retail_insight_report_en.html"

# ---------------------------------------------------------------- 页面与样式
st.set_page_config(
    page_title="电商销售与用户行为洞察 · E-commerce Sales Insights",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed",
)
ui.inject()

# ---------------------------------------------------------------- 语言
# URL 上的 lang 参数是唯一真源：切换语言时整页重新加载，筛选条件由 URL 一并带过去，
# 所以切完语言看到的还是同一个视图，只是文案换了。
i18n.set_lang(st.query_params.get("lang", "zh"))
st.session_state["lang"] = i18n.get_lang()

# 尽早声明页面语言并关掉浏览器自动翻译：Streamlit 的 index.html 写死 lang="en"，
# 中文页面会被 Edge/Chrome 判定为英文而自动翻译，翻译器重写文本节点后 React 会抛
# "removeChild 失败"，整块区域变成红色报错（曾出现在 05 结论与口径）。
ui.browser_hints("en" if i18n.get_lang() == "en" else "zh-CN")


def _lang_href(code: str) -> str:
    """生成切换语言的链接：保留除 lang 之外的全部筛选参数。"""
    params: dict[str, str] = {}
    for key in st.query_params.keys():
        if key != "lang":
            params[key] = st.query_params.get(key, "")
    if code == "en":
        params["lang"] = "en"
    return "?" + urlencode(params) if params else "?"


def lang_switch() -> str:
    """右上角的中/EN 开关（两个链接，当前语言高亮）。"""
    cur = i18n.get_lang()
    zh_cls = "on" if cur == "zh" else ""
    en_cls = "on" if cur == "en" else ""
    return (
        f'<span class="langsw">'
        f'<a class="{zh_cls}" href="{_lang_href("zh")}">中文</a>'
        f'<i></i>'
        f'<a class="{en_cls}" href="{_lang_href("en")}">EN</a>'
        f'</span>'
    )


# ---------------------------------------------------------------- 双语渲染包装
# 页面文案全部走这几个包装：中文原样输出，英文先过 i18n.tr，再把整段 HTML 交给 Streamlit。
def md(body, **kwargs):
    st.markdown(tr(body), **kwargs)


def cap(body, **kwargs):
    st.caption(tr(body), **kwargs)


def _fmt(value):
    return tr(value)


def _tkw(kwargs: dict) -> dict:
    for key in ("help", "placeholder"):
        if key in kwargs:
            kwargs[key] = tr(kwargs[key])
    return kwargs


def mselect(label, options, **kwargs):
    kwargs.setdefault("format_func", _fmt)
    return st.multiselect(tr(label), options, **_tkw(kwargs))


def sbox(label, options, **kwargs):
    kwargs.setdefault("format_func", _fmt)
    return st.selectbox(tr(label), options, **_tkw(kwargs))


def segctl(label, options, **kwargs):
    kwargs.setdefault("format_func", _fmt)
    return st.segmented_control(tr(label), options, **_tkw(kwargs))


def pills(label, options, **kwargs):
    kwargs.setdefault("format_func", _fmt)
    return st.pills(tr(label), options, **_tkw(kwargs))


def btn(label, **kwargs):
    return st.button(tr(label), **_tkw(kwargs))


def toggle(label, **kwargs):
    return st.toggle(tr(label), **_tkw(kwargs))


def dinput(label, **kwargs):
    return st.date_input(tr(label), **_tkw(kwargs))


def df_show(frame, **kwargs):
    return st.dataframe(i18n.tr_frame(frame), **kwargs)


def dlbtn(label, **kwargs):
    return st.download_button(tr(label), **_tkw(kwargs))


def expander(label, **kwargs):
    return st.expander(tr(label), **kwargs)


def spin(label, **kwargs):
    return st.spinner(tr(label), **kwargs)


def warn(body, **kwargs):
    return st.warning(tr(body), **kwargs)


def money(value: float, compact: bool = True) -> str:
    """金额格式化：大数用 K/M，便于 KPI 卡读数。"""
    if value is None or pd.isna(value):
        return "—"
    if not compact:
        return f"{CURRENCY}{value:,.0f}"
    if abs(value) >= 1_000_000:
        return f"{CURRENCY}{value / 1_000_000:.2f}M"
    if abs(value) >= 1_000:
        return f"{CURRENCY}{value / 1_000:.1f}K"
    if abs(value) >= 100:
        return f"{CURRENCY}{value:,.0f}"
    return f"{CURRENCY}{value:,.2f}"


def num(value: float) -> str:
    return f"{value:,.0f}" if value is not None and not pd.isna(value) else "—"


# ---------------------------------------------------------------- 数据
@st.cache_data(show_spinner=False)
def load_meta() -> dict:
    """读取清洗阶段留下的质量报告（清洗漏斗、字段画像）。"""
    if QUALITY_JSON.exists():
        return json.loads(QUALITY_JSON.read_text(encoding="utf-8"))
    return {}


@st.cache_resource(show_spinner=False)
def table_frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    """两份明细表：整进程只读一次、所有会话共享（`st.cache_resource` 不会复制）。

    文本列在 `src.runtime` 里已经压成 category，106 万行占 60 多 MB 而不是 260 MB。
    """
    return load_frames()


@st.cache_data(show_spinner=False, max_entries=32)
def compute_view(start: date, end: date, countries: tuple[str, ...],
                 categories: tuple[str, ...], exclude_big: bool, drill: str | None) -> dict:
    """按筛选条件算好一整套指标与图表数据。

    以筛选参数作为缓存键：同一组筛选只算一次，切换分页不重复计算。
    **返回值里不放明细表**——以前把 100 万行的销售表一起塞进缓存，每次 rerun
    都要 pickle / unpickle 一份 260 MB 的副本，内存和 GC 一起抖；现在只回
    几十 KB 的汇总结果，需要明细的地方（单品下钻、退货明细）另行按需取。
    """
    sales, returns = table_frames()

    base = an.filter_sales(sales, start, end, list(countries) or None,
                           list(categories) or None, exclude_big)
    base_ret = an.filter_returns(returns, start, end, list(countries) or None,
                                 list(categories) or None)
    view = base[base["CountryClean"] == drill] if drill else base
    view_ret = base_ret[base_ret["CountryClean"] == drill] if drill else base_ret

    # RFM 跟随筛选重算：窗口变了，"最近一次购买"也要跟着变
    rfm_df, snapshot = build_rfm(view) if len(view) else (pd.DataFrame(), "")

    trend, gran = an.trend_series(view)
    country_top = an.country_top(base, n=10)      # 国家榜用全量，避免点一下就塌成一根柱
    cat_stats = an.category_stats(view)
    amounts = an.invoice_amounts(view)
    stats = an.amount_stats(view)
    sku = an.sku_price_volume(view, view_ret)
    corr = an.price_volume_corr(sku)
    pareto = an.pareto_customers(view)
    cuts = an.pareto_cut_points(view)
    seg = an.rfm_segment_summary(rfm_df)
    matrix = an.rfm_type_matrix(rfm_df)
    heat, heat_cols = an.returns_by_country_month(view, view_ret, top_n=8)
    top_ret = an.top_return_skus(view_ret, view, n=12)
    weekday = an.weekday_profile(view)
    hours, hour_peak = an.hour_heatmap(view)
    words = an.keywords(view, n=12)
    k = an.kpis(view, view_ret)
    insights = an.build_insights(k, cuts, stats, corr, seg, trend, gran)

    # 观察窗卡里的"月度柱"：用未下钻的 base，画的是当前筛选窗口的月度节奏
    months = (base.groupby("YearMonth", observed=True)["Revenue"].sum()
              .sort_index().tail(12).tolist()) if len(base) else []
    uk_share = 0.0
    base_revenue = 0.0
    if len(base):
        base_revenue = float(base["Revenue"].sum())
        total = base_revenue or 1.0
        uk_share = float(base.loc[base["CountryClean"] == "United Kingdom", "Revenue"].sum() / total)

    # 地球与它下面的国家名单只需要"国家 → 销售额"这张 43 行的小表
    map_rows = (base.groupby("CountryClean", observed=True)["Revenue"].sum().reset_index()
                if len(base) else pd.DataFrame({"CountryClean": [], "Revenue": []}))

    # 环比：与等长的上一窗口对比
    span = (pd.Timestamp(end) - pd.Timestamp(start)).days + 1
    prev_start = pd.Timestamp(start) - timedelta(days=span)
    prev_end = pd.Timestamp(start) - timedelta(days=1)
    prev = an.filter_sales(sales, prev_start, prev_end, list(countries) or None,
                           list(categories) or None, exclude_big)
    prev_ret = an.filter_returns(returns, prev_start, prev_end, list(countries) or None,
                                 list(categories) or None)
    prev_k = an.kpis(prev, prev_ret) if len(prev) else {}

    return dict(
        rows=int(len(view)), ret_rows=int(len(view_ret)),
        base_revenue=base_revenue, map_rows=map_rows,
        rfm=rfm_df, snapshot=snapshot, k=k, prev_k=prev_k,
        trend=trend, gran=gran, country_top=country_top, cat_stats=cat_stats,
        amounts=amounts, stats=stats, sku=sku, corr=corr,
        pareto=pareto, cuts=cuts, seg=seg, matrix=matrix,
        heat=heat, heat_cols=heat_cols, top_ret=top_ret, weekday=weekday,
        hours=hours, hour_peak=hour_peak, words=words,
        insights=insights, months=months, uk_share=uk_share,
    )


@st.cache_data(show_spinner=False, max_entries=24)
def sku_detail_for(start: date, end: date, countries: tuple[str, ...],
                   categories: tuple[str, ...], exclude_big: bool,
                   drill: str | None, code: str, gran: str) -> dict:
    """单个 SKU 的下钻明细（走势 / 国家构成 / 最近订单）。

    只在页面上真的选中某个 SKU 时才算，而且算完只留这一条 SKU 的小表，
    不再让整张 100 万行的销售表跟着缓存走。
    """
    sales, returns = table_frames()
    base = an.filter_sales(sales, start, end, list(countries) or None,
                           list(categories) or None, exclude_big)
    view = base[base["CountryClean"] == drill] if drill else base
    view_ret = an.filter_returns(returns, start, end, list(countries) or None,
                                 list(categories) or None)
    if drill:
        view_ret = view_ret[view_ret["CountryClean"] == drill]
    return an.sku_detail(view, view_ret, code, gran)


@st.cache_data(show_spinner=False, max_entries=24)
def returns_detail_for(start: date, end: date, countries: tuple[str, ...],
                       categories: tuple[str, ...], drill: str | None) -> pd.DataFrame:
    """当前筛选下的退货明细（最多 1.8 万行），退货页的明细表用它。"""
    _, returns = table_frames()
    view_ret = an.filter_returns(returns, start, end, list(countries) or None,
                                 list(categories) or None)
    if drill:
        view_ret = view_ret[view_ret["CountryClean"] == drill]
    return view_ret


@st.cache_data(show_spinner=False, max_entries=16)
def globe_figure(map_rows: pd.DataFrame):
    """3D 地球：几何（色块网格）是静态的，只有"国家 → 金额"这 43 行会变。

    按这张小表缓存整张图：重跑时直接取回，省掉 38 个 Mesh3d 的校验与深拷贝
    （这一步原来要 0.5 秒，是热重跑里最贵的一块）。
    """
    return ch.country_map_fig(map_rows)


def _points(event) -> list[dict]:
    """兼容不同 Streamlit 版本的选择事件返回结构。"""
    if event is None:
        return []
    try:
        selection = event["selection"] if "selection" in event else event.selection
        return list(selection.get("points", [])) if hasattr(selection, "get") else list(selection.points)
    except Exception:
        return []


def _sel_key(base: str) -> str:
    """可点选图表的 widget key，带"代数"。

    点选状态记在 widget 自己身上：点了格子 -> 选中 -> 下钻；按"清除"时如果只把
    session_state 里的下钻值置空，下一次 rerun 里旧的选择事件仍然在，会立刻把下钻
    又写回去，看起来就是"清不掉"。所以清除时把代数 +1，换一个新 key，widget 重建、
    选择状态被丢弃，下钻才真的清干净。
    """
    epoch = int(st.session_state.get(f"{base}_epoch", 0))
    return base if epoch == 0 else f"{base}_{epoch}"


def _bump_sel(base: str) -> None:
    """清掉某个图表的点选状态（清除下钻时调用）。"""
    st.session_state[f"{base}_epoch"] = int(st.session_state.get(f"{base}_epoch", 0)) + 1


# ---------------------------------------------------------------- 口径弹窗
@st.dialog(tr("数据口径 · 字段 · 清洗 · 指标"), width="large")
def show_spec() -> None:
    """把"数据从哪来、怎么洗、指标怎么算"做成四页可查的弹窗，答辩时直接点开。"""
    t1, t2, t3, t4 = st.tabs([tr("① 数据源"), tr("② 字段字典"), tr("③ 清洗步骤"), tr("④ 指标定义")])
    with t1:
        if meta:
            s = meta["source"]
            md(f"**{s['dataset']}**")
            md(f"- 原始行数：{s['raw_rows']:,}")
            md(f"- 时间范围：{s['date_min'][:10]} ~ {s['date_max'][:10]}")
            md(f"- 下载地址：{s.get('url', 'UCI 官方静态地址')}")
            md("- 许可：CC BY 4.0，可公开复现；脚本 `scripts/fetch_data.py` 一键下载并校验 sha256")
        cap("这是英国在线礼品零售商的真实发票流水，属于 B2B 批发为主的小商品生意。")
    with t2:
        fields = pd.DataFrame([
            ("InvoiceNo", "订单号", "6 位数字；以 C 开头表示取消/退货单"),
            ("StockCode", "商品编码", "5 位字母数字，POST/M/DOT 等为邮费与人工调整"),
            ("Description", "商品描述", "自由文本，存在纯数字脏值，已统一转字符串"),
            ("Quantity", "数量", "退货行为负数；非取消单的负数量为零价库存调整"),
            ("InvoiceDate", "开票时间", "精确到分钟，用于日/周/月与小时维度"),
            ("UnitPrice", "单价", "英镑；存在 0 与负值，属坏账与调整"),
            ("CustomerID", "客户号", "缺失率约 22.8%，对应匿名交易"),
            ("Country", "国家", "43 个国家/地区，英国占绝对多数"),
        ], columns=["字段", "含义", "说明"])
        df_show(fields, width="stretch", hide_index=True)
    with t3:
        if meta:
            funnel = pd.DataFrame(meta["funnel"]).assign(
                步骤=lambda d: d["step"],
                剔除=lambda d: d["removed"].map(lambda v: f"{v:,}"),
                剩余=lambda d: d["left"].map(lambda v: f"{v:,}"),
                理由=lambda d: d["note"],
            )[["步骤", "剔除", "剩余", "理由"]]
            df_show(funnel, width="stretch", hide_index=True)
            cap(f"品类关键词命中率 {meta['sales']['category_matched_rate']:.1%}，"
                       "未命中归入「其他」；映射表见 data/category_map.csv，可逐条评审。")
    with t4:
        md(
            """
- **销售额**：有效销售行的 `Quantity × UnitPrice` 之和，不含取消单与零价行。
- **订单数**：`InvoiceNo` 去重计数；**客单价** = 销售额 ÷ 订单数。
- **退货率**：退货额 ÷ 销售额（金额口径，不用行数）。
- **复购率**：窗口内下单 ≥2 次的客户 ÷ 有 ID 客户数。
- **RFM**：R=距快照日天数、F=订单数、M=销售额，各按分位打 1–5 分，4–5 分记为高。
- **帕累托**：客户按销售额降序累计，报 1%/5%/10%/20% 切点的营收占比。
- **时间粒度**：窗口 ≤31 天按日、≤210 天按周、更长按月；首尾覆盖不足的桶会标注。
- **相关性**：SKU 层面单价与销量的 Spearman 秩相关，只报共变方向，不做因果解释。
            """
        )
        cap("所有指标都由当前筛选窗口实时重算，切换筛选后数字会同步变化。")


# ---------------------------------------------------------------- 侧边栏
meta = load_meta()
sales_all = pd.read_parquet(SALES_PARQUET, columns=["InvoiceDate", "CountryClean", "Category"])
d_min = sales_all["InvoiceDate"].min().date()
d_max = sales_all["InvoiceDate"].max().date()
country_options = sorted(sales_all["CountryClean"].dropna().unique().tolist())
category_options = sorted(sales_all["Category"].dropna().unique().tolist())

# ---------------------------------------------------------------- URL 状态
# 首次进入：URL 带着筛选参数就还原成同一视图（刷新、分享、答辩复现都靠它）
_qp = st.query_params
if "qp_ready" not in st.session_state:
    st.session_state["qp_ready"] = True
    try:
        if _qp.get("start") and _qp.get("end"):
            st.session_state["date_range"] = (date.fromisoformat(_qp["start"]),
                                              date.fromisoformat(_qp["end"]))
        # mode=day：URL 里是单日视图，start 与 end 相同
        if _qp.get("mode") == "day" and _qp.get("start"):
            st.session_state["date_mode"] = "单日"
            st.session_state["single_day"] = date.fromisoformat(_qp["start"])
        _saved_country = [c for c in str(_qp.get("country", "")).split("|") if c in country_options]
        if _saved_country:
            st.session_state["country_filter"] = _saved_country
        _saved_cat = [c for c in str(_qp.get("cat", "")).split("|") if c in category_options]
        if _saved_cat:
            st.session_state["category_filter"] = _saved_cat
        if _qp.get("drill"):
            st.session_state["drill_country"] = _qp["drill"]
        if _qp.get("nobig") == "1":
            st.session_state["exclude_big"] = True
    except ValueError:
        pass

# ---------------------------------------------------------------- 品牌条（页面最顶部）
md(
    ui.brand_bar("电商销售与用户行为洞察",
                 "RETAIL INSIGHT · 经营简报",
                 "UCI ONLINE RETAIL II · LOCAL ANALYTICS",
                 switch=lang_switch()),
    unsafe_allow_html=True,
)

# 英雄区占位：先占住页面位置，等筛选算出数据后再填内容，
# 这样「品牌条 → 英雄区 → 筛选条 → KPI」的顺序与参考作品一致。
hero_slot = st.empty()
# 重跑期间先把上一轮的英雄区放回去，避免顶部先塌成空白再长出来（看起来像页面刷新）
if st.session_state.get("hero_last_html"):
    hero_slot.markdown(tr(st.session_state["hero_last_html"]), unsafe_allow_html=True)

with st.container(border=True):
    # 头部一行：左边标题，右边两个轻按钮（口径 / 离线报告）——把"说明类工具"从筛选控件里摘出去
    hdr_l, hdr_r = st.columns([2.9, 1.1], gap="small", vertical_alignment="center")
    with hdr_l:
        md(
            f'<div class="fh-left">{ui.section("筛选", "改动即全页重算；筛选状态写入 URL，链接可直接复现同一视图")}</div>',
            unsafe_allow_html=True,
        )
    with hdr_r:
        t1, t2 = st.columns(2, gap="small")
        if t1.button(("Method" if i18n.is_en() else "口径说明"), type="secondary", width="stretch",
                     help=tr("数据从哪来、怎么洗、指标怎么算（答辩现场可翻）")):
            show_spec()
        # 英文界面下载英文版报告（两份内容不同，不能只改文件名）
        report_file = REPORT_HTML_EN if (i18n.is_en() and REPORT_HTML_EN.exists()) else REPORT_HTML
        if report_file.exists():
            t2.download_button(
                ("Report" if i18n.is_en() else "离线报告"), data=report_file.read_bytes(),
                file_name=report_file.name,
                mime="text/html",
                type="secondary", width="stretch",
                help=tr("单文件 HTML，双击即可离线查看全部图表与结论"),
            )

    def _preset(days: int | None) -> None:
        """快捷时间窗：按天数回溯，或全周期；顺手切回「范围」模式。"""
        st.session_state["date_mode"] = "范围"
        if days is None:
            st.session_state["date_range"] = (d_min, d_max)
        else:
            st.session_state["date_range"] = (max(d_min, d_max - timedelta(days=days - 1)), d_max)

    def _preset_pick() -> None:
        """药丸式快捷窗口：点一下就把日期范围设好。"""
        days = {"近 30 天": 30, "近 90 天": 90, "近 180 天": 180, "全周期": None}.get(
            st.session_state.get("preset_pills"))
        if st.session_state.get("preset_pills"):
            _preset(days)

    # 快捷窗口：一排药丸，比原来的 2×2 大按钮轻，也不占一行高度
    pills("快捷窗口", ["近 30 天", "近 90 天", "近 180 天", "全周期"],
             key="preset_pills", on_change=_preset_pick,
             help="一键切到常用窗口；手动改过日期后这里保留上一次点的那个")

    if "date_range" not in st.session_state:
        st.session_state["date_range"] = (d_min, d_max)
    if "single_day" not in st.session_state:
        st.session_state["single_day"] = d_max

    # 时间口径 + 日期：同一行，左侧是口径，右侧是具体日期
    tc1, tc2 = st.columns([1.0, 1.6], gap="small")
    with tc1:
        # 时间口径两种：一段范围，或具体某一天（单日会自动切到按小时看节奏）
        mode = segctl(
            "时间口径", ["范围", "单日"], default="范围", key="date_mode",
            help="范围：开始日 ~ 结束日；单日：只看某一天，趋势图自动切成按小时",
        ) or "范围"
    with tc2:
        if mode == "单日":
            start_d = end_d = dinput(
                "具体日期", min_value=d_min, max_value=d_max, key="single_day",
                help="按发票时间筛选；选一天即可",
            )
        else:
            date_range = dinput(
                "日期范围", min_value=d_min, max_value=d_max, key="date_range",
                help="按发票时间筛选；结束日包含当天",
            )
            if isinstance(date_range, (list, tuple)):
                start_d = date_range[0] if len(date_range) >= 1 else d_min
                end_d = date_range[1] if len(date_range) >= 2 else d_max
            else:
                start_d, end_d = date_range, date_range
            # URL 或手选给出的顺序反了（start > end）：自动对调，
            # 否则整页会算成空窗口，只剩一句"没有有效销售记录"。
            if start_d > end_d:
                start_d, end_d = end_d, start_d

    # 两个多选：国家与品类并排，等宽
    mc1, mc2 = st.columns([1.15, 1], gap="small")
    with mc1:
        picked_countries = mselect(
            "国家 / 地区", country_options, default=[], key="country_filter",
            placeholder="全部国家（不选即全部）",
            # 值仍是英文原值（筛选、URL、下钻都靠它），界面显示中文
            format_func=zh_country,
        )
    with mc2:
        picked_categories = mselect(
            "一级品类", category_options, default=[], key="category_filter",
            placeholder="全部品类（不选即全部）",
        )

    _big_tip = "剔除单笔金额进入 P99.9 的大额订单，用于观察日常经营结构"
    if meta.get("sales"):
        _big_tip = (f"剔除整单金额 ≥ {CURRENCY}{meta['sales']['big_revenue_threshold']:,.0f} 的订单"
                    f"（P99.9，共 {meta['sales']['big_order_count']} 单，占销售额 "
                    f"{meta['sales']['big_order_revenue_share']:.1%}）")

    def _reset_all() -> None:
        for key in ("date_range", "country_filter", "category_filter", "drill_country",
                    "drill_segment", "seg_picker", "drill_cell", "single_day", "_rfm_picked",
                    "preset_pills"):
            st.session_state.pop(key, None)
        for base in ("fig_country", "fig_rfm", "fig_returns"):
            _bump_sel(base)          # 一并清掉图上残留的点选
        st.session_state["date_mode"] = "范围"
        st.session_state["exclude_big"] = False

    # 底部一行：左开关（弱），右重置（只在需要时显眼）
    fc1, fc2 = st.columns([2.1, 1], gap="small", vertical_alignment="center")
    with fc1:
        exclude_big = toggle("剔除超大额订单", value=False, key="exclude_big", help=_big_tip)
    with fc2:
        btn("↺ 重置筛选", on_click=_reset_all, width="stretch")

# ---------------------------------------------------------------- 计算结果
drill = st.session_state.get("drill_country")
# 行内提示（不是整页遮罩）：只在真的要算的时候出现，让人知道"页面没卡死"
with spin("正在按当前筛选重算指标…"):
    data = compute_view(start_d, end_d, tuple(picked_countries), tuple(picked_categories),
                        exclude_big, drill)
k, prev_k = data["k"], data["prev_k"]

# 把当前筛选写回 URL：刷新、分享、答辩时可直接复现同一视图
_url_params = {"start": str(start_d), "end": str(end_d)}
if i18n.is_en():
    _url_params["lang"] = "en"
if mode == "单日":
    _url_params["mode"] = "day"
if picked_countries:
    _url_params["country"] = "|".join(picked_countries)
if picked_categories:
    _url_params["cat"] = "|".join(picked_categories)
if drill:
    _url_params["drill"] = drill
if exclude_big:
    _url_params["nobig"] = "1"
for _key in [k for k in st.query_params.keys() if k not in _url_params]:
    del st.query_params[_key]
for _key, _value in _url_params.items():
    if st.query_params.get(_key) != _value:
        st.query_params[_key] = _value

# ---------------------------------------------------------------- 英雄区
span_days = (pd.Timestamp(end_d) - pd.Timestamp(start_d)).days + 1
gran_cn = an.granularity_label(data["gran"])
single_day_view = span_days == 1

window_html = ui.window_card(
    start_d.strftime("%m.%d"), end_d.strftime("%m.%d"),
    (f"{start_d.year} · 1 天 · 按{gran_cn}汇总" if single_day_view else
     f"{start_d.year if start_d.year == end_d.year else f'{start_d.year}—{end_d.year}'}"
     f" · {span_days} 天 · 按{gran_cn}汇总"),
    # 单日视图没有「月度节奏」可言，观察窗柱条改用当天的小时序列
    (data["trend"]["Revenue"].tolist() if single_day_view else data["months"]),
    f"数据截止 {d_max} 12:50",
    f"{CURRENCY} · 有效销售口径",
)
hero_html = ui.hero_block(
    "EXHIBIT 01", f"RETAIL INTELLIGENCE / {d_min:%Y.%m}—{d_max:%Y.%m}",
    "把 106.7 万行真实交易，<br><em>拆成能行动的经营信号。</em>",
    "一家英国线上礼品批发商的 25 个月发票流水：谁在贡献营收、什么时候卖得动、"
    "什么在漏水、谁快走了。这里不堆图表，每张图只回答一个问题，"
    "所有数字随筛选实时重算。",
    [(num(data["rows"]), "有效销售行"),
     (num(k["customers"]), "可识别客户"),
     # 下钻到单个国家时英文别写成 "1 markets / countries"
     (num(k["countries"]),
      "market / country" if (k["countries"] == 1 and i18n.is_en()) else "市场 / 国家"),
     (num(k["skus"]), "在售 SKU")],
    window_html,
)
hero_slot.markdown(tr(hero_html), unsafe_allow_html=True)
st.session_state["hero_last_html"] = hero_html

chips = [
    ("窗口", (f"{start_d}（单日）" if single_day_view
              else f"{start_d} ~ {end_d}（{span_days} 天）"), ""),
    ("国家", "、".join(zh_country(c) for c in picked_countries) if picked_countries else f"全部 {k['countries']} 个", ""),
    ("品类", "、".join(picked_categories) if picked_categories else "全部品类", ""),
    ("大额单", "已剔除" if exclude_big else "保留", "warn" if exclude_big else ""),
]
if drill:
    chips.append(("下钻", zh_country(drill), "warn"))
md(ui.filter_bar(chips), unsafe_allow_html=True)

if drill:
    # 下钻提示与"清除"放在同一行：提示在左，清除在右，不用回筛选卡里找
    dn_l, dn_r = st.columns([3, 1], gap="small", vertical_alignment="center")
    with dn_l:
        md(ui.drill_note(f"🔎 当前已下钻到国家：<b>{zh_country(drill)}</b>，下方图表与 KPI 均只统计该国。"),
                    unsafe_allow_html=True)
    with dn_r:
        if btn(f"✕ 清除下钻", width="stretch"):
            st.session_state["drill_country"] = None
            _bump_sel("fig_country")   # 丢掉国家图里残留的选中状态，否则会立刻被写回
            st.rerun()

if k["orders"] == 0:
    warn("当前筛选条件下没有有效销售记录，请放宽日期或国家/品类条件。")
    st.stop()

# ---------------------------------------------------------------- KPI 行
spark_rev = ui.spark_svg(data["trend"]["Revenue"]) if len(data["trend"]) >= 2 else ""
spark_ord = ui.spark_svg(data["trend"]["Orders"], color=ui.AMBER_2) if len(data["trend"]) >= 2 else ""
md(
    ui.kpi_row([
        ui.kpi("01", "销售额", money(k["revenue"]), "GBP",
               delta=ui.delta_pill(k["revenue"], prev_k.get("revenue", 0)), spark=spark_rev),
        ui.kpi("02", "订单数", num(k["orders"]), "ORDERS",
               delta=ui.delta_pill(k["orders"], prev_k.get("orders", 0)), spark=spark_ord),
        ui.kpi("03", "有 ID 客户数", num(k["customers"]), "CUSTOMERS",
               hint=f'另有 {k["anonymous_revenue_share"]:.1%} 销售额来自匿名客户'),
        ui.kpi("04", "客单价", money(k["aov"]), "AOV", hint=f"件单价 {money(k['asp'])}"),
        ui.kpi("05", "退货率", f'{k["return_rate"]:.2%}', "RETURN",
               hint=f'退货额 {money(k["return_amount"])} / {num(k["return_orders"])} 单',
               risk=True),
    ]),
    unsafe_allow_html=True,
)

md(ui.kpi_caption("指标按当前筛选窗口重算；环比对比等长的上一窗口。退货率 = 退货额 ÷ 销售额，越低越好。"
                           " 图内：按住拖动 = 平移，Ctrl + 滚轮 = 缩放，双击 = 复位。"),
            unsafe_allow_html=True)

# ---------------------------------------------------------------- 分节（单页长滚动）
class _Section:
    """版面分节：替代 st.tabs，让全部章节在同一页顺序展开。

    参考作品是单页长滚动 + 卡片网格；分页会把三张图藏起来，演示时还要来回点。
    这里用轻量上下文管理器画出分节标题，正文逻辑与分页版完全一致。
    """

    def __init__(self, index: str, title: str, note: str = "") -> None:
        self.index, self.title, self.note = index, title, note
        self.anchor = f"sec-{index}"

    def __enter__(self):
        md(ui.section(f"{self.index} · {self.title}", self.note, anchor=self.anchor),
                    unsafe_allow_html=True)
        return self

    def __exit__(self, *exc) -> bool:
        return False


tab_overview = _Section("01", "全局概览", "趋势 → 市场 → 节律 → 地理分布")
tab_customer = _Section("02", "客户与 RFM", "集中度（帕累托）→ 分层结构 → 客群名单")
tab_product = _Section("03", "商品与价格", "品类 → 金额分布 → 价格弹性 → 单品下钻 → 商品语义")
tab_return = _Section("04", "退货诊断", "退货率 → 月×国家异常格 → 退货 SKU 榜")
tab_conclusion = _Section("05", "结论与口径", "自动结论 → 行动建议 → 口径与局限")

# ---------------------------------------------------------------- 分节导航（单页长滚动的栏目跳转）
md(
    ui.section_nav([("sec-01", "01 概览"), ("sec-02", "02 客户"), ("sec-03", "03 商品"),
                    ("sec-04", "04 退货"), ("sec-05", "05 结论")]),
    unsafe_allow_html=True,
)

# ================================================================ 总览
with tab_overview:
    peak_rev = data["trend"]["Revenue"].max() if len(data["trend"]) else 0.0
    peak_label = ""
    if len(data["trend"]):
        row = data["trend"].loc[data["trend"]["Revenue"].idxmax()]
        peak_label = str(row.get("PeriodLabel", row.get("YearMonth", "")))
    with ui.chart_card(
        "G01", f"销售趋势（按{gran_cn}汇总）",
        ("单日视图：按小时看当天节奏；点线标注覆盖不足的小时" if single_day_view
         else "销售额（面积）与订单数（橙线，右轴）；窗口变短自动切到更细的粒度"),
        money(peak_rev), f"峰值{gran_cn}销售额 · {peak_label}",
        chart_type=f"时间型 · 双轴折线 / 按{gran_cn}自适应",
        tip="时间是连续量，用折线表达趋势与拐点；销售额与订单数量纲差 3 个数量级，必须双轴。"
            "窗口 ≤31 天按日、≤210 天按周、更长按月；首尾覆盖不足的桶用虚点线标注。",
        foot=f"当前按<b>{gran_cn}</b>汇总，共 {len(data['trend'])} 个点；"
             f"点线标注的是覆盖不足的桶（数据截断，不是经营下滑）。",
    ):
        ui.plot(ch.trend_fig(data["trend"], data["gran"]), "fig_trend")

    left, right = st.columns([1.25, 1], gap="medium")
    with left:
        top_country = data["country_top"].iloc[0] if not data["country_top"].empty else None
        with ui.chart_card(
            "G02", "哪些市场在贡献销售额",
            "Top 10 国家 / 地区；点击条形可下钻该国，全页同步",
            money(float(top_country["Revenue"])) if top_country is not None else "—",
            f"第一市场 · {zh_country(top_country['CountryClean']) if top_country is not None else '—'}",
            chart_type="比较型 · 横向条形",
            tip="国家名较长、只比大小，横向条形的长度编码最准确；"
                "英国占比过高，饼图会退化成一个整圆加一圈细线。",
            foot="国家榜始终显示全量 Top 10，不会因为下钻而塌成一根柱，方便连续切换。",
        ):
            # 备注跟着数字走：只有英国确实占大头时才敢下"单一市场依赖"的结论
            if data["uk_share"] >= 0.5:
                uk_note = "单一市场依赖是本作品最重要的风险结论：海外长尾合计不足 15%。"
            else:
                uk_note = (f"当前窗口英国只占 {data['uk_share']:.1%}：海外大单把它摊薄了，"
                           "长尾结构要看范围视图。")
            md(
                ui.share_track("英国本土占比", data["uk_share"], uk_note),
                unsafe_allow_html=True,
            )
            event = ui.plot(
                ch.country_bar_fig(data["country_top"], highlight=drill), _sel_key("fig_country"),
                on_select="rerun", selection_mode="points",
            )
            points = _points(event)
            if points:
                picked = points[0].get("y")
                picked = en_country(picked) if picked else picked
                if (picked and not str(picked).startswith("其他国家")
                        and picked != st.session_state.get("drill_country")):
                    st.session_state["drill_country"] = picked
                    st.rerun()

    with right:
        peak = data["hour_peak"]
        with ui.chart_card(
            "G10", "周内 × 小时订单密度",
            "7 天 × 14 个营业时段的订单数；白色圆环是峰值格",
            f"{peak['orders']:,} 单" if peak else "—",
            f"峰值 · {peak['label']}" if peak else "峰值",
            chart_type="分布型 · 热力图",
            tip="两个离散维度交叉 + 计数型指标，热力图最紧凑；"
                "格子太小放不下数字，所以只在峰值格画圆环，数值进副标题与悬停。",
            foot=("单日视图只有一行：横轴就是当天 07:00–20:00 的营业时段，圆环即该日最忙时段。"
                  if single_day_view else
                  (f"营业时段 07:00–20:00；周末两天订单占 "
                   f"{peak['weekend_share']:.1%}。" if peak and "weekend_share" in peak
                   else "营业时段 07:00–20:00。")),
        ):
            ui.plot(ch.hour_heatmap_fig(data["hours"], peak), "fig_hours")
            if peak:
                busiest = data["weekday"].sort_values("Revenue", ascending=False).iloc[0]
                if single_day_view:
                    cap(f"该日共 {num(k['orders'])} 单；最忙的是 {peak['label']}"
                               f"（{peak['orders']:,} 单）。")
                else:
                    cap(f"该窗口共 {num(k['orders'])} 单；最忙的是 {peak['label']}"
                               f"（{peak['orders']:,} 单），{busiest['Weekday']} 销售额占全周最高。")

    with ui.chart_card(
        "G09", "全球销售分布（3D 地球）",
        "国家按 6 档紫罗兰深浅填色（球面热力图），档位不随筛选变；拖动旋转、Ctrl + 滚轮缩放、悬停看精确值；图下按金额列出 Top 10 国家",
        money(data["base_revenue"]), "窗口销售额（未下钻）",
        chart_type="地理空间型 · 3D 地球填色",
        tip="补齐地理空间维度。平面地图只能涂色、不能转；这里保留 3D 可旋转，"
            "但把「高度」这个通道去掉，改成直接用颜色铺满国家轮廓——近处的国家不会被柱子挡住，"
            "读起来就是一张世界热力图。颜色仍是固定 6 档，窗口之间可比。"
            "球面上不写字（英/爱/荷/德/法挤成一片会互相压字），国家名单放在图下。",
        foot=ch.map_example_caption() + "未出现在地球上的国家仍可在国家榜与侧边栏筛选中找到。",
    ):
        ui.plot(globe_figure(data["map_rows"]), "fig_map")
        md(ui.bin_legend(ch.MAP_LABELS, ch.MAP_COLORS), unsafe_allow_html=True)
        md(ui.country_chips(ch.map_country_rank(data["map_rows"]), money, ch.MAP_COLORS),
                    unsafe_allow_html=True)

# ================================================================ 客户与 RFM
with tab_customer:
    md(
        ui.kpi_row([
            ui.kpi("A", "复购率（≥2 单）", f'{k["repeat_rate"]:.1%}', "REPEAT",
                   hint="仅统计有 CustomerID 的交易"),
            ui.kpi("B", "人均消费", money(k["revenue_per_customer"]), "ARPU",
                   hint=f'{num(k["customers"])} 位可识别客户'),
            ui.kpi("C", "RFM 快照日", data["snapshot"] or "—", "SNAPSHOT",
                   hint="R = 距快照日天数"),
        ]),
        unsafe_allow_html=True,
    )
    st.write("")

    cut5 = next((c for c in data["cuts"] if abs(c["cust_share"] - 0.05) < 1e-9), None)
    with ui.chart_card(
        "G07", "客户贡献帕累托",
        "按销售额百分位分桶 + 累计占比线；80% 参考线标出「关键少数」",
        f"{cut5['revenue_share']:.1%}" if cut5 else "—", "前 5% 客户贡献",
        chart_type="进阶比较 · 分桶柱 + 累计线",
        tip="5,852 个客户直接画柱会糊成一片，按百分位分桶后才可读；"
            "累计线才能回答「前 x% 客户贡献多少」。",
        foot="切点金额为累计口径；随筛选窗口重算，不是写死的快照。",
    ):
        ui.plot(ch.pareto_fig(data["pareto"], data["cuts"]), "fig_pareto")
        if data["cuts"]:
            md(
                ui.stat_row([
                    (f"前 {cut['cust_share']:.0%} 客户", f"{cut['revenue_share']:.1%}",
                     f"贡献 {cut['revenue_share']:.1%} 的客户销售额，{cut['customers']:,} 人，"
                     f"{CURRENCY}{cut['revenue']:,.0f}")
                    for cut in data["cuts"]
                ]),
                unsafe_allow_html=True,
            )

    top_seg = (data["seg"].sort_values("Revenue", ascending=False).iloc[0]
               if not data["seg"].empty else None)
    with ui.chart_card(
        "G06", "RFM 客群结构",
        "环形看占比，R×F 矩阵看二维关系；点环形或用下拉定位客群",
        f"{top_seg['RevenueShare']:.1%}" if top_seg is not None else "—",
        f"{top_seg['Segment']} 贡献" if top_seg is not None else "客群",
        chart_type="比例 + 关联 · 环形图 / 热力矩阵",
        tip="环形讲结构（八类占比），矩阵讲二维关系（最近买但不常买的是谁）；"
            "单纯饼图给不出第二层信息。",
        foot="R/F/M 各按分位打 1–5 分，4–5 分记为「高」，因此八类各约占 1/8。",
    ):
        ev_rfm = ui.plot(ch.rfm_fig(data["seg"], data["matrix"]), _sel_key("fig_rfm"),
                         on_select="rerun", selection_mode="points")
        seg_names = [str(s) for s in data["seg"]["Segment"]] if not data["seg"].empty else []
        # 点环形图下钻：label 缺失时用 point_index 回退（不同 plotly 版本字段不一致）
        clicked = None
        for p in _points(ev_rfm):
            label = p.get("label")
            if not label:
                idx = p.get("point_index", p.get("pointNumber"))
                if isinstance(idx, int) and 0 <= idx < len(seg_names):
                    label = seg_names[idx]
            if label:
                clicked = str(label)
                break
        if clicked and clicked != st.session_state.get("drill_segment"):
            st.session_state["drill_segment"] = clicked
            st.session_state.pop("seg_picker", None)
            st.rerun()

        options = ["全部客群"] + seg_names
        cur = st.session_state.get("drill_segment")
        sbox("定位客群（也可直接点击上方环形图）", options,
                     index=options.index(cur) if cur in options else 0,
                     key="seg_picker")
        seg_pick = st.session_state.get("seg_picker")
        if seg_pick in (None, "全部客群"):
            seg_pick = None
        # 下拉切回「全部客群」= 清除客群下钻：同样要把环形图上残留的点选丢掉
        if seg_pick is None and st.session_state.get("_rfm_picked") not in (None, "全部客群"):
            st.session_state["drill_segment"] = None
            _bump_sel("fig_rfm")
        st.session_state["_rfm_picked"] = seg_pick

    seg_table = data["seg"].copy()
    if not seg_table.empty:
        show = seg_table.assign(
            客群=seg_table["Segment"].astype(str),
            人数=seg_table["Customers"],
            人数占比=seg_table["Share"].map(lambda v: f"{v:.1%}"),
            贡献销售额=seg_table["Revenue"].map(lambda v: f"{CURRENCY}{v:,.0f}"),
            销售额占比=seg_table["RevenueShare"].map(lambda v: f"{v:.1%}"),
            平均最近购买=seg_table["AvgRecency"].map(lambda v: f"{v:.0f} 天前"),
            平均订单数=seg_table["AvgFrequency"].map(lambda v: f"{v:.1f}"),
            平均消费=seg_table["AvgMonetary"].map(lambda v: f"{CURRENCY}{v:,.0f}"),
            运营含义=[RFM_SEGMENTS.get(str(s), ("", ""))[1] for s in seg_table["Segment"]],
        )[["客群", "人数", "人数占比", "贡献销售额", "销售额占比", "平均最近购买",
           "平均订单数", "平均消费", "运营含义"]]
        with st.container(border=True):
            md(ui.section("客群明细", "八类客群的人数、贡献与画像"), unsafe_allow_html=True)
            df_show(show, width="stretch", hide_index=True,
                         height=min(60 + 36 * len(show), 380))

    # 选中客群的客户名单
    if seg_pick and not data["rfm"].empty:
        picked_cust = data["rfm"][data["rfm"]["Segment"].astype(str) == seg_pick].copy()
        picked_cust = picked_cust.sort_values("Monetary", ascending=False).head(50)
        table = picked_cust.assign(
            客户ID=picked_cust["CustomerID"],
            国家=picked_cust["Country"],
            最近购买=picked_cust["LastPurchase"].dt.strftime("%Y-%m-%d"),
            距今=picked_cust["Recency"].map(lambda v: f"{v} 天"),
            订单数=picked_cust["Frequency"],
            消费金额=picked_cust["Monetary"].map(lambda v: f"{CURRENCY}{v:,.0f}"),
            客单价=picked_cust["AvgOrderValue"].map(lambda v: f"{CURRENCY}{v:,.0f}"),
        )[["客户ID", "国家", "最近购买", "距今", "订单数", "消费金额", "客单价"]]
        with st.container(border=True):
            md(ui.section(f"「{seg_pick}」客户名单（按消费额 Top 50）",
                                   f'{int(len(data["rfm"][data["rfm"]["Segment"].astype(str) == seg_pick])):,} 人'),
                        unsafe_allow_html=True)
            df_show(table, width="stretch", hide_index=True, height=330)

# ================================================================ 商品与价格
with tab_product:
    left, right = st.columns([1.02, 1], gap="medium")
    with left:
        cat_top = (data["cat_stats"].sort_values("Revenue", ascending=False).iloc[0]
                   if not data["cat_stats"].empty else None)
        with ui.chart_card(
            "G03", "品类结构",
            "11 个一级品类（关键词映射）+「其他」；条内标注份额",
            f"{cat_top['Share']:.1%}" if cat_top is not None and "Share" in cat_top else "—",
            f"{cat_top['Category']} 占比" if cat_top is not None else "第一品类",
            chart_type="比较 + 比例 · 横向条形",
            tip="品类是可排序类别，份额用文字标注比再画一个饼图更省版面；"
                "堆叠柱会把 12 个品类压成一条色带，难以比较。",
            foot="映射表 data/category_map.csv 公开可评审；未命中归「其他」并公开占比。",
        ):
            ui.plot(ch.category_bar_fig(data["cat_stats"]), "fig_category")
    with right:
        s = data["stats"]
        with ui.chart_card(
            "G04", "订单金额分布",
            "对数直方图 + 箱线图；参考线为中位数与均值",
            money(s["median"]) if s else "—", "中位数",
            chart_type="分布型 · 对数直方 + 箱线",
            tip="金额强右偏（偏度 48.2，最大 £168,470 vs 中位 £303），"
                "线性横轴会把 95% 的数据挤成一根柱；箱线补中位数与离群点。",
            foot=(f"均值 {money(s['mean'])} · P95 {money(s['p95'])} · P99 {money(s['p99'])} · "
                  f"最大 {money(s['max'])}；前 1% 订单贡献 {s['top1pct_share']:.1%} 销售额。"
                  if s else ""),
        ):
            ui.plot(ch.order_amount_fig(data["amounts"]), "fig_amount")

    # G05 单独占满一行：双对数散点挤在半屏宽的卡片里，横向只剩两三百像素，
    # 点云糊成一根竖条、轴线标签互相压字，趋势反而看不出来。
    with ui.chart_card(
        "G05", "价格与销量的关系",
        "每点一个 SKU；虚线为中位单价与中位销量，橙色菱形为销售额 Top 8",
        f"{data['corr'].get('spearman', float('nan')):.2f}" if data["corr"] else "—",
        f"Spearman ρ · {data['corr'].get('n', 0):,} 个 SKU",
        chart_type="关联型 · 双对数散点",
        tip="两个连续变量看关系用散点；双对数同时处理长尾与近似弹性。"
            "这张图只留两个通道（单价、销量），退货率与销售额放进悬停，避免几千个点上叠色阶和大小。",
        foot="相关系数只说明共变方向：单价越高的 SKU 卖得越少，"
             "不能解释成「涨价导致销量下降」。",
    ):
        ui.plot(ch.price_volume_fig(data["sku"], data["corr"]), "fig_scatter")
        md(ui.scatter_legend(), unsafe_allow_html=True)

    top_sku = data["sku"].sort_values("Revenue", ascending=False).head(15)
    if not top_sku.empty:
        ranked = [(sku_name(r["StockCode"], r["Desc"]), float(r["Revenue"]),
                   i18n.ret_badge(r["ReturnRate"]))
                  for _, r in top_sku.head(8).iterrows()]
        with ui.chart_card(
            "G11a", "商品引擎：销售额 Top 8",
            "排名条 + 退货率徽标；完整 Top 15 见下方表格",
            f"{float(top_sku.head(8)['Revenue'].sum() / max(float(data['sku']['Revenue'].sum()), 1.0)):.1%}",
            "Top 8 集中度",
            chart_type="比较型 · 排名条列表",
            tip="SKU 名称长、条目多，排名 + 比例条比柱状图更适合阅读；"
                "右侧徽标提示退货率，避免「卖得多所以退得多」的误读。",
            foot="退货率 = 该 SKU 退货额 ÷ 其销售额；点击下方下拉可进入单品下钻。",
        ):
            md(ui.ranked_list(ranked, CURRENCY), unsafe_allow_html=True)

    if not top_sku.empty:
        table = top_sku.assign(
            编码=top_sku["StockCode"].astype(str),
            商品=[sku_name(c, d) for c, d in zip(top_sku["StockCode"], top_sku["Desc"])],
            品类=top_sku["Category"],
            均价=top_sku["AvgPrice"].map(lambda v: f"{CURRENCY}{v:,.2f}"),
            销量=top_sku["Units"].map(lambda v: f"{v:,.0f}"),
            销售额=top_sku["Revenue"].map(lambda v: f"{CURRENCY}{v:,.0f}"),
            退货率=top_sku["ReturnRate"].map(lambda v: f"{v:.1%}"),
        )[["编码", "商品", "品类", "均价", "销量", "销售额", "退货率"]]
        with st.container(border=True):
            md(ui.section("销售额 Top 15 SKU", "退货率 = 该 SKU 退货额 ÷ 其销售额"),
                        unsafe_allow_html=True)
            df_show(table, width="stretch", hide_index=True, height=430)

    # ---------------- 单品下钻（选商品 → 走势 / 国家构成 / 最近订单 / 解读）
    with ui.chart_card(
        "G11b", "单品下钻",
        "选一个 SKU，看它在本窗口的走势、国家构成、退货与最近订单",
        "", "",
        chart_type="时间型 · 折线（辅助）",
        tip="运营真正会动手的对象是具体 SKU；给一个「从榜单点进去看它的病史」的入口，"
            "比再画一张全局大图有用。",
    ):
        pick_pool = data["sku"].sort_values("Revenue", ascending=False).head(40).reset_index(drop=True)
        options = [
            f"{row['StockCode']} · {sku_name(row['StockCode'], row['Desc'])}"
            for _, row in pick_pool.iterrows()
        ]
        code_map = {opt: str(row["StockCode"]) for opt, (_, row) in zip(options, pick_pool.iterrows())}
        # 默认不选"单笔巨额订单"这类极端 SKU，挑一个有稳定成交量的商品，演示时更好讲
        steady = pick_pool.index[pick_pool["Orders"] >= 10]
        default_idx = int(steady[0]) if len(steady) else 0
        if options:
            picked = sbox("选择商品（按销售额 Top 40）", options, index=default_idx,
                                  key="sku_pick", label_visibility="collapsed")
            detail = sku_detail_for(start_d, end_d, tuple(picked_countries),
                                    tuple(picked_categories), exclude_big, drill,
                                    code_map.get(picked, ""), data["gran"])
        else:
            detail = {}

        if detail:
            md(
                f'<div class="sec"><h4>{ui.esc(detail["code"])} · '
                f'{ui.esc(sku_name(detail["code"], detail["description"]))}</h4>'
                f'<span>品类：{ui.esc(detail["category"])} · 首次销售 {detail["first_sale"]:%Y-%m-%d}'
                f' · 最后销售 {detail["last_sale"]:%Y-%m-%d}</span></div>',
                unsafe_allow_html=True,
            )
            md(
                ui.kpi_row([
                    ui.kpi("01", "该 SKU 销售额", money(detail["revenue"]), "GBP",
                           hint=f"排名 {detail['rank']} / {detail['sku_count']:,}，"
                                f"占窗口 {detail['share']:.2%}"),
                    ui.kpi("02", "销量 / 订单", f"{detail['units']:,} 件", "UNITS",
                           hint=f"{detail['orders']:,} 单 · {detail['customers']:,} 位客户"),
                    ui.kpi("03", "加权均价", money(detail["avg_price"]), "PRICE",
                           hint=f"品类：{detail['category']}"),
                    ui.kpi("04", "该 SKU 退货率", f"{detail['return_rate']:.1%}", "RETURN",
                           hint=f"退货额 {money(detail['return_amount'])}", risk=True),
                ]),
                unsafe_allow_html=True,
            )
            st.write("")
            c_left, c_right = st.columns([1.35, 1], gap="medium")
            with c_left:
                ui.plot(ch.sku_trend_fig(detail["trend"], detail["gran"]), "fig_sku_trend")
            with c_right:
                md(ui.section("市场构成", "当前筛选窗口"), unsafe_allow_html=True)
                mix = detail["countries"]
                total_mix = float(mix.sum()) or 1.0
                rows = [(zh_country(str(name)), float(value), f"{value / total_mix:.0%}")
                        for name, value in mix.items()]
                md(ui.ranked_list(rows, CURRENCY), unsafe_allow_html=True)

            recent = detail.get("recent")
            if recent is not None and not recent.empty:
                md(ui.section("最近订单", "最新 6 笔"), unsafe_allow_html=True)
                rec = recent.assign(
                    发票=recent["InvoiceNo"],
                    时间=recent["InvoiceDate"].dt.strftime("%Y-%m-%d %H:%M"),
                    数量=recent["Quantity"].map(lambda v: f"{v:,}"),
                    金额=recent["Revenue"].map(lambda v: f"{CURRENCY}{v:,.0f}"),
                    国家=recent["CountryClean"].map(zh_country),
                )[["发票", "时间", "数量", "金额", "国家"]]
                df_show(rec, width="stretch", hide_index=True, height=240)

            md(
                ui.card_foot(
                    f"经营解读：该 SKU 在窗口内贡献 {money(detail['revenue'])}、"
                    f"{detail['orders']:,} 单、{detail['customers']:,} 位客户，"
                    f"退货率 {detail['return_rate']:.1%}；"
                    f"销售额排名 {detail['rank']} / {detail['sku_count']:,}。"
                    f"{'退货率偏高，建议先查该商品的包装与描述页。' if detail['return_rate'] >= 0.1 else '退货率处于可接受区间，可作为重点补货对象。'}"
                ),
                unsafe_allow_html=True,
            )

    # ---------------- 商品语义（文本型）
    top_word = data["words"].iloc[0] if not data["words"].empty else None
    with ui.chart_card(
        "G11", "商品语义",
        "从商品描述分词，按覆盖的销售额加权；回答「这家店到底在卖什么」",
        money(float(top_word["Revenue"])) if top_word is not None else "—",
        f"第一主题词 · {word_name(top_word['Word'])}" if top_word is not None else "主题词",
        chart_type="文本型 · 关键词标签",
        tip="11 个品类是人工映射的桶，答不了「卖什么」；从描述里抽词能让数据自己说话，"
            "也解释了为什么装饰与餐具占大头。",
        foot="规则分词 + 停用词表（未做词形还原）；词义按词表译成中文，"
             "悬停可看原英文词。颜色词仍会靠前，因为颜色确实是这家店的核心卖点。",
    ):
        ui.plot(ch.keyword_fig(data["words"]), "fig_words")

# ================================================================ 退货诊断
with tab_return:
    md(
        ui.kpi_row([
            ui.kpi("01", "退货率", f'{k["return_rate"]:.2%}', "RETURN",
                   hint="退货额 ÷ 销售额", risk=True),
            ui.kpi("02", "退货金额", money(k["return_amount"]), "GBP",
                   hint=f'{num(data["ret_rows"])} 行退货明细'),
            ui.kpi("03", "涉及订单", num(k["return_orders"]), "ORDERS",
                   hint="取消单（InvoiceNo 以 C 开头）"),
        ]),
        unsafe_allow_html=True,
    )
    st.write("")

    with ui.chart_card(
        "G08", "退货异常定位",
        "月 × 国家退货率热力图；点格子可下钻该国该月的退货明细",
        f'{k["return_rate"]:.2%}', "窗口退货率",
        chart_type="进阶关联 · 热力图",
        tip="两个维度交叉 + 连续值，热力图能一眼定位异常格；"
            "折线图在 8 条国家线交叉时会变成「意大利面」。",
        foot="小基数市场（当月销售额过低）不计算比率，色阶上限取 95 分位，避免假异常。"
             "退货没有原订单号，只能做集合口径归因。",
    ):
        ev_heat = ui.plot(ch.returns_heatmap_fig(data["heat"]), _sel_key("fig_returns"),
                          on_select="rerun", selection_mode="points")
        pts = _points(ev_heat)
        if pts:
            # 轴上是英文原值；万一某些 plotly 版本回传刻度文字，这里统一还原成英文
            cell = (pts[0].get("y"), en_country(pts[0].get("x")) if pts[0].get("x") else None)
            has_value = False
            if all(cell):
                heat = data["heat"]
                month, country = str(cell[0]), str(cell[1])
                if month in [str(i) for i in heat.index] and country in [str(c) for c in heat.columns]:
                    has_value = pd.notna(heat.loc[month, country])
            # 点到「—」格（该国当月样本不足）不下钻，否则会跳出一张 0 行的空表
            if has_value and cell != st.session_state.get("drill_cell"):
                st.session_state["drill_cell"] = cell
                st.rerun()

    cell = st.session_state.get("drill_cell")
    detail_ret = returns_detail_for(start_d, end_d, tuple(picked_countries),
                                    tuple(picked_categories), drill)
    if cell:
        month, country = cell
        detail_ret = detail_ret[(detail_ret["YearMonth"].astype(str) == str(month)) &
                                (detail_ret["CountryClean"] == str(country))]
        md(ui.drill_note(f"已选中：<b>{zh_country(country)}</b> · <b>{month}</b>，"
                                  f"下方为该国该月的退货明细（{len(detail_ret):,} 行）。"),
                    unsafe_allow_html=True)
        if btn("清除退货下钻"):
            st.session_state["drill_cell"] = None
            _bump_sel("fig_returns")   # 换掉图表 key，把残留的格子选中一起清掉
            st.rerun()

    if not detail_ret.empty:
        grp = (detail_ret.groupby("StockCode", observed=True)
               .agg(退货额=("ReturnAmount", "sum"), 行数=("ReturnAmount", "size"))
               .reset_index().sort_values("退货额", ascending=False).head(15))
        grp["商品"] = (grp["StockCode"].map(mode_by(detail_ret, "StockCode", "Description"))
                       .fillna(""))
        grp["退货额"] = grp["退货额"].map(lambda v: f"{CURRENCY}{v:,.0f}")
        grp["商品"] = [sku_name(c, n) for c, n in zip(grp["StockCode"], grp["商品"])]
        with st.container(border=True):
            md(ui.section("退货金额 Top 15 SKU", "点热力图任意格可切到「该月 × 该国」"),
                        unsafe_allow_html=True)
            df_show(grp[["商品", "StockCode", "退货额", "行数"]].rename(
                columns={"StockCode": "编码"}), width="stretch",
                         hide_index=True, height=380)

# ================================================================ 结论
with tab_conclusion:
    actions = [
        ("客户分层运营", "把「重要挽留 + 重要保持」导出成召回名单，30/60/90 天阶梯触达；"
                     "前 10% 客户配专属对接。"),
        ("旺季提前备货", "峰值集中在 Q4，按峰值月的品类结构提前 6–8 周备货，"
                     "优先保障厨房与餐具、家居装饰。"),
        ("退货先查市场", "先复核热力图上颜色最深的「月份 × 国家」格对应的商品页与包装，"
                     "再考虑收紧退换政策。"),
        ("定价看弹性", "单价与销量负相关是共变关系；调价前做同品类对照测试，不直接外推。"),
    ]
    md(
        ui.signal_panel(
            "把图表，翻译成下一步。",
            "以下判断随日期、国家、品类筛选重新计算，不是写死的结论；"
            "它们是运营讨论的起点，而不是终点。",
            data["insights"], actions,
        ),
        unsafe_allow_html=True,
    )

    with st.container(border=True):
        md(ui.section("口径说明与已知局限",
                               "点筛选卡右上角「口径说明」可看四页完整说明"),
                    unsafe_allow_html=True)
        md(
            f"""
- **有效销售口径**：`Quantity > 0` 且 `UnitPrice > 0` 且 `InvoiceNo` 不以 `C` 开头；
  非商品行（邮费 POST、手工调整 M、坏账 B、样品等）已剔除。
- **退货口径**：`InvoiceNo` 以 `C` 开头的取消单，退货额 = `|Quantity| × UnitPrice`；
  本数据中非取消单的负数量行全部为零价库存调整，不构成有金额的退货。
- **客户口径**：`CustomerID` 缺失 {meta.get('field_profile', {}).get('missing_customer_id_rate', 0):.1%}，
  金额类指标保留、客户类指标排除；不做任何插补。
- **RFM**：R = 距快照日天数，F = 订单数，M = 销售额，各按分位打 1–5 分，
  4–5 分记为「高」，因此八类客群各约占 1/8。
- **局限**：单一 B2B 零售商样本、无成本与毛利、无流量与曝光（算不出转化率）、
  退货无原订单号（无法做同单归因），结论不外推到一般电商。
            """
        )

    if meta:
        with expander("清洗漏斗（106.7 万行 → 有效销售明细）", expanded=False):
            funnel = pd.DataFrame(meta["funnel"])
            funnel = funnel.assign(
                步骤=funnel["step"], 剔除行数=funnel["removed"].map(lambda v: f"{v:,}"),
                剩余行数=funnel["left"].map(lambda v: f"{v:,}"), 说明=funnel["note"],
            )[["步骤", "剔除行数", "剩余行数", "说明"]]
            df_show(funnel, width="stretch", hide_index=True)
            cap(f"数据源：{meta['source']['dataset']}；"
                       f"原始 {meta['source']['raw_rows']:,} 行，"
                       f"{meta['source']['date_min'][:10]} ~ {meta['source']['date_max'][:10]}。")

# ---------------------------------------------------------------- 方法条与页脚
md(
    ui.method_strip(
        "从 106.7 万行原始交易，到 102.4 万行有效销售明细。",
        "数据源为 UCI Online Retail II 官方双工作表；完成去重、非商品行剔除、零价与取消单拆分、"
        "品类关键词映射、RFM 分层与质量审计。所有图表由 pandas 聚合、plotly 渲染，"
        "同一套分析与图表代码同时驱动在线仪表板与离线静态报告。",
        [("2009.12—2011.12", "数据覆盖"),
         ("11 图 · 5 维", "分析维度"),
         ("Python + Streamlit", "技术栈")],
    ),
    unsafe_allow_html=True,
)
md(
    ui.footer("Retail Insight · v1.10.2",
              "数据：UCI Machine Learning Repository #502 Online Retail II（CC BY 4.0）· 代码：MIT",
              "本地运行 · 筛选状态写入 URL，可复现"),
    unsafe_allow_html=True,
)
# 1px 高的脚本组件（放页面末尾，不干扰版面）：把"滚轮缩放"限定成 Ctrl + 滚轮
ui.wheel_zoom_gate()
