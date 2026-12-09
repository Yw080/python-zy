"""步骤 03：用 matplotlib 输出清洗前后的 EDA 图，供文档与答辩引用。

图的目的是解释"为什么这样清洗"，不是再画一遍驾驶舱的图。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # 无界面环境必须使用 Agg，避免 Tk 初始化失败

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import CLEAN_CSV, OUTPUT_DIR, QUALITY_JSON  # noqa: E402

FIG_DIR = OUTPUT_DIR / "figures"
EDA_DIR = OUTPUT_DIR / "eda"
FIG_DIR.mkdir(parents=True, exist_ok=True)
EDA_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 130


def main() -> int:
    clean = pd.read_csv(CLEAN_CSV, parse_dates=["InvoiceDate"])
    quality = json.loads(QUALITY_JSON.read_text(encoding="utf-8"))

    fig, axes = plt.subplots(2, 2, figsize=(13, 8.4))
    fig.suptitle("退货与履约风险 · 清洗前后对照", fontsize=14, fontweight="bold", x=0.06, ha="left")

    # 1) 缺失值：只画原始表里真正出现缺失的列
    missing = quality["raw"]["missing_by_column"]
    missing = {key: value for key, value in missing.items() if value > 0}
    ax = axes[0, 0]
    if missing:
        names = list(missing.keys())
        values = list(missing.values())
        ax.barh(names, values, color="#9BB9DA")
        ax.set_title("原始数据缺失值（行）", fontsize=11, loc="left")
        ax.set_xlabel("缺失行数")
        for index, value in enumerate(values):
            ax.text(value, index, f" {value:,}", va="center", fontsize=9)
    else:
        ax.text(0.5, 0.5, "原始表无字段缺失", ha="center", va="center", fontsize=12, color="#5F7089")
        ax.set_axis_off()

    # 2) 行金额分布：退货行是负数，取绝对值后看量级
    ax = axes[0, 1]
    for kind, color in [("正常销售", "#9BB9DA"), ("取消单", "#B8761F"), ("负数量调整", "#A9452F")]:
        subset = clean.loc[clean["ReturnKind"] == kind, "LineAmount"].abs()
        subset = subset[subset > 0]
        if len(subset):
            ax.hist(np.log10(subset), bins=60, alpha=0.62, label=f"{kind}（{len(subset):,} 行）", color=color)
    ax.set_title("行金额量级分布（log10 英镑）", fontsize=11, loc="left")
    ax.set_xlabel("log10(行金额)")
    ax.set_ylabel("行数")
    ax.legend(fontsize=8, frameon=False)

    # 3) 月度退货率
    ax = axes[1, 0]
    sales = clean.loc[~clean["IsReturn"]].groupby("YearMonth", observed=True)["LineAmount"].sum()
    returns = -clean.loc[clean["IsReturn"]].groupby("YearMonth", observed=True)["LineAmount"].sum()
    rate = (returns / sales * 100).fillna(0)
    ax.plot(rate.index, rate.values, marker="o", markersize=4, color="#1F5AA6", linewidth=1.8)
    ax.fill_between(range(len(rate)), rate.values, color="#1F5AA6", alpha=0.08)
    ax.set_xticks(range(len(rate)))
    ax.set_xticklabels([item[2:] for item in rate.index], rotation=45, fontsize=8)
    ax.set_title("月度退货率（全量口径）", fontsize=11, loc="left")
    ax.set_ylabel("退货率 %")
    ax.grid(axis="y", linestyle="--", alpha=0.35)

    # 4) 退货额集中度
    ax = axes[1, 1]
    product_returns = (
        -clean.loc[clean["IsReturn"]].groupby("StockCode", observed=True)["LineAmount"]
        .sum()
        .sort_values(ascending=False)
    )
    cumulative = product_returns.cumsum() / product_returns.sum() * 100
    ax.plot(range(1, len(cumulative) + 1), cumulative.values, color="#0D2F5C", linewidth=1.8)
    ax.axhline(80, color="#B8761F", linestyle="--", linewidth=1)
    ax.set_xscale("log")
    ax.set_title("退货额帕累托曲线（全量口径）", fontsize=11, loc="left")
    ax.set_xlabel("SKU 排名（对数）")
    ax.set_ylabel("累计占比 %")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
    ax.grid(linestyle="--", alpha=0.35)

    for ax in axes.flat:
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    output = FIG_DIR / "eda_overview.png"
    fig.savefig(output, bbox_inches="tight")
    plt.close(fig)

    # 把关键数字落成 CSV，方便写文档时引用
    summary = pd.DataFrame(
        [
            ("原始行数", quality["raw"]["rows"]),
            ("清洗后行数", quality["cleaning"]["rows_final"]),
            ("销售行", quality["cleaning"]["sales_rows"]),
            ("退货行", quality["cleaning"]["return_rows"]),
            ("销售金额", quality["cleaning"]["sales_amount_gbp"]),
            ("退货金额", quality["cleaning"]["return_amount_gbp"]),
            ("退货率%", quality["cleaning"]["return_rate_pct"]),
            ("剔除大额单后退货率%", quality["cleaning"]["bulk_sensitivity"]["return_rate_excluding_bulk_pct"]),
        ],
        columns=["指标", "数值"],
    )
    summary.to_csv(EDA_DIR / "eda_summary.csv", index=False)
    print(f"EDA 图：{output}")
    print(f"EDA 摘要：{EDA_DIR / 'eda_summary.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
