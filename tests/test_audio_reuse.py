# -*- coding: utf-8 -*-
"""删除书库记录后重传：按书籍/章节 md5 找回旧 .readaloud 语料目录。"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server  # noqa: E402


class AudioReuseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ebook-reuse-"))
        self.library = server.Library(self.tmp / "data")
        self.book_file = self.tmp / "book.txt"
        self.book_file.write_text(
            "第一章 甲\n这是第一段。这是第二段。\n第二章 乙\n城门缓缓关上。\n",
            encoding="utf-8",
        )
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _make_local_corpus(self, name: str, identity: dict, *, fingerprints=True) -> Path:
        directory = self.library.dir / "readaloud" / f"{name}.readaloud"
        directory.mkdir(parents=True, exist_ok=True)
        index = {
            "version": 1,
            "name": name,
            "chapters": [
                {"index": row["index"], "md5": row["md5"], "title": row.get("title", "")}
                for row in identity.get("chapters") or []
            ],
        }
        if fingerprints:
            index.update({
                "book_md5": identity.get("book_md5", ""),
                "file_md5": identity.get("file_md5", ""),
                "text_md5": identity.get("text_md5", ""),
            })
        (directory / "index.json").write_text(
            json.dumps(index, ensure_ascii=False), encoding="utf-8"
        )
        (directory / "c0000-000.wav").write_bytes(b"x" * 123)
        return directory

    def test_reupload_with_different_name_adopts_old_corpus_by_md5(self) -> None:
        first = self.library.add_book({
            "name": "旧名字",
            "book_path": str(self.book_file),
        })
        old_id = first["book"]["id"]
        identity, error = self.library.identity_for_book(self.library.get_book_raw(old_id))
        self.assertEqual(error, "")
        # 未被当前记录引用的旧语料目录（例如手工拷贝/历史遗留）在删除记录后仍应能按 md5 找回
        old_dir = self._make_local_corpus("孤儿", identity)
        self.library.delete_book(old_id)
        self.assertTrue(old_dir.is_dir())
        # 删除记录现在会真实删除电子书文件，重传前需要重新准备文件
        self.book_file.write_text(
            "第一章 甲\n这是第一段。这是第二段。\n第二章 乙\n城门缓缓关上。\n",
            encoding="utf-8",
        )

        second = self.library.add_book({
            "name": "新名字",
            "book_path": str(self.book_file),
        })
        self.assertTrue(second["audio_reused"])
        new_audio = Path(second["book"]["audio_dir_abs"])
        self.assertEqual(new_audio, old_dir.resolve())
        self.assertTrue(second["book"]["audio_has_data"])

    def test_current_directory_wins_when_it_already_has_matching_data(self) -> None:
        added = self.library.add_book({
            "name": "当前",
            "book_path": str(self.book_file),
        })
        book_id = added["book"]["id"]
        identity, _ = self.library.identity_for_book(self.library.get_book_raw(book_id))
        current = self._make_local_corpus("当前", identity)

        # 直接调用私有匹配：当前目录已经命中时不应切换
        book = self.library.get_book_raw(book_id)
        self.assertFalse(self.library._adopt_matching_audio_dir(book, identity))
        self.assertEqual(
            Path(self.library.get_book_raw(book_id)["audio_dir"]).name,
            current.name,
        )

    def test_fingerprint_scoring_prefers_book_then_file_then_text_then_chapters(self) -> None:
        content = {
            "book_md5": "book",
            "file_md5": "file",
            "text_md5": "text",
            "chapters": [
                {"index": 0, "md5": "c0"},
                {"index": 1, "md5": "c1"},
            ],
        }
        Library = server.Library
        self.assertEqual(
            Library._corpus_match_score([{"book_md5": "book"}], content), 1000
        )
        self.assertEqual(
            Library._corpus_match_score([{"file_md5": "file"}], content), 900
        )
        self.assertEqual(
            Library._corpus_match_score([{"text_md5": "text"}], content), 800
        )
        self.assertEqual(
            Library._corpus_match_score(
                [{"chapters": {0: "c0", 1: "c1"}}], content
            ),
            500,
        )
        # 章节下标错位 / md5 不一致不能作为兜底命中
        self.assertEqual(
            Library._corpus_match_score(
                [{"chapters": {0: "c0", 1: "changed"}}], content
            ),
            0,
        )
        self.assertEqual(
            Library._corpus_match_score([{"book_md5": "other"}], content), 0
        )

    def test_repair_audio_links_fixes_existing_record(self) -> None:
        added = self.library.add_book({
            "name": "旧名字",
            "book_path": str(self.book_file),
        })
        book_id = added["book"]["id"]
        identity, _ = self.library.identity_for_book(self.library.get_book_raw(book_id))
        old_dir = self._make_local_corpus("旧名字", identity)
        # 模拟历史遗留：记录里的 audio_dir 是空的/错误的
        doc = json.loads(self.library.books_file.read_text(encoding="utf-8"))
        for row in doc["books"]:
            if row.get("id") == book_id:
                row["audio_dir"] = "readaloud/已经不存在.readaloud"
        self.library.books_file.write_text(
            json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self.assertGreaterEqual(self.library.repair_audio_links(), 1)
        repaired = self.library.get_book_raw(book_id)
        self.assertEqual(
            self.library.resolve_audio(repaired),
            old_dir.resolve(),
        )


if __name__ == "__main__":
    unittest.main()
