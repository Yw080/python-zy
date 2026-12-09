"""静态报告测试：文件存在、内联 runtime、10 张图与关键结论。"""

from __future__ import annotations

import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import REPORT_HTML  # noqa: E402


class ReportTest(unittest.TestCase):
    def test_report_exists(self):
        if not REPORT_HTML.exists():
            self.skipTest("尚未生成静态报告")
        self.assertGreater(REPORT_HTML.stat().st_size, 500_000)

    def test_report_is_offline(self):
        text = REPORT_HTML.read_text(encoding="utf-8")
        self.assertNotIn("https://assets.pyecharts.org", text)
        self.assertIn("echarts.init", text)
        self.assertGreaterEqual(text.count("echarts.init"), 10)

    def test_report_contains_narrative(self):
        text = REPORT_HTML.read_text(encoding="utf-8")
        self.assertIn("退货不是噪声", text)
        self.assertIn("把图表，翻译成下一步", text)


if __name__ == "__main__":
    unittest.main()
