"""步骤 01：重建清洗表、RFM、质量报告与分析摘要。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data_pipeline import run_pipeline  # noqa: E402


def main() -> int:
    clean, rfm, quality, summary = run_pipeline()
    print("=" * 56)
    print(f"清洗后交易行：{len(clean):,}")
    print(f"可识别客户：{len(rfm):,}")
    print(f"销售额：£{summary['overall']['revenue_gbp']:,.2f}")
    print(f"退货额：£{summary['overall']['return_amount_gbp']:,.2f}")
    print(f"退货率：{summary['overall']['return_rate_pct']:.2f}%")
    print("=" * 56)
    print("下一步：python scripts/02_build_report.py（生成静态报告）")
    print("或直接：python app.py --open（启动驾驶舱）")
    print(json.dumps(quality["cleaning"]["bulk_sensitivity"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
