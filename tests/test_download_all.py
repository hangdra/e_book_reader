# -*- coding: utf-8 -*-
"""管理页「查看朗读服务」→ 一键下载服务端电子书与全部已有朗读数据。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bookid  # noqa: E402
import server  # noqa: E402
from tests._tempdirs import make_temp_dir  # noqa: E402


REMOTE_TEXT = (
    "第一章 开端\n"
    "这是第一句。\n"
    "这是第二句！\n"
    "第二章 结尾\n"
    "故事到这里结束。\n"
)


class DownloadAllTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = make_temp_dir(self, "ebook-download-all-")
        self.library = server.Library(self.tmp / "data")
        self.service = self.library.add_service({
            "name": "假朗读服务", "url": "http://tts.invalid", "is_default": True,
        })["service"]
        built = bookid.book_identity_for(REMOTE_TEXT, "远端书")
        self.md5 = built["summary"]["book_md5"]
        self.remote_id = "bk_" + self.md5
        self.built = built
        self.ebook_calls = 0

        def fake_get_json(base, path, timeout=None):
            if path == f"/api/v1/reader/books/{self.remote_id}/status":
                return {
                    "book_id": self.remote_id,
                    "name": "远端书",
                    "md5": self.md5,
                    "total_chapters": 2,
                    "done_chapters": 2,
                    "voices": [{
                        "variant_id": "var-v1",
                        "voice_id": "v1",
                        "voice_name": "音色一",
                        "done_chapters": 2,
                        "chunks_done": 3,
                        "chunks_total": 3,
                    }],
                }
            raise AssertionError("unexpected GET " + path)

        def fake_get_bytes(base, path, timeout=None, limit=0):
            if path == f"/api/v1/reader/books/{self.remote_id}/ebook":
                self.ebook_calls += 1
                return REMOTE_TEXT.encode("utf-8"), {}
            raise AssertionError("unexpected GET bytes " + path)

        self.library._tts_get_json = fake_get_json
        self.library._tts_get_bytes = fake_get_bytes

    def test_download_all_imports_ebook_and_starts_download_only_sync(self) -> None:
        captured: list[dict] = []

        def fake_sync(book_id, payload):
            captured.append({"book_id": book_id, "payload": payload})
            return {"job": {
                "id": "sync_job_1", "kind": "voices", "book_id": book_id,
                "book_name": "远端书", "status": "running", "percent": 0,
            }}

        with mock.patch.object(self.library, "start_voices_sync", side_effect=fake_sync):
            result = self.library.download_all_from_service(
                self.service["id"], self.remote_id
            )

        self.assertFalse(result["reused"])
        self.assertEqual(result["job"]["id"], "sync_job_1")
        self.assertEqual(result["book"]["name"], "远端书")
        self.assertEqual(result["remote_book"]["book_id"], self.remote_id)
        self.assertEqual(self.ebook_calls, 1)
        # 电子书已保存到 data/books 并登记，内容指纹与服务端一致
        local = self.library.get_book_raw(result["book"]["id"])
        local_file = self.library.resolve_user_path(local["book_path"])
        self.assertTrue(local_file.is_file())
        identity, _error = self.library.identity_for_book(local)
        self.assertEqual(identity["book_md5"], self.md5)
        self.assertEqual(identity["book_id_candidate"], self.remote_id)

        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]["book_id"], result["book"]["id"])
        payload = captured[0]["payload"]
        self.assertTrue(payload["download_only"])
        self.assertFalse(payload["confirm_synth"])
        self.assertEqual(payload["mode"], "missing")
        self.assertEqual(payload["voices"], [{
            "voice_id": "v1", "variant_id": "var-v1", "voice_name": "音色一",
        }])

    def test_download_all_reuses_existing_local_book(self) -> None:
        jobs: list[dict] = []

        def fake_sync(book_id, payload):
            jobs.append({"book_id": book_id, "payload": payload})
            return {"job": {
                "id": "sync_job_1", "kind": "voices", "book_id": book_id,
                "book_name": "远端书", "status": "running", "percent": 0,
            }}

        with mock.patch.object(self.library, "start_voices_sync", side_effect=fake_sync):
            first = self.library.download_all_from_service(
                self.service["id"], self.remote_id
            )
            # 没有朗读数据时只下载电子书、不创建同步任务
            status = {
                "book_id": self.remote_id, "name": "远端书", "md5": self.md5,
                "total_chapters": 2, "done_chapters": 0, "voices": [],
            }
            original = self.library._tts_get_json

            def fake_json(base, path, timeout=None):
                if path.endswith("/status"):
                    return status
                return original(base, path, timeout=timeout)

            self.library._tts_get_json = fake_json
            try:
                second = self.library.download_all_from_service(
                    self.service["id"], self.remote_id
                )
            finally:
                self.library._tts_get_json = original
        self.assertFalse(first["reused"])
        self.assertEqual(first["job"]["id"], "sync_job_1")
        self.assertTrue(second["reused"])
        self.assertEqual(second["book"]["id"], first["book"]["id"])
        self.assertIsNone(second["job"])
        self.assertEqual(len(jobs), 1)
        # 已存在的本地书不会再次下载电子书
        self.assertEqual(self.ebook_calls, 1)

    def test_browse_marks_remote_book_without_local_book_id(self) -> None:
        def fake_books(base, path, timeout=None):
            if path == "/api/v1/reader/books":
                return {"books": [{
                    "book_id": self.remote_id, "name": "远端书",
                    "md5": self.md5, "total": 2,
                }]}
            if path.endswith("/corpus"):
                return {
                    "book_id": self.remote_id, "name": "远端书",
                    "chapters": [], "voices": [],
                }
            raise AssertionError("unexpected path " + path)

        self.library._tts_get_json = fake_books
        data = self.library.browse_service(self.service["id"])
        row = data["books"][0]
        self.assertFalse(row["local_matched"])
        self.assertEqual(row["local_matched_by"], "")
        self.assertEqual(row["local_book_id"], "")

        # 本地加入同内容电子书后按 book_id（bk_<book_md5>）匹配
        local_file = self.tmp / "本地书.txt"
        local_file.write_text(REMOTE_TEXT, encoding="utf-8")
        book = self.library.add_book({
            "name": "本地名字不同", "book_path": str(local_file),
            "audio_dir": "readaloud/本地书.readaloud",
        })["book"]
        data = self.library.browse_service(self.service["id"])
        row = data["books"][0]
        self.assertTrue(row["local_matched"])
        self.assertEqual(row["local_matched_by"], "book_id")
        self.assertEqual(row["local_book_id"], book["id"])

    def test_manage_page_has_download_all_button(self) -> None:
        html = (ROOT / "web" / "manage.html").read_text(encoding="utf-8")
        self.assertIn("下载全部内容到本地服务", html)
        self.assertIn("download-all", html)
        self.assertIn("downloadAllFromBrowse", html)
        self.assertIn("data-browse-download-all", html)
        self.assertIn("book_id 匹配", html)

    def test_stale_local_book_id_falls_back_after_delete(self) -> None:
        """删除本地记录后前端仍带着旧 local_book_id 时，应重新匹配而不是报错。"""
        local_file = self.tmp / "绝世唐门.txt"
        local_file.write_text(REMOTE_TEXT, encoding="utf-8")
        book = self.library.add_book({
            "name": "绝世唐门",
            "book_path": str(local_file),
            "audio_dir": "readaloud/绝世唐门.readaloud",
        })["book"]

        def fake_json(base, path, timeout=None):
            if path == f"/api/v1/reader/books/{self.remote_id}/status":
                return {
                    "book_id": self.remote_id, "name": "绝世唐门",
                    "md5": self.md5, "total": 2, "total_chapters": 2,
                    "done_chapters": 2,
                    "chapters": [{"index": 0, "title": "第一章 开端",
                                  "md5": self.built["summary"]["chapters"][0]["md5"]}],
                    "voices": [],
                }
            if path == f"/api/v1/reader/books/{self.remote_id}/voices":
                return {"voices": []}
            raise AssertionError("unexpected GET " + path)

        self.library._tts_get_json = fake_json
        before = self.library.browse_remote_book(
            self.service["id"], self.remote_id, book["id"]
        )
        self.assertEqual(before["local"]["book_id"], book["id"])

        self.library.delete_book(book["id"])
        self.assertFalse(local_file.exists())

        # 前端还拿着已删除的 local_book_id：不能返回「书库里没有这本书」卡死下载
        after = self.library.browse_remote_book(
            self.service["id"], self.remote_id, book["id"]
        )
        self.assertIsNone(after["local"])

        # 重新下载电子书后列出服务端书单，应重新标记为本地已有（可再次对齐）
        with mock.patch.object(
            self.library, "start_voices_sync",
            return_value={"job": {"id": "sync_job_2", "kind": "voices",
                                  "book_id": "x", "status": "running"}},
        ):
            again = self.library.download_all_from_service(
                self.service["id"], self.remote_id
            )
        self.assertFalse(again["reused"])
        new_book = self.library.get_book_raw(again["book"]["id"])
        new_file = self.library.resolve_user_path(new_book["book_path"])
        self.assertTrue(new_file.is_file())
        self.assertEqual(new_file.read_text(encoding="utf-8"), REMOTE_TEXT)
        detail = self.library.browse_remote_book(
            self.service["id"], self.remote_id, ""
        )
        self.assertEqual(detail["local"]["book_id"], again["book"]["id"])


if __name__ == "__main__":
    unittest.main()
