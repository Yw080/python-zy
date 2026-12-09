"""指标层单元测试：用小型构造数据验证口径，不依赖大数据文件。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import analysis as an  # noqa: E402
from src.data_clean import build_rfm  # noqa: E402


def make_sales() -> pd.DataFrame:
    """构造 3 个客户、5 张订单、6 行明细的迷你销售表。"""
    rows = [
        # InvoiceNo, Customer, Date, Qty, Price
        ("A1", "C1", "2011-01-05", 10, 5.0),    # 50
        ("A1", "C1", "2011-01-05", 2, 10.0),    # 20
        ("A2", "C1", "2011-02-10", 5, 20.0),    # 100
        ("A3", "C2", "2011-02-11", 1, 30.0),    # 30
        ("A4", "C2", "2011-03-01", 3, 10.0),    # 30
        ("A5", None, "2011-03-02", 4, 25.0),    # 100 匿名
    ]
    df = pd.DataFrame(rows, columns=["InvoiceNo", "CustomerID", "InvoiceDate", "Quantity", "UnitPrice"])
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    df["Revenue"] = df["Quantity"] * df["UnitPrice"]
    df["StockCode"] = "10000"
    df["Description"] = "TEST ITEM"
    df["Category"] = "其他"
    df["CountryClean"] = "United Kingdom"
    df["HasCustomer"] = df["CustomerID"].notna()
    df["YearMonth"] = df["InvoiceDate"].dt.to_period("M").astype("string")
    df["Weekday"] = df["InvoiceDate"].dt.dayofweek.astype("int8")
    df["WeekdayName"] = df["InvoiceDate"].dt.day_name()
    df["Hour"] = 9
    inv_total = df.groupby("InvoiceNo")["Revenue"].transform("sum")
    df["InvoiceRevenue"] = inv_total
    df["FlagBigRevenue"] = False
    df["FlagBigQty"] = False
    return df


class TestKPIs(unittest.TestCase):
    def setUp(self) -> None:
        self.sales = make_sales()
        self.returns = self.sales.iloc[0:0].assign(ReturnAmount=pd.Series(dtype="float64"))

    def test_revenue_and_orders(self) -> None:
        k = an.kpis(self.sales, self.returns)
        self.assertAlmostEqual(k["revenue"], 330.0)
        self.assertEqual(k["orders"], 5)
        self.assertAlmostEqual(k["aov"], 66.0)

    def test_customers_exclude_anonymous(self) -> None:
        k = an.kpis(self.sales, self.returns)
        self.assertEqual(k["customers"], 2)
        # 匿名那单 100 元占 330 的 30.3%
        self.assertAlmostEqual(k["anonymous_revenue_share"], 100 / 330, places=6)

    def test_repeat_rate(self) -> None:
        k = an.kpis(self.sales, self.returns)
        # C1 两单、C2 两单 => 100%
        self.assertAlmostEqual(k["repeat_rate"], 1.0)

    def test_return_rate_bounded(self) -> None:
        returns = self.sales.iloc[0:1].assign(ReturnAmount=[25.0])
        k = an.kpis(self.sales, returns)
        self.assertGreaterEqual(k["return_rate"], 0.0)
        self.assertLessEqual(k["return_rate"], 1.0)


class TestTrend(unittest.TestCase):
    def test_monthly_and_partial_flag(self) -> None:
        trend = an.monthly_trend(make_sales())
        self.assertEqual(len(trend), 3)
        self.assertTrue(trend["MonthLabel"].is_monotonic_increasing)
        # 首月从 1-05 开始 => 覆盖率不足，应被标记为不完整
        self.assertTrue(bool(trend.iloc[0]["IsPartial"]))
        self.assertAlmostEqual(float(trend["Revenue"].sum()), 330.0)


class TestPareto(unittest.TestCase):
    def test_monotonic_and_bounds(self) -> None:
        p = an.pareto_customers(make_sales())
        self.assertTrue(p["RevenueShare"].is_monotonic_increasing)
        self.assertAlmostEqual(float(p["RevenueShare"].iloc[-1]), 1.0)
        self.assertAlmostEqual(float(p["Revenue"].sum()), 230.0)  # 排除匿名

    def test_cut_points_use_cumulative(self) -> None:
        cuts = an.pareto_cut_points(make_sales())
        self.assertTrue(cuts)
        for c in cuts:
            self.assertLessEqual(c["revenue_share"], 1.0)
            # 累计金额必须 >= 单个客户金额，且随切点单调不减
        self.assertTrue(all(a["revenue"] <= b["revenue"] for a, b in zip(cuts, cuts[1:])))


class TestAmountStats(unittest.TestCase):
    def test_invoice_aggregation(self) -> None:
        stats = an.amount_stats(make_sales())
        self.assertEqual(stats["count"], 5)
        self.assertAlmostEqual(stats["max"], 100.0)
        # 订单金额排序后为 30/30/70/100/100
        self.assertAlmostEqual(stats["median"], 70.0)

    def test_empty_input(self) -> None:
        empty = make_sales().iloc[0:0]
        self.assertEqual(an.amount_stats(empty), {})


class TestReturnMatrix(unittest.TestCase):
    def test_min_base_masks_small_cells(self) -> None:
        # 一单 20,000 的大额销售 + 一笔 500 的退货，验证只对大额格子计算比率
        sales = make_sales()
        extra = sales.iloc[[0]].assign(Revenue=20000.0, InvoiceNo="BIG", CustomerID="C9")
        sales = pd.concat([sales, extra], ignore_index=True)
        returns = extra.assign(ReturnAmount=500.0, InvoiceNo="CBIG")
        matrix, cols = an.returns_by_country_month(sales, returns, top_n=3, min_base=5000)
        self.assertTrue(cols)
        self.assertIn("United Kingdom", matrix.columns)
        # 剩余小格子销售额低于门槛，必须为缺失而不是 0%
        self.assertTrue(np.isnan(matrix.to_numpy()).any())
        # 大额格子的退货率应约为 500/20000 = 2.5%（当月还有小额销售，故用区间判断）
        self.assertTrue(0.02 < float(np.nanmax(matrix.to_numpy())) < 0.03)


class TestRFM(unittest.TestCase):
    def test_segments_are_exclusive_and_complete(self) -> None:
        rfm, snapshot = build_rfm(make_sales())
        self.assertEqual(len(rfm), 2)
        self.assertTrue(rfm["Segment"].notna().all())
        # 快照日 = 最后一个"有 ID 客户"订单日 + 1 天（匿名单不参与 RFM）
        self.assertEqual(snapshot, "2011-03-02")
        for col in ("R_Score", "F_Score", "M_Score"):
            self.assertTrue(rfm[col].between(1, 5).all())

    def test_type_matrix_shape(self) -> None:
        rfm, _ = build_rfm(make_sales())
        matrix = an.rfm_type_matrix(rfm)
        self.assertEqual(matrix.shape, (5, 5))


class TestPriceVolume(unittest.TestCase):
    def test_spearman_needs_no_scipy(self) -> None:
        sku = pd.DataFrame({
            "AvgPrice": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
            "Units": [100, 90, 80, 70, 60, 50, 40, 30, 20, 10],
            "Revenue": [100, 180, 240, 280, 300, 300, 280, 240, 180, 100],
        })
        corr = an.price_volume_corr(sku)
        self.assertLess(corr["spearman"], 0)
        self.assertAlmostEqual(corr["spearman"], -1.0, places=6)


if __name__ == "__main__":
    unittest.main()
