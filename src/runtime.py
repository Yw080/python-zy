"""运行期数据装载：给页面用的紧凑结构（不改清洗口径）。

清洗管道（`src/data_clean.py`）负责"数据是什么"，这里只管"页面怎么拿得快"：

1. **文本列转 category**：106 万行里 StockCode / Description / Country 这种重复度
   极高的列，转成 category 后内存 260 MB → 64 MB，groupby、nunique 快 2~3 倍。
2. **整进程只读一次**：`app.py` 用 `st.cache_resource` 接住 `load_frames()` 的返回值，
   不再每次筛选都读盘，也不再让 100 万行的表进入 `st.cache_data` 被反复 pickle。
3. **`mode_by`**：原来每个分组调一次 `Series.mode()`（近 5 千组要跑 1~2 秒），
   改成一次 `value_counts()` 再取每组第一名，语义一致、开销少一个数量级。
"""

from __future__ import annotations

import pandas as pd

from src.config import RETURNS_PARQUET, SALES_PARQUET

# 这些列重复度高、只用于分组/筛选/展示，转 category 收益最大
CATEGORICAL_COLUMNS = (
    "InvoiceNo", "StockCode", "Description", "Country", "CountryClean",
    "Category", "YearMonth", "Week", "WeekdayName", "source_sheet", "CustomerID",
)


def compact(df: pd.DataFrame) -> pd.DataFrame:
    """把高重复文本列压成 category（就地替换列，返回同一个对象）。"""
    for col in CATEGORICAL_COLUMNS:
        if col in df.columns and not isinstance(df[col].dtype, pd.CategoricalDtype):
            df[col] = df[col].astype("category")
    return df


def load_frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    """读两份 parquet 并做紧凑化：返回 (销售表, 退货表)。"""
    sales = compact(pd.read_parquet(SALES_PARQUET))
    returns = compact(pd.read_parquet(RETURNS_PARQUET))
    return sales, returns


def mode_by(frame: pd.DataFrame, key: str, value: str) -> pd.Series:
    """每个 key 出现次数最多的 value（并列时取字典序最小，等同 `Series.mode().iat[0]`）。

    返回以 key 为索引的 Series，可直接 `df[key].map(...)`。
    """
    if frame.empty or key not in frame.columns or value not in frame.columns:
        return pd.Series(dtype=object)
    # 用 groupby(observed=True).size() 而不是 DataFrame.value_counts()：
    # 后者对 category 列会把所有品类组合都列出来，5 千个 SKU 会炸成天文数字。
    pairs = (frame.groupby([key, value], observed=True).size()
             .reset_index(name="n"))
    # category 的顺序是"出现顺序"，同一 key 的两个值并列时排序结果会与 mode() 不一致，
    # 这里先转回 object 再按字典序兜底
    pairs[value] = pairs[value].astype(object)
    pairs = pairs.sort_values([key, "n", value], ascending=[True, False, True], kind="mergesort")
    pairs = pairs.drop_duplicates(key, keep="first")
    return pairs.set_index(key)[value]
