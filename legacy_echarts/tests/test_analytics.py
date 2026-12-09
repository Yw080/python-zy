"""分析层测试：KPI 口径、筛选联动、下钻与大额单开关。"""

from __future__ import annotations

import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.analytics import AnalyticsError, ReturnAnalytics  # noqa: E402


class AnalyticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.analytics = ReturnAnalytics()
        cls.data = cls.analytics.dashboard({})

    def test_dashboard_blocks(self):
        for key in ["kpis", "trend", "composition", "calendar", "heatmap", "countries",
                    "pareto", "price_band", "risk", "rfm", "products", "insights", "actions"]:
            self.assertIn(key, self.data)

    def test_return_rate_is_amount_based(self):
        kpi = self.data["kpis"]["return_rate"]["value"]
        sales = self.data["kpis"]["revenue"]["value"]
        returns = self.data["kpis"]["return_amount"]["value"]
        self.assertAlmostEqual(kpi, round(returns / sales * 100, 2), places=2)

    def test_net_revenue(self):
        kpi = self.data["kpis"]
        self.assertAlmostEqual(kpi["net_revenue"]["value"], kpi["revenue"]["value"] - kpi["return_amount"]["value"], delta=0.02)

    def test_bulk_toggle_changes_rate(self):
        include = self.analytics.dashboard({**{}, "bulk": "include"})
        self.assertGreater(include["kpis"]["return_rate"]["value"], self.data["kpis"]["return_rate"]["value"])
        self.assertEqual(include["meta"]["bulk"]["mode"], "include")

    def test_country_filter(self):
        data = self.analytics.dashboard({"country": "Spain"})
        self.assertEqual(data["meta"]["country"], "Spain")
        self.assertLess(data["kpis"]["revenue"]["value"], self.data["kpis"]["revenue"]["value"])
        self.assertEqual(data["meta"]["country_label"], "西班牙")

    def test_segment_filter(self):
        data = self.analytics.dashboard({"segment": "重要价值客户"})
        self.assertEqual(data["meta"]["segment"], "重要价值客户")
        self.assertGreater(data["kpis"]["revenue"]["value"], 0)

    def test_invalid_country_raises(self):
        with self.assertRaises(AnalyticsError):
            self.analytics.dashboard({"country": "Atlantis"})

    def test_product_detail(self):
        code = self.data["products"]["rows"][0]["code"]
        detail = self.analytics.product_detail(code, {})
        self.assertEqual(detail["code"], code)
        self.assertIn("return_rate", detail["kpis"])
        self.assertGreater(len(detail["trend"]), 0)

    def test_pareto_is_sorted_and_monotonic(self):
        points = self.data["pareto"]["points"]
        amounts = [point["return_amount"] for point in points[:-1]]
        self.assertEqual(amounts, sorted(amounts, reverse=True))
        shares = [point["cum_share"] for point in points]
        self.assertEqual(shares, sorted(shares))

    def test_pareto_buckets_cover_all_skus(self):
        block = self.data["pareto"]
        buckets = block["buckets"]
        self.assertEqual(len(buckets), 20)
        self.assertEqual(sum(bucket["sku_count"] for bucket in buckets), block["sku_count"])
        self.assertAlmostEqual(buckets[-1]["cum_share"], 100.0, places=1)
        self.assertAlmostEqual(sum(bucket["return_amount"] for bucket in buckets),
                               block["total_return"], places=1)
        # 前 20% 的累计占比必须与卡片指标一致
        self.assertAlmostEqual(buckets[3]["cum_share"], block["top20_share"], places=2)

    def test_previous_window_or_none(self):
        meta = self.data["meta"]
        if meta["previous"]:
            self.assertLess(meta["previous"]["end"], meta["start"])

    def test_trend_rows_have_full_fields(self):
        for row in self.data["trend"]["rows"]:
            self.assertIn("return_rate", row)
            self.assertGreaterEqual(row["revenue"], 0)


if __name__ == "__main__":
    unittest.main()
