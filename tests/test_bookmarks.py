# -*- coding: utf-8 -*-
"""书签持久化：按 id 合并、只显式删除、随书库导出。"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server  # noqa: E402


class BookmarkPersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        (ROOT / ".tmp").mkdir(exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="ebook-bookmarks-", dir=str(ROOT / ".tmp")))
        self.library = server.Library(self.tmp)
        self.key = "lib:bk_4b47a81595"
        self.first = {
            "id": "bm_1", "chapter": 77, "chapterTitle": "第71章",
            "sentence": 23, "text": "第一句", "createdAt": "2026-12-14T16:54:23Z",
        }
        self.second = {
            "id": "bm_2", "chapter": 77, "chapterTitle": "第71章",
            "sentence": 48, "text": "第二句", "createdAt": "2026-12-14T16:57:16Z",
        }

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_stale_client_never_removes_other_bookmarks(self) -> None:
        self.library.merge_bookmarks({"key": self.key, "bookmarks": [self.first]})
        self.library.merge_bookmarks({"key": self.key, "bookmarks": [self.second]})
        # 一个只记得第一条的旧标签页 / 旧浏览器发来旧列表
        result = self.library.merge_bookmarks({"key": self.key, "bookmarks": [self.first]})
        self.assertEqual([b["id"] for b in result["bookmarks"]], ["bm_1", "bm_2"])
        listed = self.library.list_bookmarks(self.key)
        self.assertEqual([b["id"] for b in listed["bookmarks"]], ["bm_1", "bm_2"])

    def test_only_explicit_delete_removes_one(self) -> None:
        self.library.merge_bookmarks({"key": self.key, "bookmarks": [self.first, self.second]})
        result = self.library.delete_bookmark(self.key, "bm_1")
        self.assertTrue(result["removed"])
        self.assertEqual([b["id"] for b in result["bookmarks"]], ["bm_2"])
        self.assertEqual(
            [b["id"] for b in self.library.list_bookmarks(self.key)["bookmarks"]],
            ["bm_2"],
        )

    def test_same_id_keeps_newer_version(self) -> None:
        self.library.merge_bookmarks({"key": self.key, "bookmarks": [self.first]})
        updated = dict(self.first, createdAt="2026-12-15T00:00:00Z")
        result = self.library.merge_bookmarks({"key": self.key, "bookmarks": [updated]})
        self.assertEqual(len(result["bookmarks"]), 1)
        self.assertEqual(result["bookmarks"][0]["createdAt"], "2026-12-15T00:00:00Z")

    def test_boot_and_export_include_bookmarks(self) -> None:
        self.library.merge_bookmarks({"key": self.key, "bookmarks": [self.first]})
        boot = self.library.boot()
        self.assertEqual(boot["bookmarks"][self.key][0]["id"], "bm_1")
        zip_path, _ = self.library.build_export()
        try:
            with zipfile.ZipFile(zip_path) as zf:
                self.assertIn("bookmarks.json", zf.namelist())
        finally:
            zip_path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
