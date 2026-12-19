# -*- coding: utf-8 -*-
"""ebook-library × novel-tts 端到端测试：按 md5 发现 / 合成 / 多音色下载。

会真实启动两个服务（只在测试期间、只在临时数据目录里）：
  * novel-tts（mock 引擎、wav 落盘，避免依赖 ffmpeg）
  * ebook-library（本项目的 server.py）

跑法：
    python -m unittest tests.test_integration -v
没有 novel-tts 项目 / 依赖时自动跳过。
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bookid  # noqa: E402
from tests._tempdirs import make_temp_dir  # noqa: E402

VOICE_ROOT = Path(os.environ.get("NOVEL_TTS_PROJECT", r"F:\code\voice_project"))


def _free_port() -> int:
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


def _http(method: str, url: str, payload=None, timeout: float = 60.0):
    """最小 HTTP 客户端：返回 (status, json)。"""
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw.decode("utf-8")) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            body = {"raw": raw.decode("utf-8", "replace")}
        return exc.code, body


def _wait_http(url: str, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            status, _ = _http("GET", url, timeout=2.0)
            if 200 <= status < 300:
                return
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as exc:
            last = exc
        time.sleep(0.2)
    raise RuntimeError(f"等待 {url} 超时：{last}")


@unittest.skipUnless((VOICE_ROOT / "src" / "novel_tts").is_dir(), "没有 novel-tts 项目，跳过端到端测试")
class EbookLibraryEndToEndTests(unittest.TestCase):
    tts: subprocess.Popen
    ebook: subprocess.Popen

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = make_temp_dir(cls, "ebook-e2e-", directory=ROOT / ".tmp")
        cls.data_dir = cls.tmp / "ebook-data"
        cls.tts_data = cls.tmp / "tts-data"
        cls.tts_tmp = cls.tmp / "tts-tmp"
        cls.ebook_run = cls.tmp / "ebook-run"
        for path in (cls.data_dir, cls.tts_data, cls.tts_tmp, cls.ebook_run):
            path.mkdir(parents=True, exist_ok=True)

        cls.tts_port = _free_port()
        cls.ebook_port = _free_port()
        cls.tts_base = f"http://127.0.0.1:{cls.tts_port}"
        cls.ebook_base = f"http://127.0.0.1:{cls.ebook_port}"

        tts_env = os.environ.copy()
        src = str(VOICE_ROOT / "src")
        tts_env["PYTHONPATH"] = src + (os.pathsep + tts_env["PYTHONPATH"] if tts_env.get("PYTHONPATH") else "")
        tts_env.update(
            {
                "NOVEL_TTS_DATA_DIR": str(cls.tts_data),
                "NOVEL_TTS_TMP": str(cls.tts_tmp),
                "NOVEL_TTS_ENGINE": "mock",
                "NOVEL_TTS_READER_FORMAT": "wav",
                "NOVEL_TTS_READER_CHUNK_SENTENCES": "2",
                "NOVEL_TTS_HOST": "127.0.0.1",
                "NOVEL_TTS_PORT": str(cls.tts_port),
            }
        )
        cls.tts_log = open(cls.tmp / "tts.log", "wb")
        cls.ebook_log = open(cls.tmp / "ebook.log", "wb")
        cls.tts = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "novel_tts.api.app:app",
             "--host", "127.0.0.1", "--port", str(cls.tts_port), "--log-level", "warning"],
            cwd=str(VOICE_ROOT),
            env=tts_env,
            stdout=cls.tts_log,
            stderr=subprocess.STDOUT,
        )
        ebook_env = os.environ.copy()
        # 测试实例使用独立的运行时目录，避免覆盖正式服务的 run/server.pid
        ebook_env["EBOOK_RUN_DIR"] = str(cls.ebook_run)
        cls.ebook = subprocess.Popen(
            [sys.executable, "server.py", "--host", "127.0.0.1",
             "--port", str(cls.ebook_port), "--data-dir", str(cls.data_dir)],
            cwd=str(ROOT),
            env=ebook_env,
            stdout=cls.ebook_log,
            stderr=subprocess.STDOUT,
        )
        try:
            _wait_http(f"{cls.tts_base}/healthz")
            _wait_http(f"{cls.ebook_base}/api/health")
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls) -> None:
        for proc in (getattr(cls, "ebook", None), getattr(cls, "tts", None)):
            if proc is None:
                continue
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        for name in ("tts_log", "ebook_log"):
            handle = getattr(cls, name, None)
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    pass
    # ---- helpers ---------------------------------------------------------
    def api(self, method: str, path: str, payload=None, timeout: float = 120.0):
        return _http(method, self.ebook_base + path, payload, timeout=timeout)

    def tts_api(self, method: str, path: str, payload=None, timeout: float = 120.0):
        return _http(method, self.tts_base + path, payload, timeout=timeout)

    def wait_sync_job(self, book_id: str, job_id: str, timeout: float = 240.0) -> dict:
        deadline = time.time() + timeout
        last: dict = {}
        while time.time() < deadline:
            status, body = self.api(
                "GET", f"/api/library/books/{book_id}/readaloud/sync/status?job_id={job_id}"
            )
            self.assertEqual(status, 200, body)
            job = body.get("job") or {}
            last = job
            if job.get("status") not in ("running", "queued", None):
                return job
            time.sleep(0.3)
        self.fail(f"同步任务超时：{last}")

    def wait_tts_job(self, book_md5: str, book_id: str, voice_id: str,
                     timeout: float = 180.0) -> dict:
        deadline = time.time() + timeout
        last: dict = {}
        while time.time() < deadline:
            status, body = self.tts_api(
                "GET",
                f"/api/v1/reader/by-md5/{book_md5}/job?book_id={book_id}&voice={voice_id}",
            )
            self.assertEqual(status, 200, body)
            last = body
            if body.get("status") not in ("running", "queued"):
                return body
            time.sleep(0.3)
        self.fail(f"朗读服务任务超时：{last}")

    def _read_index(self, relative_voice_key: str = "") -> dict:
        audio = self.data_dir / "readaloud" / "测试书.readaloud"
        target = audio if not relative_voice_key else audio / relative_voice_key
        return json.loads((target / "index.json").read_text(encoding="utf-8"))

    # ---- 主流程 ----------------------------------------------------------
    def test_download_all_from_remote_service(self) -> None:
        """本地没有的书：一键下载电子书 + 服务端全部已有朗读数据。"""
        text = (
            "第一章 远程独有\n"
            "这是只有朗读服务端才有的电子书。\n"
            "第二章 结尾\n"
            "故事结束。\n"
        )
        # 指向测试用的 novel-tts，并把这本书上传到朗读服务
        status, body = self.api("GET", "/api/library/services")
        self.assertEqual(status, 200, body)
        service = body["services"][0]
        status, body = self.api(
            "PUT",
            f"/api/library/services/{service['id']}",
            {"url": self.tts_base, "name": "测试朗读服务", "is_default": True},
        )
        self.assertEqual(status, 200, body)
        req = urllib.request.Request(
            self.tts_base + "/api/v1/reader/import?filename="
            + urllib.parse.quote("远程独有书.txt"),
            data=text.encode("utf-8"),
            headers={"Content-Type": "application/octet-stream"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            imported = json.loads(resp.read().decode("utf-8"))
        remote_id = imported["book_id"]
        remote_md5 = imported["md5"]

        # 用 mock 引擎生成第一个音色的一章，供一键下载
        status, voices_body = self.tts_api("GET", "/api/v1/voices")
        self.assertEqual(status, 200, voices_body)
        voice_id = voices_body["voices"][0]["voice_id"]
        status, started = self.tts_api(
            "POST",
            f"/api/v1/reader/books/{remote_id}/job",
            {"chapters": [0], "voice_id": voice_id, "engine": "mock"},
        )
        self.assertEqual(status, 200, started)
        deadline = time.time() + 120
        while time.time() < deadline:
            status, remote_status = self.tts_api(
                "GET", f"/api/v1/reader/books/{remote_id}/status"
            )
            self.assertEqual(status, 200, remote_status)
            job = remote_status.get("job") or {}
            if job.get("status") not in ("running", "queued", None):
                break
            time.sleep(0.3)
        else:
            self.fail("朗读服务合成任务超时")

        # 管理页浏览服务端书单：本地没有 → 标记为未匹配
        status, browse = self.api(
            "GET", f"/api/library/services/{service['id']}/browse"
        )
        self.assertEqual(status, 200, browse)
        row = next(item for item in browse["books"] if item["book_id"] == remote_id)
        self.assertFalse(row["local_matched"], row)
        self.assertEqual(row["local_book_id"], "")

        # 一键下载电子书 + 全部朗读数据
        status, result = self.api(
            "POST",
            f"/api/library/services/{service['id']}/browse/{remote_id}/download-all",
            {},
        )
        self.assertEqual(status, 202, result)
        self.assertEqual(result["remote_book"]["book_id"], remote_id)
        local_book_id = result["book"]["id"]
        self.assertTrue(result["book"]["book_exists"])
        self.assertTrue(result["job"]["id"])
        job = self.wait_sync_job(local_book_id, result["job"]["id"])
        self.assertEqual(job["status"], "done", job)
        status, local = self.api(
            "GET", f"/api/library/books/{local_book_id}/readaloud/voices"
        )
        self.assertEqual(status, 200, local)
        self.assertGreaterEqual(len(local["voices"]), 1, local)
        self.assertEqual(local["voices"][0]["chapters"], 1)
        status, identity = self.api(
            "GET", f"/api/library/books/{local_book_id}/identity"
        )
        self.assertEqual(status, 200, identity)
        self.assertEqual(identity["identity"]["book_md5"], remote_md5)
        self.assertEqual(identity["book_id_candidate"], remote_id)
        # 再次浏览：按 book_id 匹配到本地书，不再显示下载按钮所需的状态
        status, browse2 = self.api(
            "GET", f"/api/library/services/{service['id']}/browse"
        )
        row2 = next(item for item in browse2["books"] if item["book_id"] == remote_id)
        self.assertTrue(row2["local_matched"], row2)
        self.assertEqual(row2["local_book_id"], local_book_id)
        self.assertEqual(row2["local_matched_by"], "book_id")

    def test_md5_discover_synth_and_multi_voice_download(self) -> None:
        text = (
            "第一卷 起\n"
            "第一章 开端\n"
            "他抬头看天，风很大。远处……有人喊了一声！\n"
            "“走吧。”他说。\n"
            "第二章 承接\n"
            "城门在身后缓缓关上。\n"
        )
        books_dir = self.data_dir / "books"
        books_dir.mkdir(parents=True, exist_ok=True)
        book_file = books_dir / "测试书.txt"
        book_file.write_text(text, encoding="utf-8")
        raw = book_file.read_bytes()
        expected = bookid.book_identity_for(text, "测试书", hashlib.md5(raw).hexdigest())

        # 1. 把默认朗读服务指向测试用的 novel-tts
        status, body = self.api("GET", "/api/library/services")
        self.assertEqual(status, 200, body)
        service = body["services"][0]
        status, body = self.api(
            "PUT",
            f"/api/library/services/{service['id']}",
            {"url": self.tts_base, "name": "测试朗读服务", "is_default": True},
        )
        self.assertEqual(status, 200, body)

        # 2. 加入书架
        status, body = self.api(
            "POST",
            "/api/library/books",
            {
                "name": "测试书",
                "book_path": str(book_file),
                "audio_dir": "readaloud/测试书.readaloud",
            },
        )
        self.assertEqual(status, 201, body)
        book_id = body["book"]["id"]
        # 加入书架时就算好内容 md5，管理页首次加载即可显示
        self.assertEqual(
            body["book"]["identity"]["book_md5"], expected["summary"]["book_md5"]
        )
        # 管理页「电子书」区要显示全书字数
        self.assertEqual(
            body["book"]["identity"]["chars"], expected["summary"]["chars"]
        )

        # 3. 本地内容 md5 与 bookid 计算一致（章节 md5 逐条对平）
        status, ident = self.api("GET", f"/api/library/books/{book_id}/identity")
        self.assertEqual(status, 200, ident)
        identity = ident["identity"]
        self.assertEqual(identity["book_md5"], expected["summary"]["book_md5"])
        self.assertEqual(identity["file_md5"], expected["summary"]["file_md5"])
        self.assertEqual(identity["text_md5"], expected["summary"]["text_md5"])
        self.assertEqual(
            [row["md5"] for row in identity["chapters"]],
            [row["md5"] for row in expected["summary"]["chapters"]],
        )

        # 4. 服务端还没有数据：能读到音色库，注册候选 id = 阅读器会用的那个
        status, corpora = self.api(
            "GET", f"/api/library/books/{book_id}/readaloud/corpora"
        )
        self.assertEqual(status, 200, corpora)
        self.assertTrue(corpora["remote"]["available"], corpora)
        self.assertEqual(corpora["remote"]["book_id"], "")
        self.assertFalse(corpora["registration"]["can_reuse"])
        self.assertEqual(corpora["registration"]["book_id_candidate"], expected["book_id"])
        catalog = corpora["available_voices"]
        self.assertGreaterEqual(len(catalog), 2, catalog)
        self.assertTrue(all(not item["server"]["has_data"] for item in catalog))
        self.assertTrue(all(not item["local"]["has_data"] for item in catalog))
        self.assertEqual(len(corpora["chapters"]), len(expected["summary"]["chapters"]))
        voice_a, voice_b = catalog[0], catalog[1]

        # 5. 未确认合成 → 409 + 需要合成的音色/章节清单
        status, body = self.api(
            "POST",
            f"/api/library/books/{book_id}/readaloud/voices/sync",
            {
                "voices": [{"voice_id": voice_a["voice_id"], "chapters": [0, 1]}],
                "engine": "mock",
            },
        )
        self.assertEqual(status, 409, body)
        self.assertTrue(body.get("confirm_required"))
        self.assertEqual(body["needs_synth"][0]["chapters"], 2)
        self.assertEqual(body["needs_synth"][0]["voice_id"], voice_a["voice_id"])

        # 6. 确认合成 → 合成 + 下载，落到本地语料目录
        status, body = self.api(
            "POST",
            f"/api/library/books/{book_id}/readaloud/voices/sync",
            {
                "voices": [{"voice_id": voice_a["voice_id"], "chapters": [0, 1]}],
                "engine": "mock",
                "confirm_synth": True,
            },
        )
        self.assertEqual(status, 202, body)
        job = self.wait_sync_job(book_id, body["job"]["id"])
        self.assertEqual(job["status"], "done", job)
        self.assertGreater(job["downloaded_chunks"], 0)
        state_a = job["voices"][0]
        self.assertEqual(state_a["synth"]["status"], "done", state_a)
        self.assertTrue(state_a["variant_id"])
        self.assertTrue(state_a["synth_book_id"])

        status, local = self.api("GET", f"/api/library/books/{book_id}/readaloud/voices")
        self.assertEqual(status, 200, local)
        self.assertEqual(len(local["voices"]), 1)
        self.assertEqual(local["voices"][0]["chapters"], 2)
        index_a = self._read_index(local["voices"][0]["relative_dir"])
        self.assertEqual(index_a["book_md5"], expected["summary"]["book_md5"])
        self.assertEqual(
            [row["md5"] for row in index_a["chapters"]],
            [row["md5"] for row in expected["summary"]["chapters"]],
        )

        # 7. 再发现：服务端按 book_md5 命中，同一章有该音色
        status, corpora2 = self.api(
            "GET", f"/api/library/books/{book_id}/readaloud/corpora"
        )
        self.assertEqual(status, 200, corpora2)
        self.assertIn("book_md5", corpora2["remote"]["matched_by"])
        self.assertTrue(corpora2["registration"]["can_reuse"])
        remote_voice_a = next(
            row for row in corpora2["voices"] if row["voice_id"] == voice_a["voice_id"]
        )
        self.assertEqual(remote_voice_a["done_chapters"], 2)
        self.assertTrue(all(row["remote"]["matched"] for row in corpora2["chapters"]))
        for row in corpora2["chapters"]:
            self.assertTrue(any(cell["variant_id"] == remote_voice_a["variant_id"]
                                for cell in row["voices"]))

        # 8. 第二个音色：同样先 409 再确认，写进独立 voices/ 目录，不覆盖第一个
        status, body = self.api(
            "POST",
            f"/api/library/books/{book_id}/readaloud/voices/sync",
            {
                "voices": [{"voice_id": voice_b["voice_id"], "chapters": [1]}],
                "engine": "mock",
            },
        )
        self.assertEqual(status, 409, body)
        status, body = self.api(
            "POST",
            f"/api/library/books/{book_id}/readaloud/voices/sync",
            {
                "voices": [{"voice_id": voice_b["voice_id"], "chapters": [1]}],
                "engine": "mock",
                "confirm_synth": True,
            },
        )
        self.assertEqual(status, 202, body)
        job = self.wait_sync_job(book_id, body["job"]["id"])
        self.assertEqual(job["status"], "done", job)
        status, local = self.api("GET", f"/api/library/books/{book_id}/readaloud/voices")
        self.assertEqual(len(local["voices"]), 2, local)
        keys = {row["key"] for row in local["voices"]}
        self.assertIn("legacy", keys)
        self.assertTrue(any(key.startswith("voices/") for key in keys), keys)
        first = next(row for row in local["voices"] if row["key"] == "legacy")
        self.assertEqual(first["chapters"], 2)  # 第一个音色的两章还在
        second = next(row for row in local["voices"] if row["key"] != "legacy")
        self.assertEqual(second["chapters"], 1)

        # 9. 服务端已有数据时直接下载（不再要求合成确认）
        if len(catalog) >= 3:
            voice_c = catalog[2]
            remote = corpora2["remote"]
            status, started = self.tts_api(
                "POST",
                f"/api/v1/reader/by-md5/{remote['book_md5']}/job",
                {
                    "book_id": remote["book_id"],
                    "voice_id": voice_c["voice_id"],
                    "chapters": [0],
                    "engine": "mock",
                },
            )
            self.assertEqual(status, 200, started)
            result = self.wait_tts_job(remote["book_md5"], remote["book_id"], voice_c["voice_id"])
            self.assertEqual(result["status"], "done", result)

            status, corpora3 = self.api(
                "GET", f"/api/library/books/{book_id}/readaloud/corpora"
            )
            self.assertTrue(any(row["voice_id"] == voice_c["voice_id"]
                                for row in corpora3["voices"]))
            status, body = self.api(
                "POST",
                f"/api/library/books/{book_id}/readaloud/voices/sync",
                {"voices": [{"voice_id": voice_c["voice_id"], "chapters": [0]}]},
            )
            self.assertEqual(status, 202, body)
            job = self.wait_sync_job(book_id, body["job"]["id"])
            self.assertEqual(job["status"], "done", job)
            self.assertFalse(job["voices"][0]["needs_synth"])
            self.assertFalse(job["voices"][0]["synth"])
            status, local = self.api("GET", f"/api/library/books/{book_id}/readaloud/voices")
            self.assertEqual(len(local["voices"]), 3, local)

        # 9b. 旧的单音色同步接口仍在（按书名匹配、默认音色）
        status, preview = self.api(
            "GET", f"/api/library/books/{book_id}/readaloud/sync/preview"
        )
        self.assertEqual(status, 200, preview)
        self.assertTrue(preview["remote"], preview)
        self.assertGreaterEqual(len(preview["chapters"]), 2)
 
        # 9c. 一次选多个音色：已有的跳过，缺的合成后补上
        status, body = self.api(
            "POST",
            f"/api/library/books/{book_id}/readaloud/voices/sync",
            {
                "voices": [
                    {"voice_id": voice_a["voice_id"], "chapters": [0, 1]},
                    {"voice_id": voice_b["voice_id"], "chapters": [0, 1]},
                ],
                "engine": "mock",
            },
        )
        self.assertEqual(status, 409, body)
        self.assertEqual(
            [item["voice_id"] for item in body["needs_synth"]], [voice_b["voice_id"]]
        )
        self.assertEqual(body["needs_synth"][0]["chapters"], 1)
        status, body = self.api(
            "POST",
            f"/api/library/books/{book_id}/readaloud/voices/sync",
            {
                "voices": [
                    {"voice_id": voice_a["voice_id"], "chapters": [0, 1]},
                    {"voice_id": voice_b["voice_id"], "chapters": [0, 1]},
                ],
                "engine": "mock",
                "confirm_synth": True,
            },
        )
        self.assertEqual(status, 202, body)
        job = self.wait_sync_job(book_id, body["job"]["id"])
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(len(job["voices"]), 2)
        self.assertTrue(all(v["status"] in ("done", "partial") for v in job["voices"]))
        status, local = self.api("GET", f"/api/library/books/{book_id}/readaloud/voices")
        per_voice = {row["voice_id"]: row for row in local["voices"]}
        self.assertEqual(per_voice[voice_a["voice_id"]]["chapters"], 2)
        self.assertEqual(per_voice[voice_b["voice_id"]]["chapters"], 2)

        # 10. 跨版本：本地补一个序章 → 整本 md5 变了，章节 md5 仍能对上
        text2 = "序章 新增\n这是新加上的一章。\n" + text
        book_file2 = books_dir / "测试书-补序章.txt"
        book_file2.write_text(text2, encoding="utf-8")
        expected2 = bookid.book_identity_for(
            text2, "测试书-补序章", hashlib.md5(book_file2.read_bytes()).hexdigest()
        )
        self.assertNotEqual(expected2["summary"]["book_md5"], expected["summary"]["book_md5"])
        self.assertEqual(
            [row["md5"] for row in expected2["summary"]["chapters"][1:]],
            [row["md5"] for row in expected["summary"]["chapters"]],
        )
        status, created2 = self.api(
            "POST",
            "/api/library/books",
            {
                "name": "测试书-补序章",
                "book_path": str(book_file2),
                "audio_dir": "readaloud/测试书-补序章.readaloud",
            },
        )
        self.assertEqual(status, 201, created2)
        book2 = created2["book"]["id"]
        status, corpora_cross = self.api(
            "GET", f"/api/library/books/{book2}/readaloud/corpora"
        )
        self.assertEqual(status, 200, corpora_cross)
        self.assertIn("chapter_md5", corpora_cross["remote"]["matched_by"])
        self.assertFalse(corpora_cross["registration"]["can_reuse"])
        rows2 = {int(row["index"]): row for row in corpora_cross["chapters"]}
        self.assertTrue(rows2[1]["remote"]["matched"])
        self.assertEqual(rows2[1]["remote"]["remote_index"], 0)
        self.assertEqual(rows2[2]["remote"]["remote_index"], 1)
        self.assertFalse(rows2[0]["remote"]["matched"])
        self.assertEqual(rows2[0]["voices"], [])
        cell_old = next(
            cell for cell in rows2[1]["voices"]
            if cell["voice_id"] == voice_a["voice_id"]
        )
        self.assertTrue(cell_old["book_id"])

        # 11. 未确认：只有新增序章需要合成
        status, body = self.api(
            "POST",
            f"/api/library/books/{book2}/readaloud/voices/sync",
            {
                "voices": [{"voice_id": voice_a["voice_id"], "chapters": [0, 1, 2]}],
                "engine": "mock",
            },
        )
        self.assertEqual(status, 409, body)
        self.assertEqual(body["needs_synth"][0]["chapters"], 1)

        # 12. 确认：序章在新登记的书里合成，第 1/2 章仍从旧记录按章节 md5 下载
        status, body = self.api(
            "POST",
            f"/api/library/books/{book2}/readaloud/voices/sync",
            {
                "voices": [{"voice_id": voice_a["voice_id"], "chapters": [0, 1, 2]}],
                "engine": "mock",
                "confirm_synth": True,
            },
        )
        self.assertEqual(status, 202, body)
        job = self.wait_sync_job(book2, body["job"]["id"])
        self.assertEqual(job["status"], "done", job)
        status, local2 = self.api("GET", f"/api/library/books/{book2}/readaloud/voices")
        self.assertEqual(status, 200, local2)
        self.assertEqual(len(local2["voices"]), 1)
        self.assertEqual(local2["voices"][0]["chapters"], 3)
        index2 = self._read_index_for("测试书-补序章.readaloud", local2["voices"][0]["relative_dir"])
        self.assertEqual(index2["book_md5"], expected2["summary"]["book_md5"])
        self.assertEqual(
            [row["index"] for row in index2["chapters"]], [0, 1, 2]
        )
        audio2 = self.data_dir / "readaloud" / "测试书-补序章.readaloud"
        mapped = json.loads((audio2 / "c0001-000.json").read_text(encoding="utf-8"))
        self.assertEqual(mapped["chapter"], 1)
        self.assertEqual(mapped.get("remote_chapter"), 0)
        self.assertEqual(mapped["voice_id"], voice_a["voice_id"])
        # 新登记的书里只有序章这一章有音频
        status, new_found = self.tts_api(
            "GET", f"/api/v1/reader/by-md5/{expected2['summary']['book_md5']}"
        )
        self.assertEqual(status, 200, new_found)
        new_book_id = new_found["book"]["book_id"]
        status, new_status = self.tts_api(
            "GET",
            f"/api/v1/reader/books/{new_book_id}/status?voice={voice_a['voice_id']}",
        )
        self.assertEqual(status, 200, new_status)
        self.assertEqual(new_status["done_chapters"], 1)

        # 13. 服务端浏览接口：书 → 音色 → 章节；可带本地书按 md5 对齐
        status, browse = self.api(
            "GET", f"/api/library/services/{service['id']}/browse"
        )
        self.assertEqual(status, 200, browse)
        self.assertTrue(any(row["book_id"] == new_book_id for row in browse["books"]))
        self.assertTrue(any(row["id"] == book_id for row in browse["local_books"]))
        status, browse_detail = self.api(
            "GET",
            f"/api/library/services/{service['id']}/browse/{new_book_id}"
            f"?local_book_id={book2}",
        )
        self.assertEqual(status, 200, browse_detail)
        self.assertTrue(browse_detail["remote_book"]["voices"])
        self.assertEqual(len(browse_detail["chapters"]), 3)
        self.assertEqual(
            [row["local_index"] for row in browse_detail["chapters"]], [0, 1, 2]
        )
        self.assertEqual(browse_detail["local"]["chapters_matched"], 3)
        status, active = self.api("GET", "/api/library/sync/active")
        self.assertEqual(status, 200, active)
        self.assertIsNone(active["job"])

        # 14. 电子书文件暂时不可访问时：md5 从缓存/语料索引恢复，语料还能查/能下载
        book_file.unlink()
        status, ident = self.api("GET", f"/api/library/books/{book_id}/identity")
        self.assertEqual(status, 200, ident)
        self.assertEqual(ident["identity"]["book_md5"], expected["summary"]["book_md5"])
        self.assertTrue(ident["error"])
        status, corpora4 = self.api(
            "GET", f"/api/library/books/{book_id}/readaloud/corpora"
        )
        self.assertEqual(status, 200, corpora4)
        self.assertEqual(
            corpora4["identity"]["book_md5"], expected["summary"]["book_md5"]
        )
        self.assertTrue(corpora4["remote"]["book_id"])

        # 15. 文件不存在且没有缓存：语料接口返回 200 + 明确错误，不抛 500
        status, created3 = self.api(
            "POST",
            "/api/library/books",
            {
                "name": "不存在的书",
                "book_path": str(books_dir / "不存在.txt"),
                "audio_dir": "readaloud/不存在.readaloud",
            },
        )
        self.assertEqual(status, 201, created3)
        broken_id = created3["book"]["id"]
        status, corpora5 = self.api(
            "GET", f"/api/library/books/{broken_id}/readaloud/corpora"
        )
        self.assertEqual(status, 200, corpora5)
        self.assertTrue(corpora5["error"])
        self.assertEqual(corpora5["identity"], {})
        self.assertTrue(corpora5["available_voices"])
        status, body = self.api(
            "POST",
            f"/api/library/books/{broken_id}/readaloud/voices/sync",
            {"voices": [{"voice_id": voice_a["voice_id"], "chapters": [0]}]},
        )
        self.assertEqual(status, 400, body)

    def _read_index_for(self, dirname: str, relative_voice_key: str = "") -> dict:
        audio = self.data_dir / "readaloud" / dirname
        target = audio if not relative_voice_key else audio / relative_voice_key
        return json.loads((target / "index.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
