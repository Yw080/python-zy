"""指标与分析层：所有口径都在这里定义一次，图表层只负责画。

设计原则
--------
1. 每个函数都接收"已筛选的销售表/退货表"，不自己读文件，方便仪表板复用同一套口径；
2. 金额类指标用有效销售口径（Quantity>0、单价>0、非取消单）；
3. 客户类指标只在 HasCustomer=True 的子集上算，并在返回值里带上口径说明；
4. 相关性只报系数与方向，不做因果解释。
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from src.config import CATEGORY_OTHER, PARETO_CUTS, RFM_SEGMENTS
from src.runtime import mode_by


# ------------------------------------------------------------------ 筛选
def filter_sales(
    sales: pd.DataFrame,
    start=None,
    end=None,
    countries: list[str] | None = None,
    categories: list[str] | None = None,
    exclude_big: bool = False,
) -> pd.DataFrame:
    """按侧边栏条件筛选销售表。"""
    mask = pd.Series(True, index=sales.index)
    if start is not None:
        mask &= sales["InvoiceDate"] >= pd.Timestamp(start)
    if end is not None:
        # 结束日包含当天，用 < 次日零点，避免丢掉当天 23:59 的订单
        mask &= sales["InvoiceDate"] < pd.Timestamp(end) + pd.Timedelta(days=1)
    if countries:
        mask &= sales["CountryClean"].isin(countries)
    if categories:
        mask &= sales["Category"].isin(categories)
    if exclude_big:
        mask &= ~sales["FlagBigRevenue"]
    return sales.loc[mask]


def filter_returns(
    returns: pd.DataFrame,
    start=None,
    end=None,
    countries: list[str] | None = None,
    categories: list[str] | None = None,
) -> pd.DataFrame:
    """退货表按同一套时间/国家/品类条件筛选。"""
    mask = pd.Series(True, index=returns.index)
    if start is not None:
        mask &= returns["InvoiceDate"] >= pd.Timestamp(start)
    if end is not None:
        mask &= returns["InvoiceDate"] < pd.Timestamp(end) + pd.Timedelta(days=1)
    if countries:
        mask &= returns["CountryClean"].isin(countries)
    if categories:
        mask &= returns["Category"].isin(categories)
    return returns.loc[mask]


# ------------------------------------------------------------------ KPI
def kpis(sales: pd.DataFrame, returns: pd.DataFrame) -> dict:
    """核心 KPI。客户数/复购率只统计有 CustomerID 的交易。"""
    revenue = float(sales["Revenue"].sum())
    orders = int(sales["InvoiceNo"].nunique())
    cust = sales.loc[sales["HasCustomer"]]
    customers = int(cust["CustomerID"].nunique())
    units = int(sales["Quantity"].sum())
    return_amount = float(returns["ReturnAmount"].sum())

    # 复购率：同一客户在窗口内下单 >=2 次
    if customers:
        per_customer = cust.groupby("CustomerID")["InvoiceNo"].nunique()
        repeat_rate = float((per_customer >= 2).mean())
    else:
        repeat_rate = 0.0

    return {
        "revenue": revenue,
        "orders": orders,
        "customers": customers,
        "units": units,
        "aov": revenue / orders if orders else 0.0,
        "asp": revenue / units if units else 0.0,
        "return_amount": return_amount,
        "return_rate": return_amount / revenue if revenue else 0.0,
        "return_orders": int(returns["InvoiceNo"].nunique()),
        "repeat_rate": repeat_rate,
        "revenue_per_customer": revenue / customers if customers else 0.0,
        "anonymous_revenue_share": (
            float(sales.loc[~sales["HasCustomer"], "Revenue"].sum() / revenue) if revenue else 0.0
        ),
        "skus": int(sales["StockCode"].nunique()),
        "countries": int(sales["CountryClean"].nunique()),
    }


# ------------------------------------------------------------------ 时间
def monthly_trend(sales: pd.DataFrame) -> pd.DataFrame:
    """月度销售额、订单数、客单价、销量，并标记"不完整月份"。

    首尾月往往只覆盖几天（本数据末月到 12-09 就断了），若不标记，
    趋势线末端的下探会被误读成经营下滑。
    """
    empty_cols = ["YearMonth", "Revenue", "Orders", "AOV", "Units", "MonthLabel",
                  "Coverage", "IsPartial"]
    if sales.empty:
        return pd.DataFrame(columns=empty_cols)
    g = (
        sales.groupby("YearMonth", observed=True)
        .agg(Revenue=("Revenue", "sum"), Orders=("InvoiceNo", "nunique"), Units=("Quantity", "sum"))
        .reset_index()
    )
    g["AOV"] = g["Revenue"] / g["Orders"]
    g["MonthLabel"] = g["YearMonth"].astype(str)
    g["MoM"] = g["Revenue"].pct_change()

    # 覆盖率：该月被数据实际覆盖的天数 / 当月天数
    first, last = sales["InvoiceDate"].min(), sales["InvoiceDate"].max()
    per = pd.PeriodIndex(g["MonthLabel"], freq="M")
    lo = pd.Series(per.start_time, index=g.index).where(lambda s: s > first, first)
    hi = pd.Series(per.end_time, index=g.index).where(lambda s: s < last, last)
    coverage = ((hi - lo).dt.total_seconds() / 86400 + 1) / pd.Series(per.days_in_month, index=g.index)
    g["Coverage"] = coverage.clip(upper=1.0)
    g["IsPartial"] = g["Coverage"] < 0.95
    return g


def weekday_profile(sales: pd.DataFrame) -> pd.DataFrame:
    """周内分布：哪一天成交最集中（用于备货与排班）。"""
    if sales.empty:
        return pd.DataFrame(columns=["WeekdayName", "Revenue"])
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    cn = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    g = sales.groupby("Weekday", observed=True)["Revenue"].sum().reindex(range(7), fill_value=0)
    return pd.DataFrame({"Weekday": cn, "Revenue": g.to_numpy(), "Name": names})


# ------------------------------------------------------------------ 结构
def country_top(sales: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """Top N 国家销售额，其余合并为"其他国家"，保证份额加起来是 100%。"""
    if sales.empty:
        return pd.DataFrame(columns=["CountryClean", "Revenue", "Share"])
    g = (
        sales.groupby("CountryClean", observed=True)
        .agg(Revenue=("Revenue", "sum"), Orders=("InvoiceNo", "nunique"),
             Customers=("CustomerID", "nunique"))
        .reset_index()
        .sort_values("Revenue", ascending=False)
    )
    total = g["Revenue"].sum()
    g["Share"] = g["Revenue"] / total
    g["AOV"] = g["Revenue"] / g["Orders"].replace(0, np.nan)
    if len(g) > n:
        head = g.head(n).copy()
        rest = g.iloc[n:]
        head = pd.concat(
            [head, pd.DataFrame([{
                "CountryClean": f"其他国家（{len(rest)} 个）",
                "Revenue": rest["Revenue"].sum(),
                "Orders": rest["Orders"].sum(),
                "Customers": rest["Customers"].sum(),
                "Share": rest["Revenue"].sum() / total,
                "AOV": rest["Revenue"].sum() / rest["Orders"].sum() if rest["Orders"].sum() else np.nan,
            }])],
            ignore_index=True,
        )
        return head
    return g


def category_stats(sales: pd.DataFrame) -> pd.DataFrame:
    """品类销售额、SKU 数、客单价、占比。"""
    if sales.empty:
        return pd.DataFrame(columns=["Category", "Revenue", "Share"])
    g = (
        sales.groupby("Category", observed=True)
        .agg(
            Revenue=("Revenue", "sum"),
            Rows=("Revenue", "size"),
            Skus=("StockCode", "nunique"),
            Units=("Quantity", "sum"),
            Orders=("InvoiceNo", "nunique"),
        )
        .reset_index()
        .sort_values("Revenue", ascending=False)
    )
    g["Share"] = g["Revenue"] / g["Revenue"].sum()
    g["ASP"] = g["Revenue"] / g["Units"].replace(0, np.nan)
    return g


def pareto_customers(sales: pd.DataFrame) -> pd.DataFrame:
    """客户帕累托：按销售额降序累计，回答"多少客户贡献多少营收"。"""
    cust = sales.loc[sales["HasCustomer"]].groupby("CustomerID", observed=True)["Revenue"].sum()
    if cust.empty:
        return pd.DataFrame(columns=["CustomerID", "Revenue", "CustShare", "RevenueShare"])
    cust = cust.sort_values(ascending=False).reset_index()
    cust["Rank"] = np.arange(1, len(cust) + 1)
    cust["CustShare"] = cust["Rank"] / len(cust)
    cust["CumRevenue"] = cust["Revenue"].cumsum()
    cust["RevenueShare"] = cust["CumRevenue"] / cust["Revenue"].sum()
    return cust


def pareto_cut_points(sales: pd.DataFrame) -> list[dict]:
    """在固定的客户占比切点上，取累计营收占比。"""
    p = pareto_customers(sales)
    if p.empty:
        return []
    out = []
    for cut in PARETO_CUTS:
        idx = min(int(round(cut * len(p))) - 1, len(p) - 1)
        idx = max(idx, 0)
        out.append({
            "cust_share": cut,
            "revenue_share": float(p.loc[idx, "RevenueShare"]),
            "customers": int(idx + 1),
            "revenue": float(p.loc[idx, "CumRevenue"]),
        })
    return out


# ------------------------------------------------------------------ 订单分布
def invoice_amounts(sales: pd.DataFrame) -> pd.Series:
    """每笔订单的金额（用于分布分析）。"""
    if sales.empty:
        return pd.Series(dtype="float64")
    return sales.groupby("InvoiceNo", observed=True)["Revenue"].sum()


def amount_stats(sales: pd.DataFrame) -> dict:
    """订单金额分布的描述统计，含长尾程度。"""
    amt = invoice_amounts(sales)
    if amt.empty:
        return {}
    return {
        "count": int(len(amt)),
        "mean": float(amt.mean()),
        "median": float(amt.median()),
        "p25": float(amt.quantile(0.25)),
        "p75": float(amt.quantile(0.75)),
        "p95": float(amt.quantile(0.95)),
        "p99": float(amt.quantile(0.99)),
        "max": float(amt.max()),
        # 偏度至少要 3 个订单才有定义；只有一两单时 pandas 返回 nan，这里记成 None，
        # 免得结论里写出「偏度 nan」。
        "skew": (float(amt.skew()) if len(amt) >= 3 and np.isfinite(float(amt.skew())) else None),
        # 长尾程度：最大单占总额比重 + 前 1% 订单占总额比重
        "max_share": float(amt.max() / amt.sum()),
        "top1pct_share": float(amt.nlargest(max(1, int(len(amt) * 0.01))).sum() / amt.sum()),
    }


# ------------------------------------------------------------------ 价格与销量
def sku_price_volume(sales: pd.DataFrame, returns: pd.DataFrame) -> pd.DataFrame:
    """SKU 层面的价格—销量—退货三元组，用于散点与相关性。

    单价用加权均价（销售额/销量），避免同一 SKU 多次调价造成偏差。
    """
    if sales.empty:
        return pd.DataFrame(columns=["StockCode", "AvgPrice", "Units", "Revenue", "ReturnRate"])
    g = (
        sales.groupby("StockCode", observed=True)
        .agg(Revenue=("Revenue", "sum"), Units=("Quantity", "sum"))
        .reset_index()
    )
    # 订单数 = 该 SKU 出现在多少张不同单据里：先对 (SKU, 单号) 去重再数一遍，
    # 比 groupby.nunique 在 100 万行上排序便宜得多
    orders = (
        sales[["StockCode", "InvoiceNo"]].drop_duplicates()
        .groupby("StockCode", observed=True).size()
    )
    g["Orders"] = orders.reindex(g["StockCode"]).fillna(0).astype("int64").to_numpy()
    # 描述/品类取众数：一次 value_counts 顶掉每组的 Series.mode()
    g["Desc"] = g["StockCode"].map(mode_by(sales, "StockCode", "Description")).fillna("")
    g["Category"] = (g["StockCode"].map(mode_by(sales, "StockCode", "Category"))
                     .fillna(CATEGORY_OTHER))
    g["AvgPrice"] = g["Revenue"] / g["Units"].replace(0, np.nan)
    if not returns.empty:
        ret = returns.groupby("StockCode", observed=True)["ReturnAmount"].sum()
        g["ReturnAmount"] = g["StockCode"].map(ret).fillna(0.0)
    else:
        g["ReturnAmount"] = 0.0
    g["ReturnRate"] = (g["ReturnAmount"] / g["Revenue"].replace(0, np.nan)).clip(0, 1).fillna(0.0)
    return g.dropna(subset=["AvgPrice"])


def price_volume_corr(sku: pd.DataFrame) -> dict:
    """价格与销量的相关性。

    用 Spearman（秩相关）：两者都是重尾分布，Pearson 会被极端值带偏。
    Spearman 直接对秩求 Pearson，不需要额外装 scipy。
    结果为负说明"单价越高、销量越低"的共变关系，不代表因果。
    """
    if len(sku) < 10:
        return {"spearman": float("nan"), "pearson": float("nan"), "n": len(sku)}
    rx = sku["AvgPrice"].rank(method="average")
    ry = sku["Units"].rank(method="average")
    log_pearson = float(np.log10(sku["AvgPrice"]).corr(np.log10(sku["Units"].clip(lower=1))))
    return {
        "spearman": float(rx.corr(ry)),
        "pearson": log_pearson,
        "n": int(len(sku)),
    }


# ------------------------------------------------------------------ 退货
def returns_by_country_month(
    sales: pd.DataFrame, returns: pd.DataFrame, top_n: int = 8, min_base: float = 5000.0
) -> tuple[pd.DataFrame, list[str]]:
    """月 × 国家 的退货率矩阵（退货额/销售额），用于热力图。

    两个必要的口径控制：
    1. 只取销售额 Top N 的国家，避免长尾国家的极小分母把比率放大成噪声；
    2. 该国当月销售额低于 min_base 的格子直接置为缺失（图上显示"—"），
       否则"1 单退 1 单"就会算出 100% 的假异常。
    """
    if sales.empty or returns.empty:
        return pd.DataFrame(), []
    top = (
        sales.groupby("CountryClean", observed=True)["Revenue"].sum()
        .sort_values(ascending=False).head(top_n).index.tolist()
    )
    s = (
        sales[sales["CountryClean"].isin(top)]
        .groupby(["YearMonth", "CountryClean"], observed=True)["Revenue"].sum()
    )
    r = (
        returns[returns["CountryClean"].isin(top)]
        .groupby(["YearMonth", "CountryClean"], observed=True)["ReturnAmount"].sum()
    )
    idx = pd.MultiIndex.from_product(
        [sorted(s.index.get_level_values(0).unique()), top], names=["YearMonth", "CountryClean"]
    )
    s = s.reindex(idx, fill_value=0.0)
    r = r.reindex(idx, fill_value=0.0)
    rate = (r / s.where(s >= min_base)).reset_index()
    rate.columns = ["YearMonth", "Country", "ReturnRate"]
    rate["YearMonth"] = rate["YearMonth"].astype(str)
    piv = rate.pivot(index="YearMonth", columns="Country", values="ReturnRate")
    piv = piv.reindex(columns=[c for c in top if c in piv.columns])
    return piv, [c for c in top if c in piv.columns]


def top_return_skus(returns: pd.DataFrame, sales: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """退货金额最高的 SKU，并附上它的销售额与退货率，避免只看绝对额误判。"""
    if returns.empty:
        return pd.DataFrame(columns=["StockCode", "Description", "ReturnAmount", "ReturnRate"])
    r = (
        returns.groupby("StockCode", observed=True)
        .agg(ReturnAmount=("ReturnAmount", "sum"), ReturnRows=("ReturnAmount", "size"))
        .reset_index()
        .sort_values("ReturnAmount", ascending=False)
        .head(n)
    )
    r["Description"] = r["StockCode"].map(mode_by(returns, "StockCode", "Description")).fillna("")
    sold = sales.groupby("StockCode", observed=True)["Revenue"].sum()
    r["Sales"] = r["StockCode"].map(sold).fillna(0.0)
    r["ReturnRate"] = (r["ReturnAmount"] / r["Sales"].replace(0, np.nan)).clip(0, 1)
    return r


# ------------------------------------------------------------------ RFM
def rfm_segment_summary(rfm: pd.DataFrame) -> pd.DataFrame:
    """客群汇总：人数、占比、贡献销售额、客单价、平均 R 天数。"""
    if rfm.empty:
        # 列要齐：页面和报告都按列名取值，缺列会在空窗里抛 KeyError
        empty = pd.DataFrame({
            "Segment": pd.Categorical([], categories=list(RFM_SEGMENTS), ordered=True),
            "Customers": pd.Series(dtype="int64"),
            "Revenue": pd.Series(dtype="float64"),
            "AvgRecency": pd.Series(dtype="float64"),
            "AvgFrequency": pd.Series(dtype="float64"),
            "AvgMonetary": pd.Series(dtype="float64"),
            "Share": pd.Series(dtype="float64"),
            "RevenueShare": pd.Series(dtype="float64"),
        })
        return empty
    g = (
        rfm.groupby("Segment", observed=True)
        .agg(
            Customers=("CustomerID", "nunique"),
            Revenue=("Monetary", "sum"),
            AvgRecency=("Recency", "mean"),
            AvgFrequency=("Frequency", "mean"),
            AvgMonetary=("Monetary", "mean"),
        )
        .reset_index()
    )
    g["Share"] = g["Customers"] / g["Customers"].sum()
    g["RevenueShare"] = g["Revenue"] / g["Revenue"].sum()
    g["Segment"] = pd.Categorical(g["Segment"], categories=list(RFM_SEGMENTS), ordered=True)
    return g.sort_values("Segment")


def rfm_type_matrix(rfm: pd.DataFrame) -> pd.DataFrame:
    """R 分 × F 分的客户分布矩阵（热力图用）。"""
    if rfm.empty:
        return pd.DataFrame()
    m = rfm.pivot_table(index="F_Score", columns="R_Score", values="CustomerID",
                        aggfunc="count", fill_value=0)
    return m.reindex(index=[5, 4, 3, 2, 1], columns=[1, 2, 3, 4, 5], fill_value=0)


# ------------------------------------------------------------------ 洞察
def build_insights(k: dict, cuts: list[dict], stats: dict, corr: dict,
                   seg: pd.DataFrame, trend: pd.DataFrame, gran: str = "monthly") -> list[str]:
    """把算出来的数字拼成结论句，全部有数可查，不写死。

    中英各写一套句子（不是逐词替换）：这类结论句里数字夹在句中，
    只换词会把语序换成"洋泾浜"，所以按语言整句生成。
    """
    from src import i18n

    en = i18n.is_en()
    out: list[str] = []

    if cuts:
        c5 = next((c for c in cuts if abs(c["cust_share"] - 0.05) < 1e-9), cuts[0])
        if en:
            out.append(
                f"Customer revenue is highly concentrated: the top {c5['cust_share']:.0%} of identified "
                f"customers ({c5['customers']:,} accounts) bring {c5['revenue_share']:.1%} of customer sales, "
                f"£{c5['revenue']:,.0f} in total. Retention effort should be weighted the same way, "
                "not shared out evenly."
            )
        else:
            out.append(
                f"客户贡献高度集中：前 {c5['cust_share']:.0%} 的有 ID 客户（{c5['customers']:,} 人）"
                f"贡献了客户销售额的 {c5['revenue_share']:.1%}，合计 £{c5['revenue']:,.0f}；"
                "客户维护资源应按这个比例倾斜，而不是平均分配。"
            )

    if k["customers"]:
        if en:
            out.append(
                f"The window holds {k['customers']:,} identified customers, a repeat rate of "
                f"{k['repeat_rate']:.1%} and £{k['revenue_per_customer']:,.0f} spend per customer. "
                f"A further {k['anonymous_revenue_share']:.1%} of sales come from anonymous transactions "
                "with no ID, which customer-level conclusions do not cover."
            )
        else:
            out.append(
                f"窗口内有识别身份的客户 {k['customers']:,} 人，复购率 {k['repeat_rate']:.1%}，"
                f"人均消费 £{k['revenue_per_customer']:,.0f}；另有 {k['anonymous_revenue_share']:.1%} "
                "的销售额来自未留 ID 的匿名交易，客户类结论不覆盖这部分。"
            )

    if stats:
        skew = stats.get("skew")
        if en:
            tail = (f" and the distribution is right-skewed (skew {skew:.1f}) — the mean clearly "
                    "overstates a typical order." if skew is not None else
                    " — the mean overstates a typical order.")
            out.append(
                f"Order value: median £{stats['median']:,.0f}, mean £{stats['mean']:,.0f}, "
                f"P99 £{stats['p99']:,.0f} and a largest order of £{stats['max']:,.0f}. "
                f"The top 1% of orders bring {stats['top1pct_share']:.1%} of sales{tail}"
            )
        else:
            tail = (f"，分布右偏（偏度 {skew:.1f}），均值会明显高估典型订单。" if skew is not None
                    else "，均值会高估典型订单。")
            out.append(
                f"订单金额中位数 £{stats['median']:,.0f}、均值 £{stats['mean']:,.0f}，"
                f"P99 为 £{stats['p99']:,.0f}、最大单 £{stats['max']:,.0f}；"
                f"前 1% 的大额订单贡献了 {stats['top1pct_share']:.1%} 的销售额"
                + tail
            )

    if not np.isnan(corr.get("spearman", float("nan"))):
        direction = "负" if corr["spearman"] < 0 else "正"
        if en:
            out.append(
                f"At SKU level the Spearman correlation between price and units sold is "
                f"{corr['spearman']:.2f} ({'negative' if corr['spearman'] < 0 else 'positive'}, "
                f"{corr['n']:,} SKUs): pricier products move fewer units. That is co-movement — it does "
                "not prove that raising prices would cut volume."
            )
        else:
            out.append(
                f"SKU 层面单价与销量的 Spearman 相关系数为 {corr['spearman']:.2f}（{direction}相关，"
                f"{corr['n']:,} 个 SKU），即高价商品卖得更少；这是共变关系，不能解释为涨价导致销量下降。"
            )

    if not seg.empty:
        top_seg = seg.sort_values("Revenue", ascending=False).iloc[0]
        risk = seg[seg["Segment"].isin(["重要挽留客户", "重要保持客户"])]
        if en:
            seg_name = i18n.SEGMENT_EN.get(str(top_seg["Segment"]), str(top_seg["Segment"]))
            out.append(
                f"In the RFM split “{seg_name}” brings the most revenue ({top_seg['RevenueShare']:.1%}); "
                f"the high-value but cooling “Key At-Risk + Key Retain” group holds "
                f"{int(risk['Customers'].sum()):,} customers and is the first win-back target."
            )
        else:
            out.append(
                f"RFM 分层中「{top_seg['Segment']}」贡献销售额最多（{top_seg['RevenueShare']:.1%}）；"
                f"高价值但已转冷的「重要挽留 + 重要保持」共 {int(risk['Customers'].sum()):,} 人，"
                "是需要优先召回的部分。"
            )

    if not trend.empty and len(trend) >= 3:
        label_col = "PeriodLabel" if "PeriodLabel" in trend.columns else "YearMonth"
        unit = granularity_label(gran)
        complete = trend[~trend["IsPartial"]] if "IsPartial" in trend.columns else trend
        if complete.empty:
            complete = trend
        peak = complete.loc[complete["Revenue"].idxmax()]
        last = complete.iloc[-1]
        if en:
            if peak[label_col] == last[label_col]:
                trend_text = (f"Sales peak in {peak[label_col]} (£{peak['Revenue']:,.0f}), which is also "
                              f"the most recent complete {unit} in the window")
            else:
                trend_text = (f"Sales peak in {peak[label_col]} (£{peak['Revenue']:,.0f}); the latest "
                              f"complete {unit} is {last[label_col]} (£{last['Revenue']:,.0f})")
            out.append(trend_text + (" — the single-day view shows that day's rhythm, so no seasonality "
                                     "read." if gran == "hourly"
                                     else " — Q4 concentrates demand, so stock and campaigns should start "
                                          "6–8 weeks ahead."))
        else:
            if peak[label_col] == last[label_col]:
                trend_text = (f"销售额峰值出现在 {peak[label_col]}（£{peak['Revenue']:,.0f}），"
                              f"这也是窗口内最近一个完整的{unit}")
            else:
                trend_text = (f"销售额峰值出现在 {peak[label_col]}（£{peak['Revenue']:,.0f}），"
                              f"最近一个完整的{unit}为 {last[label_col]}（£{last['Revenue']:,.0f}）")
            out.append(trend_text + ("；单日视角看的是当天节奏，不涉及季节性判断。"
                                     if gran == "hourly"
                                     else "；旺季需求集中在 Q4，备货与投放应提前 6-8 周启动。"))
        partial = trend[trend["IsPartial"]] if "IsPartial" in trend.columns else trend.iloc[:0]
        if not partial.empty:
            p = partial.iloc[-1]
            if en:
                window_unit = "trading hours" if gran == "hourly" else "calendar days"
                out.append(
                    f"Mind the basis: {p[label_col]} covers only {p['Coverage']:.0%} of its "
                    f"{window_unit}, so the dip at the end of the trend is a data cutoff, not a decline."
                )
            else:
                window_unit = "日历小时" if gran == "hourly" else "日历天数"
                out.append(
                    f"注意口径：{p[label_col]} 只覆盖了 {p['Coverage']:.0%} 的{window_unit}，"
                    "趋势图末端的下探是数据截断造成的，不能读成经营下滑。"
                )

    return out


# ------------------------------------------------------------------ 自适应粒度
GRANULARITY_CN = {"hourly": "小时", "daily": "日", "weekly": "周", "monthly": "月"}
GRANULARITY_EN = {"hourly": "hour", "daily": "day", "weekly": "week", "monthly": "month"}


def granularity_label(gran: str) -> str:
    """时间粒度的展示名，跟随界面语言（图表标题、观察窗、结论句都用它）。"""
    from src import i18n

    if i18n.is_en():
        return GRANULARITY_EN.get(gran, "period")
    return GRANULARITY_CN.get(gran, "期")

_TREND_COLS = ["PeriodStart", "PeriodLabel", "Revenue", "Orders", "AOV", "Units",
               "Coverage", "IsPartial", "Weekday"]


def pick_granularity(span_days: int) -> str:
    """按窗口长度选粒度：单日看小时、短窗看日、中窗看周、长窗看月，避免只画出 1 个点。"""
    if span_days <= 1:
        return "hourly"
    if span_days <= 31:
        return "daily"
    if span_days <= 210:
        return "weekly"
    return "monthly"


def _bucket_agg(keys, revenue, units, invoices) -> pd.DataFrame:
    """按时间桶汇总金额/件数/订单数（索引 = 桶起点，已排序）。

    订单数用"(桶, 单号) 去重再计数"代替 `groupby.nunique`——后者在 100 万行、
    只有 25 个桶时要排序整表，是长窗口首屏最慢的一步。
    """
    frame = pd.DataFrame({"PeriodStart": keys, "r": revenue, "q": units, "i": invoices})
    g = frame.groupby("PeriodStart", sort=True).agg(Revenue=("r", "sum"), Units=("q", "sum"))
    orders = frame[["PeriodStart", "i"]].drop_duplicates().groupby("PeriodStart").size()
    g["Orders"] = orders.reindex(g.index).fillna(0).astype("int64")
    return g[["Revenue", "Orders", "Units"]]


def trend_series(sales: pd.DataFrame, granularity: str = "auto") -> tuple[pd.DataFrame, str]:
    """自适应粒度的销售额/订单数时间序列。

    - daily：窗口 ≤31 天，逐日
    - weekly：窗口 ≤210 天，按自然周（周一起）
    - monthly：更长窗口，按月
    - hourly：窗口只有 1 天时按小时，看当天节奏（否则整张图只有 1 个点）
    每个桶都算"覆盖率"（该桶被数据实际覆盖的天数占比），首尾桶覆盖不足时标记 IsPartial，
    避免把"数据还没开始/已经断了"读成经营下滑。
    """
    if sales.empty:
        return pd.DataFrame(columns=_TREND_COLS), (granularity if granularity != "auto" else "monthly")

    first, last = sales["InvoiceDate"].min(), sales["InvoiceDate"].max()
    span = (last - first).days + 1
    gran = pick_granularity(span) if granularity == "auto" else granularity

    if gran == "hourly":
        # 单日：按小时成桶，覆盖率按分钟折算，首尾两个不完整的小时标 IsPartial
        frame = pd.DataFrame({
            "PeriodStart": sales["InvoiceDate"].dt.floor("h"),
            "InvoiceNo": sales["InvoiceNo"].to_numpy(),
            "Revenue": sales["Revenue"].to_numpy(),
            "Units": sales["Quantity"].to_numpy(),
        })
        frame["PeriodLabel"] = frame["PeriodStart"].dt.strftime("%H:00")
        h = (
            frame.groupby(["PeriodStart", "PeriodLabel"], observed=True)
            .agg(Revenue=("Revenue", "sum"), Orders=("InvoiceNo", "nunique"),
                 Units=("Units", "sum"))
            .reset_index()
        )
        calendar_h = pd.DataFrame({"PeriodStart": pd.date_range(first.floor("h"), last.floor("h"),
                                                                freq="h")})
        calendar_h["PeriodLabel"] = calendar_h["PeriodStart"].dt.strftime("%H:00")
        h = calendar_h.merge(h, on=["PeriodStart", "PeriodLabel"], how="left")
        h[["Revenue", "Orders", "Units"]] = h[["Revenue", "Orders", "Units"]].fillna(0)
        h["BucketDays"] = 1 / 24
        h["AOV"] = h["Revenue"] / h["Orders"].replace(0, np.nan)
        bucket_end = h["PeriodStart"] + pd.Timedelta(hours=1)
        lo = h["PeriodStart"].clip(lower=first)
        hi = bucket_end.clip(upper=last)
        covered = ((hi - lo).dt.total_seconds() / 3600).clip(lower=0)
        h["Coverage"] = covered.clip(upper=1.0)
        h["IsPartial"] = h["Coverage"] < 0.95
        h["Weekday"] = h["PeriodStart"].dt.weekday
        return h, gran

    # 桶键用 numpy 直接截断：月 = 转成月精度再转回时间戳，周 = 回退到周一，日 = 取整到天。
    # 原来的 `dt.to_period(...)` 要逐行走一遍周期对象、再 strftime 出标签，是这一段的主要开销。
    inv = sales["InvoiceDate"]
    if gran == "daily":
        keys = inv.dt.floor("D").to_numpy()
    elif gran == "weekly":
        keys = (inv.dt.normalize() - pd.to_timedelta(inv.dt.weekday, unit="D")).to_numpy()
    else:
        keys = inv.to_numpy().astype("datetime64[M]").astype("datetime64[ns]")

    g = _bucket_agg(
        keys,
        sales["Revenue"].to_numpy(),
        sales["Quantity"].to_numpy(),
        sales["InvoiceNo"].to_numpy(),
    ).reset_index()

    if gran == "monthly":
        g["PeriodLabel"] = g["PeriodStart"].dt.strftime("%Y-%m")
        g["BucketDays"] = g["PeriodStart"].dt.days_in_month.astype("int64")
    else:
        g["PeriodLabel"] = g["PeriodStart"].dt.strftime("%m-%d")
        g["BucketDays"] = 7 if gran == "weekly" else 1

    # 按日看时补齐没有成交的日期（如周日），否则折线会把空档"连"过去，读成连续经营
    if gran == "daily":
        calendar = pd.DataFrame({"PeriodStart": pd.date_range(first.normalize(), last.normalize(), freq="D")})
        calendar["PeriodLabel"] = calendar["PeriodStart"].dt.strftime("%m-%d")
        g = calendar.merge(g, on=["PeriodStart", "PeriodLabel"], how="left")
        g[["Revenue", "Orders", "Units"]] = g[["Revenue", "Orders", "Units"]].fillna(0)
        g["BucketDays"] = 1

    g["AOV"] = g["Revenue"] / g["Orders"].replace(0, np.nan)

    # 覆盖率按"日历天"算：桶与数据实际日期范围的重叠天数 / 桶天数
    bucket_end = g["PeriodStart"] + pd.to_timedelta(g["BucketDays"] - 1, unit="D")
    lo = g["PeriodStart"].clip(lower=pd.Timestamp(first.date()))
    hi = bucket_end.clip(upper=pd.Timestamp(last.date()))
    overlap = ((hi - lo).dt.days + 1).clip(lower=0)
    g["Coverage"] = (overlap / g["BucketDays"]).clip(upper=1.0)
    g["IsPartial"] = g["Coverage"] < 0.95

    # 数据中标为周一的 PeriodStart 才对齐真实星期；这里同时给出周内序号供图表着色
    g["Weekday"] = g["PeriodStart"].dt.weekday
    g = g[["PeriodStart", "PeriodLabel", "Revenue", "Orders", "Units", "BucketDays",
           "AOV", "Coverage", "IsPartial", "Weekday"]]
    return g, gran


# ------------------------------------------------------------------ 周内 × 小时
def hour_heatmap(sales: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """周一~周日 × 营业时段的订单密度，用来定位"哪天的哪个钟点最忙"。

    单元格值 = 该时段内的订单数（按 InvoiceNo 去重）。每张订单只有一个时间戳，
    因此各格相加 = 营业时段内的订单总数，不会重复计数。
    """
    wd_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    hours = list(range(7, 21))
    if sales.empty:
        return pd.DataFrame(), {}

    tmp = pd.DataFrame({
        "WD": sales["InvoiceDate"].dt.weekday,
        "Hour": sales["InvoiceDate"].dt.hour,
        "InvoiceNo": sales["InvoiceNo"],
    })
    tmp = tmp[tmp["Hour"].between(hours[0], hours[-1])]
    if tmp.empty:
        return pd.DataFrame(), {}

    cells = (tmp.groupby(["WD", "Hour"], observed=True)["InvoiceNo"].nunique()
             .unstack("Hour").reindex(index=range(7), columns=hours, fill_value=0).fillna(0))
    cells.index = wd_names

    values = cells.to_numpy()
    row, col = np.unravel_index(int(np.argmax(values)), values.shape)
    total = int(tmp["InvoiceNo"].nunique())
    weekend = int(cells.loc[["周六", "周日"]].to_numpy().sum())
    peak = {
        "weekday": wd_names[row],
        "hour": hours[col],
        "orders": int(values[row, col]),
        "label": f"{wd_names[row]} {hours[col]:02d}:00",
        "weekend_share": weekend / total if total else 0.0,
        "orders_in_hours": total,
    }
    return cells, peak


# ------------------------------------------------------------------ 商品语义
_TOKEN_STOP = {
    "THE", "AND", "FOR", "WITH", "OF", "IN", "ON", "TO", "A", "AN", "OR", "IS", "ARE",
    "SET", "PACK", "PACKS", "NEW", "DESIGN", "STYLE", "ASSORTED", "EACH", "PER", "FROM",
    "LITTLE", "SMALL", "LARGE", "MINI", "RETROSPOT", "SPOTTY", "VINTAGE", "PRINTED",
    "ENGLISH", "FRENCH", "LONDON", "HOME", "MY", "YOUR", "BOOK", "NO",
}
_TOKEN_RE = re.compile(r"[A-Z][A-Z'\-]{2,}")


def keywords(sales: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    """商品描述里的高频词 × 销售额，用来看"这家店到底在卖什么"。

    统计口径：按 SKU 先去重词（同一个 SKU 里出现两次只算一次），
    再把该 SKU 的销售额累加到词上，避免描述冗长的商品霸榜。
    """
    cols = ["Word", "Revenue", "Skus", "Weight"]
    if sales.empty:
        return pd.DataFrame(columns=cols)

    per_sku = (
        sales.groupby("StockCode", observed=True)
        .agg(Desc=("Description", "first"), Revenue=("Revenue", "sum"))
        .reset_index()
    )
    tokens: dict[str, dict] = {}
    for desc, revenue in zip(per_sku["Desc"].astype(str), per_sku["Revenue"]):
        words = {w for w in _TOKEN_RE.findall(desc.upper()) if w not in _TOKEN_STOP}
        for word in words:
            entry = tokens.setdefault(word, {"Word": word, "Revenue": 0.0, "Skus": 0})
            entry["Revenue"] += float(revenue)
            entry["Skus"] += 1

    if not tokens:
        return pd.DataFrame(columns=cols)
    out = pd.DataFrame(tokens.values()).sort_values("Revenue", ascending=False).head(n)
    out["Weight"] = out["Revenue"] / out["Revenue"].max()
    return out.reset_index(drop=True)


def sku_detail(sales: pd.DataFrame, returns: pd.DataFrame, code: str,
               granularity: str = "auto") -> dict:
    """单个 SKU 的画像：窗口内表现、排名、走势、国家构成、最近订单。"""
    if not code or sales.empty:
        return {}
    rows = sales.loc[sales["StockCode"] == code]
    if rows.empty:
        return {}

    ret = returns.loc[returns["StockCode"] == code] if not returns.empty else returns.iloc[0:0]
    revenue = float(rows["Revenue"].sum())
    units = int(rows["Quantity"].sum())
    orders = int(rows["InvoiceNo"].nunique())
    customers = int(rows.loc[rows["HasCustomer"], "CustomerID"].nunique())
    ret_amount = float(ret["ReturnAmount"].sum()) if len(ret) else 0.0

    by_sku = sales.groupby("StockCode", observed=True)["Revenue"].sum().sort_values(ascending=False)
    rank = int((by_sku > revenue).sum()) + 1

    monthly = (rows.groupby("YearMonth", observed=True)
               .agg(Revenue=("Revenue", "sum"), Units=("Quantity", "sum"))
               .reset_index().sort_values("YearMonth"))
    sku_trend, sku_gran = trend_series(rows, granularity)
    countries = (rows.groupby("CountryClean", observed=True)["Revenue"].sum()
                 .sort_values(ascending=False).head(6))
    recent = (rows.sort_values("InvoiceDate", ascending=False)
              .head(6)[["InvoiceNo", "InvoiceDate", "Quantity", "Revenue", "CountryClean"]])

    return {
        "code": code,
        "description": str(rows["Description"].iloc[0]),
        "category": str(rows["Category"].iloc[0]),
        "revenue": revenue,
        "units": units,
        "orders": orders,
        "customers": customers,
        "avg_price": revenue / units if units else 0.0,
        "return_amount": ret_amount,
        "return_rate": ret_amount / revenue if revenue else 0.0,
        "rank": rank,
        "sku_count": int(len(by_sku)),
        "share": revenue / float(by_sku.sum()) if len(by_sku) else 0.0,
        "first_sale": rows["InvoiceDate"].min(),
        "last_sale": rows["InvoiceDate"].max(),
        "monthly": monthly,
        "trend": sku_trend,
        "gran": sku_gran,
        "countries": countries,
        "recent": recent,
    }
