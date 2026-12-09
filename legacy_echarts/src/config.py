"""全局配置：路径、口径常量、地区映射与风险分级规则。

本文件只放"不会随筛选变化"的常量，避免魔法值散落在分析与前端代码里。
"""

from __future__ import annotations

from pathlib import Path

APP_NAME = "Return & Fulfilment Risk Cockpit"
APP_NAME_CN = "退货与履约风险驾驶舱"
APP_VERSION = "1.0.0"

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
SOURCE_DIR = DATA_DIR / "source"
PROCESSED_DIR = DATA_DIR / "processed"
DASHBOARD_DIR = BASE_DIR / "dashboard"
DOCS_DIR = BASE_DIR / "docs"
REPORTS_DIR = BASE_DIR / "reports"
OUTPUT_DIR = BASE_DIR / "outputs"

RAW_GZ = SOURCE_DIR / "online_retail.csv.gz"
SOURCE_URL = "https://oss.alteryx.com/datasets/online-retail-logs-2018-08-28.csv.gz"
CLEAN_CSV = PROCESSED_DIR / "return_clean.csv.gz"
RFM_CSV = PROCESSED_DIR / "customer_rfm.csv"
QUALITY_JSON = PROCESSED_DIR / "data_quality.json"
SUMMARY_JSON = PROCESSED_DIR / "analysis_summary.json"
REPORT_HTML = REPORTS_DIR / "return_risk_report.html"

# 数据镜像把英镑单价统一放大了 1.65 倍（UCI 原始示例 85123A = £2.55，
# 镜像为 4.2075）。除以该系数后，所有金额回到 UCI 数据字典的英镑口径。
SOURCE_PRICE_SCALE = 1.65

# RFM 快照日取数据最后一天的后一天，避免把"最后一天下单"算成 0 天。
SNAPSHOT_DATE = "2011-12-10"

# 默认观察窗：最后 90 个完整交易日，覆盖 Q4 旺季，且存在等长的上一期可比窗口。
DEFAULT_START = "2011-09-11"
DEFAULT_END = "2011-12-09"

# 邮费、手工调整、银行费用、折扣等非商品行。它们不是 SKU，
# 留在商品榜与退货率里会同时污染分子和分母。
NON_MERCHANDISE_CODES = {
    "POST",
    "D",
    "M",
    "C2",
    "DOT",
    "CRUK",
    "BANK CHARGES",
    "PADS",
}

COUNTRY_ALIASES = {
    "EIRE": "Ireland",
    "USA": "United States",
    "RSA": "South Africa",
}

COUNTRY_CN = {
    "United Kingdom": "英国",
    "Ireland": "爱尔兰",
    "Germany": "德国",
    "France": "法国",
    "Netherlands": "荷兰",
    "Spain": "西班牙",
    "Belgium": "比利时",
    "Switzerland": "瑞士",
    "Portugal": "葡萄牙",
    "Australia": "澳大利亚",
    "Norway": "挪威",
    "Italy": "意大利",
    "Channel Islands": "海峡群岛",
    "Finland": "芬兰",
    "Cyprus": "塞浦路斯",
    "Sweden": "瑞典",
    "Austria": "奥地利",
    "Denmark": "丹麦",
    "Japan": "日本",
    "Poland": "波兰",
    "United States": "美国",
    "Israel": "以色列",
    "Unspecified": "未标注",
    "Singapore": "新加坡",
    "Iceland": "冰岛",
    "Canada": "加拿大",
    "Greece": "希腊",
    "Malta": "马耳他",
    "United Arab Emirates": "阿联酋",
    "European Community": "欧共体",
    "South Africa": "南非",
    "Lebanon": "黎巴嫩",
    "Lithuania": "立陶宛",
    "Brazil": "巴西",
    "Czech Republic": "捷克",
    "Bahrain": "巴林",
    "Saudi Arabia": "沙特阿拉伯",
}

REGION_MAP = {
    "United Kingdom": "英国本土",
    "Ireland": "欧洲大陆",
    "Germany": "欧洲大陆",
    "France": "欧洲大陆",
    "Netherlands": "欧洲大陆",
    "Spain": "欧洲大陆",
    "Belgium": "欧洲大陆",
    "Switzerland": "欧洲大陆",
    "Portugal": "欧洲大陆",
    "Norway": "欧洲大陆",
    "Italy": "欧洲大陆",
    "Channel Islands": "欧洲大陆",
    "Finland": "欧洲大陆",
    "Cyprus": "欧洲大陆",
    "Sweden": "欧洲大陆",
    "Austria": "欧洲大陆",
    "Denmark": "欧洲大陆",
    "Poland": "欧洲大陆",
    "Iceland": "欧洲大陆",
    "Greece": "欧洲大陆",
    "Malta": "欧洲大陆",
    "European Community": "欧洲大陆",
    "Lithuania": "欧洲大陆",
    "Czech Republic": "欧洲大陆",
    "Australia": "亚太",
    "Japan": "亚太",
    "Singapore": "亚太",
    "United States": "美洲",
    "Canada": "美洲",
    "Brazil": "美洲",
    "Israel": "中东及其他",
    "United Arab Emirates": "中东及其他",
    "Lebanon": "中东及其他",
    "Bahrain": "中东及其他",
    "Saudi Arabia": "中东及其他",
    "South Africa": "中东及其他",
    "Unspecified": "中东及其他",
}

# 价格带：用单价分箱，而不是用行金额，避免"买得多"把单价带跑偏。
PRICE_BANDS = [
    ("低价带 <£1", 0.0, 1.0),
    ("£1–5", 1.0, 5.0),
    ("£5–15", 5.0, 15.0),
    ("£15–50", 15.0, 50.0),
    ("高价带 >£50", 50.0, float("inf")),
]

# 退货类型：取消单（C 开头/整单撤销）与负数量冲销（非 C 的负数量调整）。
RETURN_KIND_CANCEL = "取消单"
RETURN_KIND_ADJUST = "负数量调整"
RETURN_KIND_SALE = "正常销售"
RETURN_KINDS = [RETURN_KIND_CANCEL, RETURN_KIND_ADJUST]

# 取消单按发票行数拆分：单行撤销、小单撤销、批量撤销。
# 镜像里所有负数行都带 cancelled 标记，因此"负数量调整"实际为空，
# 用发票规模做第二维度比强行保留一个恒为 0 的类别更有业务意义。
CANCEL_SCALES = ["单行取消", "小单取消", "批量取消"]

# 风险分级：退货率与退货额同时进入打分，避免"小额高退货率"商品被误杀。
RISK_HIGH_RATE = 0.10
RISK_MID_RATE = 0.05
RISK_MIN_RETURN_AMOUNT = 100.0

SEGMENT_ORDER = [
    "重要价值客户",
    "重要保持客户",
    "重要发展客户",
    "重要挽留客户",
    "一般价值客户",
    "一般保持客户",
    "一般发展客户",
    "一般挽留客户",
]

SEGMENT_DEFINITION = {
    "重要价值客户": "近期购买、频次高、金额高，是核心 VIP 客群。",
    "重要保持客户": "高价值但近期未购买，需要重点唤醒。",
    "重要发展客户": "高金额但频次偏低，具备提升复购的空间。",
    "重要挽留客户": "高金额但久未购买且频次低，存在流失风险。",
    "一般价值客户": "近期活跃、频次高但金额有限，适合提升客单。",
    "一般保持客户": "频次高但近期沉默，适合低成本触达。",
    "一般发展客户": "近期有购买但频次和金额均偏低，处于培育期。",
    "一般挽留客户": "三项指标均偏低，建议控制营销成本。",
}

WEEKDAYS_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

# 前端配色（与 styles.css 保持一致，供 pyecharts 静态报告复用）。
COLORS = {
    "ink": "#16202E",
    "muted": "#64748B",
    "line": "#E3E8EF",
    "blue900": "#0D2F5C",
    "blue": "#1F5AA6",
    "blue500": "#3D78BD",
    "blue_light": "#5B8FC9",
    "blue300": "#9BB9DA",
    "blue_pale": "#BFD3EA",
    "blue100": "#E8F0FA",
    "amber": "#B8761F",
    "rust": "#A9452F",
    "slate": "#8A9BB0",
}
