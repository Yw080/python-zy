"""标准库 HTTP 服务：静态页面 + JSON API。

不引入 Flask/FastAPI，保证在只装了 pandas 的机房电脑上也能直接运行。
"""

from __future__ import annotations

import json
import mimetypes
import posixpath
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from src.analytics import AnalyticsError, ReturnAnalytics
from src.config import APP_NAME, APP_VERSION, DASHBOARD_DIR, QUALITY_JSON, REPORTS_DIR, SUMMARY_JSON


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, analytics: ReturnAnalytics):
        super().__init__(address, DashboardHandler)
        self.analytics = analytics


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = f"ReturnRiskCockpit/{APP_VERSION}"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------------
    # 响应工具
    # ------------------------------------------------------------------
    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "SAMEORIGIN")

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, max-age=0")
        self._security_headers()
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, message: str, status: int = 400) -> None:
        self._send_json({"ok": False, "error": message}, status=status)

    def _send_file(self, path: Path, cache_seconds: int = 0) -> None:
        if not path.is_file():
            self._send_error_json("文件不存在", HTTPStatus.NOT_FOUND)
            return
        suffix = path.suffix.lower()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if suffix == ".js":
            content_type = "text/javascript; charset=utf-8"
        elif suffix in {".html", ".css", ".json", ".csv", ".md"}:
            content_type = f"{content_type}; charset=utf-8"
        body = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", f"public, max-age={cache_seconds}" if cache_seconds else "no-cache")
        self._security_headers()
        self.end_headers()
        self.wfile.write(body)

    @staticmethod
    def _params(query: str) -> dict[str, str]:
        parsed = parse_qs(query, keep_blank_values=True)
        return {key: values[0] for key, values in parsed.items() if values}

    def _safe_static(self, url_path: str) -> Path | None:
        relative = posixpath.normpath(unquote(url_path)).lstrip("/")
        if relative in {"", "."}:
            relative = "index.html"
        if relative.startswith("../") or relative == "..":
            return None
        if relative.startswith("reports/"):
            root = REPORTS_DIR
            relative = relative[len("reports/"):]
        else:
            root = DASHBOARD_DIR
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root.resolve())
        except ValueError:
            return None
        return candidate

    # ------------------------------------------------------------------
    # 路由
    # ------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - 标准库约定
        parsed = urlparse(self.path)
        path = parsed.path
        params = self._params(parsed.query)

        try:
            if path == "/api/health":
                self._send_json(
                    {
                        "ok": True,
                        "app": APP_NAME,
                        "version": APP_VERSION,
                        "rows": int(len(self.server.analytics.clean)),
                        "date_min": self.server.analytics.min_date.isoformat(),
                        "date_max": self.server.analytics.max_date.isoformat(),
                    }
                )
                return
            if path == "/api/options":
                self._send_json({"ok": True, "data": self.server.analytics.options()})
                return
            if path == "/api/dashboard":
                payload = self.server.analytics.dashboard(params)
                payload["ok"] = True
                self._send_json(payload)
                return
            if path.startswith("/api/product/"):
                code = unquote(path[len("/api/product/"):])
                payload = self.server.analytics.product_detail(code, params)
                payload["ok"] = True
                self._send_json(payload)
                return
            if path == "/api/quality":
                if not QUALITY_JSON.exists():
                    self._send_error_json("质量报告尚未生成，请先运行数据管线", 404)
                    return
                self._send_json({"ok": True, "data": json.loads(QUALITY_JSON.read_text(encoding="utf-8"))})
                return
            if path == "/api/summary":
                if not SUMMARY_JSON.exists():
                    self._send_error_json("摘要尚未生成，请先运行数据管线", 404)
                    return
                self._send_json({"ok": True, "data": json.loads(SUMMARY_JSON.read_text(encoding="utf-8"))})
                return
            if path.startswith("/api/"):
                self._send_error_json("未知 API 路径", HTTPStatus.NOT_FOUND)
                return
        except AnalyticsError as exc:
            self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
            return
        except Exception as exc:  # pragma: no cover - 服务边界兜底
            self.log_error("API failure: %s", exc)
            self._send_error_json("服务器处理请求时出错，请查看终端日志", HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        static_path = self._safe_static(path)
        if static_path is None:
            self._send_error_json("非法路径", HTTPStatus.FORBIDDEN)
            return
        cache = 86400 if "/assets/vendor/" in str(static_path) else 0
        self._send_file(static_path, cache_seconds=cache)

    def do_HEAD(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self._security_headers()
            self.end_headers()
            return
        static_path = self._safe_static(parsed.path)
        if static_path is None or not static_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(static_path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(static_path.stat().st_size))
        self._security_headers()
        self.end_headers()

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        print(f"[web] {self.address_string()} - {format % args}")

    def log_error(self, format: str, *args) -> None:  # noqa: A002
        print(f"[web:error] {format % args}")


def create_server(host: str = "127.0.0.1", port: int = 8766, analytics: ReturnAnalytics | None = None) -> DashboardServer:
    return DashboardServer((host, port), analytics or ReturnAnalytics())


__all__ = ["DashboardServer", "DashboardHandler", "create_server"]

