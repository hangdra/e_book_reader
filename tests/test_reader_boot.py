# -*- coding: utf-8 -*-
"""阅读器 boot 注入：局域网访问时把回环朗读服务地址改写成当前主机。"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server  # noqa: E402


class ReaderBootRewriteTests(unittest.TestCase):
    def setUp(self) -> None:
        (ROOT / ".tmp").mkdir(exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="ebook-boot-", dir=str(ROOT / ".tmp")))
        self.library = server.Library(self.tmp)
        services = self.library.list_services()
        self.library.update_service(services[0]["id"], {
            "name": "本机朗读",
            "url": "http://127.0.0.1:8787",
            "is_default": True,
        })

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _boot(self, html: bytes) -> dict:
        text = html.decode("utf-8")
        match = re.search(r"window\.__LIBRARY_BOOT__=(\{.*?\});</script>", text, re.S)
        self.assertIsNotNone(match, "没有找到注入的 boot")
        return json.loads(match.group(1))

    def test_lan_host_rewrites_loopback_service(self) -> None:
        boot = self._boot(self.library.reader_html("192.168.1.50:8000"))
        urls = [row["url"] for row in boot["services"]]
        self.assertIn("http://192.168.1.50:8787", urls)
        self.assertNotIn("http://127.0.0.1:8787", urls)
        self.assertEqual(boot["defaultService"], "http://192.168.1.50:8787")
        self.assertTrue(any(row.get("rewritten_for_host") for row in boot["services"]))

    def test_loopback_request_keeps_url(self) -> None:
        boot = self._boot(self.library.reader_html("127.0.0.1:8000"))
        urls = [row["url"] for row in boot["services"]]
        self.assertIn("http://127.0.0.1:8787", urls)
        self.assertEqual(boot["defaultService"], "http://127.0.0.1:8787")

    def test_remote_service_url_is_untouched(self) -> None:
        services = self.library.list_services()
        self.library.update_service(services[0]["id"], {
            "url": "http://192.168.1.23:9999",
            "is_default": True,
        })
        boot = self._boot(self.library.reader_html("192.168.1.50:8000"))
        self.assertIn(
            "http://192.168.1.23:9999", [row["url"] for row in boot["services"]]
        )


if __name__ == "__main__":
    unittest.main()
