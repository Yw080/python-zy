"""数据清洗管道：原始明细 → 销售表 / 退货表 / RFM 表 + 质量留痕。

用法::

    python -m src.data_clean          # 全流程，输出到 data/processed/
    python -m src.data_clean --force  # 忽略缓存强制重算

清洗原则
--------
1. **每一步留痕**：所有剔除量写入 data_quality.json，形成"清洗漏斗"，
   答辩时可以直接展示"106 万行是怎么变成 100 万行的"。
2. **只标注不删除**：极端数量/金额不删，只打标记，避免破坏业务分布。
3. **口径分离**：取消单、负数量退货、非商品行（邮费/调整/坏账）各自成表，
   不混在一起，避免"退货率"这类指标被污染。
4. **缺失不插补**：CustomerID 缺失约 23%，这些行保留在销售表中参与金额类分析，
   但在客户类分析中显式排除，绝不凭空填 ID。
"""

from __future__ import annotations

import argparse
import json
import re
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import (
    CATEGORY_MAP_CSV,
    CATEGORY_OTHER,
    NON_PRODUCT_CODES,
    NON_PRODUCT_KEYWORDS,
    OUTLIER_QTY_QUANTILE,
    OUTLIER_REVENUE_QUANTILE,
    PROCESSED_DIR,
    QUALITY_JSON,
    RAW_PARQUET,
    RETURNS_PARQUET,
    RFM_PARQUET,
    RFM_SEGMENTS,
    SALES_PARQUET,
)
from src.runtime import mode_by

# 国家名标准化：原始数据里同一个国家有多种写法
COUNTRY_ALIASES = {
    "EIRE": "Ireland",
    "USA": "United States",
    "RSA": "South Africa",
    "KOREA": "South Korea",
    "HONG KONG": "Hong Kong",
    "CHANNEL ISLANDS": "Channel Islands",
    "EUROPEAN COMMUNITY": "European Community",
    "UNSPECIFIED": "Unspecified",
    "CYPRUS": "Cyprus",
    "MALTA": "Malta",
}


# ------------------------------------------------------------------ 读取
def load_raw() -> pd.DataFrame:
    """读取原始 parquet 缓存；没有缓存时提示先跑 fetch_data。"""
    if not RAW_PARQUET.exists():
        raise FileNotFoundError(
            f"缺少原始数据缓存 {RAW_PARQUET}，请先执行： python scripts/fetch_data.py"
        )
    return pd.read_parquet(RAW_PARQUET)


def load_category_rules() -> list[tuple[int, str, list[str]]]:
    """读取品类关键词映射表，按 priority 升序（先匹配到的优先）。"""
    rules_df = pd.read_csv(CATEGORY_MAP_CSV, encoding="utf-8")
    rules = []
    for _, row in rules_df.sort_values("priority").iterrows():
        keywords = [k.strip().upper() for k in str(row["keywords"]).split(";") if k.strip()]
        rules.append((int(row["priority"]), str(row["category"]).strip(), keywords))
    return rules


# ------------------------------------------------------------------ 清洗
def _is_non_product(df: pd.DataFrame) -> pd.Series:
    """判定非商品行：邮费、手工调整、坏账、样品等，不计入销售与退货口径。"""
    code = df["StockCode"].fillna("").str.upper()
    desc = df["Description"].fillna("").str.upper()
    code_hit = code.isin(set(NON_PRODUCT_CODES)) | code.str.startswith(("POST", "BANK", "AMAZON", "TEST", "ADJUST"))
    desc_hit = pd.Series(False, index=df.index)
    for kw in NON_PRODUCT_KEYWORDS:
        desc_hit |= desc.str.contains(kw, regex=False, na=False)
    return code_hit | desc_hit


def _assign_category(desc: pd.Series, rules: list[tuple[int, str, list[str]]]) -> pd.Series:
    """按优先级把商品描述映射到一级品类，未命中归"其他"。

    用词边界匹配（\\b）而不是裸子串，避免 "RING" 命中 "STRING"、
    "PEN" 命中 "PENCIL" 这类跨词误判。
    """
    text = desc.fillna("").str.upper()
    result = pd.Series(CATEGORY_OTHER, index=text.index, dtype="object")
    assigned = pd.Series(False, index=text.index)
    for _, category, keywords in rules:
        if not keywords:
            continue
        # 文本已统一转大写，复数后缀要写成大写；S|ES 兼顾 BOX→BOXES、DISH→DISHES
        pattern = r"\b(?:" + "|".join(re.escape(k) + "(?:S|ES)?" for k in keywords) + r")\b"
        hit = text.str.contains(pattern, regex=True, na=False) & ~assigned
        result[hit] = category
        assigned |= hit
    return result


def clean(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """执行清洗，返回（销售表, 退货表, 质量报告）。"""
    funnel: list[OrderedDict] = []
    total_in = len(raw)

    def record(step: str, removed: int, left: int, note: str, branch: bool = False) -> None:
        """记录一步漏斗。branch=True 表示旁支（如退货表），不接在销售链上。"""
        funnel.append(OrderedDict(step=step, removed=int(removed), left=int(left),
                                  note=note, branch=bool(branch)))

    record("① 原始明细（两个工作表合并）", 0, total_in,
           "UCI Online Retail II，2009-12-01 ~ 2011-12-09")

    df = raw.copy()

    # ② 完全重复：所有字段都一致，属于导出重复，可直接删
    dup_mask = df.duplicated(keep="first")
    df = df.loc[~dup_mask]
    record("② 删除完全重复行", int(dup_mask.sum()), len(df),
           "全字段一致的导出重复，保留首条")

    # ③ 非商品行：邮费、调整、坏账、样品
    non_product = _is_non_product(df)
    df = df.loc[~non_product]
    record("③ 移除非商品行", int(non_product.sum()), len(df),
           "POST/D/M/BANK CHARGES/ADJUST 等费用与调整行，不计入商品销售")

    # ④ 单价异常：0 与负值（多为调整、赠品、坏账）
    bad_price = df["UnitPrice"] <= 0
    zero_price_neg = int(((df["Quantity"] < 0) & bad_price).sum())
    df = df.loc[~bad_price]
    record("④ 剔除单价≤0 的行", int(bad_price.sum()), len(df),
           f"单价 0 元多为赠品/调整，负价多为坏账；其中 {zero_price_neg:,} 行是零价负数量库存调整，"
           "不构成有金额的退货")

    # ⑤ 取消单：InvoiceNo 以 C 开头，整单撤销，单独进退货表
    is_cancel = df["InvoiceNo"].str.startswith("C", na=False)
    cancelled = df.loc[is_cancel].copy()
    df = df.loc[~is_cancel]
    record("⑤ 拆出取消单（C 开头）", int(is_cancel.sum()), len(df),
           "整单撤销，计入退货侧，不参与销售口径")

    # ⑥ 负数量：非取消单的负数量，属于部分退货或录入调整
    is_return = df["Quantity"] < 0
    returned = df.loc[is_return].copy()
    df = df.loc[~is_return]
    record("⑥ 拆出负数量退货行", int(is_return.sum()), len(df),
           "非 C 单的负数量，按退货处理")

    # ---------- 销售表 ----------
    sales = df.copy()
    sales["Revenue"] = sales["Quantity"].astype("float64") * sales["UnitPrice"]

    # 日期派生字段
    dt = sales["InvoiceDate"]
    sales["Year"] = dt.dt.year.astype("int16")
    sales["Month"] = dt.dt.month.astype("int8")
    sales["YearMonth"] = dt.dt.to_period("M").astype("string")
    sales["Week"] = dt.dt.to_period("W-SUN").astype("string")
    sales["Weekday"] = dt.dt.dayofweek.astype("int8")
    sales["WeekdayName"] = dt.dt.day_name()
    sales["Hour"] = dt.dt.hour.astype("int8")

    # 品类与国家标准化
    rules = load_category_rules()
    sales["Category"] = _assign_category(sales["Description"], rules)
    sales["CountryClean"] = (
        sales["Country"].fillna("Unspecified").str.strip().str.upper()
        .replace(COUNTRY_ALIASES)
        .str.title()
        .replace({"United Kingdom": "United Kingdom", "Eire": "Ireland"})
    )
    # 描述缺失时用商品编码兜底，避免下游分组出现空标签
    sales["Description"] = sales["Description"].fillna("").replace("", pd.NA)
    sales["Description"] = sales["Description"].fillna("[" + sales["StockCode"].fillna("NA") + "]")

    # 客户标识
    sales["HasCustomer"] = sales["CustomerID"].notna()
    sales["CustomerID"] = sales["CustomerID"].astype("string")

    # 极端值：只标注，不删除
    qty_cut = sales["Quantity"].quantile(OUTLIER_QTY_QUANTILE)
    # 大额订单按"整单金额"判定，而不是单行金额：
    # 批发客户的单个订单本来就多行，按行算会把正常批发误判成异常
    inv_total = sales.groupby("InvoiceNo", observed=True)["Revenue"].transform("sum")
    rev_cut = inv_total.quantile(OUTLIER_REVENUE_QUANTILE)
    sales["InvoiceRevenue"] = inv_total
    sales["FlagBigQty"] = sales["Quantity"] >= qty_cut
    sales["FlagBigRevenue"] = inv_total >= rev_cut

    record("⑦ 有效销售明细", 0, len(sales),
           f"Quantity>0 且单价>0 且非取消单；数量异常阈值 {qty_cut:.0f} 件（P99.9）仅标注")

    # ---------- 退货表 ----------
    returns = pd.concat([cancelled, returned], ignore_index=True)
    returns["ReturnType"] = np.where(
        returns["InvoiceNo"].str.startswith("C", na=False), "取消单", "负数量退货"
    )
    returns["ReturnAmount"] = (returns["Quantity"].abs() * returns["UnitPrice"]).astype("float64")
    returns["Category"] = _assign_category(returns["Description"], rules)
    returns["CountryClean"] = (
        returns["Country"].fillna("Unspecified").str.strip().str.upper()
        .replace(COUNTRY_ALIASES).str.title()
        .replace({"Eire": "Ireland"})
    )
    returns["Description"] = returns["Description"].fillna("").replace("", pd.NA)
    returns["Description"] = returns["Description"].fillna("[" + returns["StockCode"].fillna("NA") + "]")
    returns["CustomerID"] = returns["CustomerID"].astype("string")
    rdt = returns["InvoiceDate"]
    returns["Year"] = rdt.dt.year.astype("int16")
    returns["Month"] = rdt.dt.month.astype("int8")
    returns["YearMonth"] = rdt.dt.to_period("M").astype("string")

    record("⑧ 退货明细（旁支）", 0, len(returns),
           "取消单 + 负数量行；退货金额按 |数量|×单价 计，不从销售链里扣减", branch=True)

    # ---------- 质量报告 ----------
    matched = (sales["Category"] != CATEGORY_OTHER).mean()
    quality = {
        "source": {
            "dataset": "UCI Machine Learning Repository #502 Online Retail II",
            "url": "https://archive.ics.uci.edu/dataset/502/online+retail+ii",
            "sheets": ["Year 2009-2010", "Year 2010-2011"],
            "raw_rows": int(total_in),
            "date_min": str(raw["InvoiceDate"].min()),
            "date_max": str(raw["InvoiceDate"].max()),
        },
        "funnel": funnel,
        "field_profile": {
            "missing_customer_id_rows": int(raw["CustomerID"].isna().sum()),
            "missing_customer_id_rate": round(float(raw["CustomerID"].isna().mean()), 4),
            "missing_description_rows": int(raw["Description"].isna().sum()),
            "duplicate_rows": int(dup_mask.sum()),
            "negative_qty_rows": int((raw["Quantity"] < 0).sum()),
            "cancelled_invoice_rows": int(raw["InvoiceNo"].str.startswith("C", na=False).sum()),
            "zero_or_negative_price_rows": int((raw["UnitPrice"] <= 0).sum()),
            "non_product_rows": int(non_product.sum()),
        },
        "sales": {
            "rows": int(len(sales)),
            "revenue": round(float(sales["Revenue"].sum()), 2),
            "invoices": int(sales["InvoiceNo"].nunique()),
            "customers": int(sales["CustomerID"].nunique()),
            "skus": int(sales["StockCode"].nunique()),
            "countries": int(sales["CountryClean"].nunique()),
            "date_min": str(sales["InvoiceDate"].min()),
            "date_max": str(sales["InvoiceDate"].max()),
            "revenue_per_order": round(float(sales["Revenue"].sum() / sales["InvoiceNo"].nunique()), 2),
            "anonymous_revenue_share": round(
                float(sales.loc[~sales["HasCustomer"], "Revenue"].sum() / sales["Revenue"].sum()), 4
            ),
            "big_qty_threshold": float(qty_cut),
            "big_revenue_threshold": round(float(rev_cut), 2),
            "big_order_count": int(sales.loc[sales["FlagBigRevenue"], "InvoiceNo"].nunique()),
            "big_order_revenue_share": round(
                float(sales.loc[sales["FlagBigRevenue"], "Revenue"].sum() / sales["Revenue"].sum()), 4
            ),
            "category_matched_rate": round(float(matched), 4),
            "other_category_share": round(float((sales["Category"] == CATEGORY_OTHER).mean()), 4),
        },
        "returns": {
            "rows": int(len(returns)),
            "amount": round(float(returns["ReturnAmount"].sum()), 2),
            "cancelled_rows": int((returns["ReturnType"] == "取消单").sum()),
            "negative_rows": int((returns["ReturnType"] == "负数量退货").sum()),
            "zero_price_negative_rows": zero_price_neg,
            "return_amount_rate": round(
                float(returns["ReturnAmount"].sum() / sales["Revenue"].sum()), 4
            ),
            "customers": int(returns["CustomerID"].nunique()),
        },
    }
    return sales, returns, quality


# ------------------------------------------------------------------ RFM
def build_rfm(sales: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """用有效销售表构建 RFM 分层。

    R = 距数据截止日天数（越小越好）
    F = 订单数（去重 InvoiceNo）
    M = 销售额
    """
    cust = sales.loc[sales["HasCustomer"]]
    if cust.empty:
        # 窗口里全是匿名交易（或根本没有数据）时没有快照日可言：
        # 早先这里直接 .normalize() 会抛 'NaTType' object has no attribute 'normalize'
        empty = pd.DataFrame({
            "CustomerID": pd.Series(dtype="float64"),
            "LastPurchase": pd.Series(dtype="datetime64[ns]"),
            "Frequency": pd.Series(dtype="int64"),
            "Monetary": pd.Series(dtype="float64"),
            "FirstPurchase": pd.Series(dtype="datetime64[ns]"),
            "Orders": pd.Series(dtype="int64"),
            "Country": pd.Series(dtype="object"),
            "Recency": pd.Series(dtype="int32"),
            "R_Score": pd.Series(dtype="int8"),
            "F_Score": pd.Series(dtype="int8"),
            "M_Score": pd.Series(dtype="int8"),
            "AvgOrderValue": pd.Series(dtype="float64"),
            "Segment": pd.Categorical([], categories=list(RFM_SEGMENTS), ordered=True),
        })
        return empty, ""
    snapshot = cust["InvoiceDate"].max().normalize() + pd.Timedelta(days=1)

    rfm = (
        cust.groupby("CustomerID", observed=True)
        .agg(
            LastPurchase=("InvoiceDate", "max"),
            Monetary=("Revenue", "sum"),
            FirstPurchase=("InvoiceDate", "min"),
        )
        .reset_index()
    )
    # 订单数 = 该客户出现在多少张不同单据里。Frequency 与 Orders 本来就是同一个量，
    # 原来对 100 万行做了两遍 nunique；这里一次去重计数喂给两列。
    orders = (
        cust[["CustomerID", "InvoiceNo"]].drop_duplicates()
        .groupby("CustomerID", observed=True).size()
    )
    rfm["Orders"] = orders.reindex(rfm["CustomerID"]).fillna(0).astype("int64").to_numpy()
    rfm["Frequency"] = rfm["Orders"]
    # 客户国家取众数（原来每组调一次 Series.mode()，5 千多组要跑 1 秒）
    rfm["Country"] = (rfm["CustomerID"].map(mode_by(cust, "CustomerID", "CountryClean"))
                      .fillna("Unknown"))
    rfm = rfm[["CustomerID", "LastPurchase", "Frequency", "Monetary", "FirstPurchase",
               "Orders", "Country"]]
    rfm["Recency"] = (snapshot - rfm["LastPurchase"]).dt.days.astype("int32")

    # 分位打分：先按百分位排名，再切成 5 档，避免等频分箱在重复值上报错
    def _score(series: pd.Series, ascending: bool) -> pd.Series:
        pct = series.rank(pct=True, method="average", ascending=ascending)
        return pd.cut(pct, bins=[0, 0.2, 0.4, 0.6, 0.8, 1.0], labels=[1, 2, 3, 4, 5],
                      include_lowest=True).astype("int8")

    rfm["R_Score"] = _score(rfm["Recency"], ascending=False)   # 越近分数越高
    rfm["F_Score"] = _score(rfm["Frequency"], ascending=True)
    rfm["M_Score"] = _score(rfm["Monetary"], ascending=True)

    high_r = rfm["R_Score"] >= 4
    high_f = rfm["F_Score"] >= 4
    high_m = rfm["M_Score"] >= 4

    def _segment(r_hi: bool, f_hi: bool, m_hi: bool) -> str:
        if m_hi and f_hi and r_hi:
            return "重要价值客户"
        if m_hi and f_hi and not r_hi:
            return "重要保持客户"
        if m_hi and not f_hi and r_hi:
            return "重要发展客户"
        if m_hi and not f_hi and not r_hi:
            return "重要挽留客户"
        if (not m_hi) and f_hi and r_hi:
            return "一般价值客户"
        if (not m_hi) and f_hi and not r_hi:
            return "一般保持客户"
        if (not m_hi) and (not f_hi) and r_hi:
            return "一般发展客户"
        return "一般挽留客户"

    rfm["Segment"] = [
        _segment(bool(a), bool(b), bool(c)) for a, b, c in zip(high_r, high_f, high_m)
    ]
    rfm["AvgOrderValue"] = (rfm["Monetary"] / rfm["Frequency"]).round(2)
    rfm["Segment"] = pd.Categorical(rfm["Segment"], categories=list(RFM_SEGMENTS), ordered=True)
    return rfm, snapshot.strftime("%Y-%m-%d")


def main() -> int:
    parser = argparse.ArgumentParser(description="清洗 Online Retail II 并输出分析表")
    parser.add_argument("--force", action="store_true", help="强制重算（默认覆盖输出）")
    args = parser.parse_args()

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    print("读取原始数据……")
    raw = load_raw()
    print(f"  原始 {len(raw):,} 行")

    print("执行清洗……")
    sales, returns, quality = clean(raw)
    rfm, snapshot = build_rfm(sales)
    quality["rfm"] = {
        "snapshot_date": snapshot,
        "customers": int(len(rfm)),
        "segment_counts": {k: int(v) for k, v in rfm["Segment"].value_counts().items()},
        "repeat_rate": round(float((rfm["Frequency"] >= 2).mean()), 4),
        "median_recency_days": float(rfm["Recency"].median()),
        "median_frequency": float(rfm["Frequency"].median()),
        "median_monetary": round(float(rfm["Monetary"].median()), 2),
    }

    sales.to_parquet(SALES_PARQUET, index=False, compression="snappy")
    returns.to_parquet(RETURNS_PARQUET, index=False, compression="snappy")
    rfm.to_parquet(RFM_PARQUET, index=False, compression="snappy")
    QUALITY_JSON.write_text(json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n清洗漏斗：")
    for step in quality["funnel"]:
        print(f"  {step['step']:<26} 剔除 {step['removed']:>7,}  剩余 {step['left']:>9,}")

    print("\n销售口径：")
    s = quality["sales"]
    print(f"  行数 {s['rows']:,} / 订单 {s['invoices']:,} / 客户 {s['customers']:,} / SKU {s['skus']:,} / 国家 {s['countries']}")
    print(f"  销售额 £{s['revenue']:,.2f} / 客单价 £{s['revenue_per_order']:,.2f}")
    print(f"  品类命中率 {s['category_matched_rate']:.2%}，未归类占比 {s['other_category_share']:.2%}")
    print(f"  匿名客户贡献销售额占比 {s['anonymous_revenue_share']:.2%}")

    r = quality["returns"]
    print("\n退货口径：")
    print(f"  行数 {r['rows']:,}（取消单 {r['cancelled_rows']:,} / 负数量 {r['negative_rows']:,}）")
    print(f"  退货额 £{r['amount']:,.2f}，退货率 {r['return_amount_rate']:.2%}")

    print("\nRFM：")
    q = quality["rfm"]
    print(f"  快照日 {q['snapshot_date']}，客户 {q['customers']:,}，复购率 {q['repeat_rate']:.2%}")
    for name, cnt in sorted(q["segment_counts"].items(), key=lambda kv: -kv[1]):
        print(f"    {name:<8} {cnt:>6,}")
    print(f"\n已输出到 {PROCESSED_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
