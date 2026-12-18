# -*- coding: utf-8 -*-
"""阅读器逐段实时合成 / 服务端语料下载 / 下一章预取的关键逻辑与脚本语法。"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests._tempdirs import temporary_directory  # noqa: E402


class ReaderLiveTests(unittest.TestCase):
    def test_reader_has_paragraph_synth_and_sixty_second_prefetch(self) -> None:
        html = (ROOT / "ds2V2.html").read_text(encoding="utf-8")
        for marker in (
            "function ensureLiveAudio",
            "function playLiveAi",
            "function maybePrefetchNextChapter",
            "function prewarmNextChapterLive",
            "function buildLiveParagraphChunks",
            "function startLiveAiParagraph",
            "function requestWholeChapterPrefetch",
            "function downloadVoiceChapterIfAvailable",
            "function showCorpusWaitPrompt",
            "/api/v1/tts",
            "LIVE_PREFETCH_REMAIN_MS = 60000",
            "remain > 60000",
            "idx > state.current + 2",
            "download_only: true",
            "max_chars",
            "got !== wanted",
            "function resetChapterVoiceCache",
            "function statusForSelectedVoice",
            "LIVE_TTS_TIMEOUT_MIN_MS",
            "合成超时",
            "overwrite: false",
            "不同音色在本地和服务器分别保存",
            "AI 音色实时逐段合成",
            "正在下载/合成",
            "本章剩余 &gt;60s",
            "IS_APPLE_SAFARI",
            "LOCAL_AUDIO_FORMAT",
            "format=' + encodeURIComponent(LOCAL_AUDIO_FORMAT)",
        ):
            self.assertIn(marker, html)
        self.assertNotIn("id=\"genOverwrite\"", html)
        self.assertNotIn("覆盖已生成", html)

    def test_click_play_stops_old_audio_before_async_setup(self) -> None:
        html = (ROOT / "ds2V2.html").read_text(encoding="utf-8")
        start = html.index("async function playFrom(idx, partIdx)")
        end = html.index("function afterPlaybackStarted", start)
        body = html[start:end]
        self.assertIn("点句即停", body)
        stop = body.index("haltAll();")
        settings = body.index("await refreshPauseSettings();")
        self.assertLess(stop, settings)

    def test_click_on_current_sentence_also_jumps_to_it(self) -> None:
        html = (ROOT / "ds2V2.html").read_text(encoding="utf-8")
        start = html.index("  content.addEventListener('click'")
        end = html.index("$('#btnOpen')", start)
        body = html[start:end]
        self.assertIn("playFrom(idx, partIdx);", body)
        self.assertIn("closest('.part')", body)
        self.assertNotIn("tts.idx === idx", body)

    def test_inline_reader_script_parses(self) -> None:
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            self.skipTest("没有 Node")
        html = (ROOT / "ds2V2.html").read_text(encoding="utf-8")
        scripts = re.findall(
            r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S | re.I
        )
        self.assertTrue(scripts)
        with temporary_directory("ebook-reader-js-") as tmp:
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
