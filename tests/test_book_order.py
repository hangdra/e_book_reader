# -*- coding: utf-8 -*-
"""书架拖动排序：顺序持久化到 library.json，并在 state 中按保存的顺序返回。"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server  # noqa: E402


class BookOrderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ebook-order-"))
        self.library = server.Library(self.tmp / "data")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.ids = []
        for index in range(3):
            path = self.tmp / f"book{index}.txt"
            path.write_text(
                f"第一章 第{index}本\n这是第{index}本的内容。\n",
                encoding="utf-8",
            )
            added = self.library.add_book({
                "name": f"书{index}",
                "book_path": str(path),
            })
            self.ids.append(added["book"]["id"])

    def test_order_endpoint_persists_and_survives_reload(self) -> None:
        httpd = server.AppServer(("127.0.0.1", 0), server.Handler, self.library)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        wanted = [self.ids[2], self.ids[0], self.ids[1]]
        req = urllib.request.Request(
            f"http://127.0.0.1:{httpd.server_address[1]}/api/library/books/order",
            data=json.dumps({"ids": wanted}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertEqual(data["ids"], wanted)

        state = self.library.state()
        self.assertEqual([book["id"] for book in state["books"]], wanted)

        reloaded = server.Library(self.library.dir)
        self.assertEqual(
            [book["id"] for book in reloaded.state()["books"]],
            wanted,
        )
        doc = json.loads(self.library.books_file.read_text(encoding="utf-8"))
        self.assertEqual(doc["book_order"], wanted)

    def test_partial_order_appends_remaining_books(self) -> None:
        result = self.library.set_book_order({"ids": [self.ids[1]]})
        self.assertEqual(result["ids"][0], self.ids[1])
        self.assertEqual(set(result["ids"]), set(self.ids))

    def test_bad_order_payload_is_rejected(self) -> None:
        with self.assertRaises(server.ApiError):
            self.library.set_book_order({"ids": "not-a-list"})

    def test_manage_page_has_drag_handle_and_order_call(self) -> None:
        html = self.library.manage_html().decode("utf-8")
        for text in (
            'draggable="true"',
            "data-drag-handle",
            "/api/library/books/order",
            "onBookDragStart",
            "saveBookOrder",
        ):
            self.assertIn(text, html)


if __name__ == "__main__":
    unittest.main()
