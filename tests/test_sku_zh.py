"""商品描述中文化（src.sku_zh）的单元测试。

约束：宁可保留英文，也不臆造中文名；所以这里既验"该翻的翻到了"，
也验"没收录的词不会被替换掉"。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.sku_zh import NAME_ZH, has_english, zh_desc, zh_sku, zh_word  # noqa: E402


class TestSkuZh(unittest.TestCase):
    def test_curated_name_wins(self) -> None:
        """人工校对的货名优先于规则翻译。"""
        self.assertEqual(zh_sku("22423", "REGENCY CAKESTAND 3 TIER"), NAME_ZH["22423"])
        self.assertEqual(zh_sku("85123A", "WHITE HANGING HEART T-LIGHT HOLDER"),
                         "白色心形悬挂茶蜡烛台")

    def test_curated_code_is_case_insensitive(self) -> None:
        self.assertEqual(zh_sku("22423 ", "x"), NAME_ZH["22423"])

    def test_token_fallback_translates_known_words(self) -> None:
        """未收录的货名走规则翻译：词都该翻到，且不留英文。

        英文语序里修饰语常在名词之后（``JUMBO BAG PINK POLKADOT``），
        规则层只保证"每个词都译出"，语序是否最自然交给 ``NAME_ZH`` 人工校对。
        """
        text = zh_desc("JUMBO BAG PINK POLKADOT")
        for piece in ("粉色", "波点", "大号纸袋"):
            self.assertIn(piece, text)
        self.assertFalse(has_english(text))
        self.assertEqual(zh_sku("22386", "JUMBO BAG PINK POLKADOT"), "粉色波点大号纸袋")

    def test_quantity_phrases(self) -> None:
        self.assertIn("5 件套", zh_desc("SET/5 RED SPOTTY LID GLASS BOWLS"))
        self.assertIn("72 只装", zh_desc("PACK OF 72 RETRO SPOT CAKE CASES"))
        self.assertIn("4 件套", zh_desc("ROUND SNACK BOXES ,SET4, WOODLAND"))

    def test_phrase_not_split(self) -> None:
        """多词短语不能被逐词拆开，也不能被更短的短语抢走。"""
        self.assertEqual(zh_desc("RED/WHITE DOTS RUFFLED UMBRELLA"), "红色/白色圆点荷叶边雨伞")
        self.assertIn("仙女蛋糕", zh_desc("60 TEATIME FAIRY CAKE CASES"))

    def test_unknown_words_kept(self) -> None:
        """没收录的词保留原文，避免出现看不懂的中文。"""
        text = zh_desc("ZZZGADGET BLUE")
        self.assertIn("ZZZGADGET", text)
        self.assertIn("蓝色", text)
        self.assertTrue(has_english(text))

    def test_led_is_allowed(self) -> None:
        self.assertFalse(has_english("红色蘑菇 LED 小夜灯"))

    def test_empty_input(self) -> None:
        self.assertEqual(zh_desc(""), "")
        self.assertEqual(zh_sku("", ""), "")

    def test_word_zh_known(self) -> None:
        """商品语义模块的单词翻译：大小写都能命中。"""
        self.assertEqual(zh_word("RED"), "红色")
        self.assertEqual(zh_word("bag"), "纸袋")
        self.assertEqual(zh_word(" T-LIGHT "), "茶蜡")

    def test_word_zh_unknown_kept(self) -> None:
        """词表外的词原样返回大写，不臆造。"""
        self.assertEqual(zh_word("zzzgadget"), "ZZZGADGET")


if __name__ == "__main__":
    unittest.main()
