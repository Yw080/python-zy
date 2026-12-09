"""新增能力（自适应粒度 / 时段热力 / 商品语义 / 单品下钻）的单元测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import analysis as an  # noqa: E402
from src import charts as ch  # noqa: E402


def frame(rows: list[tuple]) -> pd.DataFrame:
    """把 (单号, 客户, 日期, 数量, 单价, 商品码, 描述, 国家) 变成销售表。"""
    df = pd.DataFrame(
        rows,
        columns=["InvoiceNo", "CustomerID", "InvoiceDate", "Quantity", "UnitPrice",
                 "StockCode", "Description", "CountryClean"],
    )
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    df["Revenue"] = df["Quantity"] * df["UnitPrice"]
    df["HasCustomer"] = df["CustomerID"].notna()
    df["Category"] = "其他"
    df["YearMonth"] = df["InvoiceDate"].dt.to_period("M").astype("string")
    return df


def returns_frame(rows: list[tuple]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["InvoiceNo", "StockCode", "InvoiceDate", "ReturnAmount",
                                     "Description", "YearMonth", "CountryClean"])
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    df["YearMonth"] = df["InvoiceDate"].dt.to_period("M").astype("string")
    return df


class GranularityTests(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(an.pick_granularity(1), "hourly")   # 单日看小时，否则只有 1 个点
        self.assertEqual(an.pick_granularity(2), "daily")
        self.assertEqual(an.pick_granularity(31), "daily")
        self.assertEqual(an.pick_granularity(32), "weekly")
        self.assertEqual(an.pick_granularity(210), "weekly")
        self.assertEqual(an.pick_granularity(211), "monthly")

    def test_single_day_uses_hours(self):
        one_day = frame([("A1", "C1", "2011-03-15 09:20", 1, 10.0, "10000", "X", "UK"),
                         ("A2", "C1", "2011-03-15 14:05", 1, 10.0, "10000", "X", "UK")])
        series, gran = an.trend_series(one_day)
        self.assertEqual(gran, "hourly")
        self.assertEqual(list(series["PeriodLabel"]), ["09:00", "10:00", "11:00", "12:00",
                                                       "13:00", "14:00"])
        self.assertAlmostEqual(series["Revenue"].sum(), 20.0)
        self.assertEqual(len(series[series["IsPartial"]]), 2)  # 首尾小时不完整

    def test_auto_switches_with_span(self):
        long_sales = frame([("A1", "C1", "2011-01-05", 1, 10.0, "10000", "X", "UK"),
                            ("A2", "C1", "2011-12-05", 1, 10.0, "10000", "X", "UK")])
        _, gran = an.trend_series(long_sales)
        self.assertEqual(gran, "monthly")

        short_sales = frame([("A1", "C1", "2011-11-01", 1, 10.0, "10000", "X", "UK"),
                             ("A2", "C1", "2011-11-20", 1, 10.0, "10000", "X", "UK")])
        _, gran = an.trend_series(short_sales)
        self.assertEqual(gran, "daily")

    def test_series_keeps_total(self):
        rows = [("A1", "C1", "2011-01-03", 2, 10.0, "10000", "X", "UK"),
                ("A2", "C1", "2011-02-07", 3, 10.0, "10000", "X", "UK"),
                ("A3", "C2", "2011-03-14", 4, 10.0, "10000", "X", "UK")]
        sales = frame(rows)
        for gran in ("daily", "weekly", "monthly"):
            series, used = an.trend_series(sales, gran)
            self.assertEqual(used, gran)
            self.assertAlmostEqual(float(series["Revenue"].sum()), float(sales["Revenue"].sum()))
            self.assertEqual(int(series["Orders"].sum()), sales["InvoiceNo"].nunique())

    def test_partial_flags_only_edges(self):
        """覆盖不足只应出现在首尾桶：中间桶即使周日没成交，也算覆盖完整。"""
        rows = [(f"A{i}", "C1", f"2011-03-{d:02d}", 1, 10.0, "10000", "X", "UK")
                for i, d in enumerate([1, 8, 15, 22, 31], start=1)]
        sales = frame(rows)
        series, _ = an.trend_series(sales, "monthly")
        self.assertEqual(len(series), 1)          # 2011-03 全月覆盖 → 不算不完整
        self.assertFalse(bool(series["IsPartial"].iloc[0]))
        self.assertAlmostEqual(float(series["Coverage"].iloc[0]), 1.0)

    def test_empty_input(self):
        empty = frame([])
        series, gran = an.trend_series(empty)
        self.assertTrue(series.empty)
        self.assertEqual(gran, "monthly")


class HourHeatmapTests(unittest.TestCase):
    def test_cells_sum_to_orders(self):
        sales = frame([
            ("A1", "C1", "2011-01-03 09:10", 1, 10.0, "10000", "X", "UK"),   # 周一 9 点
            ("A2", "C1", "2011-01-03 12:05", 1, 10.0, "10000", "X", "UK"),   # 周一 12 点
            ("A3", "C1", "2011-01-05 12:40", 1, 10.0, "10000", "X", "UK"),   # 周三 12 点
            ("A4", "C1", "2011-01-05 23:50", 1, 10.0, "10000", "X", "UK"),   # 营业时段外
        ])
        cells, peak = an.hour_heatmap(sales)
        self.assertEqual(cells.shape[0], 7)
        self.assertEqual(cells.loc["周三", 12], 1)
        self.assertEqual(cells.loc["周一", 9], 1)
        # 23:50 不在 7–20 点内，不应计入
        self.assertEqual(peak["orders_in_hours"], 3)
        self.assertEqual(int(cells.to_numpy().sum()), 3)
        self.assertEqual(peak["label"], "周一 09:00")

    def test_empty(self):
        cells, peak = an.hour_heatmap(frame([]))
        self.assertTrue(cells.empty)
        self.assertEqual(peak, {})


class KeywordTests(unittest.TestCase):
    def test_stopwords_and_weight(self):
        sales = frame([
            ("A1", "C1", "2011-01-03", 1, 100.0, "10000", "RED HEART HOLDER", "UK"),
            ("A2", "C1", "2011-01-04", 1, 50.0, "10001", "RED BAG SET", "UK"),
            ("A3", "C1", "2011-01-05", 1, 10.0, "10002", "BLUE TIN", "UK"),
        ])
        words = an.keywords(sales, n=10)
        self.assertEqual(words["Word"].iloc[0], "RED")          # 150 > 100 > 50 > 10
        self.assertAlmostEqual(float(words["Weight"].max()), 1.0)
        self.assertNotIn("SET", set(words["Word"]))             # 停用词被过滤
        self.assertTrue(words["Revenue"].is_monotonic_decreasing)
        self.assertEqual(int(words.loc[words["Word"] == "HOLDER", "Skus"].iloc[0]), 1)

    def test_empty(self):
        self.assertTrue(an.keywords(frame([])).empty)


class SkuDetailTests(unittest.TestCase):
    def setUp(self):
        self.sales = frame([
            ("A1", "C1", "2011-01-03", 10, 5.0, "10000", "RED HEART", "UK"),
            ("A2", "C2", "2011-02-03", 4, 5.0, "10000", "RED HEART", "Ireland"),
            ("A3", "C1", "2011-02-05", 1, 90.0, "20000", "BIG ITEM", "UK"),
        ])
        self.returns = returns_frame([("C1", "10000", "2011-02-20", 10.0, "RED HEART",
                                       "2011-02", "UK")])

    def test_numbers(self):
        d = an.sku_detail(self.sales, self.returns, "10000", granularity="monthly")
        self.assertEqual(d["code"], "10000")
        self.assertAlmostEqual(d["revenue"], 70.0)
        self.assertEqual(d["units"], 14)
        self.assertEqual(d["orders"], 2)
        self.assertEqual(d["customers"], 2)
        self.assertEqual(d["rank"], 2)                 # 70 < 90，排第二
        self.assertAlmostEqual(d["return_rate"], 10.0 / 70.0)
        self.assertAlmostEqual(d["share"], 70.0 / 160.0)
        self.assertEqual(len(d["countries"]), 2)
        self.assertEqual(d["gran"], "monthly")

    def test_missing_code(self):
        self.assertEqual(an.sku_detail(self.sales, self.returns, "99999"), {})
        self.assertEqual(an.sku_detail(self.sales, self.returns, ""), {})


class ReturnHeatmapClickTests(unittest.TestCase):
    """热力图本身不支持点选，靠一层透明散点当点击热区，这里守住这个约定。"""

    def setUp(self):
        self.matrix = pd.DataFrame(
            [[0.02, 0.05], [np.nan, 0.31]],
            index=["2011-01", "2011-02"], columns=["United Kingdom", "Germany"],
        )

    def test_overlay_has_one_marker_per_cell(self):
        fig = ch.returns_heatmap_fig(self.matrix)
        self.assertEqual(len(fig.data), 2)                     # 热力 + 点击热区
        overlay = fig.data[1]
        self.assertEqual(overlay.type, "scatter")
        self.assertEqual(len(overlay.x), 4)                    # 2 月 × 2 国
        self.assertIn("Germany", list(overlay.x))              # x 仍是英文原值，回传才不会错
        self.assertIn("2011-02", list(overlay.y))
        self.assertFalse(overlay.showlegend)

    def test_overlay_keeps_pan_and_chinese_hover(self):
        fig = ch.returns_heatmap_fig(self.matrix)
        self.assertEqual(fig.layout.dragmode, "pan")
        overlay = fig.data[1]
        # customdata = (中文国家名, 百分比文本)
        self.assertIn("德国", [tuple(c)[0] for c in overlay.customdata])

    def test_empty_matrix(self):
        fig = ch.returns_heatmap_fig(pd.DataFrame())
        self.assertTrue(fig.layout.annotations)                # 走 _empty 分支，不抛错


class WheelZoomGateTests(unittest.TestCase):
    """Ctrl + 滚轮缩放的守卫脚本：常量应包含按键判定与幂等标记。"""

    def test_gate_script_contents(self):
        from src import ui
        js = ui.WHEEL_GATE_HTML
        self.assertIn("__riCtrlWheelZoom", js)   # 幂等：rerun 重建 iframe 不叠加监听
        self.assertIn("ctrlKey", js)             # 只放行按住 Ctrl（或 ⌘）的滚轮
        self.assertIn("stopPropagation", js)     # 不按 Ctrl 时不把滚轮交给 plotly
        self.assertIn("preventDefault", js)      # 按住 Ctrl 时不触发浏览器整页缩放
        self.assertIn("js-plotly-plot", js)      # 只作用于图表，不影响页面其他区域


class GlobeTests(unittest.TestCase):
    """G09 是可旋转的 3D 地球：球面 + 陆地轮廓 + 按国家填色（球面热力图）。"""

    def setUp(self):
        from src import charts as ch
        self.ch = ch
        self.sales = pd.DataFrame({
            "CountryClean": ["United Kingdom", "Ireland", "Nigeria", "Unspecified"],
            "Revenue": [17_170_002.39, 628_317.59, 112.57, 9_999.0],
        })

    def test_globe_has_sphere_and_land(self):
        fig = self.ch.country_map_fig(self.sales)
        types = [t.type for t in fig.data]
        self.assertEqual(types[0], "surface")            # 球面
        self.assertEqual(types[1], "scatter3d")          # 陆地轮廓
        self.assertTrue(any(t.type == "scatter3d" and t.mode == "lines" for t in fig.data))

    def test_patches_only_for_known_countries(self):
        fig = self.ch.country_map_fig(self.sales)
        meshes = [t for t in fig.data if t.type == "mesh3d"]
        self.assertTrue(meshes)                           # 英国/爱尔兰都该有填色块
        names = {t.name for t in meshes}
        self.assertIn("英国", names)
        self.assertNotIn("未注明", names)                  # Unspecified 不入地球

    def test_patch_color_follows_revenue_bin(self):
        fig = self.ch.country_map_fig(self.sales)
        color = {t.name: t.color for t in fig.data if t.type == "mesh3d"}
        # 英国 ≥£1M → 最深一档；爱尔兰 £200K–1M → 倒数第二档
        self.assertEqual(color["英国"], self.ch.MAP_COLORS[5])
        self.assertEqual(color["爱尔兰"], self.ch.MAP_COLORS[4])
        # 色块顶点确实贴在球面上（半径 = PATCH_R），不是飘在球外
        xs, ys, zs, ii, jj, kk = self.ch._patch_mesh("United Kingdom")
        self.assertGreater(len(xs), 50)                   # 轮廓确实被栅格化成网格
        self.assertEqual(len(ii), len(jj))
        for x, y, z in zip(xs[:50], ys[:50], zs[:50]):
            self.assertAlmostEqual((x ** 2 + y ** 2 + z ** 2) ** 0.5, self.ch.PATCH_R, places=2)

    def test_world_outline_loaded(self):
        xs, ys, zs = self.ch._world_outlines()
        # 轮廓按 3/4 点抽样（控制下发体积），全量约 3 千多点：只要远大于"空数据"
        # 就说明确实读到了离线国界文件。
        self.assertGreater(len(xs), 3000)                # 轮廓确实读了离线数据


class MapLegendTests(unittest.TestCase):
    """G09 分级设色的图下注脚：每档必须有一个代表国家。"""

    def test_every_bin_has_example(self):
        from src import charts as ch
        self.assertEqual(len(ch.MAP_EXAMPLE_COUNTRIES), len(ch.MAP_LABELS))
        self.assertEqual(len(set(ch.MAP_EXAMPLE_COUNTRIES)), len(ch.MAP_LABELS))
        caption = ch.map_example_caption()
        for lab, country in zip(ch.MAP_LABELS, ch.MAP_EXAMPLE_COUNTRIES):
            self.assertIn(f"{lab} {country}", caption)


class PriceVolumeClarityTests(unittest.TestCase):
    """G05 只讲"贵的是不是卖得少"：三层记号（散点 / Top 8 / 趋势线）+ 中位十字线。"""

    def setUp(self):
        rng = np.random.default_rng(0)
        n = 60
        self.sku = pd.DataFrame({
            "StockCode": [f"10{i:03d}" for i in range(n)],
            "Desc": ["RED HEART"] * n,
            "AvgPrice": np.round(10 ** rng.uniform(-0.5, 2.0, n), 2),
            "Units": 10 ** rng.uniform(0, 4, n),
            "Revenue": 10 ** rng.uniform(1, 5, n),
            "Orders": rng.integers(1, 20, n),
            "ReturnRate": rng.uniform(0, 0.5, n),
        })

    def test_traces_and_reference_lines(self):
        fig = ch.price_volume_fig(self.sku, {"spearman": -0.42, "n": len(self.sku)})
        self.assertEqual(len(fig.data), 3)                 # 散点 + Top 8 + 趋势线
        self.assertEqual(fig.data[1].name, "销售额 Top 8")
        self.assertEqual(len(fig.layout.shapes), 2)        # 中位单价 / 中位销量
        self.assertTrue(fig.layout.showlegend in (False, None))   # 图例交给 HTML
        self.assertEqual(len(fig.layout.annotations), 4)   # 四象限读法提示
        # 退货率不再占用颜色/色标通道，改放悬停
        self.assertFalse(bool(fig.data[0].marker.showscale))
        self.assertIn("退货率", fig.data[0].hovertemplate)
        # 单一亮蓝：点位只有一种颜色，深浅靠叠点而不是换色相
        self.assertEqual(fig.data[0].marker.color, "#6D28D9")

    def test_empty(self):
        fig = ch.price_volume_fig(self.sku.iloc[:0], {})
        self.assertTrue(fig.layout.annotations)            # 走 _empty 分支，不抛错


if __name__ == "__main__":
    unittest.main()
