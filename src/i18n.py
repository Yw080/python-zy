"""中文单语支持：国名/品类/客群对照与页面文案出口（英文版已下线）。

设计要点
--------
- 语言状态放在模块级 ``LANG``，一次 rerun 内全局一致；切换语言后整页文案、图表
  标题、坐标轴、悬停文字一起变，不需要每个函数都多一个 lang 参数。
- 数据层永远是中文口径（品类、客群、国家中文名都当内部值用），只在**渲染前**
  过一道 :func:`tr`。因此筛选、下钻、URL 参数都不受语言影响。
- 对照表既收整句（卡片标题、注释、结论），也收片段（f-string 里被数字切开的
  半句），按「长串优先」替换，避免「订单」先被「单」吃掉。
"""

from __future__ import annotations

import re

COUNTRY_ZH: dict[str, str] = {
    "Australia": "澳大利亚",
    "Austria": "奥地利",
    "Bahrain": "巴林",
    "Belgium": "比利时",
    "Bermuda": "百慕大",
    "Brazil": "巴西",
    "Canada": "加拿大",
    "Channel Islands": "海峡群岛",
    "Cyprus": "塞浦路斯",
    "Czech Republic": "捷克",
    "Denmark": "丹麦",
    "European Community": "欧共体（未列明国别）",
    "Finland": "芬兰",
    "France": "法国",
    "Germany": "德国",
    "Greece": "希腊",
    "Hong Kong": "中国香港",
    "Iceland": "冰岛",
    "Ireland": "爱尔兰",
    "Israel": "以色列",
    "Italy": "意大利",
    "Japan": "日本",
    "Lebanon": "黎巴嫩",
    "Lithuania": "立陶宛",
    "Malta": "马耳他",
    "Netherlands": "荷兰",
    "Nigeria": "尼日利亚",
    "Norway": "挪威",
    "Poland": "波兰",
    "Portugal": "葡萄牙",
    "Saudi Arabia": "沙特阿拉伯",
    "Singapore": "新加坡",
    "South Africa": "南非",
    "South Korea": "韩国",
    "Spain": "西班牙",
    "Sweden": "瑞典",
    "Switzerland": "瑞士",
    "Thailand": "泰国",
    "United Arab Emirates": "阿联酋",
    "United Kingdom": "英国",
    "United States": "美国",
    "Unspecified": "未标明国家",
    "West Indies": "西印度群岛",
}

ZH_TO_COUNTRY: dict[str, str] = {v: k for k, v in COUNTRY_ZH.items()}


def zh_country(name: str) -> str:
    """英文国名 → 中文展示名；未收录时原样返回。"""
    return COUNTRY_ZH.get(str(name), str(name))


def en_country(label: str) -> str:
    """中文展示名 → 英文原值；已是英文则原样返回（图表点击事件兜底用）。"""
    text = str(label)
    if text in COUNTRY_ZH:
        return text
    return ZH_TO_COUNTRY.get(text, text)


def zh_countries(names) -> list[str]:
    """批量翻译，保持原有顺序。"""
    return [zh_country(n) for n in names]


# ---------------------------------------------------------------- 语言状态
LANG: dict[str, str] = {"code": "zh"}
LANGS = ("zh", "en")
LANG_LABELS = {"zh": "中文", "en": "English"}


def set_lang(code: str | None) -> str:
    """设置当前语言，非法值回退中文；返回生效后的语言码。"""
    code = str(code or "zh").lower()
    LANG["code"] = "en" if code.startswith("en") else "zh"
    return LANG["code"]


def get_lang() -> str:
    return LANG["code"]


def is_en() -> bool:
    return LANG["code"] == "en"


# ---------------------------------------------------------------- 品类 / 客群
CATEGORY_EN: dict[str, str] = {
    "圣诞节庆": "Christmas & Festive",
    "灯具与蜡烛": "Lighting & Candles",
    "厨房与餐具": "Kitchen & Tableware",
    "家纺布艺": "Home Textiles",
    "卫浴与个护": "Bath & Personal Care",
    "文具与手工": "Stationery & Craft",
    "玩具与游戏": "Toys & Games",
    "花园与户外": "Garden & Outdoor",
    "饰品配件": "Jewellery & Accessories",
    "纸袋与包装": "Bags & Packaging",
    "家居装饰": "Home Decoration",
    "其他": "Other",
    "全部品类": "All categories",
}

SEGMENT_EN: dict[str, str] = {
    "重要价值客户": "Key Champions",
    "重要保持客户": "Key Retain",
    "重要发展客户": "Key Growth",
    "重要挽留客户": "Key At-Risk",
    "一般价值客户": "Regular Champions",
    "一般保持客户": "Regular Retain",
    "一般发展客户": "Regular Growth",
    "一般挽留客户": "Regular At-Risk",
}

# ---------------------------------------------------------------- 渲染出口
# 英文版已下线：tr / tr_columns / tr_frame / L 全部退化为"原样返回"，
# 保留这一层的意义是——页面上所有文案仍然只从这几个函数出去，
# 以后要换文案来源（比如接 AI 改写）只需改这里，不用动 1200 行的 app.py。
def tr(text):
    return text


def ret_badge(rate: float) -> str:
    return f"退{rate:.0%}"


def tr_columns(df):
    return df


def tr_frame(df):
    return df


def L(text: str) -> str:
    return text
