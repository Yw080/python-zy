"""全局配置：路径、字段映射、口径常量、配色方案。

所有下游模块统一从这里取路径与口径，避免"同一个指标两处定义"。
"""

from __future__ import annotations

from pathlib import Path

# ---------------------------------------------------------------- 路径
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
DOCS_DIR = ROOT_DIR / "docs"
OUTPUT_DIR = ROOT_DIR / "outputs"
FIG_DIR = OUTPUT_DIR / "figures"

RAW_ZIP = RAW_DIR / "online_retail_ii.zip"
RAW_XLSX = RAW_DIR / "extracted" / "online_retail_II.xlsx"
RAW_PARQUET = RAW_DIR / "online_retail_ii.parquet"

SALES_PARQUET = PROCESSED_DIR / "sales.parquet"
RETURNS_PARQUET = PROCESSED_DIR / "returns.parquet"
RFM_PARQUET = PROCESSED_DIR / "rfm.parquet"
QUALITY_JSON = PROCESSED_DIR / "data_quality.json"
CATEGORY_MAP_CSV = DATA_DIR / "category_map.csv"

# ---------------------------------------------------------------- 数据源
DATASET_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
EXPECTED_ROWS = 1_067_371          # UCI 官方两个工作表合计行数，用于校验下载完整性
EXPECTED_SHEETS = ("Year 2009-2010", "Year 2010-2011")

# 原始列名 → 统一列名
RAW_COLUMN_MAP = {
    "Invoice": "InvoiceNo",
    "StockCode": "StockCode",
    "Description": "Description",
    "Quantity": "Quantity",
    "InvoiceDate": "InvoiceDate",
    "Price": "UnitPrice",
    "Customer ID": "CustomerID",
    "Country": "Country",
}

# 非商品行：邮费、手工调整、坏账、样品等，不计入销售口径
NON_PRODUCT_CODES = {
    "POST", "D", "M", "BANK CHARGES", "B", "C2", "CRUK", "DOT", "PADS",
    "S", "AMAZONFEE", "gift_0001_10", "gift_0001_20", "gift_0001_30",
    "gift_0001_40", "gift_0001_50", "gift_0001_70",
}
NON_PRODUCT_KEYWORDS = ("ADJUSTMENT", "ADJUST", "DAMAGED", "LOST", "CHECK", "BROKEN")

# 数据里的货币单位（图表统一标注）
CURRENCY = "£"

# ---------------------------------------------------------------- 口径
# 异常值判定：只标注不删除，用于分布图说明
OUTLIER_QTY_QUANTILE = 0.999
OUTLIER_REVENUE_QUANTILE = 0.999
# 帕累托分析中"关键少数"的客户占比
PARETO_CUTS = (0.01, 0.05, 0.10, 0.20)
# RFM 打分位数（1-5 分）
RFM_BINS = (0, 0.2, 0.4, 0.6, 0.8, 1.0)

# ---------------------------------------------------------------- 配色
# v1.6.0 起跟随「柔和 SaaS」界面（浅紫底 + 白色圆角卡 + 靛蓝主色）。
COLOR_PRIMARY = "#4F46E5"      # 主色：靛蓝，用于销售额类
COLOR_ACCENT = "#F59E0B"       # 强调色：琥珀，用于对比/高亮
COLOR_DANGER = "#DC2626"       # 风险色：红，只用于退货/流失
COLOR_MUTED = "#8A93A8"        # 辅助灰
COLOR_OK = "#16A34A"           # 正向：绿
COLOR_GRID = "rgba(79,70,229,0.10)"

# G05 散点专用三色：高饱和紫 / 亮橙 / 朱红。
# 取舍：优先"一眼能分开、对比强"，不再承诺色盲友好（蓝橙对在红绿色盲下仍可分，
# 但不再做灰度等价校验）。点位用深色底 + 低透明度叠加，深浅即密度。
COLOR_POINT = "#6D28D9"
COLOR_MARK = "#FF8A1F"
COLOR_TREND = "#E23A1F"

# 品类配色（与品类顺序一一对应，保证跨图一致）
CATEGORY_PALETTE = [
    "#4F46E5", "#7C3AED", "#A855F7", "#EC4899", "#F59E0B",
    "#FBBF24", "#10B981", "#34D399", "#0EA5E9", "#DC2626", "#A3AEC2",
]

CATEGORY_OTHER = "其他"

# RFM 八类客群（经典 R/F/M 高低组合）：名称、颜色、一句话运营含义
# 打分 1-5 分，4-5 分记为"高"，1-3 分记为"低"，因此每类约占样本的 16%
RFM_SEGMENTS = {
    "重要价值客户": ("#4F46E5", "近期买、买得频、金额高：优先维护，专属对接"),
    "重要保持客户": ("#7C3AED", "曾经高价值但近期冷淡：重点召回，别等流失"),
    "重要发展客户": ("#0EA5E9", "近期活跃但频次不高：有提升空间，做连带销售"),
    "重要挽留客户": ("#F59E0B", "金额高但很久没来：流失预警，定向让利"),
    "一般价值客户": ("#10B981", "近期活跃、频次高但金额低：提客单价"),
    "一般保持客户": ("#64748B", "频次高、金额低且久未下单：低成本触达"),
    "一般发展客户": ("#A5B4FC", "近期来过、频次与金额都低：培育期"),
    "一般挽留客户": ("#DC2626", "三项皆低：基本流失，控制投入"),
}

FONT_FAMILY = '"Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif'
