# -*- coding: utf-8 -*-
"""Safari / iPad 本地语料：Ogg Opus 按需转成 M4A 后播放。"""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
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


class SafariAudioTranscodeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ebook-safari-audio-"))
        self.data_dir = self.tmp / "data"
        self.library = server.Library(self.data_dir)
        self.book_file = self.tmp / "测试书.txt"
        self.book_file.write_text("第一章\n测试朗读。\n", encoding="utf-8")
        created = self.library.add_book({
            "name": "测试书",
            "book_path": str(self.book_file),
            "audio_dir": "readaloud/测试书.readaloud",
        })
        self.book_id = created["book"]["id"]
        self.audio = self.data_dir / "readaloud" / "测试书.readaloud"
        self.audio.mkdir(parents=True, exist_ok=True)
        self._write_opus_corpus()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_opus_corpus(self) -> None:
        ffmpeg = server.find_ffmpeg()
        if not ffmpeg:
            self.skipTest("需要 ffmpeg")
        wav = self.audio / "source.wav"
        _write_wav(wav)
        opus = self.audio / "c0000-000.ogg"
        result = subprocess.run(
            [ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
             "-i", str(wav), "-c:a", "libopus", "-b:a", "24k", str(opus)],
            capture_output=True, text=True,
        )
        wav.unlink(missing_ok=True)
        if result.returncode != 0 or not opus.is_file():
            self.skipTest("ffmpeg 没有 libopus 编码器")
        (self.audio / "c0000-000.json").write_text(
            json.dumps({
                "chapter": 0,
                "chunk": 0,
                "first": 0,
                "count": 1,
                "format": "opus",
                "ext": "ogg",
                "duration_ms": 200,
                "segments": [{
                    "index": 0,
                    "text": "测试朗读。",
                    "start_ms": 0,
                    "duration_ms": 200,
                }],
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        (self.audio / "index.json").write_text(
            json.dumps({
                "version": 1,
                "name": "测试书",
                "voice_id": "v_test",
                "voice_name": "测试音色",
                "chapters": [{
                    "index": 0,
                    "title": "第1章",
                    "chunks": [{
                        "index": 0,
                        "first": 0,
                        "count": 1,
                        "file": "c0000-000.ogg",
                        "manifest": "c0000-000.json",
                        "bytes": opus.stat().st_size,
                        "duration_ms": 200,
                    }],
                }],
            }, ensure_ascii=False),
            encoding="utf-8",
        )

    def _start_server(self) -> str:
        httpd = server.AppServer(("127.0.0.1", 0), server.Handler, self.library)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return f"http://127.0.0.1:{httpd.server_address[1]}"

    def _get(self, url: str, headers: dict | None = None):
        request = urllib.request.Request(url, headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=20) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers, exc.read()

    def test_format_query_transcodes_opus_to_m4a_and_caches(self) -> None:
        base = self._start_server()
        url = f"{base}/api/library/books/{self.book_id}/readaloud/c0000-000.ogg"
        status, headers, body = self._get(url + "?voice=legacy&format=m4a",
                                          {"Range": "bytes=0-31"})
        self.assertEqual(status, 206, body[:200])
        self.assertIn("audio/mp4", headers.get("Content-Type", ""))
        self.assertIn(b"ftyp", body[:16])
        cache_dir = self.data_dir / ".cache" / "readaloud-audio"
        cached = list(cache_dir.glob("*.m4a"))
        self.assertEqual(len(cached), 1, cached)

        status2, headers2, body2 = self._get(url + "?voice=legacy&format=m4a",
                                             {"Range": "bytes=0-31"})
        self.assertEqual(status2, 206)
        self.assertEqual(body2, body)
        self.assertEqual(len(list(cache_dir.glob("*.m4a"))), 1)

    def test_without_format_query_keeps_original_audio(self) -> None:
        base = self._start_server()
        url = f"{base}/api/library/books/{self.book_id}/readaloud/c0000-000.ogg"
        status, headers, body = self._get(url + "?voice=legacy",
                                          {"Range": "bytes=0-31"})
        self.assertEqual(status, 206)
        self.assertIn("audio/ogg", headers.get("Content-Type", ""))
        self.assertIn(b"OggS", body)
        self.assertFalse((self.data_dir / ".cache").exists())

    def test_old_ipad_and_safari_pages_get_m4a_without_format_query(self) -> None:
        base = self._start_server()
        url = f"{base}/api/library/books/{self.book_id}/readaloud/c0000-000.ogg?voice=legacy"
        ipad_ua = (
            "Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
        )
        status, headers, body = self._get(url, {
            "Range": "bytes=0-31",
            "User-Agent": ipad_ua,
        })
        self.assertEqual(status, 206)
        self.assertIn("audio/mp4", headers.get("Content-Type", ""))
        self.assertIn(b"ftyp", body[:16])

        mac_safari_ua = (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/26.6 Safari/605.1.15"
        )
        status, headers, body = self._get(url, {
            "Range": "bytes=0-31",
            "User-Agent": mac_safari_ua,
        })
        self.assertEqual(status, 206)
        self.assertIn("audio/mp4", headers.get("Content-Type", ""))

    def test_chrome_user_agent_keeps_original_audio(self) -> None:
        base = self._start_server()
        url = f"{base}/api/library/books/{self.book_id}/readaloud/c0000-000.ogg?voice=legacy"
        chrome_ua = (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
        status, headers, body = self._get(url, {
            "Range": "bytes=0-31",
            "User-Agent": chrome_ua,
        })
        self.assertEqual(status, 206)
        self.assertIn("audio/ogg", headers.get("Content-Type", ""))
        self.assertIn(b"OggS", body)

    def test_user_agent_format_detection(self) -> None:
        cases = [
            ("Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) Safari/604.1", True),
            ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) CriOS/131 Safari/604.1", True),
            ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18.0 Safari/605.1.15", True),
            ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/131 Safari/537.36", False),
            ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Firefox/131.0", False),
            ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131 Safari/537.36", False),
            ("", False),
        ]
        for user_agent, expected in cases:
            with self.subTest(user_agent=user_agent):
                self.assertEqual(server.needs_safari_audio_format(user_agent), expected)

    def test_already_compatible_source_is_served_as_is(self) -> None:
        source = self.audio / "c0000-001.m4a"
        source.write_bytes(b"fake-m4a")
        self.assertEqual(self.library.readaloud_audio_for_format(source, "m4a"), source)

    def test_unknown_format_is_rejected_and_missing_ffmpeg_is_clear(self) -> None:
        source = self.audio / "c0000-000.ogg"
        with self.assertRaises(server.ApiError):
            self.library.readaloud_audio_for_format(source, "flac")
        original = server.find_ffmpeg
        server.find_ffmpeg = lambda: ""
        try:
            with self.assertRaises(server.ApiError) as ctx:
                self.library.readaloud_audio_for_format(source, "m4a")
            self.assertIn("ffmpeg", str(ctx.exception))
        finally:
            server.find_ffmpeg = original


if __name__ == "__main__":
    unittest.main()
