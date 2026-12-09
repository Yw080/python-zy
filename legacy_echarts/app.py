"""驾驶舱入口：加载数据 → 启动本地 HTTP 服务。

用法::

    python app.py                # http://127.0.0.1:8766
    python app.py --port 9000
    python app.py --open         # 启动后自动打开浏览器
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser

from src.analytics import AnalyticsError, ReturnAnalytics
from src.config import APP_NAME_CN, CLEAN_CSV, QUALITY_JSON, RFM_CSV
from src.dashboard_service import create_server


def _check_outputs() -> bool:
    missing = [path for path in (CLEAN_CSV, RFM_CSV, QUALITY_JSON) if not path.exists()]
    if not missing:
        return True
    print("缺少清洗后的数据文件：")
    for path in missing:
        print(f"  - {path}")
    print("\n请先执行数据管线：\n  python scripts/01_clean_data.py\n")
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME_CN} · 本地交互式仪表板")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"),
                        help="监听地址，默认 127.0.0.1；部署到云平台时用 --host 0.0.0.0")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8766")),
                        help="监听端口，默认 8766，也可用环境变量 PORT 指定")
    parser.add_argument("--open", action="store_true", help="启动后自动打开默认浏览器")
    args = parser.parse_args()

    if not _check_outputs():
        return 1

    print("正在加载清洗数据与客群分层……")
    try:
        analytics = ReturnAnalytics()
        server = create_server(args.host, args.port, analytics=analytics)
    except AnalyticsError as exc:
        print(f"数据加载失败：{exc}")
        return 1
    except OSError as exc:
        print(f"端口 {args.port} 无法监听：{exc}")
        print(f"可改用：python app.py --port {args.port + 1}")
        return 1

    url = f"http://{args.host}:{args.port}/"
    print(f"\n{APP_NAME_CN} 已启动")
    print(f"  本地地址: {url}")
    print(f"  数据窗口: {analytics.min_date} ~ {analytics.max_date}")
    print("  按 Ctrl+C 停止服务\n")

    if args.open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务……")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
