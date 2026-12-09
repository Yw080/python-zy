"""中英双语支持：语言状态、文案对照表、图表翻译。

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

# ---------------------------------------------------------------- 文案对照表
# 键＝源码里的中文原文（整句或片段），值＝英文。按长度降序匹配。
EN_TEXT: dict[str, str] = {
    # ---------- 品牌条 / 英雄区 ----------
    "电商销售与用户行为洞察": "E-commerce Sales & User Behaviour Insights",
    "RETAIL INSIGHT · 经营简报": "RETAIL INSIGHT · BUSINESS BRIEF",
    "改动即全页重算；筛选状态写入 URL，链接可直接复现同一视图": (
        "Every change recomputes the page; filter state lives in the URL, so a link reproduces the view"
    ),
    "把 106.7 万行真实交易，<br><em>拆成能行动的经营信号。</em>": (
        "Turning 1.067M real transactions<br><em>into signals you can act on.</em>"
    ),
    "一家英国线上礼品批发商的 25 个月发票流水：谁在贡献营收、什么时候卖得动、什么在漏水、谁快走了。"
    "这里不堆图表，每张图只回答一个问题，所有数字随筛选实时重算。": (
        "25 months of invoices from a UK online gift wholesaler: who brings the revenue, when things sell, "
        "where money leaks, who is drifting away. No chart pile-up — each chart answers one question, "
        "and every number recomputes with the filters."
    ),
    "有效销售行": "Valid sales lines",
    "可识别客户": "Identified customers",
    "市场 / 国家": "Markets",
    "在售 SKU": "Active SKUs",
    "数据截止 ": "Data up to ",
    " · 有效销售口径": " · valid-sales basis",
    "（单日）": " (single day)",
    " 天）": " days)",
    " · 1 天 · 按": " · 1 day · by ",
    " 天 · 按": " days · by ",
    "汇总）": " total)",
    "全部国家（不选即全部）": "All countries (empty = all)",
    "全部品类（不选即全部）": "All categories (empty = all)",
    "全部客群": "All segments",

    # ---------- 筛选卡 ----------
    "筛选": "Filters",
    "口径说明": "Method notes",
    "数据从哪来、怎么洗、指标怎么算（答辩现场可翻）": (
        "Where the data comes from, how it is cleaned, how each metric is defined"
    ),
    "离线报告": "Offline report",
    "单文件 HTML，双击即可离线查看全部图表与结论": (
        "Single-file HTML — double-click to read every chart and finding offline"
    ),
    "快捷窗口": "Quick ranges",
    "近 30 天": "Last 30 days",
    "近 90 天": "Last 90 days",
    "近 180 天": "Last 180 days",
    "全周期": "Full period",
    "一键切到常用窗口；手动改过日期后这里保留上一次点的那个": (
        "One click to a common window; keeps the last preset after manual date edits"
    ),
    "时间口径": "Date mode",
    "范围": "Range",
    "单日": "Single day",
    "范围：开始日 ~ 结束日；单日：只看某一天，趋势图自动切成按小时": (
        "Range: start–end; Single day: one day only — the trend switches to hourly"
    ),
    "具体日期": "Pick a date",
    "按发票时间筛选；选一天即可": "Filtered by invoice time; pick a single day",
    "日期范围": "Date range",
    "按发票时间筛选；结束日包含当天": "Filtered by invoice time; the end date is inclusive",
    "国家 / 地区": "Country / region",
    "一级品类": "Top-level category",
    "剔除超大额订单": "Exclude oversized orders",
    "剔除单笔金额进入 P99.9 的大额订单，用于观察日常经营结构": (
        "Drops orders above the 99.9th percentile so the everyday business structure stays visible"
    ),
    "↺ 重置筛选": "↺ Reset filters",
    "正在按当前筛选重算指标…": "Recomputing for the current filters…",

    # ---------- KPI ----------
    "销售额": "Sales",
    "订单数": "Orders",
    "有 ID 客户数": "Customers with ID",
    "客单价": "Avg. order value",
    "件单价": "Avg. unit price",
    "退货率": "Return rate",
    "退货额": "Returns",
    "退货金额": "Returned amount",
    "销售额（": "Sales (",
    "订单数（单）": "Orders",
    " 单": " orders",
    " 件": " units",
    "人均消费": "Spend per customer",
    "复购率（≥2 单）": "Repeat rate (≥2 orders)",
    "仅统计有 CustomerID 的交易": "Only transactions with a CustomerID",
    " 位可识别客户": " identified customers",
    "RFM 快照日": "RFM snapshot",
    "R = 距快照日天数": "R = days since snapshot",
    "指标按当前筛选窗口重算；环比对比等长的上一窗口。退货率 = 退货额 ÷ 销售额，越低越好。"
    " 图内：按住拖动 = 平移，Ctrl + 滚轮 = 缩放，双击 = 复位。": (
        "All metrics recompute for the current window; MoM compares an equally long previous window. "
        "Return rate = returns ÷ sales (lower is better). In charts: drag = pan, Ctrl + wheel = zoom, "
        "double-click = reset."
    ),
    "较上期": "vs. prev.",
    "无可比数据": " no comparable data",

    # ---------- 下钻 ----------
    "请先放宽筛选条件。": "Widen the filters first.",
    "🔎 当前已下钻到国家：<b>": "🔎 Drilled down to: <b>",
    "，下方图表与 KPI 均只统计该国。": "; charts and KPIs below cover this country only.",
    "✕ 清除下钻": "✕ Clear drill-down",
    "下钻": "Drill-down",
    "当前筛选条件下没有有效销售记录，请放宽日期或国家/品类条件。": (
        "No valid sales under the current filters — widen the date, country or category."
    ),
    "已选中：<b>": "Selected: <b>",
    "清除退货下钻": "Clear returns drill-down",
    "点热力图任意格可切到「该月 × 该国」": "Click any cell to jump to that month × country",

    # ---------- 分节标题 ----------
    "全局概览": "Overview",
    "趋势 → 市场 → 节律 → 地理分布": "Trend → Markets → Rhythm → Geography",
    "客户与 RFM": "Customers & RFM",
    "集中度（帕累托）→ 分层结构 → 客群名单": "Concentration (Pareto) → Segments → Segment lists",
    "商品与价格": "Products & pricing",
    "品类 → 金额分布 → 价格弹性 → 单品下钻 → 商品语义": (
        "Categories → Order value → Price elasticity → SKU drill-down → Product semantics"
    ),
    "退货诊断": "Returns diagnostics",
    "退货率 → 月×国家异常格 → 退货 SKU 榜": "Return rate → Month × country outliers → Returned SKUs",
    "结论与口径": "Findings & method",
    "自动结论 → 行动建议 → 口径与局限": "Auto findings → Actions → Method & limits",
    "01 概览": "01 Overview",
    "02 客户": "02 Customers",
    "03 商品": "03 Products",
    "04 退货": "04 Returns",
    "05 结论": "05 Findings",

    # ---------- 销售趋势 ----------
    "销售趋势（按": "Sales trend (by ",
    "单日视图：按小时看当天节奏；点线标注覆盖不足的小时": (
        "Single-day view: hourly rhythm of that day; dotted markers flag under-covered hours"
    ),
    "销售额（面积）与订单数（橙线，右轴）；窗口变短自动切到更细的粒度": (
        "Sales (area) and orders (orange line, right axis); shorter windows switch to a finer grain"
    ),
    "峰值": "Peak",
    "销售额 · ": "Sales · ",
    "时间型 · 双轴折线 / 按": "Temporal · dual-axis line / by ",
    "自适应": " (adaptive)",
    "时间是连续量，用折线表达趋势与拐点；销售额与订单数量纲差 3 个数量级，必须双轴。"
    "窗口 ≤31 天按日、≤210 天按周、更长按月；首尾覆盖不足的桶用虚点线标注。": (
        "Time is continuous, so a line shows trend and turning points; sales and order counts differ by "
        "three orders of magnitude, hence two axes. Windows ≤31 days aggregate daily, ≤210 weekly, longer "
        "monthly; edge buckets with partial coverage are dotted."
    ),
    " 个点；点线标注的是覆盖不足的桶（数据截断，不是经营下滑）。": (
        " points; dotted markers flag under-covered buckets (data cutoff, not a decline)."
    ),
    "当前按<b>": "Aggregated by <b>",
    "</b>汇总，共 ": "</b>, ",
    " 个点；点线标注的是覆盖不足的桶（数据截断，不是经营下滑）": (
        " points; dotted markers flag under-covered buckets (data cutoff, not a decline)"
    ),

    # ---------- 国家榜 ----------
    "哪些市场在贡献销售额": "Which markets bring the sales",
    "Top 10 国家 / 地区；点击条形可下钻该国，全页同步": (
        "Top 10 countries / regions; click a bar to drill down, the whole page follows"
    ),
    "第一市场 · ": "Top market · ",
    "比较型 · 横向条形": "Comparative · horizontal bars",
    "国家名较长、只比大小，横向条形的长度编码最准确；英国占比过高，饼图会退化成一个整圆加一圈细线。": (
        "Country names are long and only magnitudes matter, so bar length is the most accurate encoding; "
        "with the UK so dominant a pie would collapse into one circle plus slivers."
    ),
    "国家榜始终显示全量 Top 10，不会因为下钻而塌成一根柱，方便连续切换。": (
        "The ranking always keeps the full Top 10 instead of collapsing to a single bar, so you can switch quickly."
    ),
    "单一市场依赖是本作品最重要的风险结论：海外长尾合计不足 15%。": (
        "Single-market dependence is the headline risk here: the overseas tail adds up to under 15%."
    ),
    "当前窗口英国只占 ": "The UK is only ",
    "：海外大单把它摊薄了，长尾结构要看范围视图。": (
        " of this window — a few large overseas orders dilute it; switch to Range for the tail."
    ),
    "英国本土占比": "UK share",
    "其他国家": "Other countries",

    # ---------- 时段热力 ----------
    "周内 × 小时订单密度": "Weekday × hour order density",
    "7 天 × 14 个营业时段的订单数；白色圆环是峰值格": (
        "Orders across 7 days × 14 trading hours; the white ring marks the peak cell"
    ),
    "分布型 · 热力图": "Distribution · heatmap",
    "两个离散维度交叉 + 计数型指标，热力图最紧凑；格子太小放不下数字，所以只在峰值格画圆环，"
    "数值进副标题与悬停。": (
        "Two discrete dimensions plus a count metric: a heatmap is the most compact form. Cells are too "
        "small for numbers, so only the peak gets a ring — values live in the subtitle and on hover."
    ),
    "单日视图只有一行：横轴就是当天 07:00–20:00 的营业时段，圆环即该日最忙时段。": (
        "Single-day view has one row: the x-axis is that day's 07:00–20:00 trading hours, and the ring "
        "marks the busiest one."
    ),
    "营业时段 07:00–20:00；周末两天订单占 ": "Trading hours 07:00–20:00; weekends account for ",
    "营业时段 07:00–20:00。": "Trading hours 07:00–20:00.",
    " 单；最忙的是 ": " orders; the busiest is ",
    "该日共 ": "That day: ",
    "该窗口共 ": "This window: ",
    " 单），": " orders), ",
    " 销售额占全周最高。": " carries the week's highest sales.",
    " 单，": " orders, ",

    # ---------- 全球销售分布 ----------
    "全球销售分布（3D 地球）": "Global sales distribution (3D globe)",
    "国家按 6 档紫罗兰深浅填色（球面热力图），档位不随筛选变；拖动旋转、Ctrl + 滚轮缩放、悬停看精确值；"
    "图下按金额列出 Top 10 国家": (
        "Countries shaded in six violet steps (a heatmap wrapped on the sphere); bins stay fixed across "
        "filters. Drag to rotate, Ctrl + wheel to zoom, hover for exact values. Top 10 markets are listed below."
    ),
    "窗口销售额（未下钻）": "Window sales (before drill-down)",
    "地理空间型 · 3D 地球填色": "Geospatial · 3D globe shading",
    "补齐地理空间维度。平面地图只能涂色、不能转；这里保留 3D 可旋转，但把「高度」这个通道去掉，"
    "改成直接用颜色铺满国家轮廓——近处的国家不会被柱子挡住，读起来就是一张世界热力图。"
    "颜色仍是固定 6 档，窗口之间可比。球面上不写字（英/爱/荷/德/法挤成一片会互相压字），国家名单放在图下。": (
        "Completes the geospatial dimension. A flat map can only be shaded, never rotated; here the globe "
        "keeps 3D rotation but drops the height channel — colour fills each country outline instead, so nearby "
        "countries are no longer hidden behind pillars and it reads as a world heatmap. Bins stay fixed, so "
        "windows compare. No labels on the sphere (UK/IE/NL/DE/FR would overlap), the ranking sits below."
    ),
    "未出现在地球上的国家仍可在国家榜与侧边栏筛选中找到。": (
        "Countries too small to appear on the globe are still in the ranking and the country filter."
    ),
    "各档代表（全周期）：": "One example per bin (full period): ",
    "该区域无销售记录": "No sales recorded in this area",

    # ---------- 帕累托 ----------
    "客户贡献帕累托": "Customer contribution (Pareto)",
    "按销售额百分位分桶 + 累计占比线；80% 参考线标出「关键少数」": (
        "Revenue deciles plus a cumulative share line; the 80% guide marks the vital few"
    ),
    "前 5% 客户贡献": "Top 5% customers bring",
    "进阶比较 · 分桶柱 + 累计线": "Advanced comparison · bucketed bars + cumulative line",
    "5,852 个客户直接画柱会糊成一片，按百分位分桶后才可读；累计线才能回答「前 x% 客户贡献多少」。": (
        "Plotting 5,852 customers directly becomes a smear; percentile buckets make it readable, and only "
        "the cumulative line answers “how much do the top x% bring”."
    ),
    "切点金额为累计口径；随筛选窗口重算，不是写死的快照。": (
        "Cut-off values are cumulative and recomputed with the window — not a hard-coded snapshot."
    ),
    " 客户": " customers",
    "前 ": "Top ",
    " 人，": " customers, ",
    " 的客户销售额，": " of customer sales, ",
    "贡献 ": "contributing ",

    # ---------- RFM ----------
    "RFM 客群结构": "RFM segment structure",
    "环形看占比，R×F 矩阵看二维关系；点环形或用下拉定位客群": (
        "The ring shows shares, the R×F matrix shows the two-dimensional picture; click the ring or use the dropdown"
    ),
    " 贡献": " contribute",
    "客群": "Segment",
    "比例 + 关联 · 环形图 / 热力矩阵": "Proportion + relation · ring / heatmap matrix",
    "环形讲结构（八类占比），矩阵讲二维关系（最近买但不常买的是谁）；单纯饼图给不出第二层信息。": (
        "The ring gives structure (eight segments), the matrix gives the second layer (who bought recently "
        "but rarely); a plain pie cannot."
    ),
    "R/F/M 各按分位打 1–5 分，4–5 分记为「高」，因此八类各约占 1/8。": (
        "R, F and M are each scored 1–5 by quantile, 4–5 counts as high, so the eight segments hold about 1/8 each."
    ),
    "定位客群（也可直接点击上方环形图）": "Locate a segment (or click the ring above)",
    " 天前": " days ago",
    "人数": "Customers",
    "人数占比": "Customer share",
    "平均最近购买": "Avg. recency",
    "贡献销售额": "Revenue",
    "销售额占比": "Revenue share",
    "平均消费": "Avg. spend",
    "平均订单数": "Avg. orders",
    "运营含义": "What it means",
    "八类客群的人数、贡献与画像": "Size, contribution and profile of the eight segments",
    "客群明细": "Segment detail",
    "」客户名单（按消费额 Top 50）": "” customer list (Top 50 by spend)",
    " 天": " days",
    "客户ID": "CustomerID",
    "最近购买": "Last purchase",
    "消费金额": "Spend",
    "距今": "Recency",

    # ---------- 品类 / 金额分布 ----------
    "品类结构": "Category structure",
    "11 个一级品类（关键词映射）+「其他」；条内标注份额": (
        "11 top-level categories (keyword mapping) plus “Other”; shares are labelled inside the bars"
    ),
    " 占比": " share",
    "第一品类": "Top category",
    "比较 + 比例 · 横向条形": "Comparison + proportion · horizontal bars",
    "品类是可排序类别，份额用文字标注比再画一个饼图更省版面；堆叠柱会把 12 个品类压成一条色带，难以比较。": (
        "Categories are rankable, so labelling shares beats a second pie; a stacked bar would squeeze 12 "
        "categories into one colour band."
    ),
    "映射表 data/category_map.csv 公开可评审；未命中归「其他」并公开占比。": (
        "The mapping table data/category_map.csv is public and reviewable; unmatched items fall into “Other”, shown openly."
    ),
    "订单金额分布": "Order value distribution",
    "对数直方图 + 箱线图；参考线为中位数与均值": "Log histogram plus box plot; reference lines at median and mean",
    "中位数": "Median",
    "分布型 · 对数直方 + 箱线": "Distribution · log histogram + box",
    "金额强右偏（偏度 48.2，最大 £168,470 vs 中位 £303），线性横轴会把 95% 的数据挤成一根柱；"
    "箱线补中位数与离群点。": (
        "Order value is heavily right-skewed (skew 48.2, max £168,470 vs median £303); a linear axis would "
        "squash 95% of the data into one bar, and the box plot adds median and outliers."
    ),
    " · 最大 ": " · max ",
    "；前 1% 订单贡献 ": "; the top 1% of orders bring ",
    " 销售额。": " of sales.",

    # ---------- 价格与销量 ----------
    "价格与销量的关系": "Price vs. sales volume",
    "每点一个 SKU；虚线为中位单价与中位销量，橙色菱形为销售额 Top 8": (
        "One dot per SKU; dashed lines are median price and median volume, orange diamonds are the Top 8 by revenue"
    ),
    " 个 SKU": " SKUs",
    "关联型 · 双对数散点": "Relational · log-log scatter",
    "两个连续变量看关系用散点；双对数同时处理长尾与近似弹性。这张图只留两个通道（单价、销量），"
    "退货率与销售额放进悬停，避免几千个点上叠色阶和大小。": (
        "Two continuous variables call for a scatter; log-log handles the long tail and reads as elasticity. "
        "Only two channels are used (price, volume) — return rate and revenue live on hover, so thousands of "
        "points are not stacked with colour scales and sizes."
    ),
    "相关系数只说明共变方向：单价越高的 SKU 卖得越少，不能解释成「涨价导致销量下降」。": (
        "The coefficient only states co-movement: pricier SKUs sell less — it does not prove that raising "
        "prices cuts volume."
    ),
    "便宜 · 走量": "Cheap · high volume",
    "贵 · 但仍走量": "Pricey · still moves",
    "便宜 · 却滞销": "Cheap · slow",
    "贵 · 且卖得少": "Pricey · slow",
    "便宜": "Cheap",
    "贵": "Pricey",

    # ---------- 商品引擎 / 下钻 ----------
    "商品引擎：销售额 Top 8": "Product engine: Top 8 by revenue",
    "排名条 + 退货率徽标；完整 Top 15 见下方表格": "Ranked bars with return-rate badges; full Top 15 in the table below",
    "Top 8 集中度": "Top 8 concentration",
    "比较型 · 排名条列表": "Comparative · ranked bar list",
    "SKU 名称长、条目多，排名 + 比例条比柱状图更适合阅读；右侧徽标提示退货率，避免「卖得多所以退得多」的误读。": (
        "SKU names are long and numerous, so a rank plus share bar reads better than a column chart; return-rate "
        "badges prevent the “sells a lot so returns a lot” misreading."
    ),
    "退货率 = 该 SKU 退货额 ÷ 其销售额；点击下方下拉可进入单品下钻。": (
        "Return rate = this SKU's returns ÷ its sales; use the dropdown below to drill into one SKU."
    ),
    "销售额 Top 15 SKU": "Top 15 SKUs by revenue",
    "退货率 = 该 SKU 退货额 ÷ 其销售额": "Return rate = SKU returns ÷ SKU sales",
    "商品": "Product",
    "编码": "Code",
    "销量": "Units",
    "均价": "Avg. price",
    "行数": "Rows",
    "单品下钻": "SKU drill-down",
    "选一个 SKU，看它在本窗口的走势、国家构成、退货与最近订单": (
        "Pick a SKU to see its trend, market mix, returns and latest orders in this window"
    ),
    "时间型 · 折线（辅助）": "Temporal · line (secondary)",
    "运营真正会动手的对象是具体 SKU；给一个「从榜单点进去看它的病史」的入口，比再画一张全局大图有用。": (
        "Operations act on individual SKUs; an entry point from the ranking into one product's history is more "
        "useful than another global chart."
    ),
    "选择商品（按销售额 Top 40）": "Choose a SKU (Top 40 by revenue)",
    "</h4><span>品类：": "</h4><span>Category: ",
    "品类：": "Category: ",
    " · 首次销售 ": " · first sold ",
    " · 最后销售 ": " · last sold ",
    "该 SKU 销售额": "SKU sales",
    "排名 ": "Rank ",
    "，占窗口 ": ", ",
    "销量 / 订单": "Units / orders",
    " 位客户": " customers",
    " 单 · ": " orders · ",
    "加权均价": "Weighted avg. price",
    "该 SKU 退货率": "SKU return rate",
    "市场构成": "Market mix",
    "当前筛选窗口": "Current filter window",
    "最新 6 笔": "Latest 6",
    "最近订单": "Recent orders",
    "发票": "Invoice",
    "数量": "Qty",
    "时间": "Time",
    "金额": "Amount",
    "经营解读：该 SKU 在窗口内贡献 ": "Read-out: this SKU brings ",
    " 位客户，退货率 ": " customers with a return rate of ",
    " 单、": " orders, ",
    "；销售额排名 ": "; revenue rank ",
    "退货率偏高，建议先查该商品的包装与描述页。": (
        "Return rate is high — check the packaging and the product page first."
    ),
    "退货率处于可接受区间，可作为重点补货对象。": (
        "Return rate is acceptable; a good candidate for priority restocking."
    ),

    # ---------- 商品语义 ----------
    "商品语义": "Product semantics",
    "从商品描述分词，按覆盖的销售额加权；回答「这家店到底在卖什么」": (
        "Tokenised from descriptions, weighted by the sales they cover — what this shop actually sells"
    ),
    "主题词": "Theme words",
    "第一主题词 · ": "Top theme · ",
    "文本型 · 关键词标签": "Textual · keyword tags",
    "11 个品类是人工映射的桶，答不了「卖什么」；从描述里抽词能让数据自己说话，也解释了为什么装饰与餐具占大头。": (
        "The 11 categories are hand-made buckets and cannot answer “what do you sell”; words drawn from the "
        "descriptions let the data speak and explain why decoration and tableware dominate."
    ),
    "规则分词 + 停用词表（未做词形还原）；词义按词表译成中文，悬停可看原英文词。"
    "颜色词仍会靠前，因为颜色确实是这家店的核心卖点。": (
        "Rule-based tokenising with a stop-word list (no lemmatisation); terms are translated for display and "
        "hover shows the original English word. Colour words stay near the top — colour really is the selling point."
    ),

    # ---------- 退货诊断 ----------
    "退货额 ÷ 销售额": "Returns ÷ sales",
    " 行退货明细": " return lines",
    "涉及订单": "Orders affected",
    "取消单（InvoiceNo 以 C 开头）": "Cancellations (InvoiceNo starting with C)",
    "退货异常定位": "Where returns spike",
    "月 × 国家退货率热力图；点格子可下钻该国该月的退货明细": (
        "Month × country return-rate heatmap; click a cell for that country-month's return lines"
    ),
    "窗口退货率": "Window return rate",
    "进阶关联 · 热力图": "Advanced relation · heatmap",
    "两个维度交叉 + 连续值，热力图能一眼定位异常格；折线图在 8 条国家线交叉时会变成「意大利面」。": (
        "Two dimensions plus a continuous value: a heatmap locates outliers at a glance, while eight country "
        "lines would turn into spaghetti."
    ),
    "小基数市场（当月销售额过低）不计算比率，色阶上限取 95 分位，避免假异常。"
    "退货没有原订单号，只能做集合口径归因。": (
        "Low-volume markets (tiny monthly sales) get no ratio, and the colour scale is capped at the 95th "
        "percentile to avoid fake outliers. Returns carry no original invoice, so attribution is set-based."
    ),
    "</b>，下方为该国该月的退货明细（": "</b> — return lines for that country and month (",
    " 行）。": " lines).",
    "已选中：": "Selected: ",
    "退货金额 Top 15 SKU": "Top 15 SKUs by returned amount",
    "该月 × 该国": "that month × country",

    # ---------- 结论 / 行动建议 ----------
    "客户分层运营": "Segment-based CRM",
    "把「重要挽留 + 重要保持」导出成召回名单，30/60/90 天阶梯触达；前 10% 客户配专属对接。": (
        "Export Key At-Risk and Key Retain as a win-back list, touched in 30/60/90-day steps; the top 10% of "
        "customers get a dedicated contact."
    ),
    "峰值集中在 Q4，按峰值月的品类结构提前 6–8 周备货，优先保障厨房与餐具、家居装饰。": (
        "Peaks sit in Q4 — stock 6–8 weeks ahead using the peak month's category mix, prioritising kitchen and "
        "tableware plus home decoration."
    ),
    "旺季提前备货": "Stock up before peak",
    "先复核热力图上颜色最深的「月份 × 国家」格对应的商品页与包装，再考虑收紧退换政策。": (
        "Review the darkest month × country cells against product pages and packaging before tightening the "
        "returns policy."
    ),
    "退货先查市场": "Check markets before policy",
    "单价与销量负相关是共变关系；调价前做同品类对照测试，不直接外推。": (
        "The negative price-volume link is co-movement; run an in-category A/B test before repricing, do not extrapolate."
    ),
    "定价看弹性": "Price on elasticity",
    "把图表，翻译成下一步。": "Turning charts into next steps.",
    "以下判断随日期、国家、品类筛选重新计算，不是写死的结论；它们是运营讨论的起点，而不是终点。": (
        "These judgements recompute with date, country and category filters — not hard-coded. They are a "
        "starting point for discussion, not the end."
    ),
    "口径说明与已知局限": "Method and known limits",
    "点筛选卡右上角「口径说明」可看四页完整说明": "The “Method notes” button at the top right of the filter card opens four pages",

    # ---------- 方法条 / 页脚 ----------
    "清洗漏斗（106.7 万行 → 有效销售明细）": "Cleaning funnel (1.067M rows → valid sales)",
    "剔除行数": "Removed rows",
    "剩余行数": "Remaining rows",
    "步骤": "Step",
    "说明": "Note",
    "数据源：": "Source: ",
    "；原始 ": "; raw ",
    " 行，": " rows, ",
    "从 106.7 万行原始交易，到 102.4 万行有效销售明细。": (
        "From 1.067M raw transactions to 1.024M valid sales lines."
    ),
    "数据源为 UCI Online Retail II 官方双工作表；完成去重、非商品行剔除、零价与取消单拆分、"
    "品类关键词映射、RFM 分层与质量审计。所有图表由 pandas 聚合、plotly 渲染，"
    "同一套分析与图表代码同时驱动在线仪表板与离线静态报告。": (
        "Built on both sheets of the official UCI Online Retail II set: de-duplication, non-product rows removed, "
        "zero-price and cancellation split, keyword category mapping, RFM segmentation and a quality audit. "
        "Charts are pandas aggregations rendered with plotly, and the same code drives the live dashboard and "
        "the offline report."
    ),
    "数据源为 UCI Online Retail II 官方双工作表；完成去重、非商品行剔除、零价与取消单拆分、"
    "品类关键词映射、RFM 分层与质量审计。所有图表由 pandas 聚合、plotly 渲染，"
    "同一套分析与图表代码同时驱动在线仪表板与本离线报告。":
        "Both official UCI Online Retail II sheets: de-duplication, non-product rows removed, "
        "zero-price and cancellation split, keyword category mapping, RFM segmentation and a "
        "quality audit. Charts are pandas aggregations rendered with plotly, and the same code "
        "drives the live dashboard and this offline report.",
    # 中文标点：片断替换后常留下「。」这类全角标点，英文界面顺手换掉
    "。": ". ",
    "，": ", ",
    "；": "; ",
    "：": ": ",
    "数据覆盖": "Coverage",
    "11 图 · 5 维": "11 charts · 5 dimensions",
    "分析维度": "Dimensions",
    "技术栈": "Stack",
    "数据：UCI Machine Learning Repository #502 Online Retail II（CC BY 4.0）· 代码：MIT": (
        "Data: UCI Machine Learning Repository #502 Online Retail II (CC BY 4.0) · Code: MIT"
    ),
    "本地运行 · 筛选状态写入 URL，可复现": "Runs locally · filter state in the URL, reproducible",

    # ---------- 口径弹窗 ----------
    "数据口径 · 字段 · 清洗 · 指标": "Data, fields, cleaning, metrics",
    "把「数据从哪来、怎么洗、指标怎么算」做成四页可查的弹窗，答辩时直接点开。": (
        "Four browsable pages on where the data comes from, how it is cleaned and how metrics are defined."
    ),
    "① 数据源": "① Source",
    "② 字段字典": "② Field dictionary",
    "③ 清洗步骤": "③ Cleaning steps",
    "④ 指标定义": "④ Metric definitions",
    "- 原始行数：": "- Raw rows: ",
    "- 时间范围：": "- Date range: ",
    "- 下载地址：": "- Download: ",
    "UCI 官方静态地址": "official UCI static URL",
    "- 许可：CC BY 4.0，可公开复现；脚本 `scripts/fetch_data.py` 一键下载并校验 sha256": (
        "- Licence: CC BY 4.0, publicly reproducible; `scripts/fetch_data.py` downloads and verifies sha256"
    ),
    "这是英国在线礼品零售商的真实发票流水，属于 B2B 批发为主的小商品生意。": (
        "Real invoice records from a UK online gift retailer — a small-goods business dominated by B2B wholesale."
    ),
    "6 位数字；以 C 开头表示取消/退货单": "Six digits; a leading C means a cancellation/return",
    "订单号": "Invoice",
    "5 位字母数字，POST/M/DOT 等为邮费与人工调整": "Five alphanumerics; POST/M/DOT are postage and manual adjustments",
    "商品编码": "StockCode",
    "商品描述": "Description",
    "自由文本，存在纯数字脏值，已统一转字符串": "Free text; pure-digit noise is cast to string",
    "退货行为负数；非取消单的负数量为零价库存调整": (
        "Negative for returns; negative quantities outside cancellations are zero-price stock adjustments"
    ),
    "开票时间": "InvoiceDate",
    "精确到分钟，用于日/周/月与小时维度": "Minute-level, used for day/week/month and hourly views",
    "单价": "Price",
    "英镑；存在 0 与负值，属坏账与调整": "GBP; zeros and negatives are bad debt and adjustments",
    "客户号": "CustomerID",
    "缺失率约 22.8%，对应匿名交易": "About 22.8% missing, i.e. anonymous transactions",
    "43 个国家/地区，英国占绝对多数": "43 countries/regions, the UK dominates",
    "国家": "Country",
    "字段": "Field",
    "含义": "Meaning",
    "剔除": "Removed",
    "剩余": "Remaining",
    "理由": "Reason",
    "品类关键词命中率 ": "Category keyword match rate ",
    "，未命中归入「其他」；映射表见 data/category_map.csv，可逐条评审。": (
        "; unmatched items go to “Other”. The mapping lives in data/category_map.csv and is reviewable line by line."
    ),
    "所有指标都由当前筛选窗口实时重算，切换筛选后数字会同步变化。": (
        "Every metric recomputes for the current window; numbers follow the filters."
    ),

    # ---------- 图表内部 ----------
    "当前筛选条件下没有数据": "No data under the current filters",
    "3 月移动平均": "3-period moving average",
    "移动平均": "Moving average",
    "实线=销售额，橙线=订单数（右轴）": "Solid = sales, orange = orders (right axis)",
    "月度销售额与订单量": "Monthly sales and orders",
    "条形右侧数字为该国家销售额占比；点击条形可下钻": (
        "The figure beside each bar is its sales share; click a bar to drill down"
    ),
    "其他": "Other",
    "一级品类销售额": "Sales by top-level category",
    "品类由商品描述关键词映射，未命中归入「其他」": "Categories come from description keywords; unmatched items go to “Other”",
    "订单金额（对数刻度，": "Order value (log scale, ",
    "订单金额分布（长尾结构）": "Order value distribution (long tail)",
    "绿=中位数，红=均值；横轴为对数刻度": "Green = median, red = mean; x-axis is logarithmic",
    "全部 SKU（": "All SKUs (",
    "销售额 Top 8": "Top 8 by revenue",
    "趋势线": "Trend line",
    "SKU 平均单价（对数刻度，": "SKU average price (log scale, ",
    "销量（对数刻度，件）": "Units sold (log scale)",
    " × 中位销量 ": " × median volume ",
    " 件；橙色菱形=销售额 Top 8": " units; orange diamonds = Top 8 by revenue",
    "中位单价 ": "median price ",
    " 个 SKU，负相关）· ": " SKUs, negative correlation) · ",
    "R 分 %{x} · F 分 %{y}<br>客户 %{z:,} 人<extra></extra>": (
        "R score %{x} · F score %{y}<br>Customers %{z:,}<extra></extra>"
    ),
    "R 分（越大越近，5=最近买过）": "R score (higher = more recent, 5 = bought recently)",
    "F 分（5=下单最多）": "F score (5 = most orders)",
    "左：八类客群占比；右：R 分 × F 分分布": "Left: segment shares; right: R × F distribution",
    "该百分位客户销售额": "Sales of customers in this percentile",
    "累计销售额占比": "Cumulative sales share",
    "80% 参考线": "80% guide",
    "柱子按客户百分位分桶；虚线=累计 80% 参考线": "Bars are customer percentiles; dashed line = cumulative 80% guide",
    " 的客户销售额": " of customer sales",
    "前 10% 客户贡献 ": "Top 10% of customers bring ",
    "客户累计占比（%，按销售额降序）": "Cumulative customer share (%, sorted by sales)",
    "累计占比（%）": "Cumulative share (%)",
    "当前筛选下退货样本不足，无法计算退货率": "Too few returns in this window to compute a rate",
    "月份": "Month",
    "月 × 国家退货率": "Return rate by month × country",
    "「—」=该国当月销售额低于 £5,000，样本不足不计算；色阶上限取 95 分位": (
        "“—” = that country sold under £5,000 that month, too small to rate; colour scale capped at the 95th percentile"
    ),
    "全球销售分布": "Global sales distribution",
    "3D 地球：国家按 6 档紫罗兰深浅填色；拖动可旋转，Ctrl + 滚轮缩放": (
        "3D globe: countries shaded in six violet steps; drag to rotate, Ctrl + wheel to zoom"
    ),
    "周内销售额分布：用于排班与投放节奏。": "Weekday sales distribution: staffing and campaign rhythm.",
    "周内销售额分布": "Sales by weekday",
    "数字为该天占全周销售额的比重": "Figures are each day's share of the week's sales",
    "小时": "Hour",
    "日": "Day",
    "日期（日）": "Date (day)",
    "时段（小时）": "Hour of day",
    "周": "Week",
    "周起始日": "Week starting",
    "月": "Month",
    " 覆盖 ": " covers ",
    "按": "By ",
    "汇总；实线=销售额，橙线=订单数（右轴）": " aggregate; solid = sales, orange = orders (right axis)",
    "度趋势": " trend",
    "销售额与订单量的": "Sales and orders — ",
    "当前筛选下没有可用于时段分析的数据": "No data for time-of-day analysis under these filters",
    "格子=该时段订单数；颜色越深越忙": "Cell = orders in that slot; deeper colour means busier",
    "峰值 ": "Peak ",
    "；周末仅占 ": "; weekends only ",
    "周内 × 小时的成交密度": "Order density by weekday × hour",
    "当前筛选下没有足够的商品描述": "Not enough product descriptions in this window",
    "）<br>覆盖销售额 ": ")<br>Sales covered ",
    " 个 SKU<extra></extra>": " SKUs<extra></extra>",
    "商品语义：这家店在卖什么": "Product semantics: what this shop sells",
    "字号/颜色=该词覆盖的销售额；词按 SKU 去重后累加": (
        "Size and colour = sales the word covers; words are de-duplicated per SKU then summed"
    ),
    "该商品在当前窗口没有销售记录": "This SKU has no sales in the window",
    "该商品的销售额走势": "Sales trend for this SKU",
    "当前筛选下没有可落到地球上的市场": "No market in this window can be placed on the globe",
    "周内销售额分布：用于排班与投放节奏": "Weekday sales distribution: staffing and campaign rhythm",

    # ---------- 页面零碎 ----------
    "期": "Period",
    "窗口": "Window",
    "当前观察": "Now viewing",
    "行动建议": "Suggested actions",
    "另有 ": "A further ",
    " 销售额来自匿名客户": " of sales come from anonymous customers",
    "均值 ": "mean ",
    "大额单": "big orders",
    "已剔除": "excluded",
    "保留": "kept",
    "全部 ": "All ",
    " 个": "",
    "汇总": " total",
    "品类": "Category",
    "客群贡献": "Segment share",
    "占比": "Share",
    "每个点 = 1 个 SKU": "One dot = one SKU",
    "中位线": "Median line",
    "退": "R",
    "订单": "Orders",
    "客户": "Customers",
    "国家": "Country",
    "商品": "Product",
    "金额": "Amount",
    "时间": "Time",
    "单价": "Price",
    "销量": "Units",
    "退货": "Returns",
    "销售": "Sales",
    "月份": "Month",
    "时段": "Hour",
    "周内": "Weekday",
    "件数": "Units",

    # ---------- 图表悬停模板（整串命中，避免被切碎） ----------
    "%{x}<br>销售额 ": "%{x}<br>Sales ",
    "%{x}<br>移动平均 ": "%{x}<br>Moving average ",
    "%{x}<br>订单 %{y:,.0f} 单<extra></extra>": "%{x}<br>Orders %{y:,.0f}<extra></extra>",
    "%{y} %{x}<br>订单 %{z:,.0f} 单<extra></extra>": "%{y} %{x}<br>Orders %{z:,.0f}<extra></extra>",
    "%{customdata:,.0f}<br>订单 %{y} 笔<extra></extra>": (
        "%{customdata:,.0f}<br>Orders %{y}<extra></extra>"
    ),
    "%{x:,.0f}<br>占比 %{customdata[0]:.1%}<br>订单 %{customdata[1]:,.0f} 单<br>客单价 ": (
        "%{x:,.0f}<br>Share %{customdata[0]:.1%}<br>Orders %{customdata[1]:,.0f}<br>Avg. order value "
    ),
    "%{x:,.0f}<br>占比 %{customdata[0]:.1%}<br>SKU %{customdata[1]:,.0f} 个<br>件单价 ": (
        "%{x:,.0f}<br>Share %{customdata[0]:.1%}<br>%{customdata[1]:,.0f} SKUs<br>Avg. unit price "
    ),
    "%{x:,.2f}<br>销量 %{y:,.0f} 件<br>销售额 ": "%{x:,.2f}<br>Units %{y:,.0f}<br>Sales ",
    "%{customdata[1]:,.0f}<br>订单 %{customdata[2]:,.0f} 单<br>退货率 %{customdata[3]:.1%}<extra></extra>": (
        "%{customdata[1]:,.0f}<br>Orders %{customdata[2]:,.0f}<br>Return rate %{customdata[3]:.1%}<extra></extra>"
    ),
    "%{customdata[0]:,.0f}<br>退货率 %{customdata[1]:.1%}<extra></extra>": (
        "%{customdata[0]:,.0f}<br>Return rate %{customdata[1]:.1%}<extra></extra>"
    ),
    "<b>%{label}</b><br>客户 %{value:,} 人<br>占全部客户 %{percent}<extra></extra>": (
        "<b>%{label}</b><br>%{value:,} customers<br>%{percent} of all customers<extra></extra>"
    ),
    "R 分 %{x} · F 分 %{y}<br>客户 %{z:,} 人<extra></extra>": (
        "R score %{x} · F score %{y}<br>%{z:,} customers<extra></extra>"
    ),
    "客户第 %{x} 百分位<br>销售额 ": "Customer percentile %{x}<br>Sales ",
    "前 %{x}% 客户<br>累计贡献 %{y:.1f}%<extra></extra>": (
        "Top %{x}% of customers<br>cumulative %{y:.1f}%<extra></extra>"
    ),
    "<b>%{y}</b> · %{customdata}<br>退货率 %{z:.1f}%<extra></extra>": (
        "<b>%{y}</b> · %{customdata}<br>Return rate %{z:.1f}%<extra></extra>"
    ),
    "<b>%{y}</b> · %{customdata[0]}<br>退货率 %{customdata[1]}<extra></extra>": (
        "<b>%{y}</b> · %{customdata[0]}<br>Return rate %{customdata[1]}<extra></extra>"
    ),
    "%{customdata[1]:,.0f}<br>占比 %{customdata[2]:.2%}<extra></extra>": (
        "%{customdata[1]:,.0f}<br>Share %{customdata[2]:.2%}<extra></extra>"
    ),
    "）<br>覆盖销售额 ": ")<br>Sales covered ",
    " 个 SKU<extra></extra>": " SKUs<extra></extra>",
    "<b>%{customdata[3]}</b><br>销售额 ": "<b>%{customdata[3]}</b><br>Sales ",
    "<b>%{customdata[0]}</b><br>均价 ": "<b>%{customdata[0]}</b><br>Avg. price ",
    "<b>%{text}</b><br>均价 ": "<b>%{text}</b><br>Avg. price ",
    "<b>%{y}</b><br>销售额 ": "<b>%{y}</b><br>Sales ",
    "</b><br>有 ID 客户": "</b><br>customers with ID",
    "箱线（对数轴）<extra></extra>": "Box plot (log axis)<extra></extra>",
    " 仅 ": " only ",
    " 天": " days",
    " 单": "",
    " 笔": "",
    " 件": "",
    " 人": "",

    # ---------- 长篇口径说明（整块命中） ----------
    "\n- **销售额**：有效销售行的 `Quantity × UnitPrice` 之和，不含取消单与零价行。\n"
    "- **订单数**：`InvoiceNo` 去重计数；**客单价** = 销售额 ÷ 订单数。\n"
    "- **退货率**：退货额 ÷ 销售额（金额口径，不用行数）。\n"
    "- **复购率**：窗口内下单 ≥2 次的客户 ÷ 有 ID 客户数。\n"
    "- **RFM**：R=距快照日天数、F=订单数、M=销售额，各按分位打 1–5 分，4–5 分记为高。\n"
    "- **帕累托**：客户按销售额降序累计，报 1%/5%/10%/20% 切点的营收占比。\n"
    "- **时间粒度**：窗口 ≤31 天按日、≤210 天按周、更长按月；首尾覆盖不足的桶会标注。\n"
    "- **相关性**：SKU 层面单价与销量的 Spearman 秩相关，只报共变方向，不做因果解释。\n"
    "            ": (
        "\n- **Sales**: sum of `Quantity × UnitPrice` on valid sales lines, excluding cancellations and zero-price rows.\n"
        "- **Orders**: distinct `InvoiceNo`; **average order value** = sales ÷ orders.\n"
        "- **Return rate**: returned amount ÷ sales (by value, not by row count).\n"
        "- **Repeat rate**: customers with ≥2 orders in the window ÷ customers with an ID.\n"
        "- **RFM**: R = days since snapshot, F = orders, M = sales; each scored 1–5 by quantile, 4–5 counts as high.\n"
        "- **Pareto**: customers sorted by sales, reporting revenue share at the 1%/5%/10%/20% cut-offs.\n"
        "- **Time grain**: windows ≤31 days daily, ≤210 weekly, longer monthly; edge buckets with partial coverage are flagged.\n"
        "- **Correlation**: SKU-level Spearman rank correlation between price and units — direction only, no causal claim.\n"
        "            "
    ),
    "\n- **有效销售口径**：`Quantity > 0` 且 `UnitPrice > 0` 且 `InvoiceNo` 不以 `C` 开头；\n"
    "  非商品行（邮费 POST、手工调整 M、坏账 B、样品等）已剔除。\n"
    "- **退货口径**：`InvoiceNo` 以 `C` 开头的取消单，退货额 = `|Quantity| × UnitPrice`；\n"
    "  本数据中非取消单的负数量行全部为零价库存调整，不构成有金额的退货。\n"
    "- **客户口径**：`CustomerID` 缺失 ": (
        "\n- **Valid sales**: `Quantity > 0`, `UnitPrice > 0` and `InvoiceNo` not starting with `C`; "
        "non-product rows (postage POST, manual adjustments M, bad debt B, samples) are removed.\n"
        "- **Returns**: cancellations whose `InvoiceNo` starts with `C`, returned amount = `|Quantity| × UnitPrice`; "
        "negative quantities outside cancellations are all zero-price stock adjustments and carry no money.\n"
        "- **Customers**: `CustomerID` missing "
    ),
    "，\n  金额类指标保留、客户类指标排除；不做任何插补。\n"
    "- **RFM**：R = 距快照日天数，F = 订单数，M = 销售额，各按分位打 1–5 分，\n"
    "  4–5 分记为「高」，因此八类客群各约占 1/8。\n"
    "- **局限**：单一 B2B 零售商样本、无成本与毛利、无流量与曝光（算不出转化率）、\n"
    "  退货无原订单号（无法做同单归因），结论不外推到一般电商。\n"
    "            ": (
        ", value metrics keep those rows while customer metrics drop them; no imputation is done.\n"
        "- **RFM**: R = days since snapshot, F = orders, M = sales, each scored 1–5 by quantile, "
        "4–5 counts as high, so the eight segments hold roughly 1/8 each.\n"
        "- **Limits**: one B2B retailer, no cost or margin, no traffic or impressions (so no conversion rate), "
        "returns carry no original invoice (no same-order attribution) — findings do not generalise to e-commerce at large.\n"
        "            "
    ),
    "剔除整单金额 ≥ ": "Orders of ",
    " 的订单（P99.9，共 ": " and above are excluded (P99.9, ",
    " 单，占销售额 ": " orders, ",
    "金额约 ": "about ",
    "单价与销量的关系": "Price vs. sales volume",
    "全部品类": "All categories",

    # ---------- RFM 客群运营含义（表里"运营含义"列的取值） ----------
    "近期买、买得频、金额高：优先维护，专属对接": "Recent, frequent, high value: protect first with a dedicated contact",
    "曾经高价值但近期冷淡：重点召回，别等流失": "Once high value, now cooling: win back before they churn",
    "近期活跃但频次不高：有提升空间，做连带销售": "Recently active but infrequent: room to grow, cross-sell",
    "金额高但很久没来：流失预警，定向让利": "High value but long absent: churn warning, targeted offers",
    "近期活跃、频次高但金额低：提客单价": "Recent and frequent but low value: raise the order size",
    "频次高、金额低且久未下单：低成本触达": "Frequent, low value, long absent: reach out cheaply",
    "近期来过、频次与金额都低：培育期": "Came recently, low frequency and value: still nurturing",
    "三项皆低：基本流失，控制投入": "Low on all three: effectively churned, keep spend low",

    # ---------- 星期与标点 ----------
    "周一": "Monday",
    "周二": "Tuesday",
    "周三": "Wednesday",
    "周四": "Thursday",
    "周五": "Friday",
    "周六": "Saturday",
    "周日": "Sunday",
    "周天": "Sunday",
    "、": ", ",
    "（": " (",
    "）": ")",
}

# 国家、品类、客群的中文名直接复用各自对照表，避免三处维护
for _zh, _en in {v: k for k, v in COUNTRY_ZH.items()}.items():
    EN_TEXT.setdefault(_zh, _en)
for _zh, _en in CATEGORY_EN.items():
    EN_TEXT.setdefault(_zh, _en)
for _zh, _en in SEGMENT_EN.items():
    EN_TEXT.setdefault(_zh, _en)

# ============================================================ 离线报告专用词条
# 报告里的句子比仪表板长（卡片副标题、方法说明、漏斗理由），集中放这里：
# 整句命中优先，长句不会被片断替换拆成中英混排。
EN_TEXT.update({
    "电商销售与用户行为洞察": "E-commerce Sales & User Behaviour Insights",
    "RETAIL INSIGHT · 经营简报": "RETAIL INSIGHT · BUSINESS BRIEF",
    "电商销售与用户行为洞察 · 离线报告": "E-commerce Sales & User Behaviour Insights · Offline Report",
    "把 106.7 万行真实交易，<br><em>拆成能行动的经营信号。</em>":
        "Turning 1.067M real transactions<br><em>into signals you can act on.</em>",
    "一家英国线上礼品批发商的 25 个月发票流水：谁在贡献营收、什么时候卖得动、"
    "什么在漏水、谁快走了。这里不堆图表，每张图只回答一个问题。":
        "25 months of invoices from a UK online gift wholesaler: who brings the revenue, "
        "when things sell, where money leaks, who is drifting away. No chart pile-up — "
        "each chart answers one question.",
    "有效销售行": "valid sales lines",
    "可识别客户": "identified customers",
    "市场 / 国家": "markets / countries",
    "在售 SKU": "active SKUs",
    "£ · 有效销售口径": "£ · valid-sales basis",
    "当前观察": "OBSERVATION WINDOW",
    "窗口": "Window",
    "国家": "Country",
    "品类": "Category",
    "大额单": "Large orders",
    "保留": "Kept",
    "形态": "Form",
    "全部品类": "All categories",
    "离线快照（不含交互筛选）": "Offline snapshot (no interactive filters)",
    "退货率 = 退货额 ÷ 销售额，越低越好；客户类指标只统计有 CustomerID 的交易。":
        "Return rate = returns ÷ sales, lower is better; customer metrics count only rows "
        "with a CustomerID.",
    "把图表，翻译成下一步。": "Turning charts into next steps.",
    "以下判断由本窗口数据实时计算，数字可在在线仪表板中逐项复算；"
    "它们是运营讨论的起点，而不是终点。":
        "These judgements recompute from the window — they are a starting point for "
        "discussion, not the end.",
    "行动建议": "Suggested actions",
    "客户分层运营": "Segment-based CRM",
    "旺季提前备货": "Stock up before peak",
    "退货先查市场": "Check markets before policy",
    "定价看弹性": "Price on elasticity",
    "把「重要挽留 + 重要保持」导出成召回名单，30/60/90 天阶梯触达；前 10% 客户配专属对接。":
        "Export Key At-Risk + Key Retain as a win-back list, touched in 30/60/90-day steps; "
        "the top 10% of customers get a dedicated contact.",
    "峰值集中在 Q4，按峰值月的品类结构提前 6–8 周备货，优先保障厨房与餐具、家居装饰。":
        "Peaks sit in Q4 — stock 6–8 weeks ahead using the peak month's category mix, "
        "prioritising kitchen and tableware plus home decoration.",
    "先复核热力图上颜色最深的「月份 × 国家」格对应的商品页与包装，再考虑收紧退换政策。":
        "Review the darkest month × country cells against product pages and packaging before "
        "tightening the returns policy.",
    "单价与销量负相关是共变关系；调价前做同品类对照测试，不直接外推。":
        "The negative price–volume link is co-movement; run an in-category A/B test before "
        "repricing, do not extrapolate.",
    # ---------------- 图表卡：副标题 / 说明 / 脚注
    "销售额（面积）与订单数（橙线，右轴）；窗口变短自动切到更细的粒度":
        "Sales (area) and orders (orange line, right axis); shorter windows switch to a finer grain",
    "时间是连续量，用折线表达趋势与拐点；销售额与订单数量纲差 3 个数量级，必须双轴。"
    "窗口 ≤31 天按日、≤210 天按周、更长按月；首尾覆盖不足的桶用虚点线标注。":
        "Time is continuous, so a line carries trend and turning points; sales and order counts "
        "differ by three orders of magnitude, so they need two axes. ≤31 days by day, ≤210 by "
        "week, longer by month; buckets with partial coverage are drawn dotted.",
    "Top 10 国家 / 地区；条形数字为该国销售额占比":
        "Top 10 countries / regions; the number on each bar is that market's share of sales",
    "国家名较长、只比大小，横向条形的长度编码最准确；"
    "英国占比过高，饼图会退化成一个整圆加一圈细线。":
        "Country names are long and only their size matters, so horizontal length is the most "
        "accurate encoding; the UK share is so high that a pie would collapse into one slice.",
    "英国本土占比": "UK home-market share",
    "单一市场依赖是本作品最重要的风险结论：海外长尾合计不足 15%。":
        "Single-market dependence is the headline risk here: the overseas long tail adds up to "
        "less than 15%.",
    "在线版可点击条形下钻该国；离线报告为固定快照。":
        "In the live dashboard a bar can be clicked to drill into that country; the offline "
        "report is a fixed snapshot.",
    "7 天 × 14 个营业时段的订单数；白色圆环是峰值格":
        "Orders across 7 days × 14 business hours; the white ring marks the peak cell",
    "两个离散维度交叉 + 计数型指标，热力图最紧凑；"
    "格子太小放不下数字，所以只在峰值格画圆环，数值进副标题与悬停。":
        "Two discrete dimensions crossed with a count — a heatmap is the most compact form; "
        "cells are too small for numbers, so only the peak cell gets a ring.",
    "11 个一级品类（关键词映射）+「其他」；条内标注份额":
        "11 top-level categories (keyword mapping) plus \u201cOther\u201d; shares are labelled inside the bars",
    "品类是可排序类别，份额用文字标注比再画一个饼图更省版面；"
    "堆叠柱会把 12 个品类压成一条色带，难以比较。":
        "Categories are sortable classes, so labelling shares beats another pie; a stacked bar "
        "would compress 12 categories into one colour band.",
    "映射表 data/category_map.csv 公开可评审；未命中归「其他」并公开占比。":
        "The mapping table data/category_map.csv is public and reviewable; unmatched items go to "
        "\u201cOther\u201d with the share shown openly.",
    "对数直方图 + 箱线图；参考线为中位数与均值":
        "Log histogram plus box plot; reference lines mark median and mean",
    "金额强右偏（最大 £168,470 vs 中位 £303），线性横轴会把 95% 的数据挤成一根柱；"
    "箱线补中位数与离群点。":
        "Amounts are strongly right-skewed (max £168,470 vs median £303) — a linear axis squeezes "
        "95% of rows into a single bar; the box plot adds median and outliers.",
    "每点一个 SKU；虚线为中位单价与中位销量，橙色菱形为销售额 Top 8":
        "One dot per SKU; dashed lines are median price and median volume, orange diamonds are "
        "the Top 8 by revenue",
    "两个连续变量看关系用散点；双对数同时处理长尾与近似弹性。"
    "这张图只留两个通道（单价、销量），退货率与销售额放进悬停，避免几千个点上叠色阶和大小。":
        "Two continuous variables call for a scatter; log axes handle the long tail and "
        "approximate elasticity. Only price and units stay visible — return rate and revenue live "
        "in the hover, so thousands of points do not stack colour and size.",
    "相关系数只说明共变方向：单价越高的 SKU 卖得越少，不能解释成「涨价导致销量下降」。":
        "The coefficient only states co-movement: pricier SKUs sell fewer units — it does not "
        "prove that raising prices cuts volume.",
    "每个点 = 1 个 SKU": "One dot = one SKU",
    "销售额 Top 8": "Top 8 by revenue",
    "趋势线": "Trend line",
    "中位线": "Median line",
    "按销售额百分位分桶 + 累计占比线；80% 参考线标出「关键少数」":
        "Buckets by sales percentile plus a cumulative share line; the 80% guide marks the vital few",
    "数千个客户直接画柱会糊成一片，按百分位分桶后才可读；累计线才能回答「前 x% 客户贡献多少」。":
        "Thousands of customers as bars is mush; percentile buckets make it readable, and only "
        "the cumulative line answers \u201chow much do the top x% contribute\u201d.",
    "切点金额为累计口径；随筛选窗口重算，不是写死的快照。":
        "Cut-off values are cumulative and recomputed with the window — not a hard-coded snapshot.",
    "环形看占比，R×F 矩阵看二维关系": "The ring shows shares, the R×F matrix the 2-D picture",
    "环形讲结构（八类占比），矩阵讲二维关系（最近买但不常买的是谁）；单纯饼图给不出第二层信息。":
        "The ring tells structure (eight segments), the matrix the relationship (recent but "
        "infrequent buyers); a plain pie gives no second layer.",
    "月 × 国家退货率热力图；样本不足的格子显示「—」":
        "Month × country return-rate heatmap; thin cells show \u201c—\u201d",
    "小基数市场（当月销售额过低）不计算比率，色阶上限取 95 分位，避免假异常。"
    "退货没有原订单号，只能做集合口径归因。":
        "Thin months (sales too low that month) get no ratio and the colour cap sits at the 95th "
        "percentile, so false alarms do not appear. Returns carry no original invoice, so "
        "attribution stays set-based.",
    "排名条 + 退货率徽标；完整 Top 15 见下方表格":
        "Ranked bars with return-rate badges; the full Top 15 is in the table below",
    "SKU 名称长、条目多，排名 + 比例条比柱状图更适合阅读；"
    "右侧徽标提示退货率，避免「卖得多所以退得多」的误读。":
        "SKU names are long and there are many of them, so rank + share bars read better than a "
        "bar chart; badges flag the return rate, guarding against \u201csells a lot, returns a lot\u201d.",
    "退货率 = 该 SKU 退货额 ÷ 其销售额；在线版可下钻单个 SKU 的走势与最近订单。":
        "Return rate = that SKU's returns ÷ its sales; the live dashboard drills into one SKU's "
        "trend and latest orders.",
    "从商品描述分词，按覆盖的销售额加权；回答「这家店到底在卖什么」":
        "Tokenised from descriptions, weighted by the sales they cover — what this shop actually sells",
    "11 个品类是人工映射的桶，答不了「卖什么」；从描述里抽词能让数据自己说话，"
    "也解释了为什么装饰与餐具占大头。":
        "The 11 categories are hand-made buckets and cannot answer \u201cwhat does it sell\u201d; words "
        "pulled from descriptions let the data speak, and explain why decoration and tableware "
        "dominate.",
    "规则分词 + 停用词表（未做词形还原）；颜色词仍会靠前，因为颜色确实是这家店的核心卖点。":
        "Rule-based tokenising with a stop-word list (no lemmatisation); colour words stay near "
        "the top — colour really is the selling point.",
    "球面热力图：国家按 6 档紫罗兰深浅填色，档位不随筛选变；"
    "可拖动旋转查看任意半球，图下按金额列出 Top 10 国家":
        "Spherical heatmap: countries shaded in six violet steps, bins fixed across filters; "
        "drag to rotate, hover for values. Top 10 markets are listed below.",
    "平面地图只能涂色、不能转；这里保留 3D 可旋转，但去掉「高度」这个通道，"
    "直接用颜色铺满国家轮廓——近处的国家不会被柱子挡住，读起来就是一张世界热力图。"
    "球面上不写字（英/爱/荷/德/法挤成一片会互相压字），国家名单放在图下。":
        "A flat map can be shaded but not turned; this keeps the 3D sphere yet drops the height "
        "channel and paints country outlines directly — nearby countries are not hidden behind "
        "bars, so matte continents read like a world heatmap. Labels stay off the sphere (UK, "
        "IE, NL, DE, FR would collide), with the market list below.",
    "未落在地球上的国家仍可在国家榜中找到。":
        "Countries that cannot be placed on the sphere still appear in the country ranking.",
    # ---------------- 口径 / 漏斗 / 方法 / 页脚
    "口径说明与已知局限": "Method and known limits",
    "写清楚口径，结论才可被复核": "Conclusions are only checkable when the method is written down",
    "清洗漏斗": "Cleaning funnel",
    "每一步剔除多少行、为什么剔除": "How many rows each step removes, and why",
    "步骤": "Step",
    "剔除": "Removed",
    "剩余": "Left",
    "理由": "Why",
    "① 原始明细（两个工作表合并）": "1. Raw detail (both sheets merged)",
    "② 删除完全重复行": "2. Drop exact duplicates",
    "③ 移除非商品行": "3. Remove non-product rows",
    "④ 剔除单价≤0 的行": "4. Drop price ≤ 0 rows",
    "⑤ 拆出取消单（C 开头）": "5. Split out cancellations (C-prefixed)",
    "⑥ 拆出负数量退货行": "6. Split out negative-quantity returns",
    "⑦ 有效销售明细": "7. Valid sales lines",
    "⑧ 退货明细（旁支）": "8. Return lines (side branch)",
    "全字段一致的导出重复，保留首条": "Export duplicates identical on every field; the first is kept",
    "POST/D/M/BANK CHARGES/ADJUST 等费用与调整行，不计入商品销售":
        "Postage, manual, bank-charge and adjustment rows are not product sales",
    "单价 0 元多为赠品/调整，负价多为坏账；其中 3,189 行是零价负数量库存调整，不构成有金额的退货":
        "Zero prices are mostly giveaways or adjustments and negatives mostly bad debt; 3,189 rows "
        "are zero-price negative-quantity stock adjustments, not money-valued returns",
    "整单撤销，计入退货侧，不参与销售口径": "Whole-order reversals go to the returns side, not to sales",
    "非 C 单的负数量，按退货处理": "Negative quantities outside C-invoices are handled as returns",
    "Quantity>0 且单价>0 且非取消单；数量异常阈值 500 件（P99.9）仅标注":
        "Quantity > 0, price > 0, not a cancellation; the 500-unit outlier threshold (P99.9) only flags rows",
    "取消单 + 负数量行；退货金额按 |数量|×单价 计，不从销售链里扣减":
        "Cancellations plus negative rows; returned amount = |qty| × price, never deducted from the sales chain",
    "数据覆盖": "Coverage",
    "分析维度": "Dimensions",
    "技术栈": "Stack",
    "离线快照": "offline snapshot",
    "数据：UCI Machine Learning Repository #502 Online Retail II（CC BY 4.0）· 代码：MIT":
        "Data: UCI Machine Learning Repository #502 Online Retail II (CC BY 4.0) · Code: MIT",
})

_HAS_ZH = re.compile(r"[\u4e00-\u9fff]")
_CODE_BLOCK = re.compile(r"<style|</style>|<script|function \(|--paper")
_PHRASES: list[tuple[str, str]] = sorted(EN_TEXT.items(), key=lambda kv: -len(kv[0]))

# 整页有上百段中文要翻，每段都要扫一遍几千条短句表；把结果按 (语言, 原文) 记住，
# 重跑时直接命中，省下每轮几十毫秒到上百毫秒。
_TR_CACHE: dict[tuple[str, str], str] = {}
_TR_CACHE_MAX = 20000
# 严格模式：只认整句命中，不做片断替换。离线报告的长段落用它，
# 否则「一家英国线上礼品批发商」这类句子会被片断替换拆成中英混排。
STRICT: dict[str, bool] = {"on": False}


def set_strict(on: bool) -> None:
    STRICT["on"] = bool(on)


def tr(text):
    """中文 → 英文（当前语言为中文时原样返回）。

    整句命中优先；否则按「长串优先」逐段替换。不是字符串的值原样返回，
    数字、None、DataFrame 之类不会被误伤。
    """
    if not is_en() or text is None:
        return text
    if not isinstance(text, str):
        return text
    if not text or not _HAS_ZH.search(text):
        return text
    key = (LANG["code"], text)
    cached = _TR_CACHE.get(key)
    if cached is not None:
        return cached
    out = _tr_uncached(text)
    if len(_TR_CACHE) > _TR_CACHE_MAX:   # 有上限，不跟着页面内容无限长
        _TR_CACHE.clear()
    _TR_CACHE[key] = out
    return out


def _tr_uncached(text: str) -> str:
    if _CODE_BLOCK.search(text):  # 样式表、脚本里的中文注释不参与翻译
        return text
    if text in EN_TEXT:
        return EN_TEXT[text]
    if STRICT["on"]:
        return text
    out = text
    for zh, en in _PHRASES:
        if zh in out:
            out = out.replace(zh, en)
    return out


def ret_badge(rate: float) -> str:
    """排名条右侧的退货率徽标：中文 "退5%"，英文 "5% ret."。"""
    return f"{rate:.0%} ret." if is_en() else f"退{rate:.0%}"


def tr_columns(df):
    """DataFrame 的列名换语言（st.dataframe 不经过 tr，要单独处理）。"""
    if not is_en() or df is None:
        return df
    try:
        return df.rename(columns={c: tr(c) for c in df.columns})
    except Exception:
        return df


def tr_frame(df):
    """列名 + 单元格文字一起换语言（客群、品类这类中文取值也要换成英文）。

    只动 object 列，数字列保持原样，避免把数值变成字符串影响排序与格式。
    """
    if not is_en() or df is None:
        return df
    try:
        out = df.copy()
    except Exception:
        return df
    try:
        out = out.rename(columns={c: tr(c) for c in out.columns})
        for col in out.columns:
            dt = str(out[col].dtype).lower()
            if any(k in dt for k in ("object", "str", "category")):
                out[col] = out[col].astype(object).map(lambda v: tr(v) if isinstance(v, str) else v)
    except Exception:
        return df
    return out


def _seq_strs(vals):
    """把 list / tuple / ndarray / pandas Index 统一成字符串列表；不是字符串序列就返回 None。

    plotly 的 trace.y 常常是 numpy 数组而不是 list，只认 list/tuple 会漏翻（品类条形图就这么漏过）。
    """
    if vals is None or isinstance(vals, str):
        return None
    try:
        seq = list(vals)
    except Exception:
        return None
    if seq and all(isinstance(v, str) for v in seq):
        return seq
    return None


def fig_en(fig):
    """把一张 plotly 图里的标题、注释、轴名、图例、悬停模板翻成英文。

    图表是数据层直接产出的，与其在每个 charts 函数里加 lang 分支，
    不如在渲染前统一过一遍：字段名、档位数、几何都不动，只动文字。
    逐块 try/except：某一处结构不认识时跳过它，不影响其余部分。
    """
    if not is_en() or fig is None:
        return fig
    lay = fig.layout

    try:
        if getattr(getattr(lay, "title", None), "text", None):
            lay.title.text = tr(lay.title.text)
    except Exception:
        pass

    try:
        for ann in list(getattr(lay, "annotations", None) or []):
            if getattr(ann, "text", None):
                ann.text = tr(ann.text)
    except Exception:
        pass

    for key in list(lay.to_plotly_json().keys()):
        try:
            obj = getattr(lay, key, None)
            if obj is None or isinstance(obj, (str, int, float, bool, list, tuple)):
                continue
            title = getattr(obj, "title", None)
            if title is not None and getattr(title, "text", None):
                title.text = tr(title.text)
            cbar = getattr(obj, "colorbar", None)
            if cbar is not None and getattr(getattr(cbar, "title", None), "text", None):
                cbar.title.text = tr(cbar.title.text)
            # 类别轴的刻度文字常被手工换成中文（tickvals 英文 + ticktext 中文），这里两个都换，
            # 否则 tickvals 与已经换过的 y 值对不上，那一根刻度会整条消失。
            ticktext = getattr(obj, "ticktext", None)
            if isinstance(ticktext, (list, tuple)) and ticktext and isinstance(ticktext[0], str):
                obj.ticktext = [tr(v) for v in ticktext]
            tickvals = getattr(obj, "tickvals", None)
            if isinstance(tickvals, (list, tuple)) and tickvals and isinstance(tickvals[0], str):
                obj.tickvals = [tr(v) for v in tickvals]
        except Exception:
            continue

    for trace in fig.data:
        for attr in ("name", "hovertemplate", "hovertext", "text"):
            try:
                val = getattr(trace, attr, None)
            except Exception:
                continue
            try:
                if isinstance(val, str):
                    setattr(trace, attr, tr(val))
                else:
                    seq = _seq_strs(val)
                    if seq is not None:
                        setattr(trace, attr, [tr(v) for v in seq])
            except Exception:
                pass
        try:
            seq = _seq_strs(getattr(trace, "labels", None))
            if seq is not None:
                trace.labels = [tr(v) for v in seq]
        except Exception:
            pass
        try:
            if getattr(trace, "customdata", None) is not None:
                trace.customdata = _tr_customdata(trace.customdata)
        except Exception:
            pass
        # 类别轴：柱状/热力图的刻度文字就是数据本身（国名、品类、星期），要一起换
        for attr in ("x", "y"):
            try:
                seq = _seq_strs(getattr(trace, attr, None))
                if seq is not None:
                    setattr(trace, attr, [tr(v) for v in seq])
            except Exception:
                pass
        # 色阶标题挂在 trace 上（热力图），不在 layout 里
        try:
            cbar = getattr(trace, "colorbar", None)
            if cbar is not None and getattr(getattr(cbar, "title", None), "text", None):
                cbar.title.text = tr(cbar.title.text)
        except Exception:
            pass
    return fig


def _tr_customdata(cd):
    """customdata 里可能有中文国名 / 品类名，逐个换掉，数字保持原样。"""
    try:
        rows = list(cd)
    except Exception:
        return cd
    out = []
    for row in rows:
        if isinstance(row, (list, tuple)):
            out.append([tr(v) if isinstance(v, str) else v for v in row])
        elif isinstance(row, str):
            out.append(tr(row))
        else:
            out.append(row)
    return out


def L(text: str) -> str:
    """tr 的短别名，方便在 f-string 里内联使用。"""
    return tr(text)
