"""步骤 00：准备原始数据。

优先使用仓库内的 data/source/online_retail.csv.gz；
文件缺失时自动从 Alteryx 公开镜像下载，便于换机复现。
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import RAW_GZ, SOURCE_URL  # noqa: E402


def _download() -> bool:
    RAW_GZ.parent.mkdir(parents=True, exist_ok=True)
    print(f"正在下载：{SOURCE_URL}")
    try:
        urllib.request.urlretrieve(SOURCE_URL, RAW_GZ)
    except OSError as exc:
        print(f"下载失败：{exc}")
        return False
    print(f"下载完成：{RAW_GZ.stat().st_size / 1024 / 1024:.1f} MB")
    return True


def main() -> int:
    if not RAW_GZ.exists() and not _download():
        print("请手动下载在线零售数据集，改名为 online_retail.csv.gz 后放入 data/source/。")
        return 1
    try:
        sample = pd.read_csv(RAW_GZ, nrows=5)
    except (OSError, ValueError) as exc:
        print(f"原始数据无法读取：{exc}")
        return 1
    print(f"原始数据就位：{RAW_GZ}")
    print(f"文件大小：{RAW_GZ.stat().st_size / 1024 / 1024:.1f} MB")
    print(f"列：{', '.join(sample.columns)}")
    print("下一步：python scripts/01_clean_data.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
