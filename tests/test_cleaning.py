"""清洗层单元测试：品类映射、非商品行识别、漏斗行数守恒。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.data_clean import (  # noqa: E402
    _assign_category,
    _is_non_product,
    clean,
    load_category_rules,
)


class TestCategoryMapping(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rules = load_category_rules()

    def classify(self, text: str) -> str:
        return _assign_category(pd.Series([text]), self.rules).iat[0]

    def test_priority_christmas_first(self) -> None:
        # 含 PAPER（文具）与 CHRISTMAS（节庆），优先级 1 应该赢
        self.assertEqual(self.classify("PAPER CHAIN KIT 50'S CHRISTMAS"), "圣诞节庆")

    def test_lighting_before_decor(self) -> None:
        self.assertEqual(self.classify("WHITE HANGING HEART T-LIGHT HOLDER"), "灯具与蜡烛")

    def test_word_boundary_prevents_false_hit(self) -> None:
        # STRING 不能被 "RING"（饰品）命中
        self.assertNotEqual(self.classify("STRING LIGHT GARLAND"), "饰品配件")

    def test_plural_matching(self) -> None:
        self.assertEqual(self.classify("ROUND SNACK BOXES SET OF 4"), "纸袋与包装")

    def test_unmatched_goes_to_other(self) -> None:
        self.assertEqual(self.classify("SOMETHING TOTALLY UNKNOWN"), "其他")

    def test_empty_description(self) -> None:
        self.assertEqual(self.classify(""), "其他")


class TestNonProduct(unittest.TestCase):
    def test_postage_and_adjustment(self) -> None:
        df = pd.DataFrame({
            "StockCode": ["POST", "M", "85048", "ADJUST"],
            "Description": ["POSTAGE", "Manual", "GLASS BALL", "ADJUSTMENT"],
        })
        mask = _is_non_product(df)
        self.assertEqual(mask.tolist(), [True, True, False, True])

    def test_damaged_keyword(self) -> None:
        df = pd.DataFrame({
            "StockCode": ["85048", "85049"],
            "Description": ["DAMAGED GLASS", "WHITE HANGING HEART"],
        })
        self.assertEqual(_is_non_product(df).tolist(), [True, False])


class TestCleanFunnel(unittest.TestCase):
    def test_funnel_is_conserved(self) -> None:
        """构造含各类脏数据的样本，验证漏斗每步不增行、最终对得上。"""
        raw = pd.DataFrame({
            "InvoiceNo": ["A1", "A1", "A1", "C1", "A2", "A3", "A4"],
            "StockCode": ["85048", "85048", "POST", "85048", "85049", "85050", "85051"],
            "Description": ["GLASS", "GLASS", "POSTAGE", "GLASS", "BAG RED", "CAKESTAND", "X"],
            "Quantity": [10, 10, 1, -10, 5, 2, 1],
            "InvoiceDate": pd.to_datetime(["2011-01-01"] * 7),
            "UnitPrice": [2.0, 2.0, 5.0, 2.0, 3.0, 4.0, 0.0],
            "CustomerID": ["C1", "C1", None, "C1", None, "C2", None],
            "Country": ["United Kingdom"] * 7,
            "source_sheet": ["Year 2010-2011"] * 7,
        })
        sales, returns, quality = clean(raw)

        # 漏斗：销售链每一步"剩余"必须等于上一步剩余减去本次剔除（旁支不计入链条）
        prev_left = None
        for step in quality["funnel"]:
            if step.get("branch"):
                continue
            if prev_left is not None:
                self.assertEqual(step["left"], prev_left - step["removed"], msg=step["step"])
            prev_left = step["left"]

        # 1 行完全重复 + 1 行邮费 + 1 行零价 + 1 行取消单 => 销售 3 行
        self.assertEqual(len(sales), 3)
        self.assertEqual(len(returns), 1)
        self.assertTrue((sales["Revenue"] > 0).all())
        self.assertTrue(quality["sales"]["category_matched_rate"] >= 0)
        self.assertAlmostEqual(quality["sales"]["revenue"], 10 * 2 + 5 * 3 + 2 * 4)


if __name__ == "__main__":
    unittest.main()
