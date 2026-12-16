# -*- coding: utf-8 -*-
"""朗读数据查看 / 删除接口的单元测试（不依赖朗读服务）。"""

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


class ReadaloudManageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ebook-readaloud-"))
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

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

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
