# -*- coding: utf-8 -*-
"""后台批量合成页：静态页面与朗读服务选项接口。"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server  # noqa: E402


class BatchPageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ebook-batch-"))
        self.library = server.Library(self.tmp / "data")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_batch_page_contains_upload_voice_type_and_char_progress(self) -> None:
        html = self.library.batch_html().decode("utf-8")
        for text in (
            "上传并登记", "音色", "语料类型", "开始合成",
            "合成语料句子", "合成字数", "当前批", "batchLine",
            "全选", "已选", "预估总时间", "预估剩余时间", "实际已执行",
            "合成块（排序后长度相近的分批，整批写入中间文件即完成）",
            "中间态完成数据（等待合并最终落盘）", "intermediateStat",
            "batchHint", "等待本任务首批句子合成完成",
            "选择此章节及以后", "chapterWarn", "chapter-utils.js",
            "跳过合成", "serverChapterPercent",
            "跳过 TTS 合成",
            "每千字耗时", "perThousandSeconds",
            "实时率 RTF", "RTF（实时率）", "纯合成耗时 ÷ 合成的语料可播放时长",
            "缓存命中不计入",
            "rtfValue", "rtfDetail", "/api/library/synth-stats", "data-tip",
            "resumeActiveJob", "/api/library/sync/active",
            "本地已有数据", "服务器合成数据", "待下载", "localChapterPercent",
            "选择已收录的本地电子书", "localBook", "localPane", "uploadPane",
            "使用这本书", "bookSource",
        ):
            self.assertIn(text, html)
        self.assertLess(
            html.index("音色与语料类型"),
            html.index("选择章节（默认全选）"),
        )
        self.assertLess(
            html.index("选择章节（默认全选）"),
            html.index('id="startBtn"'),
        )
        self.assertIn("reader/options", html)
        self.assertIn("profile", html)
        self.assertIn("selectedChapters", html)

    def test_js_chapter_utils_suite(self) -> None:
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            self.skipTest("没有 Node，跳过章节校验 JS 用例")
        result = subprocess.run(
            [node, str(ROOT / "tests" / "chapter_utils.test.js")],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("passed: 28 cases", result.stdout)

    def test_reader_options_returns_profiles_and_non_draft_voices(self) -> None:
        service = self.library.list_services()[0]
        self.library._tts_get_json = lambda base, path, timeout=15: {
            "settings": {"profile": "m4a-48", "format": "m4a"},
            "chunk_sentences": 10,
            "profiles": [
                {"id": "opus-24", "label": "Opus 24 kbps"},
                {"id": "m4a-48", "label": "M4A 48 kbps"},
            ],
        }
        self.library._remote_voice_catalog = lambda base: [
            {"voice_id": "v1", "name": "音色一", "status": "active"},
            {"voice_id": "draft", "name": "草稿", "status": "draft"},
        ]
        data = self.library.reader_options(service["id"])
        self.assertEqual(data["settings"]["profile"], "m4a-48")
        self.assertEqual(data["chunk_sentences"], 10)
        self.assertEqual([p["id"] for p in data["profiles"]], ["opus-24", "m4a-48"])
        self.assertEqual([v["voice_id"] for v in data["voices"]], ["v1"])
        self.assertEqual(data["error"], "")

    def test_reader_options_reports_service_error(self) -> None:
        service = self.library.list_services()[0]

        def fail(base, path, timeout=15):
            raise server.ApiError(502, "朗读服务不可用")

        self.library._tts_get_json = fail
        data = self.library.reader_options(service["id"])
        self.assertIn("朗读服务不可用", data["error"])
        self.assertEqual(data["profiles"], [])

    def test_synth_stats_proxies_recent_synthesis_rtf(self) -> None:
        service = self.library.list_services()[0]
        seen = {}

        def fake(base, path, timeout=15):
            seen["path"] = path
            return {
                "limit": 5,
                "samples": 3,
                "synth_ms": 1500,
                "audio_ms": 6000,
                "rtf": 0.25,
                "items": [
                    {
                        "ts": "2026-01-01T00:00:00+00:00",
                        "elapsed_ms": 500,
                        "audio_ms": 2000,
                        "voice_id": "v1",
                        "engine": "qwen3tts",
                        "speed": 1.0,
                        "chars": 12,
                    }
                ],
            }

        self.library._tts_get_json = fake
        data = self.library.synth_stats(service["id"], 5)
        self.assertEqual(seen["path"], "/api/v1/reader/synth-stats?limit=5")
        self.assertEqual(data["samples"], 3)
        self.assertEqual(data["synth_ms"], 1500)
        self.assertEqual(data["audio_ms"], 6000)
        self.assertEqual(data["rtf"], 0.25)
        self.assertEqual(data["error"], "")
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["elapsed_ms"], 500)

    def test_synth_stats_reports_service_error(self) -> None:
        service = self.library.list_services()[0]

        def fail(base, path, timeout=15):
            raise server.ApiError(502, "朗读服务不可用")

        self.library._tts_get_json = fail
        data = self.library.synth_stats(service["id"], 5)
        self.assertIn("朗读服务不可用", data["error"])
        self.assertIsNone(data["rtf"])

    def test_synth_progress_fields_forwarded_for_progress_stats(self) -> None:
        fields = self.library._synth_progress_fields({
            "task_chars_done": 1200,
            "task_chars_total": 5000,
            "task_sentences_done": 30,
            "task_sentences_total": 120,
            "batch": {"done": 4, "total": 10, "chunks": 2},
            "synth_batches_done": 7,
            "synth_batches_total": 20,
            "intermediate_chars": 300,
            "intermediate_sentences": 8,
            "intermediate_chunks": 1,
            "rtf_synth_ms": 2500,
            "rtf_audio_ms": 10000,
        })
        self.assertEqual(fields["task_chars_done"], 1200)
        self.assertEqual(fields["task_chars_total"], 5000)
        self.assertEqual(fields["task_sentences_done"], 30)
        self.assertEqual(fields["task_sentences_total"], 120)
        self.assertEqual(fields["batch"], {"done": 4, "total": 10, "chunks": 2})
        self.assertEqual(fields["synth_batches_done"], 7)
        self.assertEqual(fields["synth_batches_total"], 20)
        self.assertEqual(fields["intermediate_chars"], 300)
        self.assertEqual(fields["intermediate_sentences"], 8)
        self.assertEqual(fields["intermediate_chunks"], 1)
        self.assertEqual(fields["rtf"], 0.25)

    def test_synth_progress_fields_fall_back_to_pending_counts(self) -> None:
        fields = self.library._synth_progress_fields({
            "pending_chars": 800,
            "pending_sentences": 20,
        })
        self.assertEqual(fields["task_chars_total"], 800)
        self.assertEqual(fields["task_sentences_total"], 20)
        self.assertIsNone(fields["rtf"])

    def test_upload_reuses_existing_local_book_by_signature(self) -> None:
        book_file = self.tmp / "local.txt"
        book_file.write_text(
            "第一章 甲\n这是第一段。这是第二段。\n第二章 乙\n城门缓缓关上。\n",
            encoding="utf-8",
        )
        added = self.library.add_book({"name": "本地书", "book_path": str(book_file)})
        book_id = added["book"]["id"]

        httpd = server.AppServer(("127.0.0.1", 0), server.Handler, self.library)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        base = f"http://127.0.0.1:{httpd.server_address[1]}"

        # 内容相同但换行符不同：book_md5 / text_md5 一致，file_md5 不同
        upload = (
            "第一章 甲\r\n这是第一段。这是第二段。\r\n"
            "第二章 乙\r\n城门缓缓关上。\r\n"
        ).encode("utf-8")
        req = urllib.request.Request(
            base + "/api/library/upload?filename=upload.txt",
            data=upload,
            headers={"Content-Type": "application/octet-stream"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            status = resp.status
            data = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(status, 200)
        self.assertTrue(data.get("reused"))
        self.assertEqual(data["book"]["id"], book_id)
        self.assertEqual(data["matched_by"], "book_md5")
        self.assertIn("按本地电子书处理", data.get("message", ""))
        self.assertEqual(len(self.library.state()["books"]), 1)
        # 复用时不会把上传文件留在 data/books
        self.assertEqual([], list(self.library.books_dir.iterdir()))

        fresh = "第一章 丙\n全新的内容。\n".encode("utf-8")
        req = urllib.request.Request(
            base + "/api/library/upload?filename=fresh.txt",
            data=fresh,
            headers={"Content-Type": "application/octet-stream"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            status = resp.status
            data = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(status, 201)
        self.assertFalse(data.get("reused"))
        self.assertEqual(len(self.library.state()["books"]), 2)
        self.assertTrue(any(self.library.books_dir.iterdir()))

    def test_manage_topbar_has_batch_link(self) -> None:
        html = self.library.manage_html().decode("utf-8")
        header = html[html.index('<header class="topbar">'):html.index('</header>')]
        self.assertIn('href="/batch"', header)
        self.assertIn("批量合成", header)


if __name__ == "__main__":
    unittest.main()
