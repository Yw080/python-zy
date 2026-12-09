"""数据获取契约、清洗、退货口径与 RFM 分层。

运行 ``python scripts/01_clean_data.py`` 可重建全部加工产物。

清洗策略（一句话）
------------------
保留有正单价、有数量的商品行；把取消单与负数量冲销单独标记而不是删除；
大额批发单保留并做敏感性对照；金额统一还原到 UCI 的英镑口径。

为什么退货行不能直接删
----------------------
退货行是本次分析的分析对象，不是脏数据。删除它们会让"退货率"恒等于 0。
本管线把退货行拆成"取消单"和"负数量调整"两类，销售与退货各自聚合，
只在计算净销售额时相减。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.config import (
    CLEAN_CSV,
    COUNTRY_ALIASES,
    COUNTRY_CN,
    DEFAULT_END,
    DEFAULT_START,
    NON_MERCHANDISE_CODES,
    PRICE_BANDS,
    QUALITY_JSON,
    RAW_GZ,
    REGION_MAP,
    RETURN_KIND_ADJUST,
    RETURN_KIND_CANCEL,
    RETURN_KIND_SALE,
    RFM_CSV,
    SEGMENT_DEFINITION,
    SEGMENT_ORDER,
    SNAPSHOT_DATE,
    SOURCE_PRICE_SCALE,
    SUMMARY_JSON,
)

SOURCE_URL = "https://oss.alteryx.com/datasets/online-retail-logs-2018-08-28.csv.gz"
SOURCE_LANDING = "https://archive.ics.uci.edu/dataset/352/online+retail"
SOURCE_CITATION = (
    "Chen, D., Sain, S. L., & Guo, K. (2012). Data mining for the online "
    "retail industry: A case study of clustering and predicting future "
    "customer value. UCI Machine Learning Repository."
)

FIELD_DEFINITIONS = [
    {"name": "InvoiceNo", "type": "string", "meaning": "发票号；C 开头表示取消发票。", "source": "UCI InvoiceNo"},
    {"name": "StockCode", "type": "string", "meaning": "商品编码，一个编码对应一个 SKU。", "source": "UCI StockCode"},
    {"name": "Description", "type": "string", "meaning": "商品描述；缺失时填 UNKNOWN PRODUCT 并保留编码。", "source": "UCI Description"},
    {"name": "Quantity", "type": "integer", "meaning": "件数；负数表示退货或冲销。", "source": "UCI Quantity"},
    {"name": "InvoiceDate", "type": "datetime", "meaning": "开票时间，精度到分钟。", "source": "UCI InvoiceDate"},
    {"name": "UnitPrice", "type": "float", "meaning": "单价（英镑），已按 1.65 还原镜像价格。", "source": "UCI UnitPrice"},
    {"name": "CustomerKey", "type": "string", "meaning": "顾客标识的哈希键，不含姓名。", "source": "派生字段"},
    {"name": "Country", "type": "string", "meaning": "顾客所在国家；EIRE/USA/RSA 已标准化。", "source": "UCI Country"},
    {"name": "Region", "type": "string", "meaning": "国家归并的大区。", "source": "派生字段"},
    {"name": "LineAmount", "type": "float", "meaning": "行金额 = Quantity × UnitPrice；退货行为负。", "source": "派生字段"},
    {"name": "IsReturn", "type": "boolean", "meaning": "是否退货/取消行，是本作品的核心标记。", "source": "派生字段"},
    {"name": "ReturnKind", "type": "string", "meaning": "取消单 / 负数量调整 / 正常销售。", "source": "派生字段"},
    {"name": "CancelScale", "type": "string", "meaning": "取消发票的规模：单行 / 小单（2–5 行）/ 批量（6 行以上）。", "source": "派生字段"},
    {"name": "PriceBand", "type": "string", "meaning": "按单价划分的价格带。", "source": "派生字段"},
    {"name": "YearMonth", "type": "string", "meaning": "YYYY-MM 月份键。", "source": "派生字段"},
    {"name": "Date", "type": "string", "meaning": "YYYY-MM-DD 日期键，用于日历热力图。", "source": "派生字段"},
    {"name": "Weekday", "type": "integer", "meaning": "星期，0=周一。", "source": "派生字段"},
    {"name": "Hour", "type": "integer", "meaning": "小时，0–23。", "source": "派生字段"},
]


def _find_source() -> Path:
    if RAW_GZ.exists():
        return RAW_GZ
    raise FileNotFoundError(
        "未找到原始数据。请把 online_retail.csv.gz 放到 data/source/ 后重试。"
    )


def _hash_customer(raw_value: Any) -> str:
    """把顾客姓名替换为稳定、不可逆的短键，避免展示个人信息。"""
    digest = hashlib.sha1(f"return-risk::{raw_value}".encode("utf-8")).hexdigest()[:10].upper()
    return f"C-{digest}"


def _to_bool(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower().isin({"true", "1", "yes", "y"})


def _load_raw(path: Path | None = None) -> tuple[pd.DataFrame, str]:
    """读取镜像数据并统一成内部字段名。"""
    path = path or _find_source()
    raw = pd.read_csv(
        path,
        compression="gzip" if path.suffix == ".gz" else None,
        dtype={"order_id": "string", "product_id": "string"},
    )
    required = {"order_id", "product_id", "quantity", "order_date", "unit_price"}
    if not required.issubset(raw.columns):
        raise ValueError(f"无法识别的数据列：{list(raw.columns)}")

    frame = pd.DataFrame(
        {
            "InvoiceNo": raw["order_id"].astype("string"),
            "StockCode": raw["product_id"].astype("string"),
            "Description": raw.get("description", pd.Series(index=raw.index, dtype="string")).astype("string"),
            "Quantity": pd.to_numeric(raw["quantity"], errors="coerce"),
            "InvoiceDate": pd.to_datetime(raw["order_date"], errors="coerce"),
            "UnitPrice": pd.to_numeric(raw["unit_price"], errors="coerce"),
            "CustomerRaw": raw.get("customer_name", pd.Series(index=raw.index, dtype="string")).astype("string"),
            "Country": raw.get("country", pd.Series(index=raw.index, dtype="string")).astype("string"),
            "CancelledFlag": _to_bool(raw["cancelled"]) if "cancelled" in raw.columns else False,
        }
    )
    return frame, "alteryx-mirror"


def _price_band(unit_price: float) -> str:
    for label, low, high in PRICE_BANDS:
        if low <= unit_price < high:
            return label
    return PRICE_BANDS[-1][0]


def build_clean_data(path: Path | None = None) -> tuple[pd.DataFrame, dict[str, Any]]:
    """执行清洗并返回明细表 + 可追溯的质量报告。"""
    raw, source_mode = _load_raw(path)
    raw_rows = len(raw)

    missing_before = {col: int(raw[col].isna().sum()) for col in raw.columns}
    timestamps_bad = int(raw["InvoiceDate"].isna().sum())

    # 1) 时间戳无法解析的行无法进入任何时间序列，只能删除。
    frame = raw.dropna(subset=["InvoiceDate"]).copy()
    # 2) 主键/数量/单价缺失的行无法计算金额，删除并在报告中计数。
    frame = frame.dropna(subset=["InvoiceNo", "StockCode", "Quantity", "UnitPrice"])
    rows_after_dates = int(len(frame))

    frame["InvoiceNo"] = frame["InvoiceNo"].str.strip()
    frame["StockCode"] = frame["StockCode"].str.strip().str.upper()
    # 3) 描述缺失不删行：编码仍在，商品维度仍可聚合，用统一占位符标记。
    frame["Description"] = frame["Description"].fillna("UNKNOWN PRODUCT").str.strip()
    frame["Country"] = frame["Country"].fillna("Unspecified").str.strip().replace(COUNTRY_ALIASES)
    frame["CustomerRaw"] = frame["CustomerRaw"].fillna("UNKNOWN")

    frame["UnitPrice"] = (frame["UnitPrice"] / SOURCE_PRICE_SCALE).round(4)
    frame["LineAmount"] = (frame["Quantity"] * frame["UnitPrice"]).round(2)

    # 4) 非商品行：邮费/调整/银行费用等，既不是 SKU 也不该进退货率分母。
    non_merchandise_mask = frame["StockCode"].isin(NON_MERCHANDISE_CODES)
    non_merchandise_rows = int(non_merchandise_mask.sum())
    frame = frame.loc[~non_merchandise_mask].copy()
    rows_after_merchandise = int(len(frame))

    # 5) 零/负单价：赠品或价格调整，金额无业务含义。
    invalid_price_mask = frame["UnitPrice"] <= 0
    invalid_price_rows = int(invalid_price_mask.sum())
    frame = frame.loc[~invalid_price_mask].copy()
    rows_after_price = int(len(frame))

    # 6) 数量为 0：既不构成销售也不构成退货。
    zero_quantity_rows = int((frame["Quantity"] == 0).sum())
    frame = frame.loc[frame["Quantity"] != 0].copy()
    rows_after_quantity = int(len(frame))

    # 7) 业务主键去重，避免同一发票行重复计数。
    dedupe_keys = [
        "InvoiceNo",
        "StockCode",
        "Quantity",
        "InvoiceDate",
        "UnitPrice",
        "CustomerRaw",
        "Country",
    ]
    duplicates = int(frame.duplicated(subset=dedupe_keys).sum())
    frame = frame.drop_duplicates(subset=dedupe_keys).copy()
    rows_after_dedupe = int(len(frame))

    # 8) 退货标记与类型拆分。取消单优先于"数量为负"，因为 C 单可能整单冲销。
    invoice_cancel = frame["InvoiceNo"].str.upper().str.startswith("C", na=False)
    frame["IsReturn"] = invoice_cancel | frame["CancelledFlag"] | (frame["Quantity"] < 0)
    frame["ReturnKind"] = np.select(
        [
            frame["IsReturn"] & (invoice_cancel | frame["CancelledFlag"]),
            frame["IsReturn"],
        ],
        [RETURN_KIND_CANCEL, RETURN_KIND_ADJUST],
        default=RETURN_KIND_SALE,
    )

    # 取消发票的行数决定撤销规模：1 行是单行撤销，2–5 行是小单，6 行以上是批量撤销。
    return_line_counts = frame.loc[frame["IsReturn"]].groupby("InvoiceNo")["StockCode"].size()
    line_counts = frame["InvoiceNo"].map(return_line_counts)
    frame["CancelScale"] = np.select(
        [
            ~frame["IsReturn"],
            line_counts.fillna(0) <= 1,
            line_counts.fillna(0) <= 5,
        ],
        ["—", "单行取消", "小单取消"],
        default="批量取消",
    )

    # 9) 派生维度。
    frame["CustomerKey"] = frame["CustomerRaw"].map(_hash_customer)
    frame["Region"] = frame["Country"].map(REGION_MAP).fillna("中东及其他")
    frame["YearMonth"] = frame["InvoiceDate"].dt.strftime("%Y-%m")
    frame["Date"] = frame["InvoiceDate"].dt.strftime("%Y-%m-%d")
    frame["Weekday"] = frame["InvoiceDate"].dt.dayofweek.astype("int8")
    frame["Hour"] = frame["InvoiceDate"].dt.hour.astype("int8")
    frame["PriceBand"] = frame["UnitPrice"].map(_price_band)
    frame["InvoiceDate"] = frame["InvoiceDate"].dt.floor("min")

    frame = frame[
        [
            "InvoiceNo",
            "StockCode",
            "Description",
            "Quantity",
            "InvoiceDate",
            "UnitPrice",
            "CustomerKey",
            "Country",
            "Region",
            "LineAmount",
            "IsReturn",
            "ReturnKind",
            "CancelScale",
            "PriceBand",
            "YearMonth",
            "Date",
            "Weekday",
            "Hour",
        ]
    ].sort_values(["InvoiceDate", "InvoiceNo", "StockCode"], kind="stable")

    sales = frame.loc[~frame["IsReturn"]]
    returns = frame.loc[frame["IsReturn"]]
    sales_amount = float(sales["LineAmount"].sum())
    return_amount = float(-returns["LineAmount"].sum())

    # 10) 大额批发单敏感性：保留但单独测算，回答"是不是这些单把退货率拉偏了"。
    bulk_sales = sales.loc[sales["Quantity"] >= 1000]
    bulk_return = returns.loc[returns["Quantity"].abs() >= 1000]
    clean_sales_amount = float(sales.loc[sales["Quantity"] < 1000, "LineAmount"].sum())
    clean_return_amount = float(-returns.loc[returns["Quantity"].abs() < 1000, "LineAmount"].sum())

    bulk_examples = (
        sales.nlargest(5, "Quantity")[
            ["InvoiceNo", "StockCode", "Description", "Quantity", "UnitPrice", "Country"]
        ].to_dict(orient="records")
    )
    return_examples = (
        returns.nsmallest(5, "LineAmount")[
            ["InvoiceNo", "StockCode", "Description", "Quantity", "UnitPrice", "Country", "ReturnKind"]
        ].to_dict(orient="records")
    )

    quality = {
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "source": {
            "title": "UCI Online Retail（Alteryx 公开镜像）",
            "url": SOURCE_URL,
            "landing_page": SOURCE_LANDING,
            "citation": SOURCE_CITATION,
            "license": "CC BY 4.0（数据）；代码 MIT",
            "source_mode": source_mode,
            "price_scale_restored": SOURCE_PRICE_SCALE,
            "note": "镜像保留有客户标识的交易；UCI 原始表另有 14 万行匿名交易未包含在镜像中。",
        },
        "raw": {
            "rows": raw_rows,
            "orders": int(raw["InvoiceNo"].nunique()),
            "customers": int(raw["CustomerRaw"].nunique()),
            "countries": int(raw["Country"].nunique()),
            "start": raw["InvoiceDate"].min().isoformat(),
            "end": raw["InvoiceDate"].max().isoformat(),
            "missing_by_column": missing_before,
            "missing_customer_rows": int(raw["CustomerRaw"].isna().sum()),
        },
        "cleaning": {
            "steps": [
                {"step": "剔除无法解析的时间戳", "removed": timestamps_bad, "remaining": rows_after_dates,
                 "reason": "没有时间就无法进入任何趋势或时段分析。"},
                {"step": "剔除非商品行（邮费/调整/银行费用/折扣）", "removed": non_merchandise_rows,
                 "remaining": rows_after_merchandise, "reason": "非 SKU 行会同时污染销售额与退货率。"},
                {"step": "剔除零/负单价行", "removed": invalid_price_rows, "remaining": rows_after_price,
                 "reason": "赠品或价格调整无法计算有意义的金额。"},
                {"step": "剔除数量为 0 的行", "removed": zero_quantity_rows, "remaining": rows_after_quantity,
                 "reason": "既不是销售也不是退货。"},
                {"step": "按业务主键去重", "removed": duplicates, "remaining": rows_after_dedupe,
                 "reason": "避免同一发票行被重复计数。"},
            ],
            "rows_final": int(len(frame)),
            "sales_rows": int(len(sales)),
            "return_rows": int(len(returns)),
            "orders": int(sales["InvoiceNo"].nunique()),
            "return_orders": int(returns["InvoiceNo"].nunique()),
            "customers": int(sales["CustomerKey"].nunique()),
            "products": int(sales["StockCode"].nunique()),
            "return_products": int(returns["StockCode"].nunique()),
            "countries": int(sales["Country"].nunique()),
            "date_start": sales["InvoiceDate"].min().isoformat(),
            "date_end": sales["InvoiceDate"].max().isoformat(),
            "sales_amount_gbp": round(sales_amount, 2),
            "return_amount_gbp": round(return_amount, 2),
            "net_revenue_gbp": round(sales_amount - return_amount, 2),
            "return_rate_pct": round(return_amount / sales_amount * 100, 2),
            "return_kind_summary": [
                {
                    "kind": kind,
                    "rows": int((returns["ReturnKind"] == kind).sum()),
                    "amount_gbp": round(float(-returns.loc[returns["ReturnKind"] == kind, "LineAmount"].sum()), 2),
                }
                for kind in (RETURN_KIND_CANCEL, RETURN_KIND_ADJUST)
            ],
            "cancel_scale_summary": [
                {
                    "scale": scale,
                    "rows": int((returns["CancelScale"] == scale).sum()),
                    "orders": int(returns.loc[returns["CancelScale"] == scale, "InvoiceNo"].nunique()),
                    "amount_gbp": round(float(-returns.loc[returns["CancelScale"] == scale, "LineAmount"].sum()), 2),
                }
                for scale in ("单行取消", "小单取消", "批量取消")
            ],
            "bulk_sensitivity": {
                "bulk_sales_rows": int(len(bulk_sales)),
                "bulk_sales_amount_gbp": round(float(bulk_sales["LineAmount"].sum()), 2),
                "bulk_return_rows": int(len(bulk_return)),
                "bulk_return_amount_gbp": round(float(-bulk_return["LineAmount"].sum()), 2),
                "return_rate_excluding_bulk_pct": round(clean_return_amount / clean_sales_amount * 100, 2),
                "return_rate_all_pct": round(return_amount / sales_amount * 100, 2),
            },
            "retained_bulk_examples": bulk_examples,
            "largest_return_examples": return_examples,
        },
        "fields": FIELD_DEFINITIONS,
        "quality_notes": [
            "退货行没有原订单号，无法做订单级因果归因；本作品所有退货率都是聚合口径，不写成'某单被退'。",
            "取消单与负数量调整合并进退货额，但分开展示，避免把两种业务动作混为一谈。",
            "描述缺失用 UNKNOWN PRODUCT 占位而不删行，是为了保留商品编码维度的金额。",
            "数据结束于 2011-12-09，12 月是不完整月份，月度趋势的最后一点需要标注。",
            "金额单位为英镑；不做汇率换算，避免引入额外假设。",
        ],
    }
    return frame, quality


def build_rfm(clean: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """基于销售行构建 RFM 八分类；匿名客户不参与分层。"""
    sales = clean.loc[~clean["IsReturn"]].copy()
    # 匿名客户在哈希后统一成同一个键，不能当成一个"超级客户"参与分层。
    sales = sales.loc[sales["CustomerKey"] != _hash_customer("UNKNOWN")]
    snapshot = pd.Timestamp(SNAPSHOT_DATE)
    customer = (
        sales.groupby("CustomerKey", observed=True)
        .agg(
            Country=("Country", "last"),
            LastPurchase=("InvoiceDate", "max"),
            Frequency=("InvoiceNo", "nunique"),
            Monetary=("LineAmount", "sum"),
            Items=("Quantity", "sum"),
        )
        .reset_index()
    )
    customer["RecencyDays"] = (snapshot - customer["LastPurchase"]).dt.days.clip(lower=0)
    customer["Monetary"] = customer["Monetary"].round(2)

    r_cut = float(customer["RecencyDays"].median())
    f_cut = float(customer["Frequency"].median())
    m_cut = float(customer["Monetary"].median())

    customer["R"] = (customer["RecencyDays"] <= r_cut).astype(int)
    customer["F"] = (customer["Frequency"] >= f_cut).astype(int)
    customer["M"] = (customer["Monetary"] >= m_cut).astype(int)

    labels = {
        "111": "重要价值客户", "011": "重要保持客户", "101": "重要发展客户", "001": "重要挽留客户",
        "110": "一般价值客户", "010": "一般保持客户", "100": "一般发展客户", "000": "一般挽留客户",
    }
    customer["Segment"] = (
        customer["R"].astype(str) + customer["F"].astype(str) + customer["M"].astype(str)
    ).map(labels)
    order_map = {name: index for index, name in enumerate(SEGMENT_ORDER)}
    customer["SegmentOrder"] = customer["Segment"].map(order_map)
    customer = customer.sort_values(["SegmentOrder", "Monetary"], ascending=[True, False]).reset_index(drop=True)

    segment_stats = (
        customer.groupby("Segment", observed=True)
        .agg(customers=("CustomerKey", "nunique"), revenue=("Monetary", "sum"),
             avg_monetary=("Monetary", "mean"), avg_frequency=("Frequency", "mean"))
        .reindex(SEGMENT_ORDER)
        .fillna(0)
        .reset_index()
    )
    segment_stats["revenue_share_pct"] = (segment_stats["revenue"] / segment_stats["revenue"].sum() * 100).round(2)

    stats = {
        "snapshot_date": SNAPSHOT_DATE,
        "thresholds": {
            "recency_days_median": round(r_cut, 2),
            "frequency_median": round(f_cut, 2),
            "monetary_gbp_median": round(m_cut, 2),
        },
        "definition": SEGMENT_DEFINITION,
        "segments": segment_stats.round(2).to_dict(orient="records"),
        "repeat_customer_rate_pct": round(float((customer["Frequency"] > 1).mean() * 100), 2),
    }
    return customer, stats


def build_analysis_summary(clean: pd.DataFrame, rfm_stats: dict[str, Any], quality: dict[str, Any]) -> dict[str, Any]:
    """生成全周期经营摘要，供静态报告与答辩引用。"""
    sales = clean.loc[~clean["IsReturn"]]
    returns = clean.loc[clean["IsReturn"]]
    revenue = float(sales["LineAmount"].sum())
    return_amount = float(-returns["LineAmount"].sum())

    by_month = (
        sales.groupby("YearMonth", observed=True)
        .agg(revenue=("LineAmount", "sum"), orders=("InvoiceNo", "nunique"))
        .reset_index()
    )
    monthly_returns = (
        returns.groupby("YearMonth", observed=True)
        .agg(return_amount=("LineAmount", lambda s: float(-s.sum())))
        .reset_index()
    )
    by_month = by_month.merge(monthly_returns, on="YearMonth", how="left").fillna({"return_amount": 0})
    by_month["return_rate_pct"] = (by_month["return_amount"] / by_month["revenue"] * 100).round(2)

    by_country = (
        sales.groupby("Country", observed=True)
        .agg(revenue=("LineAmount", "sum"), orders=("InvoiceNo", "nunique"))
        .reset_index()
    )
    country_returns = (
        returns.groupby("Country", observed=True)
        .agg(return_amount=("LineAmount", lambda s: float(-s.sum())))
        .reset_index()
    )
    by_country = by_country.merge(country_returns, on="Country", how="left").fillna({"return_amount": 0})
    by_country["return_rate_pct"] = (by_country["return_amount"] / by_country["revenue"] * 100).round(2)
    by_country = by_country.sort_values("return_amount", ascending=False)

    by_product = (
        sales.groupby(["StockCode", "Description"], observed=True)
        .agg(revenue=("LineAmount", "sum"), units=("Quantity", "sum"))
        .reset_index()
    )
    product_returns = (
        returns.groupby("StockCode", observed=True)
        .agg(return_amount=("LineAmount", lambda s: float(-s.sum())), return_units=("Quantity", lambda s: int(-s.sum())))
        .reset_index()
    )
    by_product = by_product.merge(product_returns, on="StockCode", how="left").fillna({"return_amount": 0, "return_units": 0})
    by_product["return_rate_pct"] = (by_product["return_amount"] / by_product["revenue"] * 100).round(2)
    by_product["net_revenue"] = (by_product["revenue"] - by_product["return_amount"]).round(2)
    by_product = by_product.sort_values("return_amount", ascending=False)

    default_sales = sales.loc[
        (sales["InvoiceDate"] >= pd.Timestamp(DEFAULT_START))
        & (sales["InvoiceDate"] < pd.Timestamp(DEFAULT_END) + pd.Timedelta(days=1))
    ]
    default_returns = returns.loc[
        (returns["InvoiceDate"] >= pd.Timestamp(DEFAULT_START))
        & (returns["InvoiceDate"] < pd.Timestamp(DEFAULT_END) + pd.Timedelta(days=1))
    ]
    default_revenue = float(default_sales["LineAmount"].sum())
    default_return = float(-default_returns["LineAmount"].sum())

    summary = {
        "generated_at": quality["generated_at"],
        "coverage": {
            "start": quality["cleaning"]["date_start"][:10],
            "end": quality["cleaning"]["date_end"][:10],
            "rows": quality["cleaning"]["rows_final"],
            "orders": quality["cleaning"]["orders"],
            "customers": quality["cleaning"]["customers"],
            "products": quality["cleaning"]["products"],
            "countries": quality["cleaning"]["countries"],
        },
        "overall": {
            "revenue_gbp": round(revenue, 2),
            "return_amount_gbp": round(return_amount, 2),
            "net_revenue_gbp": round(revenue - return_amount, 2),
            "return_rate_pct": round(return_amount / revenue * 100, 2),
            "aov_gbp": round(revenue / sales["InvoiceNo"].nunique(), 2),
            "repeat_customer_rate_pct": rfm_stats["repeat_customer_rate_pct"],
            "peak_month": str(by_month.sort_values("revenue", ascending=False).iloc[0]["YearMonth"]),
            "top_return_country": str(by_country.iloc[0]["Country"]),
            "top_return_country_amount": round(float(by_country.iloc[0]["return_amount"]), 2),
            "top_return_product": str(by_product.iloc[0]["Description"]),
            "top_return_product_code": str(by_product.iloc[0]["StockCode"]),
            "top_return_product_amount": round(float(by_product.iloc[0]["return_amount"]), 2),
        },
        "default_window": {
            "start": DEFAULT_START,
            "end": DEFAULT_END,
            "revenue_gbp": round(default_revenue, 2),
            "return_amount_gbp": round(default_return, 2),
            "net_revenue_gbp": round(default_revenue - default_return, 2),
            "orders": int(default_sales["InvoiceNo"].nunique()),
            "customers": int(default_sales["CustomerKey"].nunique()),
            "return_rate_pct": round(default_return / default_revenue * 100, 2),
        },
        "monthly": [
            {
                "month": row.YearMonth,
                "revenue_gbp": round(float(row.revenue), 2),
                "return_amount_gbp": round(float(row.return_amount), 2),
                "return_rate_pct": float(row.return_rate_pct),
                "orders": int(row.orders),
            }
            for row in by_month.itertuples()
        ],
        "top_return_countries": [
            {
                "country": row.Country,
                "country_cn": COUNTRY_CN.get(row.Country, row.Country),
                "revenue_gbp": round(float(row.revenue), 2),
                "return_amount_gbp": round(float(row.return_amount), 2),
                "return_rate_pct": float(row.return_rate_pct),
                "orders": int(row.orders),
            }
            for row in by_country.head(12).itertuples()
        ],
        "top_return_products": [
            {
                "code": row.StockCode,
                "description": row.Description,
                "revenue_gbp": round(float(row.revenue), 2),
                "return_amount_gbp": round(float(row.return_amount), 2),
                "return_rate_pct": float(row.return_rate_pct),
                "net_revenue_gbp": float(row.net_revenue),
            }
            for row in by_product.head(12).itertuples()
        ],
        "rfm": rfm_stats,
        "return_kinds": quality["cleaning"]["return_kind_summary"],
    }
    return summary


def write_outputs(clean: pd.DataFrame, rfm: pd.DataFrame, quality: dict, summary: dict) -> None:
    PROCESSED_DIR = CLEAN_CSV.parent
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    clean.to_csv(CLEAN_CSV, index=False, compression="gzip", date_format="%Y-%m-%d %H:%M:%S")
    rfm.assign(
        LastPurchase=rfm["LastPurchase"].dt.strftime("%Y-%m-%d")
    ).to_csv(RFM_CSV, index=False)
    QUALITY_JSON.write_text(json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8")
    SUMMARY_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def run_pipeline(path: Path | None = None):
    clean, quality = build_clean_data(path)
    rfm, rfm_stats = build_rfm(clean)
    quality["rfm"] = rfm_stats
    summary = build_analysis_summary(clean, rfm_stats, quality)
    write_outputs(clean, rfm, quality, summary)
    return clean, rfm, quality, summary


if __name__ == "__main__":
    clean_df, rfm_df, quality_json, summary_json = run_pipeline()
    print(f"清洗后行数: {len(clean_df):,}")
    print(f"客户数: {len(rfm_df):,}")
    print(json.dumps(summary_json["overall"], ensure_ascii=False, indent=2))
