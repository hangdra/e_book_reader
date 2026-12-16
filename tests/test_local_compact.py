# -*- coding: utf-8 -*-
"""本机朗读数据压缩：预览、转码、索引对齐与“已符合格式不操作”。"""

from __future__ import annotations

import json
import math
import shutil
import struct
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server  # noqa: E402


def _write_wav(path: Path, seconds: float = 0.2, sample_rate: int = 24000) -> None:
    frames = int(seconds * sample_rate)
    samples = bytearray()
    for index in range(frames):
        value = int(1200 * math.sin(2 * math.pi * 220 * index / sample_rate))
        samples.extend(struct.pack("<h", value))
    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(sample_rate)
        fh.writeframes(bytes(samples))


class LocalCompactTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ebook-compact-"))
        self.data_dir = self.tmp / "data"
        self.library = server.Library(self.data_dir)
        self.book_file = self.tmp / "测试书.txt"
        self.book_file.write_text("第一章\n这是测试。\n", encoding="utf-8")
        created = self.library.add_book({
            "name": "测试书",
            "book_path": str(self.book_file),
            "audio_dir": "readaloud/测试书.readaloud",
        })
        self.book_id = created["book"]["id"]
        self.audio = self.data_dir / "readaloud" / "测试书.readaloud"
        self._write_corpus(self.audio, chunks=2)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def _write_chunk(corpus: Path, chapter: int, chunk: int, *,
                     ext: str = "wav", fmt: str = "wav",
                     hours_text: str = "测试", audio_bytes: bytes | None = None) -> dict:
        stem = f"c{chapter:04d}-{chunk:03d}"
        audio_path = corpus / f"{stem}.{ext}"
        if audio_bytes is not None:
            audio_path.write_bytes(audio_bytes)
        elif ext == "wav":
            _write_wav(audio_path)
        else:
            # 非 wav 的源文件在测试里只用于扫描；真正转码的测试从 wav 开始。
            audio_path.write_bytes(b"\x00" * 64)
        manifest = {
            "chapter": chapter,
            "chunk": chunk,
            "first": chunk * 10,
            "count": 10,
            "hash": f"hash-{chapter}-{chunk}",
            "duration_ms": 200,
            "sample_rate": 24000,
            "bytes": audio_path.stat().st_size,
            "engine": "qtts",
            "voice_id": "v_test",
            "voice_name": "测试音色",
            "speed": 1,
            "format": fmt,
            "ext": ext,
            "segments": [{
                "index": 0,
                "text": hours_text,
                "start_ms": 0,
                "duration_ms": 200,
                "pause_after_ms": 0,
            }],
        }
        (corpus / f"{stem}.json").write_text(
            json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
        )
        return {
            "index": chunk,
            "first": chunk * 10,
            "count": 10,
            "duration_ms": 200,
            "bytes": manifest["bytes"],
            "file": f"{stem}.{ext}",
            "manifest": f"{stem}.json",
        }

    def _write_corpus(self, corpus: Path, chunks: int = 2) -> None:
        corpus.mkdir(parents=True, exist_ok=True)
        rows = [
            self._write_chunk(corpus, 0, chunk)
            for chunk in range(chunks)
        ]
        index = {
            "version": 1,
            "book_id": "bk_test",
            "name": "测试书",
            "voice_id": "v_test",
            "voice_name": "测试音色",
            "chapters": [{"index": 0, "title": "第1章", "chunks": rows}],
        }
        (corpus / "index.json").write_text(
            json.dumps(index, ensure_ascii=False), encoding="utf-8"
        )

    def _wait_job(self, job_id: str, timeout: float = 30.0) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = self.library.get_sync_job(self.book_id, job_id)["job"]
            if job and job.get("status") != "running":
                return job
            time.sleep(0.05)
        self.fail("压缩任务超时")

    def test_preview_then_compress_updates_audio_manifest_and_index(self) -> None:
        if not server.find_ffmpeg():
            self.skipTest("需要 ffmpeg")
        before_size = sum(
            path.stat().st_size for path in self.audio.rglob("*") if path.is_file()
        )
        preview = self.library.compact_preview(self.book_id, "opus")
        self.assertEqual(preview["format"], "opus")
        self.assertFalse(preview["noop"])
        self.assertEqual(preview["would_convert"], 2)
        self.assertTrue(preview["ffmpeg_available"])
        self.assertEqual(
            [item["format"] for item in preview["local"]["formats"]], ["wav"]
        )

        started = self.library.start_local_compact(self.book_id, {"format": "opus"})
        self.assertFalse(started["noop"])
        job = self._wait_job(started["job"]["id"])
        self.assertEqual(job["status"], "done", job.get("message"))
        self.assertEqual(job["converted_chunks"], 2)

        for chunk in range(2):
            stem = f"c0000-{chunk:03d}"
            self.assertTrue((self.audio / f"{stem}.ogg").is_file())
            self.assertFalse((self.audio / f"{stem}.wav").exists())
            manifest = json.loads(
                (self.audio / f"{stem}.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["format"], "opus")
            self.assertEqual(manifest["ext"], "ogg")
            self.assertEqual(
                manifest["bytes"], (self.audio / f"{stem}.ogg").stat().st_size
            )
            self.assertTrue(manifest.get("segments"), "分段信息必须保留")

        index = json.loads((self.audio / "index.json").read_text(encoding="utf-8"))
        for chunk, row in zip(index["chapters"][0]["chunks"], range(2)):
            self.assertEqual(chunk["file"], f"c0000-{row:03d}.ogg")
            self.assertEqual(
                chunk["bytes"],
                (self.audio / f"c0000-{row:03d}.ogg").stat().st_size,
            )

        after_size = sum(
            path.stat().st_size for path in self.audio.rglob("*") if path.is_file()
        )
        self.assertLess(after_size, before_size)

        # 再压一次：已经全部符合 opus，不创建任务，文件保持不变。
        again = self.library.compact_preview(self.book_id, "opus")
        self.assertTrue(again["noop"])
        self.assertEqual(again["would_convert"], 0)
        self.assertEqual(again["already"], 2)
        result = self.library.start_local_compact(self.book_id, {"format": "opus"})
        self.assertTrue(result["noop"])
        self.assertIsNone(result["job"])
        self.assertFalse(self.library.get_active_sync_job().get("job"))

    def test_already_conforming_format_is_noop(self) -> None:
        corpus = self.audio
        # 把第一个块改成 ogg，第二个保持 wav：预览只应转换 1 块。
        self._write_chunk(corpus, 0, 0, ext="ogg", fmt="opus",
                          audio_bytes=b"OggS" + b"\x00" * 32)
        preview = self.library.compact_preview(self.book_id, "opus")
        self.assertEqual(preview["would_convert"], 1)
        self.assertEqual(preview["already"], 1)
        # 选 wav：已经是 opus 的块比 wav 小，不能反向转成 wav，只保留原样。
        preview_wav = self.library.compact_preview(self.book_id, "wav")
        self.assertEqual(preview_wav["would_convert"], 0)
        self.assertEqual(preview_wav["already"], 1)
        self.assertEqual(preview_wav["would_keep_smaller"], 1)
        self.assertTrue(preview_wav["noop"])
        # 选 m4a：只压缩 wav 块，已更小的 opus 块保留。
        preview_m4a = self.library.compact_preview(self.book_id, "m4a")
        self.assertEqual(preview_m4a["would_convert"], 1)
        self.assertEqual(preview_m4a["already"], 0)
        self.assertEqual(preview_m4a["would_keep_smaller"], 1)
        self.assertFalse(preview_m4a["noop"])
        formats = {row["format"]: row for row in preview_m4a["formats"]}
        self.assertEqual(formats["opus"]["convertible"], 1)
        self.assertEqual(formats["m4a"]["convertible"], 1)
        self.assertEqual(formats["mp3"]["convertible"], 1)
        self.assertEqual(formats["flac"]["convertible"], 1)
        self.assertEqual(formats["wav"]["convertible"], 0)

    def test_all_opus_disables_bigger_targets(self) -> None:
        corpus = self.audio
        index_path = corpus / "index.json"
        index = json.loads(index_path.read_text(encoding="utf-8"))
        rows = []
        for chunk in range(2):
            rows.append(self._write_chunk(
                corpus, 0, chunk, ext="ogg", fmt="opus",
                audio_bytes=b"OggS" + b"\x00" * 32,
            ))
            (corpus / f"c0000-{chunk:03d}.wav").unlink()
        index["chapters"][0]["chunks"] = rows
        index_path.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")

        preview = self.library.compact_preview(self.book_id, "opus")
        self.assertTrue(preview["noop"])
        self.assertEqual(preview["would_convert"], 0)
        self.assertEqual(preview["already"], 2)
        # 全部已经是体积最小的 opus：所有更高码率目标都不可压缩。
        for format_name in ("m4a", "mp3", "flac", "wav"):
            other = self.library.compact_preview(self.book_id, format_name)
            self.assertTrue(other["noop"], format_name)
            self.assertEqual(other["would_convert"], 0, format_name)
            self.assertEqual(other["would_keep_smaller"], 2, format_name)
            self.assertEqual(
                {row["format"]: row["convertible"] for row in other["formats"]},
                {"opus": 0, "m4a": 0, "mp3": 0, "flac": 0, "wav": 0},
                format_name,
            )
        result = self.library.start_local_compact(self.book_id, {"format": "m4a"})
        self.assertTrue(result["noop"])
        self.assertIsNone(result["job"])

    def test_compact_never_transcodes_smaller_chunks(self) -> None:
        if not server.find_ffmpeg():
            self.skipTest("需要 ffmpeg")
        corpus = self.audio
        # 第 0 块已是 opus（内容仅用于占位，不应被读取/转码），第 1 块是 wav。
        old_ogg = self._write_chunk(
            corpus, 0, 0, ext="ogg", fmt="opus",
            audio_bytes=b"OggS" + b"\x00" * 32,
        )
        index_path = corpus / "index.json"
        index = json.loads(index_path.read_text(encoding="utf-8"))
        index["chapters"][0]["chunks"][0] = old_ogg
        index_path.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
        (corpus / "c0000-000.wav").unlink()

        preview = self.library.compact_preview(self.book_id, "m4a")
        self.assertEqual(preview["would_convert"], 1)
        started = self.library.start_local_compact(self.book_id, {"format": "m4a"})
        job = self._wait_job(started["job"]["id"])
        self.assertEqual(job["status"], "done", job.get("message"))
        self.assertEqual(job["converted_chunks"], 1)
        # opus 块原样保留，不生成 m4a；wav 块转成 m4a。
        self.assertTrue((corpus / "c0000-000.ogg").is_file())
        self.assertFalse((corpus / "c0000-000.m4a").exists())
        self.assertTrue((corpus / "c0000-001.m4a").is_file())
        self.assertFalse((corpus / "c0000-001.wav").exists())
        manifest = json.loads(
            (corpus / "c0000-000.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["format"], "opus")

    def test_manifest_ext_preferred_and_stale_duplicate_cleaned(self) -> None:
        if not server.find_ffmpeg():
            self.skipTest("需要 ffmpeg")
        corpus = self.audio
        stem = "c0000-000"
        # 模拟上次中断：同时留下旧 wav 和新 ogg，manifest 指向 ogg。
        old_wav = corpus / f"{stem}.wav"
        old_wav.write_bytes(b"RIFF" + b"\x00" * 128)
        self._write_chunk(corpus, 0, 0, ext="ogg", fmt="opus",
                          audio_bytes=b"OggS" + b"\x00" * 64)
        preview = self.library.compact_preview(self.book_id, "opus")
        # 这个块已经算符合 opus；另一个 wav 块仍需转换。
        self.assertEqual(preview["already"], 1)
        self.assertEqual(preview["would_convert"], 1)
        started = self.library.start_local_compact(self.book_id, {"format": "opus"})
        job = self._wait_job(started["job"]["id"])
        self.assertEqual(job["status"], "done", job.get("message"))
        # 已符合格式的块不应被重新编码，但残留的旧 wav 会被清理。
        self.assertTrue((corpus / f"{stem}.ogg").is_file())
        self.assertFalse(old_wav.exists())

    def test_missing_ffmpeg_refuses_to_start(self) -> None:
        original = server.find_ffmpeg
        server.find_ffmpeg = lambda: ""
        try:
            preview = self.library.compact_preview(self.book_id, "opus")
            self.assertFalse(preview["ffmpeg_available"])
            with self.assertRaises(server.ApiError) as ctx:
                self.library.start_local_compact(self.book_id, {"format": "opus"})
            self.assertEqual(ctx.exception.status, 400)
            # 文件必须原样保留。
            self.assertTrue((self.audio / "c0000-000.wav").is_file())
            self.assertFalse((self.audio / "c0000-000.ogg").exists())
        finally:
            server.find_ffmpeg = original

    def test_bad_source_is_reported_and_leaves_files_untouched(self) -> None:
        if not server.find_ffmpeg():
            self.skipTest("需要 ffmpeg")
        bad = self.audio / "c0000-000.wav"
        bad.write_bytes(b"not audio at all")
        started = self.library.start_local_compact(self.book_id, {"format": "opus"})
        job = self._wait_job(started["job"]["id"])
        # 另一块能正常转码，所以是“部分完成”；坏块原样保留，不生成空文件。
        self.assertEqual(job["status"], "done", job.get("message"))
        self.assertEqual(job["failed"], 1)
        self.assertTrue(bad.is_file())
        self.assertFalse((self.audio / "c0000-000.ogg").exists())
        self.assertTrue((self.audio / "c0000-001.ogg").is_file())
        self.assertFalse((self.audio / "c0000-001.wav").exists())

    def test_supported_formats_all_convert(self) -> None:
        if not server.find_ffmpeg():
            self.skipTest("需要 ffmpeg")
        for format_name in ("m4a", "mp3", "flac"):
            # 每轮换回 wav 源
            shutil.rmtree(self.audio, ignore_errors=True)
            self._write_corpus(self.audio, chunks=1)
            started = self.library.start_local_compact(
                self.book_id, {"format": format_name}
            )
            self.assertFalse(started["noop"], format_name)
            job = self._wait_job(started["job"]["id"])
            self.assertEqual(job["status"], "done", (format_name, job.get("message")))
            ext = server.COMPACT_FORMAT_MAP[format_name]["ext"]
            self.assertTrue((self.audio / f"c0000-000.{ext}").is_file(), format_name)
            self.assertFalse((self.audio / "c0000-000.wav").exists(), format_name)


if __name__ == "__main__":
    unittest.main()
