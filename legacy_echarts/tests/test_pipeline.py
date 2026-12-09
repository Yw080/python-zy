"""数据管线测试：金额守恒、退货口径、价格带覆盖与 RFM 完整性。"""

from __future__ import annotations

import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import CLEAN_CSV, PRICE_BANDS, QUALITY_JSON, RFM_CSV, SEGMENT_ORDER  # noqa: E402
from src.data_pipeline import build_clean_data, build_rfm  # noqa: E402


class PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CLEAN_CSV.exists():
            raise unittest.SkipTest("尚未生成清洗数据")
        import pandas as pd

        cls.clean = pd.read_csv(CLEAN_CSV, parse_dates=["InvoiceDate"])
        cls.rfm = pd.read_csv(RFM_CSV)
        cls.quality = __import__("json").loads(QUALITY_JSON.read_text(encoding="utf-8"))

    def test_sales_and_returns_add_up(self):
        total = float(self.clean["LineAmount"].sum())
        sales = float(self.clean.loc[~self.clean["IsReturn"], "LineAmount"].sum())
        returns = float(self.clean.loc[self.clean["IsReturn"], "LineAmount"].sum())
        self.assertAlmostEqual(total, sales + returns, places=2)

    def test_return_rate_matches_quality(self):
        sales = float(self.clean.loc[~self.clean["IsReturn"], "LineAmount"].sum())
        returns = float(-self.clean.loc[self.clean["IsReturn"], "LineAmount"].sum())
        rate = round(returns / sales * 100, 2)
        self.assertAlmostEqual(rate, self.quality["cleaning"]["return_rate_pct"], places=2)

    def test_no_invalid_price_or_zero_quantity(self):
        self.assertTrue((self.clean["UnitPrice"] > 0).all())
        self.assertTrue((self.clean["Quantity"] != 0).all())

    def test_price_band_covers_every_row(self):
        labels = {item[0] for item in PRICE_BANDS}
        self.assertTrue(set(self.clean["PriceBand"].unique()).issubset(labels))
        self.assertFalse(self.clean["PriceBand"].isna().any())

    def test_return_kind_split(self):
        kinds = set(self.clean["ReturnKind"].unique())
        self.assertTrue(kinds.issubset({"正常销售", "取消单", "负数量调整"}))
        self.assertIn("取消单", kinds)
        self.assertTrue((self.clean.loc[~self.clean["IsReturn"], "ReturnKind"] == "正常销售").all())

    def test_cancel_scale_covers_return_rows(self):
        returns = self.clean.loc[self.clean["IsReturn"]]
        self.assertTrue(set(returns["CancelScale"].unique()).issubset({"单行取消", "小单取消", "批量取消"}))
        self.assertFalse(returns["CancelScale"].isna().any())

    def test_rfm_segments_complete(self):
        self.assertEqual(len(self.rfm), self.rfm["CustomerKey"].nunique())
        self.assertTrue(set(self.rfm["Segment"]).issubset(set(SEGMENT_ORDER)))
        counts = self.rfm["Segment"].value_counts()
        self.assertEqual(sum(counts.values), len(self.rfm))

    def test_bulk_sensitivity_is_reported(self):
        bulk = self.quality["cleaning"]["bulk_sensitivity"]
        self.assertIn("return_rate_excluding_bulk_pct", bulk)
        self.assertGreaterEqual(bulk["return_rate_all_pct"], 0)


if __name__ == "__main__":
    unittest.main()
