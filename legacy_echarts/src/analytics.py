"""退货与履约风险的分析层。

所有图表数据都从这里出，前端只负责渲染与交互，不重复计算口径。
设计原则：
1. 退货率一律用"退货额 / 销售额"，不使用行数，避免低价商品被高估。
2. 国家榜、客群环图在计算时故意忽略自身的筛选条件，保证点击联动后榜单不塌陷。
3. 所有金额单位为英镑，所有比率单位为百分比（0–100）。
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from src.config import (
    CANCEL_SCALES,
    CLEAN_CSV,
    COUNTRY_CN,
    DEFAULT_END,
    DEFAULT_START,
    PRICE_BANDS,
    QUALITY_JSON,
    RFM_CSV,
    RISK_HIGH_RATE,
    RISK_MID_RATE,
    RISK_MIN_RETURN_AMOUNT,
    SEGMENT_DEFINITION,
    SEGMENT_ORDER,
    WEEKDAYS_CN,
)


class AnalyticsError(ValueError):
    """筛选参数不合法时抛出，由服务层转成 400。"""


def _round(value: float | int | None, digits: int = 2) -> float | int | None:
    if value is None:
        return None
    if isinstance(value, (int, np.integer)) and digits == 0:
        return int(value)
    return round(float(value), digits)


def _num(value: Any, digits: int = 2) -> float:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return 0.0
    return round(float(value), digits)


def _int(value: Any) -> int:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return 0
    return int(value)


def _pct(part: float, whole: float) -> float:
    if not whole:
        return 0.0
    return round(part / whole * 100, 2)


def _jsonable(value: Any) -> Any:
    """递归地把 numpy / Timestamp / NaN 转成标准 JSON 类型。"""
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if value is pd.NaT:
        return None
    if isinstance(value, (np.floating,)):
        return None if math.isnan(float(value)) else round(float(value), 4)
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return None if math.isnan(value) else value
    return value


class ReturnAnalytics:
    """把清洗表切成图表需要的形状。"""

    def __init__(self, clean_path=CLEAN_CSV, rfm_path=RFM_CSV):
        if not clean_path.exists():
            raise AnalyticsError("清洗数据不存在，请先运行 python scripts/01_clean_data.py")
        frame = pd.read_csv(clean_path, parse_dates=["InvoiceDate"])
        frame["InvoiceDate"] = pd.to_datetime(frame["InvoiceDate"])
        frame["IsReturn"] = frame["IsReturn"].astype(bool)
        self.clean = frame
        self.sales = frame.loc[~frame["IsReturn"]].copy()
        self.returns = frame.loc[frame["IsReturn"]].copy()
        self.rfm = pd.read_csv(rfm_path) if rfm_path.exists() else pd.DataFrame()
        self.min_date = self.clean["InvoiceDate"].min().date()
        self.max_date = self.clean["InvoiceDate"].max().date()

        # 客群 → 客户键的映射，避免每次筛选都重扫 RFM 表。
        self.segment_keys: dict[str, set[str]] = {}
        if not self.rfm.empty:
            for segment, group in self.rfm.groupby("Segment", observed=True):
                self.segment_keys[str(segment)] = set(group["CustomerKey"].astype(str))

        # 全周期基准，用于把"当前筛选"与"全周期"对照。
        total_sales = float(self.sales["LineAmount"].sum())
        total_return = float(-self.returns["LineAmount"].sum())
        self.baseline = {
            "revenue": total_sales,
            "return_amount": total_return,
            "return_rate": _pct(total_return, total_sales),
        }

    # ------------------------------------------------------------------
    # 参数与切片
    # ------------------------------------------------------------------
    def _parse_date(self, raw: str | None, fallback: date) -> date:
        if not raw:
            return fallback
        try:
            return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
        except ValueError as exc:
            raise AnalyticsError(f"日期格式应为 YYYY-MM-DD，收到：{raw}") from exc

    def parse_filters(self, params: dict[str, str] | None = None) -> dict:
        params = params or {}
        start = self._parse_date(params.get("start"), date.fromisoformat(DEFAULT_START))
        end = self._parse_date(params.get("end"), date.fromisoformat(DEFAULT_END))
        if start > end:
            start, end = end, start
        start = max(start, self.min_date)
        end = min(end, self.max_date)
        if start > end:
            raise AnalyticsError("筛选后的日期区间为空")

        country = (params.get("country") or "ALL").strip()
        if country != "ALL" and country not in set(self.clean["Country"].unique()):
            raise AnalyticsError(f"未知市场：{country}")

        segment = (params.get("segment") or "ALL").strip()
        if segment != "ALL" and segment not in SEGMENT_ORDER:
            raise AnalyticsError(f"未知客群：{segment}")

        # 大额单口径：默认剔除单笔 |数量| ≥ 1000 件的批发行，避免一张单绑架全窗口退货率。
        bulk = (params.get("bulk") or "exclude").strip()
        if bulk not in {"exclude", "include"}:
            raise AnalyticsError(f"未知大额单口径：{bulk}")

        return {"start": start, "end": end, "country": country, "segment": segment, "bulk": bulk}

    def _base_mask(self, frame: pd.DataFrame, filters: dict) -> pd.Series:
        mask = (frame["InvoiceDate"] >= pd.Timestamp(filters["start"])) & (
            frame["InvoiceDate"] < pd.Timestamp(filters["end"]) + pd.Timedelta(days=1)
        )
        if filters["country"] != "ALL":
            mask &= frame["Country"] == filters["country"]
        if filters["segment"] != "ALL":
            keys = self.segment_keys.get(filters["segment"], set())
            mask &= frame["CustomerKey"].astype(str).isin(keys)
        return mask

    def _mask(self, frame: pd.DataFrame, filters: dict) -> pd.Series:
        mask = self._base_mask(frame, filters)
        if filters.get("bulk", "exclude") == "exclude":
            mask &= frame["Quantity"].abs() < 1000
        return mask

    def _bulk_meta(self, filters: dict) -> dict:
        """报告当前筛选下被大额单口径排除掉的数量与金额。"""
        if filters.get("bulk") != "exclude":
            return {"mode": "include", "label": "含大额单", "rows": 0, "amount": 0.0, "orders": 0,
                    "return_amount": 0.0, "top_order": None}
        bulk_mask = self._base_mask(self.clean, filters) & (self.clean["Quantity"].abs() >= 1000)
        subset = self.clean.loc[bulk_mask]
        top_order = None
        if len(subset):
            row = subset.loc[subset["LineAmount"].abs().idxmax()]
            top_order = {
                "invoice": str(row["InvoiceNo"]),
                "date": row["InvoiceDate"].strftime("%Y-%m-%d"),
                "quantity": int(row["Quantity"]),
                "amount": round(abs(float(row["LineAmount"])), 2),
                "description": str(row["Description"]),
            }
        return {
            "mode": "exclude",
            "label": "已剔除大额单",
            "rows": int(len(subset)),
            "orders": int(subset["InvoiceNo"].nunique()),
            "amount": round(float(subset["LineAmount"].abs().sum()), 2),
            "return_amount": round(float(-subset.loc[subset["IsReturn"], "LineAmount"].sum()), 2),
            "top_order": top_order,
        }

    def _slice(self, filters: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
        return self.sales.loc[self._mask(self.sales, filters)], self.returns.loc[self._mask(self.returns, filters)]

    def _previous_filters(self, filters: dict) -> dict | None:
        """等长上一期；不足一个完整窗口时返回 None，KPI 不编造同比。"""
        days = (filters["end"] - filters["start"]).days + 1
        prev_end = filters["start"] - timedelta(days=1)
        prev_start = prev_end - timedelta(days=days - 1)
        if prev_start < self.min_date:
            return None
        return {**filters, "start": prev_start, "end": prev_end}

    # ------------------------------------------------------------------
    # 指标
    # ------------------------------------------------------------------
    def _core_metrics(self, sales: pd.DataFrame, returns: pd.DataFrame) -> dict:
        revenue = float(sales["LineAmount"].sum())
        return_amount = float(-returns["LineAmount"].sum())
        orders = int(sales["InvoiceNo"].nunique())
        customers = int(sales["CustomerKey"].nunique())
        risk = self._risk_products(sales, returns)
        return {
            "revenue": revenue,
            "return_amount": return_amount,
            "net_revenue": revenue - return_amount,
            "return_rate": _pct(return_amount, revenue),
            "orders": orders,
            "customers": customers,
            "aov": round(revenue / orders, 2) if orders else 0.0,
            "return_orders": int(returns["InvoiceNo"].nunique()),
            "risk_sku_count": int((risk["risk_level"] == "高风险").sum()) if len(risk) else 0,
        }

    @staticmethod
    def _metric_delta(current: float, previous: float | None, kind: str = "pct") -> dict:
        if previous is None:
            return {"delta": None, "delta_type": kind}
        if kind == "pp":
            return {"delta": round(current - previous, 2), "delta_type": "pp"}
        if previous == 0:
            return {"delta": None, "delta_type": "pct"}
        return {"delta": round((current - previous) / previous * 100, 2), "delta_type": "pct"}

    # ------------------------------------------------------------------
    # 1. 时间趋势
    # ------------------------------------------------------------------
    def _trend_block(self, filters: dict, sales: pd.DataFrame, returns: pd.DataFrame) -> dict:
        days = (filters["end"] - filters["start"]).days + 1
        if days <= 45:
            granularity, fmt = "day", "%m-%d"
        elif days <= 200:
            granularity, fmt = "week", "%m-%d"
        else:
            granularity, fmt = "month", "%Y-%m"

        def bucket(frame: pd.DataFrame) -> pd.Series:
            if granularity == "day":
                return frame["InvoiceDate"].dt.strftime("%Y-%m-%d")
            if granularity == "week":
                return frame["InvoiceDate"].dt.to_period("W-SUN").dt.start_time.dt.strftime("%Y-%m-%d")
            return frame["InvoiceDate"].dt.strftime("%Y-%m")

        sales_frame = sales.assign(Bucket=bucket(sales))
        return_frame = returns.assign(Bucket=bucket(returns))
        sales_group = (
            sales_frame.groupby("Bucket", observed=True)
            .agg(revenue=("LineAmount", "sum"), orders=("InvoiceNo", "nunique"))
            .reset_index()
        )
        return_group = (
            return_frame.groupby("Bucket", observed=True)
            .agg(return_amount=("LineAmount", lambda s: float(-s.sum())))
            .reset_index()
        )
        merged = sales_group.merge(return_group, on="Bucket", how="left").fillna({"return_amount": 0.0})
        merged = merged.sort_values("Bucket").reset_index(drop=True)

        rows = []
        for row in merged.itertuples():
            label = row.Bucket
            if granularity == "month":
                label = f"{int(row.Bucket[5:7])}月"
            elif granularity in {"day", "week"}:
                label = row.Bucket[5:]
            rows.append(
                {
                    "bucket": row.Bucket,
                    "label": label,
                    "revenue": round(float(row.revenue), 2),
                    "return_amount": round(float(row.return_amount), 2),
                    "net_revenue": round(float(row.revenue) - float(row.return_amount), 2),
                    "return_rate": _pct(float(row.return_amount), float(row.revenue)),
                    "orders": int(row.orders),
                }
            )
        peak = max(rows, key=lambda item: item["revenue"]) if rows else None
        worst = max(rows, key=lambda item: item["return_rate"]) if rows else None
        return {
            "granularity": granularity,
            "granularity_label": {"day": "按日", "week": "按周", "month": "按月"}[granularity],
            "rows": rows,
            "peak": peak,
            "worst_return": worst,
            "partial_last": granularity == "month" and filters["end"].day < 25,
        }

    # ------------------------------------------------------------------
    # 2. 退货构成
    # ------------------------------------------------------------------
    def _composition_block(self, filters: dict, returns: pd.DataFrame, trend: dict) -> dict:
        granularity = trend["granularity"]
        if granularity == "day":
            bucket = returns["InvoiceDate"].dt.strftime("%Y-%m-%d")
        elif granularity == "week":
            bucket = returns["InvoiceDate"].dt.to_period("W-SUN").dt.start_time.dt.strftime("%Y-%m-%d")
        else:
            bucket = returns["InvoiceDate"].dt.strftime("%Y-%m")
        frame = returns.assign(Bucket=bucket)
        grouped = (
            frame.groupby(["Bucket", "CancelScale"], observed=True)
            .agg(amount=("LineAmount", lambda s: float(-s.sum())))
            .reset_index()
        )
        labels = [row["bucket"] for row in trend["rows"]]
        series = []
        for scale in CANCEL_SCALES:
            mapping = {
                row.Bucket: round(float(row.amount), 2)
                for row in grouped.loc[grouped["CancelScale"] == scale].itertuples()
            }
            series.append({"name": scale, "values": [mapping.get(label, 0.0) for label in labels]})
        totals = {scale: round(float(sum(item["values"])), 2) for scale, item in zip(CANCEL_SCALES, series)}
        return {"labels": labels, "series": series, "totals": totals, "dimension": "取消发票规模"}

    # ------------------------------------------------------------------
    # 3. 日历热力
    # ------------------------------------------------------------------
    def _calendar_block(self, filters: dict, sales: pd.DataFrame, returns: pd.DataFrame) -> dict:
        sales_daily = (
            sales.assign(Day=sales["InvoiceDate"].dt.strftime("%Y-%m-%d"))
            .groupby("Day", observed=True)
            .agg(revenue=("LineAmount", "sum"))
        )
        return_daily = (
            returns.assign(Day=returns["InvoiceDate"].dt.strftime("%Y-%m-%d"))
            .groupby("Day", observed=True)
            .agg(return_amount=("LineAmount", lambda s: float(-s.sum())))
        )
        daily = sales_daily.join(return_daily, how="outer").fillna(0.0).sort_index()
        cells = []
        for day, row in daily.iterrows():
            cells.append(
                {
                    "date": day,
                    "revenue": round(float(row["revenue"]), 2),
                    "return_amount": round(float(row["return_amount"]), 2),
                    "return_rate": _pct(float(row["return_amount"]), float(row["revenue"])),
                }
            )
        peak = max(cells, key=lambda item: item["return_amount"]) if cells else None
        return {"cells": cells, "peak": peak, "start": filters["start"].isoformat(), "end": filters["end"].isoformat()}

    # ------------------------------------------------------------------
    # 4. 周内 × 小时
    # ------------------------------------------------------------------
    @staticmethod
    def _heatmap_block(sales: pd.DataFrame, returns: pd.DataFrame) -> dict:
        matrix = [[0.0 for _ in range(24)] for _ in range(7)]
        count_matrix = [[0 for _ in range(24)] for _ in range(7)]
        if len(returns):
            grouped = (
                returns.groupby(["Weekday", "Hour"], observed=True)
                .agg(amount=("LineAmount", lambda s: float(-s.sum())), rows=("InvoiceNo", "size"))
                .reset_index()
            )
            for row in grouped.itertuples():
                matrix[int(row.Weekday)][int(row.Hour)] = round(float(row.amount), 2)
                count_matrix[int(row.Weekday)][int(row.Hour)] = int(row.rows)
        peak = {"weekday": 0, "hour": 0, "amount": 0.0}
        for weekday in range(7):
            for hour in range(24):
                if matrix[weekday][hour] > peak["amount"]:
                    peak = {"weekday": weekday, "hour": hour, "amount": matrix[weekday][hour]}
        return {
            "matrix": matrix,
            "counts": count_matrix,
            "weekdays": WEEKDAYS_CN,
            "hours": list(range(24)),
            "peak": {
                **peak,
                "weekday_label": WEEKDAYS_CN[peak["weekday"]],
                "hour_label": f"{peak['hour']:02d}:00",
            },
        }

    # ------------------------------------------------------------------
    # 5. 市场对比
    # ------------------------------------------------------------------
    def _country_block(self, filters: dict) -> dict:
        # 故意忽略国家筛选：榜单是"市场全景"，否则点进去只剩一个国家。
        market_filters = {**filters, "country": "ALL"}
        sales, returns = self._slice(market_filters)
        sales_group = (
            sales.groupby("Country", observed=True)
            .agg(revenue=("LineAmount", "sum"), orders=("InvoiceNo", "nunique"))
            .reset_index()
        )
        return_group = (
            returns.groupby("Country", observed=True)
            .agg(return_amount=("LineAmount", lambda s: float(-s.sum())))
            .reset_index()
        )
        merged = sales_group.merge(return_group, on="Country", how="left").fillna({"return_amount": 0.0})
        merged["return_rate"] = merged.apply(lambda row: _pct(row["return_amount"], row["revenue"]), axis=1)
        merged["net_revenue"] = merged["revenue"] - merged["return_amount"]
        merged = merged.sort_values("return_amount", ascending=False).reset_index(drop=True)

        total_return = float(merged["return_amount"].sum())
        uk_row = merged.loc[merged["Country"] == "United Kingdom"]
        uk_return = float(uk_row["return_amount"].iloc[0]) if len(uk_row) else 0.0
        top = merged.head(10).copy()
        if filters["country"] != "ALL" and filters["country"] not in set(top["Country"]):
            top = pd.concat([top, merged.loc[merged["Country"] == filters["country"]]], ignore_index=True)

        rows = [
            {
                "country": row.Country,
                "label": COUNTRY_CN.get(row.Country, row.Country),
                "revenue": round(float(row.revenue), 2),
                "return_amount": round(float(row.return_amount), 2),
                "net_revenue": round(float(row.net_revenue), 2),
                "return_rate": float(row.return_rate),
                "orders": int(row.orders),
                "share": _pct(float(row.return_amount), total_return),
            }
            for row in top.itertuples()
        ]
        return {
            "rows": rows,
            "uk_return_share": _pct(uk_return, total_return),
            "total_return": round(total_return, 2),
            "country_count": int(len(merged)),
            "top_country": rows[0] if rows else None,
        }

    # ------------------------------------------------------------------
    # 6. 帕累托
    # ------------------------------------------------------------------
    @staticmethod
    def _pareto_block(returns: pd.DataFrame) -> dict:
        grouped = (
            returns.groupby("StockCode", observed=True)
            .agg(return_amount=("LineAmount", lambda s: float(-s.sum())))
            .reset_index()
            .sort_values("return_amount", ascending=False)
            .reset_index(drop=True)
        )
        total = float(grouped["return_amount"].sum())
        grouped["cum_share"] = (grouped["return_amount"].cumsum() / total * 100) if total else 0.0
        count = len(grouped)
        top20_n = max(1, int(round(count * 0.2)))

        # 20 个等量分位，既能让"前 20% 贡献 80%"直接落在图上，
        # 又不会因为 1,153 根柱子把图表压成一片色块。
        bucket_count = 20
        bucket_ids = np.arange(count) * bucket_count // max(count, 1)
        buckets = []
        for bucket in range(bucket_count):
            mask = bucket_ids == bucket
            if not mask.any():
                continue
            subset = grouped.loc[mask]
            start_rank = int(mask.argmax()) + 1
            end_rank = start_rank + len(subset) - 1
            buckets.append(
                {
                    "label": f"前{(bucket + 1) * 5}%",
                    "share_to": (bucket + 1) * 5,
                    "rank_from": start_rank,
                    "rank_to": end_rank,
                    "sku_count": int(len(subset)),
                    "return_amount": round(float(subset["return_amount"].sum()), 2),
                    "cum_share": round(float(subset["cum_share"].iloc[-1]), 2),
                }
            )

        points = []
        # 只画前 80 个点 + 尾部汇总点，避免 3,000+ 点把图压成一条黑线。
        shown = grouped.head(80)
        for index, row in shown.iterrows():
            points.append(
                {
                    "rank": int(index) + 1,
                    "code": row.StockCode,
                    "return_amount": round(float(row.return_amount), 2),
                    "cum_share": round(float(row["cum_share"]), 2),
                }
            )
        if count > 80:
            points.append(
                {
                    "rank": count,
                    "code": f"其余 {count - 80} 个 SKU",
                    "return_amount": round(float(grouped["return_amount"].iloc[80:].sum()), 2),
                    "cum_share": 100.0,
                }
            )
        return {
            "points": points,
            "buckets": buckets,
            "sku_count": count,
            "total_return": round(total, 2),
            "top20_share": round(float(grouped["cum_share"].iloc[top20_n - 1]), 2) if count else 0.0,
            "top10_amount": round(float(grouped["return_amount"].head(10).sum()), 2),
        }

    # ------------------------------------------------------------------
    # 7. 价格带
    # ------------------------------------------------------------------
    @staticmethod
    def _price_band_block(sales: pd.DataFrame, returns: pd.DataFrame) -> dict:
        labels = [item[0] for item in PRICE_BANDS]
        sales_group = sales.groupby("PriceBand", observed=True).agg(revenue=("LineAmount", "sum")).reindex(labels).fillna(0)
        return_group = (
            returns.groupby("PriceBand", observed=True)
            .agg(return_amount=("LineAmount", lambda s: float(-s.sum())))
            .reindex(labels)
            .fillna(0)
        )
        total_revenue = float(sales_group["revenue"].sum())
        rows = []
        for label in labels:
            revenue = float(sales_group.loc[label, "revenue"])
            return_amount = float(return_group.loc[label, "return_amount"])
            rows.append(
                {
                    "band": label,
                    "revenue": round(revenue, 2),
                    "return_amount": round(return_amount, 2),
                    "return_rate": _pct(return_amount, revenue),
                    "revenue_share": _pct(revenue, total_revenue),
                }
            )
        worst = max(rows, key=lambda item: item["return_rate"]) if rows else None
        return {"rows": rows, "worst": worst}

    # ------------------------------------------------------------------
    # 8. 风险矩阵
    # ------------------------------------------------------------------
    @staticmethod
    def _risk_products(sales: pd.DataFrame, returns: pd.DataFrame) -> pd.DataFrame:
        if sales.empty:
            return pd.DataFrame(columns=["StockCode", "Description", "revenue", "units", "orders", "return_amount", "return_units", "return_rate", "net_revenue", "risk_level"])
        base = (
            sales.groupby(["StockCode", "Description"], observed=True)
            .agg(revenue=("LineAmount", "sum"), units=("Quantity", "sum"), orders=("InvoiceNo", "nunique"))
            .reset_index()
        )
        ret = (
            returns.groupby("StockCode", observed=True)
            .agg(return_amount=("LineAmount", lambda s: float(-s.sum())), return_units=("Quantity", lambda s: int(-s.sum())))
            .reset_index()
        )
        merged = base.merge(ret, on="StockCode", how="left").fillna({"return_amount": 0.0, "return_units": 0})
        merged["return_rate"] = np.where(merged["revenue"] > 0, merged["return_amount"] / merged["revenue"] * 100, 0.0)
        merged["net_revenue"] = merged["revenue"] - merged["return_amount"]

        def level(row) -> str:
            if row["return_amount"] >= RISK_MIN_RETURN_AMOUNT and row["return_rate"] >= RISK_HIGH_RATE * 100:
                return "高风险"
            if row["return_amount"] >= RISK_MIN_RETURN_AMOUNT and row["return_rate"] >= RISK_MID_RATE * 100:
                return "中风险"
            return "低风险"

        merged["risk_level"] = merged.apply(level, axis=1)
        return merged.sort_values("return_amount", ascending=False).reset_index(drop=True)

    def _risk_matrix_block(self, sales: pd.DataFrame, returns: pd.DataFrame) -> dict:
        products = self._risk_products(sales, returns)
        if products.empty:
            return {"points": [], "high_count": 0, "mid_count": 0, "risk_amount_share": 0.0}
        top = products.sort_values("revenue", ascending=False).head(160).copy()
        points = [
            {
                "code": row.StockCode,
                "description": row.Description,
                "revenue": round(float(row.revenue), 2),
                "units": int(row.units),
                "return_amount": round(float(row.return_amount), 2),
                "return_rate": round(float(row.return_rate), 2),
                "net_revenue": round(float(row.net_revenue), 2),
                "risk": row.risk_level,
            }
            for row in top.itertuples()
        ]
        high = products.loc[products["risk_level"] == "高风险"]
        mid = products.loc[products["risk_level"] == "中风险"]
        total_return = float(products["return_amount"].sum())
        return {
            "points": points,
            "high_count": int(len(high)),
            "mid_count": int(len(mid)),
            "risk_amount_share": _pct(float(high["return_amount"].sum()), total_return),
            "high_amount": round(float(high["return_amount"].sum()), 2),
            "total_sku": int(len(products)),
        }

    # ------------------------------------------------------------------
    # 9. 客群
    # ------------------------------------------------------------------
    def _rfm_block(self, filters: dict) -> dict:
        # 与市场榜同理：客群图不应用客群筛选，否则点一个客群只剩一根柱。
        rfm_filters = {**filters, "segment": "ALL"}
        sales, returns = self._slice(rfm_filters)
        sales = sales.loc[sales["CustomerKey"].astype(str).isin(set(self.rfm["CustomerKey"].astype(str)))] if not self.rfm.empty else sales.iloc[0:0]
        returns = returns.loc[returns["CustomerKey"].astype(str).isin(set(self.rfm["CustomerKey"].astype(str)))] if not self.rfm.empty else returns.iloc[0:0]
        segment_map = dict(zip(self.rfm["CustomerKey"].astype(str), self.rfm["Segment"])) if not self.rfm.empty else {}
        sales = sales.assign(Segment=sales["CustomerKey"].astype(str).map(segment_map))
        returns = returns.assign(Segment=returns["CustomerKey"].astype(str).map(segment_map))
        sales_group = sales.groupby("Segment", observed=True).agg(revenue=("LineAmount", "sum"), customers=("CustomerKey", "nunique")).reindex(SEGMENT_ORDER).fillna(0)
        return_group = returns.groupby("Segment", observed=True).agg(return_amount=("LineAmount", lambda s: float(-s.sum()))).reindex(SEGMENT_ORDER).fillna(0)
        rows = []
        total_revenue = float(sales_group["revenue"].sum())
        for segment in SEGMENT_ORDER:
            revenue = float(sales_group.loc[segment, "revenue"])
            return_amount = float(return_group.loc[segment, "return_amount"])
            rows.append(
                {
                    "segment": segment,
                    "customers": int(sales_group.loc[segment, "customers"]),
                    "revenue": round(revenue, 2),
                    "return_amount": round(return_amount, 2),
                    "return_rate": _pct(return_amount, revenue),
                    "revenue_share": _pct(revenue, total_revenue),
                }
            )
        return {"rows": rows, "definition": SEGMENT_DEFINITION}

    # ------------------------------------------------------------------
    # 10. 商品榜
    # ------------------------------------------------------------------
    def _product_block(self, sales: pd.DataFrame, returns: pd.DataFrame) -> dict:
        products = self._risk_products(sales, returns)
        if products.empty:
            return {"rows": [], "top10_share": 0.0, "total_return": 0.0}
        top = products.sort_values("return_amount", ascending=False).head(12)
        total_return = float(products["return_amount"].sum())
        rows = [
            {
                "code": row.StockCode,
                "description": row.Description,
                "revenue": round(float(row.revenue), 2),
                "return_amount": round(float(row.return_amount), 2),
                "net_revenue": round(float(row.net_revenue), 2),
                "return_rate": round(float(row.return_rate), 2),
                "risk": row.risk_level,
            }
            for row in top.itertuples()
        ]
        return {
            "rows": rows,
            "top10_share": _pct(float(top.head(10)["return_amount"].sum()), total_return),
            "top10_amount": round(float(top.head(10)["return_amount"].sum()), 2),
            "total_return": round(total_return, 2),
        }

    # ------------------------------------------------------------------
    # 洞察与行动
    # ------------------------------------------------------------------
    def _insights(self, filters, core, prev_core, countries, heatmap, rfm_block, price_band, pareto, product_block, bulk) -> list[dict]:
        items = []
        rate = core["return_rate"]
        base = self.baseline["return_rate"]
        diff = round(rate - base, 2)
        items.append(
            {
                "tag": "退货水平",
                "value": f"{rate:.2f}%",
                "title": "当前窗口退货率",
                "text": (
                    f"较全周期基准 {base:.2f}% {'高' if diff >= 0 else '低'} {abs(diff):.2f} 个百分点；"
                    f"退货额 £{core['return_amount']:,.0f}，相当于净销售额的 "
                    f"{(core['return_amount'] / core['net_revenue'] * 100) if core['net_revenue'] else 0:.1f}%。"
                ),
            }
        )
        if bulk.get("mode") == "exclude" and bulk.get("return_amount", 0) > 0:
            share = bulk["return_amount"] / (core["return_amount"] + bulk["return_amount"]) * 100
            top = bulk.get("top_order") or {}
            items.append(
                {
                    "tag": "口径",
                    "value": f"£{bulk['return_amount']:,.0f}",
                    "title": "被剔出的大额退货",
                    "text": (
                        f"{bulk['rows']} 行 / {bulk['orders']} 单，占全窗口退货额 {share:.0f}%；最大一笔 "
                        f"{top.get('quantity', 0):,} 件 £{top.get('amount', 0):,.0f}（{top.get('date', '—')} 整单取消）。"
                        "切到「保留全部交易」可复核全量口径。"
                    ),
                }
            )
        if countries.get("top_country"):
            top = countries["top_country"]
            items.append(
                {
                    "tag": "市场集中",
                    "value": f"{top['share']:.1f}%",
                    "title": f"{top['label']}占退货额",
                    "text": (
                        f"{top['label']}退货额 £{top['return_amount']:,.0f}，退货率 {top['return_rate']:.2f}%；"
                        f"英国本土整体占退货额 {countries['uk_return_share']:.1f}%。"
                    ),
                }
            )
        if price_band.get("worst"):
            worst = price_band["worst"]
            items.append(
                {
                    "tag": "价格带",
                    "value": f"{worst['return_rate']:.2f}%",
                    "title": f"{worst['band']}退货率最高",
                    "text": (
                        f"该价格带贡献销售额 {worst['revenue_share']:.1f}%、退货额 £{worst['return_amount']:,.0f}，"
                        f"退货率 {worst['return_rate']:.2f}%；"
                        + ("绝对额有限，优先级应低于高退货额 SKU。" if worst["revenue_share"] < 5 else "需核对包装与描述预期。")
                    ),
                }
            )
        items.append(
            {
                "tag": "商品集中",
                "value": f"{pareto.get('top20_share', 0):.1f}%",
                "title": "前 20% SKU 的退货占比",
                "text": (
                    f"共 {pareto.get('sku_count', 0):,} 个有退货的 SKU，前 10 名合计 £{product_block.get('top10_amount', 0):,.0f}，"
                    f"占全部退货额 {product_block.get('top10_share', 0):.1f}%。"
                ),
            }
        )
        high_segment = max(rfm_block["rows"], key=lambda item: item["return_rate"]) if rfm_block["rows"] else None
        if high_segment and high_segment["revenue"] > 0:
            items.append(
                {
                    "tag": "客群",
                    "value": f"{high_segment['return_rate']:.2f}%",
                    "title": f"{high_segment['segment']}退货率最高",
                    "text": (
                        f"该客群贡献销售额 {high_segment['revenue_share']:.1f}%，"
                        f"退货额 £{high_segment['return_amount']:,.0f}；高价值客群的退货更值得逐单复盘。"
                    ),
                }
            )
        return items[:6]

    @staticmethod
    def _actions(trend, core, countries, risk, product_block) -> list[dict]:
        actions = []
        if product_block["rows"]:
            top = product_block["rows"][0]
            actions.append(
                {
                    "title": f"先复盘 {top['code']}",
                    "text": f"{top['description'][:34]} 的退货额 £{top['return_amount']:,.0f}、退货率 {top['return_rate']:.1f}%，建议核对批次质检与商品描述。",
                    "owner": "商品 / 质检",
                }
            )
        if risk.get("high_count"):
            actions.append(
                {
                    "title": f"锁定 {risk['high_count']} 个高风险 SKU",
                    "text": f"这些 SKU 贡献了 {risk['risk_amount_share']:.1f}% 的退货额，应优先进入下架评估或包装改造清单。",
                    "owner": "运营",
                }
            )
        if countries.get("uk_return_share", 0) > 50:
            actions.append(
                {
                    "title": "本土市场做批量拦截",
                    "text": f"英国本土占退货额 {countries['uk_return_share']:.1f}%，取消单可在发货前用二次确认降低损耗。",
                    "owner": "履约",
                }
            )
        if trend.get("worst_return"):
            worst = trend["worst_return"]
            actions.append(
                {
                    "title": f"回看 {worst['label']} 的异常",
                    "text": f"该时段退货率 {worst['return_rate']:.2f}%，高于窗口均值，建议核对是否存在批量取消或录入错误。",
                    "owner": "数据 / 客服",
                }
            )
        return actions[:4]

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------
    def dashboard(self, params: dict[str, str] | None = None) -> dict:
        filters = self.parse_filters(params)
        sales, returns = self._slice(filters)
        core = self._core_metrics(sales, returns)

        prev_filters = self._previous_filters(filters)
        prev_core = None
        if prev_filters:
            prev_sales, prev_returns = self._slice(prev_filters)
            prev_core = self._core_metrics(prev_sales, prev_returns)

        def metric(value, previous, digits, kind="pct"):
            return {
                "value": _round(value, digits),
                "previous": _round(previous, digits) if previous is not None else None,
                **self._metric_delta(float(value), float(previous) if previous is not None else None, kind),
            }

        kpis = {
            "revenue": {**metric(core["revenue"], prev_core["revenue"] if prev_core else None, 2), "label": "销售额", "format": "currency", "good": 1},
            "net_revenue": {**metric(core["net_revenue"], prev_core["net_revenue"] if prev_core else None, 2), "label": "净销售额", "format": "currency", "good": 1},
            "return_amount": {**metric(core["return_amount"], prev_core["return_amount"] if prev_core else None, 2), "label": "退货额", "format": "currency", "good": -1},
            "return_rate": {**metric(core["return_rate"], prev_core["return_rate"] if prev_core else None, 2, "pp"), "label": "退货率", "format": "percent", "good": -1},
            "risk_sku": {**metric(core["risk_sku_count"], prev_core["risk_sku_count"] if prev_core else None, 0), "label": "高风险 SKU", "format": "integer", "good": -1},
            "customers": {**metric(core["customers"], prev_core["customers"] if prev_core else None, 0), "label": "活跃客户", "format": "integer", "good": 1},
        }

        trend = self._trend_block(filters, sales, returns)
        composition = self._composition_block(filters, returns, trend)
        calendar = self._calendar_block(filters, sales, returns)
        heatmap = self._heatmap_block(sales, returns)
        countries = self._country_block(filters)
        pareto = self._pareto_block(returns)
        price_band = self._price_band_block(sales, returns)
        risk = self._risk_matrix_block(sales, returns)
        rfm_block = self._rfm_block(filters)
        products = self._product_block(sales, returns)

        insights = self._insights(filters, core, prev_core, countries, heatmap, rfm_block, price_band, pareto, products, self._bulk_meta(filters))
        actions = self._actions(trend, core, countries, risk, products)

        return _jsonable(
            {
                "meta": {
                    "start": filters["start"].isoformat(),
                    "end": filters["end"].isoformat(),
                    "days": (filters["end"] - filters["start"]).days + 1,
                    "country": filters["country"],
                    "country_label": "全部市场" if filters["country"] == "ALL" else COUNTRY_CN.get(filters["country"], filters["country"]),
                    "segment": filters["segment"],
                    "segment_label": "全部客群" if filters["segment"] == "ALL" else filters["segment"],
                    "bulk": self._bulk_meta(filters),
                    "previous": (
                        {"start": prev_filters["start"].isoformat(), "end": prev_filters["end"].isoformat()}
                        if prev_filters else None
                    ),
                    "sales_rows": int(len(sales)),
                    "return_rows": int(len(returns)),
                    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                },
                "kpis": kpis,
                "trend": trend,
                "composition": composition,
                "calendar": calendar,
                "heatmap": heatmap,
                "countries": countries,
                "pareto": pareto,
                "price_band": price_band,
                "risk": risk,
                "rfm": rfm_block,
                "products": products,
                "insights": insights,
                "actions": actions,
            }
        )

    # ------------------------------------------------------------------
    # 单 SKU 下钻
    # ------------------------------------------------------------------
    def product_detail(self, code: str, params: dict[str, str] | None = None) -> dict:
        code = (code or "").strip().upper()
        if not code:
            raise AnalyticsError("缺少商品编码")
        filters = self.parse_filters(params)
        sales, returns = self._slice(filters)
        sku_sales = sales.loc[sales["StockCode"] == code]
        sku_returns = returns.loc[returns["StockCode"] == code]
        if sku_sales.empty and sku_returns.empty:
            raise AnalyticsError(f"当前筛选下没有商品 {code} 的记录")

        revenue = float(sku_sales["LineAmount"].sum())
        return_amount = float(-sku_returns["LineAmount"].sum())
        description = (
            (sku_sales["Description"].mode().iloc[0] if not sku_sales.empty else sku_returns["Description"].mode().iloc[0])
            if (not sku_sales.empty or not sku_returns.empty) else code
        )

        trend_rows = []
        if not sku_sales.empty:
            monthly_sales = sku_sales.assign(Month=sku_sales["InvoiceDate"].dt.strftime("%Y-%m")).groupby("Month", observed=True).agg(revenue=("LineAmount", "sum"))
            monthly_returns = sku_returns.assign(Month=sku_returns["InvoiceDate"].dt.strftime("%Y-%m")).groupby("Month", observed=True).agg(return_amount=("LineAmount", lambda s: float(-s.sum())))
            monthly = monthly_sales.join(monthly_returns, how="outer").fillna(0.0).sort_index()
            trend_rows = [
                {
                    "month": month,
                    "revenue": round(float(row["revenue"]), 2),
                    "return_amount": round(float(row["return_amount"]), 2),
                    "return_rate": _pct(float(row["return_amount"]), float(row["revenue"])),
                }
                for month, row in monthly.iterrows()
            ]

        country_rows = []
        if not sku_returns.empty:
            grouped = sku_returns.groupby("Country", observed=True).agg(amount=("LineAmount", lambda s: float(-s.sum())), rows=("InvoiceNo", "size")).sort_values("amount", ascending=False).head(6)
            country_rows = [
                {"country": COUNTRY_CN.get(index, index), "raw": index, "amount": round(float(row.amount), 2), "rows": int(row.rows)}
                for index, row in grouped.iterrows()
            ]

        recent = []
        if not sku_returns.empty:
            for row in sku_returns.sort_values("InvoiceDate", ascending=False).head(8).itertuples():
                recent.append(
                    {
                        "date": row.InvoiceDate.strftime("%Y-%m-%d %H:%M"),
                        "invoice": row.InvoiceNo,
                        "quantity": int(row.Quantity),
                        "amount": round(float(-row.LineAmount), 2),
                        "country": COUNTRY_CN.get(row.Country, row.Country),
                        "kind": row.CancelScale,
                    }
                )

        scales = []
        for scale in CANCEL_SCALES:
            subset = sku_returns.loc[sku_returns["CancelScale"] == scale]
            scales.append({"scale": scale, "rows": int(len(subset)), "amount": round(float(-subset["LineAmount"].sum()), 2)})

        rate = _pct(return_amount, revenue)
        level = "高风险" if (return_amount >= RISK_MIN_RETURN_AMOUNT and rate >= RISK_HIGH_RATE * 100) else (
            "中风险" if (return_amount >= RISK_MIN_RETURN_AMOUNT and rate >= RISK_MID_RATE * 100) else "低风险"
        )
        insight = (
            f"当前窗口销售额 £{revenue:,.0f}、退货额 £{return_amount:,.0f}，退货率 {rate:.2f}%，风险等级为{level}。"
            + (
                f"退货主要集中在{country_rows[0]['country']}（£{country_rows[0]['amount']:,.0f}）。"
                if country_rows else "当前窗口没有退货记录，但仍需关注后续批次。"
            )
        )
        return _jsonable(
            {
                "code": code,
                "description": description,
                "meta": {
                    "start": filters["start"].isoformat(),
                    "end": filters["end"].isoformat(),
                    "country_label": "全部市场" if filters["country"] == "ALL" else COUNTRY_CN.get(filters["country"], filters["country"]),
                },
                "kpis": {
                    "revenue": round(revenue, 2),
                    "return_amount": round(return_amount, 2),
                    "return_rate": rate,
                    "net_revenue": round(revenue - return_amount, 2),
                    "orders": int(sku_sales["InvoiceNo"].nunique()),
                    "units": int(sku_sales["Quantity"].sum()),
                    "return_rows": int(len(sku_returns)),
                },
                "risk_level": level,
                "trend": trend_rows,
                "countries": country_rows,
                "recent_returns": recent,
                "return_scales": scales,
                "insight": insight,
            }
        )

    # ------------------------------------------------------------------
    # 选项
    # ------------------------------------------------------------------
    def options(self) -> dict:
        countries = (
            self.clean.groupby("Country", observed=True)["LineAmount"].sum().sort_values(ascending=False)
        )
        segment_counts = (
            self.rfm.groupby("Segment", observed=True)["CustomerKey"].nunique().reindex(SEGMENT_ORDER).fillna(0).astype(int).to_dict()
            if not self.rfm.empty else {}
        )
        return {
            "date_min": self.min_date.isoformat(),
            "date_max": self.max_date.isoformat(),
            "default_start": DEFAULT_START,
            "default_end": DEFAULT_END,
            "countries": [
                {"value": name, "label": COUNTRY_CN.get(name, name), "amount": round(float(amount), 2)}
                for name, amount in countries.items()
            ],
            "segments": [{"value": name, "label": name, "customers": int(segment_counts.get(name, 0))} for name in SEGMENT_ORDER],
            "return_kinds": CANCEL_SCALES,
            "bulk_modes": [
                {"value": "exclude", "label": "剔除 ≥1000 件大额单（推荐）"},
                {"value": "include", "label": "保留全部交易"},
            ],
            "baseline": self.baseline,
        }


__all__ = ["ReturnAnalytics", "AnalyticsError"]
