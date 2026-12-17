# -*- coding: utf-8 -*-
"""阅读器实时逐句合成 / 下一章预取的关键逻辑与脚本语法。"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReaderLiveTests(unittest.TestCase):
    def test_reader_has_live_sentence_synth_and_thirty_second_prefetch(self) -> None:
        html = (ROOT / "ds2V2.html").read_text(encoding="utf-8")
        for marker in (
            "function ensureLiveAudio",
            "function playLiveAi",
            "function maybePrefetchNextChapter",
            "function prewarmNextChapterLive",
            "/api/v1/tts",
            "remain > 30000",
            "AI 音色实时逐句合成",
            "剩余 &gt;30s 整章合成",
        ):
            self.assertIn(marker, html)

    def test_inline_reader_script_parses(self) -> None:
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            self.skipTest("没有 Node")
        html = (ROOT / "ds2V2.html").read_text(encoding="utf-8")
        scripts = re.findall(
            r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S | re.I
        )
        self.assertTrue(scripts)
        with tempfile.TemporaryDirectory(prefix="ebook-reader-js-") as tmp:
            for i, js in enumerate(scripts):
                path = Path(tmp) / f"reader-{i}.js"
                path.write_text(js, encoding="utf-8")
                result = subprocess.run(
                    [node, "--check", str(path)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                self.assertEqual(result.returncode, 0, result.stderr[:1200])


if __name__ == "__main__":
    unittest.main()
