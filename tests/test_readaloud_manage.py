# -*- coding: utf-8 -*-
"""朗读数据查看 / 删除接口的单元测试（不依赖朗读服务）。"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server  # noqa: E402
from tests._tempdirs import make_temp_dir  # noqa: E402


class ReadaloudManageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = make_temp_dir(self, "ebook-readaloud-")
        self.data_dir = self.tmp / "data"
        self.library = server.Library(self.data_dir)
        # 模拟没有配置朗读服务，只管理本地语料
        (self.data_dir / "services.json").write_text(
            json.dumps({"version": 1, "services": []}), encoding="utf-8"
        )
        self.book_file = self.tmp / "测试书.txt"
        self.book_file.write_text(
            "第一章 甲\n这是第一章。\n第二章 乙\n这是第二章。\n", encoding="utf-8"
        )
        created = self.library.add_book({
            "name": "测试书",
            "book_path": str(self.book_file),
            "audio_dir": "readaloud/测试书.readaloud",
        })
        self.book_id = created["book"]["id"]
        self.audio = self.data_dir / "readaloud" / "测试书.readaloud"
        self._write_corpus(self.audio, "v1", "音色一", [0, 1])
        self._write_corpus(self.audio / "voices" / "v2", "v2", "音色二", [1])

    @staticmethod
    def _write_corpus(path: Path, voice_id: str, voice_name: str,
                      chapters: list[int]) -> None:
        path.mkdir(parents=True, exist_ok=True)
        index = {
            "version": 1,
            "name": "测试书",
            "voice_id": voice_id,
            "voice_name": voice_name,
            "chapters": [],
        }
        for chapter in chapters:
            stem = f"c{chapter:04d}-000"
            (path / f"{stem}.wav").write_bytes(b"x" * (100 + chapter))
            (path / f"{stem}.json").write_text(
                json.dumps({"chapter": chapter, "chunk": 0}), encoding="utf-8"
            )
            index["chapters"].append({
                "index": chapter,
                "title": f"第{chapter}章",
                "chunks": [{
                    "index": 0,
                    "first": 0,
                    "count": 1,
                    "file": f"{stem}.wav",
                    "manifest": f"{stem}.json",
                    "bytes": 100 + chapter,
                    "duration_ms": 1000,
                }],
            })
        (path / "index.json").write_text(
            json.dumps(index, ensure_ascii=False), encoding="utf-8"
        )

    def test_book_size_and_local_corpora_without_service(self) -> None:
        public = self.library.get_book_public(self.book_id)
        expected_size = sum(
            path.stat().st_size
            for path in self.audio.rglob("*") if path.is_file()
        )
        self.assertEqual(public["audio_size"], expected_size)
        self.assertEqual(public["audio_duration_ms"], 3000)

        data = self.library.readaloud_corpora(self.book_id)
        self.assertFalse(data["remote"]["available"])
        self.assertTrue(data["error"])
        self.assertEqual(data["local"]["bytes"], expected_size)
        self.assertEqual(data["local"]["duration_ms"], 3000)
        self.assertEqual(len(data["local"]["voices"]), 2)
        rows = {int(row["index"]): row for row in data["chapters"]}
        self.assertEqual(len(rows), 2)
        cells = {cell["key"]: cell for cell in rows[1]["local"]}
        self.assertEqual(cells["legacy"]["chunks"], 1)
        self.assertEqual(cells["legacy"]["voice_name"], "音色一")
        self.assertEqual(cells["voices/v2"]["bytes"], 101)

    def test_browse_candidates_prefer_content_md5_match(self) -> None:
        svc = self.library.add_service({
            "name": "假朗读服务", "url": "http://tts.invalid", "is_default": True,
        })["service"]
        identity, _ = self.library.identity_for_book(
            self.library.get_book_raw(self.book_id)
        )
        # 另一本同名但内容不同的书：不能因为名字对上就优先拿它
        other_file = self.tmp / "测试书-旧版.txt"
        other_file.write_text(
            "第一章 甲\n这是旧版本的内容。\n", encoding="utf-8"
        )
        other_id = self.library.add_book({
            "name": "测试书",
            "book_path": str(other_file),
            "audio_dir": "readaloud/测试书-旧版.readaloud",
        })["book"]["id"]
        remote_md5 = str(identity.get("book_md5") or "")
        remote_chapters = [
            {
                "index": row["index"],
                "title": row.get("title") or "",
                "md5": row.get("md5") or "",
            }
            for row in identity.get("chapters") or []
        ]

        def fake_get_json(base, path, timeout=None):
            if path == "/api/v1/reader/books":
                return {
                    "books": [{
                        "book_id": "remote-book",
                        "name": "测试书",
                        "md5": remote_md5,
                        "file_md5": identity.get("file_md5") or "",
                        "text_md5": identity.get("text_md5") or "",
                        "total": 2,
                        "storage_dir": "/remote",
                    }]
                }
            if path == "/api/v1/reader/books/remote-book/corpus":
                return {
                    "book_id": "remote-book",
                    "name": "测试书",
                    "chapters": remote_chapters,
                    "voices": [
                        {
                            "variant_id": "var-v1",
                            "voice_id": "v1",
                            "voice_name": "音色一",
                            "chapters": {
                                "0": {"chunks_done": 1, "chunks_total": 1,
                                      "duration_ms": 1000, "bytes": 100},
                                "1": {"chunks_done": 1, "chunks_total": 1,
                                      "duration_ms": 1000, "bytes": 101},
                            },
                        },
                        {
                            "variant_id": "var-v2",
                            "voice_id": "v2",
                            "voice_name": "音色二",
                            "chapters": {
                                "0": {"chunks_done": 2, "chunks_total": 2,
                                      "duration_ms": 4000, "bytes": 2048},
                                "1": {"chunks_done": 1, "chunks_total": 1,
                                      "duration_ms": 1000, "bytes": 512},
                            },
                        },
                    ],
                }
            raise AssertionError("unexpected path: " + path)

        self.library._tts_get_json = fake_get_json
        data = self.library.browse_service(svc["id"])
        row = data["books"][0]
        self.assertEqual(row["md5"], remote_md5)
        self.assertEqual(row["file_md5"], identity.get("file_md5"))
        self.assertEqual(row["text_md5"], identity.get("text_md5"))
        candidates = row["local_candidates"]
        self.assertEqual(candidates[0]["id"], self.book_id)
        self.assertTrue(candidates[0]["content_match"])
        self.assertTrue(any(c["id"] == other_id and not c["content_match"]
                            for c in candidates))
        # 本地音色一已有 2 章、音色二只有第 1 章：还缺音色二的第 0 章。
        self.assertEqual(row["downloadable_chapters"], 1)
        self.assertEqual(row["downloadable_cells"], 1)
        self.assertEqual(row["downloadable_chunks"], 2)
        self.assertEqual(row["downloadable_duration_ms"], 4000)
        self.assertEqual(row["downloadable_bytes"], 2048)
        self.assertEqual(row["downloadable_voices"], ["v2"])

    def test_browse_sorts_books_with_downloadable_data_first(self) -> None:
        svc = self.library.add_service({
            "name": "假朗读服务", "url": "http://tts.invalid", "is_default": True,
        })["service"]
        identity, _ = self.library.identity_for_book(
            self.library.get_book_raw(self.book_id)
        )
        remote_md5 = str(identity.get("book_md5") or "")
        chapters = [
            {
                "index": row["index"],
                "title": row.get("title") or "",
                "md5": row.get("md5") or "",
            }
            for row in identity.get("chapters") or []
        ]
        local_cells = {
            str(row["index"]): {
                "chunks_done": 1, "chunks_total": 1,
                "duration_ms": 1000, "bytes": 100,
            }
            for row in identity.get("chapters") or []
        }
        missing_cells = dict(local_cells)
        missing_cells["0"] = {
            "chunks_done": 2, "chunks_total": 2,
            "duration_ms": 3000, "bytes": 1024,
        }

        def fake_get_json(base, path, timeout=None):
            if path == "/api/v1/reader/books":
                return {
                    "books": [
                        {"book_id": "full-book", "name": "测试书",
                         "md5": remote_md5, "total": 2, "storage_dir": "/remote"},
                        {"book_id": "missing-book", "name": "测试书",
                         "md5": remote_md5, "total": 2, "storage_dir": "/remote"},
                    ]
                }
            if path.endswith("/full-book/corpus"):
                return {
                    "book_id": "full-book", "name": "测试书", "chapters": chapters,
                    "voices": [{
                        "variant_id": "var", "voice_id": "v1",
                        "voice_name": "音色一", "chapters": local_cells,
                    }],
                }
            if path.endswith("/missing-book/corpus"):
                return {
                    "book_id": "missing-book", "name": "测试书", "chapters": chapters,
                    "voices": [{
                        "variant_id": "var", "voice_id": "v1",
                        "voice_name": "音色一", "chapters": missing_cells,
                    }],
                }
            raise AssertionError("unexpected path: " + path)

        self.library._tts_get_json = fake_get_json
        data = self.library.browse_service(svc["id"])
        self.assertEqual(
            [row["book_id"] for row in data["books"]],
            ["missing-book", "full-book"],
        )
        missing = data["books"][0]
        full = data["books"][1]
        self.assertEqual(missing["downloadable_chapters"], 1)
        self.assertEqual(missing["downloadable_chunks"], 1)
        self.assertEqual(missing["downloadable_duration_ms"], 1500)
        self.assertEqual(missing["downloadable_bytes"], 512)
        self.assertEqual(full["downloadable_chapters"], 0)

    def test_full_cover_requires_every_chapter_sentence(self) -> None:
        public = self.library.get_book_public(self.book_id)
        self.assertTrue(public["audio_full_cover"])
        self.assertEqual((public["audio_full_cover_voice"] or {}).get("key"), "legacy")

        # 删掉覆盖全书的音色里的第 0 章后，另一个音色只有第 1 章，整本书不再完整
        self.library.delete_readaloud_data(self.book_id, {
            "chapters": [0],
            "voices": [{"key": "legacy"}],
        })
        public = self.library.get_book_public(self.book_id)
        self.assertFalse(public["audio_full_cover"])
        self.assertIsNone(public["audio_full_cover_voice"])

    def test_full_cover_uses_union_of_local_voices(self) -> None:
        # 音色一保留第 0 章，音色二只有第 1 章：并集覆盖全书，但单看任一音色都不完整
        self.library.delete_readaloud_data(self.book_id, {
            "chapters": [1],
            "voices": [{"key": "legacy"}],
        })
        public = self.library.get_book_public(self.book_id)
        self.assertTrue(public["audio_full_cover"])
        self.assertIsNone(public["audio_full_cover_voice"])

    def test_full_cover_ignores_chunks_whose_audio_is_missing(self) -> None:
        (self.audio / "c0001-000.wav").unlink()
        (self.audio / "voices" / "v2" / "c0001-000.wav").unlink()
        public = self.library.get_book_public(self.book_id)
        self.assertFalse(public["audio_full_cover"])

    def test_remote_extra_detects_only_missing_local_voice_chapters(self) -> None:
        coverage = {
            "voices": {
                "legacy": {
                    "chapters": {
                        0: {"complete": True},
                        1: {"complete": True},
                    }
                }
            }
        }
        data = {
            "remote": {"available": True, "book_id": "remote-book"},
            "chapters": [
                {
                    "index": 0,
                    "local": [{"key": "legacy", "voice_id": "v1", "chunks": 1}],
                    "voices": [{"voice_id": "v1", "chunks_done": 1}],
                },
                {
                    "index": 1,
                    "local": [{"key": "legacy", "voice_id": "v1", "chunks": 1}],
                    "voices": [
                        {"voice_id": "v1", "chunks_done": 1},
                        {"voice_id": "v2", "chunks_done": 1},
                    ],
                },
            ],
        }
        extra = self.library._remote_extra_from_corpora(data, coverage)
        self.assertEqual(extra["chapters"], [1])
        self.assertEqual(extra["voices"], ["v2"])
        self.assertEqual(extra["cells"], 1)
        self.assertEqual(extra["chunks"], 1)

        data["chapters"][1]["voices"] = [{"voice_id": "v1", "chunks_done": 1}]
        self.assertIsNone(self.library._remote_extra_from_corpora(data, coverage))

    def test_remote_scan_exposes_downloadable_flag_in_book_public(self) -> None:
        (self.data_dir / "services.json").write_text(
            json.dumps({
                "version": 1,
                "services": [{
                    "id": "svc_fake",
                    "name": "假服务",
                    "url": "http://tts.invalid",
                    "is_default": True,
                }],
            }),
            encoding="utf-8",
        )
        fake = {
            "remote": {"available": True, "book_id": "remote-book", "name": "测试书"},
            "chapters": [
                {
                    "index": 0,
                    "local": [{"key": "legacy", "voice_id": "v1", "chunks": 1}],
                    "voices": [{"voice_id": "v1", "chunks_done": 1}],
                },
                {
                    "index": 1,
                    "local": [{"key": "legacy", "voice_id": "v1", "chunks": 1}],
                    "voices": [
                        {"voice_id": "v1", "chunks_done": 1},
                        {"voice_id": "v2", "chunks_done": 1},
                    ],
                },
            ],
        }
        self.library.readaloud_corpora = lambda *args, **kwargs: fake
        self.library._scan_remote_availability()

        snapshot = self.library.remote_status_snapshot()
        self.assertEqual(
            snapshot["books"][self.book_id]["services"][0]["voices"], ["v2"]
        )
        public = self.library.get_book_public(self.book_id)
        self.assertTrue(public["audio_remote_downloadable"])
        self.assertEqual(public["audio_remote_services"][0]["name"], "假服务")
        state = self.library.state()
        book = next(row for row in state["books"] if row["id"] == self.book_id)
        self.assertTrue(book["audio_remote_downloadable"])

    def test_delete_book_removes_files_and_related_data(self) -> None:
        self.library.set_progress({
            "book_id": self.book_id, "chapter": 1, "frac": 0.5,
        })
        self.library.merge_bookmarks({
            "book_id": self.book_id,
            "bookmarks": [{"id": "bm1", "chapter": 0, "text": "x"}],
        })

        result = self.library.delete_book(self.book_id)
        self.assertTrue(result["ok"])
        self.assertFalse(self.book_file.exists())
        self.assertFalse(self.audio.exists())
        self.assertNotIn(self.book_id, self.library.state()["progress"])
        self.assertNotIn(
            f"lib:{self.book_id}",
            self.library.list_bookmarks()["items"],
        )
        with self.assertRaises(server.ApiError):
            self.library.get_book_raw(self.book_id)

    def test_delete_selected_voice_and_chapter_only(self) -> None:
        result = self.library.delete_readaloud_data(self.book_id, {
            "chapters": [1],
            "voices": [{"key": "legacy"}],
        })
        self.assertTrue(result["ok"])
        self.assertEqual(result["deleted"]["chapters"], 1)
        self.assertEqual(result["deleted"]["files"], 2)
        self.assertGreater(result["deleted"]["bytes"], 100)

        legacy_index = json.loads(
            (self.audio / "index.json").read_text(encoding="utf-8")
        )
        self.assertEqual([row["index"] for row in legacy_index["chapters"]], [0])
        self.assertTrue((self.audio / "c0000-000.wav").is_file())
        self.assertFalse((self.audio / "c0001-000.wav").exists())
        self.assertFalse((self.audio / "c0001-000.json").exists())
        # 另一个音色的同一章不受影响
        self.assertTrue((self.audio / "voices" / "v2" / "c0001-000.wav").is_file())

        voices = self.library.readaloud_voices(
            self.library.get_book_raw(self.book_id)
        )["voices"]
        by_key = {row["key"]: row for row in voices}
        self.assertEqual(by_key["legacy"]["chapters"], 1)
        self.assertEqual(by_key["voices/v2"]["chapters"], 1)

    def test_delete_by_voice_id_removes_empty_corpus_dir(self) -> None:
        result = self.library.delete_readaloud_data(self.book_id, {
            "chapters": [1],
            "voices": [{"voice_id": "v2"}],
        })
        self.assertTrue(result["ok"])
        self.assertEqual(result["deleted"]["voices"][0]["key"], "voices/v2")
        self.assertFalse((self.audio / "voices" / "v2").exists())
        # 旧版平铺目录里的第 1 章仍然保留
        self.assertTrue((self.audio / "c0001-000.wav").is_file())
        # 没有可删数据时返回 400
        with self.assertRaises(server.ApiError) as ctx:
            self.library.delete_readaloud_data(self.book_id, {
                "chapters": [1],
                "voices": [{"voice_id": "v2"}],
            })
        self.assertEqual(ctx.exception.status, 400)

    def test_delete_by_voice_id_when_legacy_index_has_no_voice_meta(self) -> None:
        # 旧版 index.json 可能没有 voice_id / voice_name，只能从分段 manifest 里识别
        index_path = self.audio / "index.json"
        index = json.loads(index_path.read_text(encoding="utf-8"))
        index.pop("voice_id", None)
        index.pop("voice_name", None)
        index_path.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
        for stem in ("c0000-000", "c0001-000"):
            manifest_path = self.audio / f"{stem}.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest.update({"voice_id": "v1", "voice_name": "音色一"})
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
            )
        voices = self.library.readaloud_voices(
            self.library.get_book_raw(self.book_id)
        )["voices"]
        legacy = next(row for row in voices if row["key"] == "legacy")
        self.assertEqual(legacy["voice_id"], "v1")

        result = self.library.delete_readaloud_data(self.book_id, {
            "chapters": [0, 1],
            "voices": [{"voice_id": "v1"}],
        })
        self.assertTrue(result["ok"])
        self.assertEqual(result["deleted"]["chapters"], 2)
        self.assertFalse((self.audio / "index.json").exists())
        self.assertFalse((self.audio / "c0000-000.wav").exists())
        # 另一个音色的数据保留
        self.assertTrue((self.audio / "voices" / "v2" / "c0001-000.wav").is_file())


if __name__ == "__main__":
    unittest.main()
