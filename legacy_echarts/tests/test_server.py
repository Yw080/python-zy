"""HTTP 服务测试：API 契约、静态文件与路径穿越防护。"""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.analytics import ReturnAnalytics  # noqa: E402
from src.dashboard_service import create_server  # noqa: E402


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.analytics = ReturnAnalytics()
        cls.server = create_server("127.0.0.1", 0, analytics=cls.analytics)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def _get(self, path: str):
        url = f"http://127.0.0.1:{self.port}{path}"
        with urllib.request.urlopen(url, timeout=20) as response:
            return response.status, response.read()

    def test_health(self):
        status, body = self._get("/api/health")
        payload = json.loads(body)
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["rows"], len(self.analytics.clean))

    def test_options(self):
        _, body = self._get("/api/options")
        payload = json.loads(body)
        self.assertTrue(payload["ok"])
        self.assertIn("countries", payload["data"])
        self.assertEqual(len(payload["data"]["segments"]), 8)

    def test_dashboard(self):
        _, body = self._get("/api/dashboard?start=2011-09-11&end=2011-12-09")
        payload = json.loads(body)
        self.assertTrue(payload["ok"])
        self.assertIn("kpis", payload)
        self.assertEqual(payload["meta"]["days"], 90)

    def test_product(self):
        _, body = self._get("/api/product/23113?start=2011-09-11&end=2011-12-09")
        payload = json.loads(body)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["code"], "23113")

    def test_unknown_api(self):
        with self.assertRaises(urllib.error.HTTPError) as context:
            self._get("/api/nope")
        self.assertEqual(context.exception.code, 404)

    def test_index(self):
        status, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("退货与履约风险驾驶舱".encode("utf-8"), body)

    def test_static_asset(self):
        status, body = self._get("/assets/app.js")
        self.assertEqual(status, 200)
        self.assertGreater(len(body), 1000)

    def test_path_traversal_blocked(self):
        with self.assertRaises(urllib.error.HTTPError) as context:
            self._get("/%2e%2e/src/config.py")
        self.assertIn(context.exception.code, (403, 404))


if __name__ == "__main__":
    unittest.main()
