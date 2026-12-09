"""数据接入：下载 → sha256 校验 → 解压 → 合并两个工作表 → 落一份原始 parquet 缓存。

用法::

    python scripts/fetch_data.py            # 缺什么补什么
    python scripts/fetch_data.py --force    # 强制重新下载并重建缓存

设计说明：
1. 只从 UCI 官方静态地址下载，不做任何网页爬取，合规且可复现；
2. 下载后校验行数（1,067,371）与 sha256（首次记录、之后比对），对不上直接报错；
3. 把 xlsx 转成 parquet 缓存，后续每次读数据从 60 秒级降到秒级。
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import (  # noqa: E402
    DATASET_URL,
    EXPECTED_ROWS,
    EXPECTED_SHEETS,
    RAW_COLUMN_MAP,
    RAW_DIR,
    RAW_PARQUET,
    RAW_XLSX,
    RAW_ZIP,
)

_HASH_FILE = RAW_DIR / "sha256.txt"


def _human(size: int) -> str:
    return f"{size / 1024 / 1024:.1f} MB"


def sha256_of(path: Path) -> str:
    """整文件 sha256，用于证明"拿到的就是同一份数据"。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_checksum(path: Path, record: bool = True) -> str:
    """首次运行时记录哈希，之后每次下载都与记录值比对。"""
    current = sha256_of(path)
    if _HASH_FILE.exists():
        recorded = _HASH_FILE.read_text(encoding="utf-8").split()[0].strip()
        if recorded and recorded != current:
            raise RuntimeError(
                f"sha256 校验失败：记录值 {recorded[:12]}…，当前 {current[:12]}…。"
                "文件可能被改动或下载不完整，请加 --force 重新下载。"
            )
        print(f"      sha256 校验通过：{current[:16]}…")
    elif record:
        _HASH_FILE.write_text(f"{current}  {RAW_ZIP.name}\n", encoding="utf-8")
        print(f"      已记录 sha256：{current[:16]}…（{_HASH_FILE.name}）")
    return current


def download(force: bool = False) -> Path:
    """下载官方压缩包（已存在则跳过）。"""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if RAW_ZIP.exists() and not force and RAW_ZIP.stat().st_size > 40_000_000:
        print(f"[1/4] 压缩包已存在，跳过下载：{RAW_ZIP.name}（{_human(RAW_ZIP.stat().st_size)}）")
        return RAW_ZIP

    print(f"[1/4] 正在从 UCI 下载：{DATASET_URL}")
    tmp = RAW_ZIP.with_suffix(".part")
    urllib.request.urlretrieve(DATASET_URL, tmp)
    tmp.replace(RAW_ZIP)
    print(f"      下载完成：{RAW_ZIP.name}（{_human(RAW_ZIP.stat().st_size)}）")
    return RAW_ZIP


def extract(force: bool = False) -> Path:
    """解压出 xlsx（已存在则跳过）。"""
    if RAW_XLSX.exists() and not force and RAW_XLSX.stat().st_size > 40_000_000:
        print(f"[3/4] 解压文件已存在，跳过：{RAW_XLSX.name}")
        return RAW_XLSX

    print("[3/4] 正在解压……")
    RAW_XLSX.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(RAW_ZIP) as zf:
        zf.extractall(RAW_XLSX.parent)
    print(f"      解压完成：{RAW_XLSX.name}（{_human(RAW_XLSX.stat().st_size)}）")
    return RAW_XLSX


def build_parquet(force: bool = False) -> pd.DataFrame:
    """把两个工作表合并成一张原始明细表并缓存为 parquet。"""
    if RAW_PARQUET.exists() and not force:
        print(f"[4/4] parquet 缓存已存在，跳过：{RAW_PARQUET.name}")
        return pd.read_parquet(RAW_PARQUET)

    print("[4/4] 正在读取 Excel（约 1 分钟）……")
    frames = []
    for sheet in EXPECTED_SHEETS:
        part = pd.read_excel(
            RAW_XLSX,
            sheet_name=sheet,
            dtype={"Invoice": str, "StockCode": str, "Customer ID": str},
        )
        part["source_sheet"] = sheet
        frames.append(part)
        print(f"      {sheet}: {len(part):,} 行")

    raw = pd.concat(frames, ignore_index=True)
    raw = raw.rename(columns=RAW_COLUMN_MAP)

    if len(raw) != EXPECTED_ROWS:
        raise RuntimeError(
            f"行数校验失败：期望 {EXPECTED_ROWS:,} 行，实际 {len(raw):,} 行。"
            "下载可能不完整，请加 --force 重新下载。"
        )

    raw["InvoiceNo"] = raw["InvoiceNo"].astype("string")
    raw["StockCode"] = raw["StockCode"].astype("string")
    raw["CustomerID"] = raw["CustomerID"].astype("string")
    raw["Country"] = raw["Country"].astype("string")
    # Description 里混有纯数字单元格，统一转字符串，否则 parquet 写入会因类型冲突失败
    raw["Description"] = raw["Description"].astype("string").str.strip()
    raw["InvoiceDate"] = pd.to_datetime(raw["InvoiceDate"])
    raw["Quantity"] = raw["Quantity"].astype("int64")
    raw["UnitPrice"] = raw["UnitPrice"].astype("float64")

    raw.to_parquet(RAW_PARQUET, index=False, compression="snappy")
    print(f"      已缓存：{RAW_PARQUET.name}（{_human(RAW_PARQUET.stat().st_size)}，{len(raw):,} 行）")
    return raw


def main() -> int:
    parser = argparse.ArgumentParser(description="下载并缓存 Online Retail II 数据集")
    parser.add_argument("--force", action="store_true", help="强制重新下载与重建缓存")
    args = parser.parse_args()

    download(force=args.force)
    print("[2/4] 校验压缩包完整性……")
    verify_checksum(RAW_ZIP)
    extract(force=args.force)
    raw = build_parquet(force=args.force)

    print("\n数据接入完成：")
    print(f"  行数      : {len(raw):,}")
    print(f"  时间范围  : {raw['InvoiceDate'].min()} ~ {raw['InvoiceDate'].max()}")
    print(f"  订单数    : {raw['InvoiceNo'].nunique():,}")
    print(f"  SKU 数    : {raw['StockCode'].nunique():,}")
    print(f"  国家数    : {raw['Country'].nunique():,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
