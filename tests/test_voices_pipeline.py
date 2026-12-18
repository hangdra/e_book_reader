# -*- coding: utf-8 -*-
"""多音色合成/下载管线：先下载已有章节、边合成边下载、暂停/取消。"""

from __future__ import annotations

import sys
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server  # noqa: E402
from tests._tempdirs import make_temp_dir  # noqa: E402


class VoicesPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = make_temp_dir(self, "ebook-voices-pipeline-")
        self.library = server.Library(self.tmp / "data")

    def _job(self, job_id: str = "j1") -> dict:
        job = {
            "id": job_id,
            "kind": "voices",
            "book_id": "book-1",
            "status": "running",
            "message": "",
            "voices": [{
                "voice_id": "v1",
                "synth": {"active": True, "base": "http://tts"},
                "synth_book_id": "remote-book",
                "synth_book_md5": "book-md5",
            }],
            "pause_requested": False,
            "paused": False,
            "cancel_requested": False,
        }
        self.library.sync_jobs[job_id] = job
        self.library.sync_active_id = job_id
        return job

    def _download_only_corpora(self) -> dict:
        return {
            "remote": {"available": True, "book_id": "remote-book", "name": "书"},
            "identity": {
                "book_md5": "book-md5",
                "chapters": [{"index": 0, "md5": "m0", "title": "第一章"}],
            },
            "service": {"id": "svc", "name": "服务"},
            "warnings": [],
            "chapters": [{
                "index": 0,
                "md5": "m0",
                "title": "第一章",
                "remote": {"matched": True, "remote_index": 0},
                "local": [],
                "voices": [{
                    "variant_id": "var", "voice_id": "v1",
                    "chunks_done": 2, "chunks_total": 2, "ready": True,
                }],
            }],
            "voices": [{
                "variant_id": "var", "voice_id": "v1", "voice_name": "音色一",
                "downloadable_chapters": 1, "chunks_done": 2,
                "updated_at": "2026-01-01T00:00:00+08:00",
            }],
            "available_voices": [{"voice_id": "v1", "name": "音色一"}],
            "local": {"voices": []},
        }

    def _synth_corpora(self) -> dict:
        return {
            "remote": {"available": True, "book_id": "remote-book", "name": "书"},
            "identity": {
                "book_md5": "book-md5",
                "chapters": [{"index": 0, "md5": "m0", "title": "第一章"}],
            },
            "service": {"id": "svc", "name": "服务"},
            "warnings": [],
            "chapters": [{
                "index": 0,
                "md5": "m0",
                "title": "第一章",
                "remote": {"matched": True, "remote_index": 0},
                "local": [],
                "voices": [],
            }],
            "voices": [{
                "variant_id": "var", "voice_id": "v1", "voice_name": "音色一",
                "downloadable_chapters": 0, "chunks_done": 0,
                "updated_at": "2026-01-01T00:00:00+08:00",
            }],
            "available_voices": [{"voice_id": "v1", "name": "音色一"}],
            "local": {"voices": []},
        }

    def test_download_only_jobs_run_concurrently(self) -> None:
        corpora = self._download_only_corpora()
        self.library.get_book_raw = lambda book_id: {"id": book_id, "name": "书" + book_id}
        self.library.readaloud_corpora = lambda book_id, service_id="", refresh=False: corpora
        started: list[tuple] = []

        class FakeThread:
            def __init__(self, *args, **kwargs) -> None:
                started.append(tuple(kwargs.get("args") or ()))

            def start(self) -> None:
                pass

        with mock.patch.object(server.threading, "Thread", FakeThread):
            first = self.library.start_voices_sync("book-1", {
                "service_id": "svc",
                "download_only": True,
                "voices": [{"voice_id": "v1", "chapters": [0]}],
            })
            second = self.library.start_voices_sync("book-2", {
                "service_id": "svc",
                "download_only": True,
                "voices": [{"voice_id": "v1", "chapters": [0]}],
            })
        self.assertEqual(first["job"]["status"], "running")
        self.assertEqual(second["job"]["status"], "running")
        self.assertFalse(first["queued"])
        self.assertFalse(second["queued"])
        self.assertEqual(len(started), 2)
        active = self.library.get_active_sync_job()
        self.assertEqual(len(active["jobs"]), 2)
        self.assertEqual(active["queue"], [])

    def test_synth_jobs_queue_and_show_queue_list(self) -> None:
        corpora = self._synth_corpora()
        self.library.get_book_raw = lambda book_id: {"id": book_id, "name": "书" + book_id}
        self.library.readaloud_corpora = lambda book_id, service_id="", refresh=False: corpora
        started: list[tuple] = []

        class FakeThread:
            def __init__(self, *args, **kwargs) -> None:
                started.append(tuple(kwargs.get("args") or ()))

            def start(self) -> None:
                pass

        def create(book_id: str) -> dict:
            return self.library.start_voices_sync(book_id, {
                "service_id": "svc",
                "confirm_synth": True,
                "voices": [{"voice_id": "v1", "chapters": [0]}],
            })

        with mock.patch.object(server.threading, "Thread", FakeThread):
            first = create("book-1")
            second = create("book-2")
            third = create("book-3")
        self.assertEqual(first["job"]["status"], "running")
        self.assertEqual(second["job"]["status"], "queued")
        self.assertEqual(second["job"]["queue_position"], 1)
        self.assertEqual(third["job"]["status"], "queued")
        self.assertEqual(third["job"]["queue_position"], 2)
        self.assertTrue(second["queued"])
        self.assertEqual(
            [row["book_name"] for row in third["queue"]],
            ["书book-2", "书book-3"],
        )
        self.assertEqual(len(started), 1)

        active = self.library.get_active_sync_job()
        self.assertEqual(
            [job["id"] for job in active["jobs"]],
            [first["job"]["id"], second["job"]["id"], third["job"]["id"]],
        )
        self.assertEqual(
            [job["id"] for job in active["queue"]],
            [second["job"]["id"], third["job"]["id"]],
        )

        # 取消排队中的任务：立刻变成已取消，后面的任务顺位前移。
        cancelled = self.library.cancel_readaloud_sync("book-2", second["job"]["id"])
        self.assertTrue(cancelled["ok"])
        self.assertEqual(cancelled["job"]["status"], "cancelled")
        remaining = self.library.get_active_sync_job()["queue"]
        self.assertEqual([job["id"] for job in remaining], [third["job"]["id"]])
        self.assertEqual(remaining[0]["queue_position"], 1)

        # 当前合成任务结束后，自动启动排队的下一个合成任务。
        with self.library.sync_guard:
            self.library.sync_jobs[first["job"]["id"]]["status"] = "done"
            self.library.sync_active_id = None
        with mock.patch.object(server.threading, "Thread", FakeThread):
            self.library._promote_next_queued_sync_job()
        self.assertEqual(
            self.library.sync_jobs[third["job"]["id"]]["status"], "running"
        )
        self.assertEqual(started[-1], (third["job"]["id"],))

    def test_ready_synth_chapter_becomes_download_task(self) -> None:
        identity = {"chapters": [
            {"index": 0, "md5": "m0", "title": "第一章"},
            {"index": 1, "md5": "m1", "title": "第二章"},
        ]}
        remote = {
            "voices": [{"variant_id": "var", "voice_id": "v1"}],
            "chapters": [
                {"index": 0, "md5": "m0", "voices": [
                    {"variant_id": "var", "chunks_done": 2, "chunks_total": 2,
                     "ready": True},
                ]},
                {"index": 1, "md5": "m1", "voices": [
                    {"variant_id": "var", "chunks_done": 1, "chunks_total": 2,
                     "ready": False},
                ]},
            ],
        }
        self.library._remote_book_by_md5 = lambda base, md5, book_id="": remote
        state = {
            "synth_book_id": "remote-book",
            "synth_book_md5": "book-md5",
            "variant_id": "var",
            "synth_chapters": [0, 1],
            "tasks": [],
        }
        added = self.library._refresh_voice_tasks(
            {}, "http://tts", identity, state, require_ready=True
        )
        self.assertEqual(added, 1)
        self.assertEqual([task["index"] for task in state["tasks"]], [0])
        self.assertTrue(state["tasks"][0]["synth"])
        self.assertEqual(state["synth_chapters"], [1])

        remote["chapters"][1]["voices"][0].update(
            {"chunks_done": 2, "ready": True}
        )
        added = self.library._refresh_voice_tasks(
            {}, "http://tts", identity, state, require_ready=True
        )
        self.assertEqual(added, 1)
        self.assertEqual(state["synth_chapters"], [])
        self.assertEqual([task["index"] for task in state["tasks"]], [0, 1])

    def test_chapter_display_label_includes_volume(self) -> None:
        self.assertEqual(
            self.library._chapter_display_label(281, "第七章 否极泰来", "第五卷 劫波卷"),
            "第五卷 劫波卷 · 第 282 章 · 第七章 否极泰来",
        )

    def test_job_public_eta_breakdown(self) -> None:
        started = datetime.now(timezone.utc) - timedelta(seconds=100)
        job = {
            "id": "j-eta",
            "kind": "voices",
            "status": "running",
            "started_at": started.isoformat(),
            "total": 2,
            "done_units": 0.5,
            "downloaded_chunks": 25,
            "voices": [{
                "phase": "synth",
                "tasks": [{"index": 0, "expected_chunks": 50}],
                "synth_chapters": [0, 1],
                "synth": {"active": True, "eta_sec": 300},
                "synth_estimate_per_chapter_sec": 60,
            }],
            "paused": False,
            "pause_requested": False,
            "cancel_requested": False,
        }
        out = self.library._job_public(job)
        self.assertEqual(out["eta_download_sec"], 200.0)
        self.assertEqual(out["eta_synth_sec"], 300.0)
        self.assertTrue(out["eta_download_pending"])
        self.assertTrue(out["eta_synth_pending"])
        self.assertEqual(out["eta_sec"], 500.0)
        self.assertAlmostEqual(out["elapsed_sec"], 100.0, delta=2.0)

    def test_synth_eta_falls_back_to_per_chapter_estimate(self) -> None:
        job = {
            "id": "j-eta-fallback",
            "kind": "voices",
            "status": "running",
            "started_at": server.now_iso(),
            "total": 3,
            "done_units": 0.0,
            "downloaded_chunks": 0,
            "voices": [{
                "phase": "synth",
                "tasks": [],
                "synth_chapters": [0, 1, 2],
                "synth": {"active": False},
                "synth_estimate_per_chapter_sec": 60,
            }],
            "paused": False,
            "pause_requested": False,
            "cancel_requested": False,
        }
        out = self.library._job_public(job)
        self.assertIsNone(out["eta_download_sec"])
        self.assertEqual(out["eta_synth_sec"], 180.0)
        self.assertFalse(out["eta_download_pending"])
        self.assertTrue(out["eta_synth_pending"])
        self.assertEqual(out["eta_sec"], 180.0)

    def test_job_public_elapsed_for_finished_job(self) -> None:
        now = datetime.now(timezone.utc)
        job = {
            "id": "j-elapsed",
            "kind": "voices",
            "status": "done",
            "started_at": (now - timedelta(seconds=100)).isoformat(),
            "finished_at": (now - timedelta(seconds=40)).isoformat(),
            "total": 1,
            "done_units": 1.0,
            "downloaded_chunks": 0,
            "voices": [],
            "paused": False,
            "pause_requested": False,
            "cancel_requested": False,
        }
        out = self.library._job_public(job)
        self.assertAlmostEqual(out["elapsed_sec"], 60.0, delta=2.0)

    def test_remote_voice_estimate_per_chapter(self) -> None:
        self.library._tts_get_json = lambda *args, **kwargs: {
            "book": {
                "chapters_pending": 10,
                "pending": {"estimated_ms": 100000},
            }
        }
        self.assertEqual(
            self.library._remote_voice_estimate_per_chapter(
                "http://tts", "book-1", "v1"
            ),
            10.0,
        )

    def test_existing_chapters_download_before_synth(self) -> None:
        job = self._job()
        events: list[tuple[str, list[int]]] = []
        voice_state = {
            "voice_id": "v1",
            "voice_name": "音色一",
            "status": "pending",
            "phase": "pending",
            "needs_synth": True,
            "synth_chapters": [1, 2],
            "tasks": [{"index": 0, "synth": False}],
            "total": 3,
            "done": 0,
            "failed": 0,
            "skipped": 0,
            "downloaded_chunks": 0,
        }

        def download(*args) -> None:
            state = args[-1]
            events.append(("download", [task["index"] for task in state["tasks"]]))
            state["tasks"] = []

        def synth(*args) -> None:
            state = args[-1]
            events.append(("synth", list(state["synth_chapters"])))
            state["synth_chapters"] = []

        self.library._download_voice = download
        self.library._synth_voice = synth
        self.library._run_one_voice(
            job["id"], job, {}, "http://tts", {"chapters": []}, voice_state
        )
        self.assertEqual(events, [("download", [0]), ("synth", [1, 2])])
        self.assertEqual(voice_state["status"], "done")

    def test_start_voices_sync_skips_local_complete_chapters(self) -> None:
        identity = {
            "book_md5": "book-md5",
            "chapters": [
                {"index": 0, "md5": "m0", "title": "第一章"},
                {"index": 1, "md5": "m1", "title": "第二章"},
            ],
        }
        corpora = {
            "remote": {"available": True, "book_id": "remote-book", "name": "书"},
            "identity": identity,
            "service": {"id": "svc", "name": "服务"},
            "warnings": [],
            "chapters": [
                {
                    "index": 0,
                    "md5": "m0",
                    "title": "第一章",
                    "remote": {"matched": True, "remote_index": 0},
                    "local": [{"key": "legacy", "voice_id": "v1", "chunks": 2}],
                    "voices": [{
                        "variant_id": "var", "voice_id": "v1",
                        "chunks_done": 2, "chunks_total": 2,
                    }],
                },
                {
                    "index": 1,
                    "md5": "m1",
                    "title": "第二章",
                    "remote": {"matched": True, "remote_index": 1},
                    "local": [{"key": "legacy", "voice_id": "v1", "chunks": 1}],
                    "voices": [{
                        "variant_id": "var", "voice_id": "v1",
                        "chunks_done": 2, "chunks_total": 2,
                    }],
                },
            ],
            "voices": [{
                "variant_id": "var", "voice_id": "v1", "voice_name": "音色一",
                "downloadable_chapters": 2, "chunks_done": 4,
                "updated_at": "2026-01-01T00:00:00+08:00",
            }],
            "available_voices": [{"voice_id": "v1", "name": "音色一"}],
            "local": {"voices": [{"key": "legacy", "voice_id": "v1"}]},
        }
        self.library.get_book_raw = lambda book_id: {"id": book_id, "name": "书"}
        self.library.readaloud_corpora = lambda book_id, service_id="", refresh=False: corpora

        class FakeThread:
            def __init__(self, *args, **kwargs) -> None:
                pass

            def start(self) -> None:
                pass

        with mock.patch.object(server.threading, "Thread", FakeThread):
            result = self.library.start_voices_sync("book-1", {
                "service_id": "svc",
                "profile": "m4a-48",
                "voices": [{"voice_id": "v1", "chapters": [0, 1]}],
            })
        plan = result["job"]["voices"][0]
        self.assertEqual(result["job"]["profile"], "m4a-48")
        # 第 0 章本地已经完整（2/2 块）跳过；第 1 章本地只有 1/2 块，
        # 仍需进入下载任务补齐剩余分块。
        self.assertEqual([task["index"] for task in plan["tasks"]], [1])
        self.assertEqual(plan["total"], 1)

    def test_resync_mode_redownloads_chapters_even_if_locally_complete(self) -> None:
        identity = {
            "book_md5": "book-md5",
            "chapters": [
                {"index": 0, "md5": "m0", "title": "第一章"},
                {"index": 1, "md5": "m1", "title": "第二章"},
            ],
        }
        corpora = {
            "remote": {"available": True, "book_id": "remote-book", "name": "书"},
            "identity": identity,
            "service": {"id": "svc", "name": "服务"},
            "warnings": [],
            "chapters": [
                {
                    "index": 0,
                    "md5": "m0",
                    "title": "第一章",
                    "remote": {"matched": True, "remote_index": 0},
                    "local": [{"key": "legacy", "voice_id": "v1", "chunks": 2}],
                    "voices": [{
                        "variant_id": "var", "voice_id": "v1",
                        "chunks_done": 2, "chunks_total": 2,
                        "ready": True,
                    }],
                },
                {
                    "index": 1,
                    "md5": "m1",
                    "title": "第二章",
                    "remote": {"matched": True, "remote_index": 1},
                    "local": [{"key": "legacy", "voice_id": "v1", "chunks": 2}],
                    "voices": [{
                        "variant_id": "var", "voice_id": "v1",
                        "chunks_done": 1, "chunks_total": 2,
                        "ready": False,
                    }],
                },
            ],
            "voices": [{
                "variant_id": "var", "voice_id": "v1", "voice_name": "音色一",
                "downloadable_chapters": 2, "chunks_done": 3,
                "updated_at": "2026-01-01T00:00:00+08:00",
            }],
            "available_voices": [{"voice_id": "v1", "name": "音色一"}],
            "local": {"voices": [{"key": "legacy", "voice_id": "v1"}]},
        }
        self.library.get_book_raw = lambda book_id: {"id": book_id, "name": "书"}
        self.library.readaloud_corpora = lambda book_id, service_id="", refresh=False: corpora

        class FakeThread:
            def __init__(self, *args, **kwargs) -> None:
                pass

            def start(self) -> None:
                pass

        with mock.patch.object(server.threading, "Thread", FakeThread):
            result = self.library.start_voices_sync("book-1", {
                "service_id": "svc",
                "mode": "resync",
                "voices": [{"voice_id": "v1", "chapters": [0, 1]}],
            })
        plan = result["job"]["voices"][0]
        self.assertEqual([task["index"] for task in plan["tasks"]], [0, 1])
        self.assertEqual(
            [task["expected_chunks"] for task in plan["tasks"]], [2, 1]
        )
        self.assertFalse(plan["needs_synth"])
        self.assertEqual(plan["synth_chapters"], [])

    def test_partial_remote_chapter_is_scheduled_for_synth(self) -> None:
        identity = {
            "book_md5": "book-md5",
            "chapters": [{"index": 0, "md5": "m0", "title": "第一章"}],
        }
        corpora = {
            "remote": {"available": True, "book_id": "remote-book", "name": "书"},
            "identity": identity,
            "service": {"id": "svc", "name": "服务"},
            "warnings": [],
            "chapters": [{
                "index": 0,
                "md5": "m0",
                "title": "第一章",
                "remote": {"matched": True, "remote_index": 0},
                # 本地有 2 块，服务端只合成了 2/7 块：剩下 5 块还需要合成。
                "local": [{"key": "legacy", "voice_id": "v1", "chunks": 2}],
                "voices": [{
                    "variant_id": "var", "voice_id": "v1",
                    "chunks_done": 2, "chunks_total": 7, "ready": False,
                }],
            }],
            "voices": [{
                "variant_id": "var", "voice_id": "v1", "voice_name": "音色一",
                "downloadable_chapters": 1, "chunks_done": 2,
                "updated_at": "2026-01-01T00:00:00+08:00",
            }],
            "available_voices": [{"voice_id": "v1", "name": "音色一"}],
            "local": {"voices": [{"key": "legacy", "voice_id": "v1"}]},
        }
        self.library.get_book_raw = lambda book_id: {"id": book_id, "name": "书"}
        self.library.readaloud_corpora = lambda book_id, service_id="", refresh=False: corpora
        with self.assertRaises(server.ApiError) as ctx:
            self.library.start_voices_sync("book-1", {
                "service_id": "svc",
                "voices": [{"voice_id": "v1", "chapters": [0]}],
            })
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.extra["needs_synth"][0]["chapters"], 1)

    def test_stop_synth_waits_until_remote_job_stops(self) -> None:
        events: list[tuple[str, str]] = []
        statuses = iter(["running", "running", "stopped"])

        def get_job(base, md5, book_id, voice="") -> dict:
            events.append(("get", voice))
            return {"status": next(statuses)}

        def stop_job(base, md5, book_id) -> dict:
            events.append(("stop", book_id))
            return {"status": "running"}

        self.library._remote_md5_job = get_job
        self.library._remote_stop_md5_job = stop_job
        with mock.patch.object(server.time, "sleep", lambda _: None):
            info = self.library._remote_stop_synth_and_wait(
                "http://tts", "book-md5", "remote-book"
            )
        self.assertEqual(info.get("status"), "stopped")
        self.assertEqual(
            [kind for kind, _ in events], ["get", "stop", "get", "get"]
        )
        self.assertTrue(all(voice == "" for kind, voice in events if kind == "get"))

    def test_synth_stops_old_job_before_start_and_retries_stale(self) -> None:
        job = self._job("j-synth")
        state = {
            "voice_id": "v1",
            "voice_name": "音色一",
            "variant_id": "var",
            "status": "pending",
            "phase": "synth",
            "needs_synth": True,
            "synth_chapters": [0],
            "synth_total": 1,
            "synth_downloaded": 0,
            "tasks": [],
            "total": 1,
            "done": 0,
            "failed": 0,
            "skipped": 0,
            "downloaded_chunks": 0,
            "synth": {},
            "synth_book_id": "remote-book",
            "synth_book_md5": "book-md5",
        }
        job["voices"] = [state]
        job.update({
            "engine": "",
            "total": 1,
            "done": 0,
            "failed": 0,
            "skipped": 0,
            "downloaded_chunks": 0,
            "done_units": 0.0,
            "current": None,
            "errors": [],
            "warnings": [],
        })
        identity = {"chapters": [{"index": 0, "md5": "m0", "title": "第一章"}]}
        self.library._resolve_synth_book = lambda *args, **kwargs: {
            "book_id": "remote-book", "md5": "book-md5",
        }
        self.library._remote_book_by_md5 = lambda *args, **kwargs: {
            "chapters": [{"index": 0, "md5": "m0"}],
        }
        self.library._remote_stop_md5_job = lambda *args, **kwargs: {}
        events: list[str] = []
        start_count = {"n": 0}
        fresh_started = {"value": False}

        def stop_wait(base, md5, book_id, job_id="", timeout=0.0) -> dict:
            events.append("stop_wait")
            return {}

        def start(base, md5, payload) -> dict:
            start_count["n"] += 1
            events.append("start")
            if start_count["n"] == 1:
                # 模拟暂停后仍在运行的旧任务：章节数不一致且带 already_running。
                return {"job": {
                    "status": "running", "variant_id": "var",
                    "done": 0, "total": 4, "done_chapters": 0,
                    "total_chapters": 2, "order": [1, 2],
                    "already_running": True,
                }}
            fresh_started["value"] = True
            return {"job": {
                "status": "done", "variant_id": "var",
                "done": 4, "total": 4, "done_chapters": 1,
                "total_chapters": 1, "order": [0],
            }}

        def get_job(base, md5, book_id, voice="") -> dict:
            return {
                "status": "done", "done": 4, "total": 4,
                "done_chapters": 1, "total_chapters": 1, "order": [0],
            }

        def refresh(job_arg, base, identity_arg, voice_state,
                    require_ready=True) -> int:
            events.append("refresh")
            if fresh_started["value"]:
                voice_state["synth_chapters"] = []
                return 1
            return 0

        def download(*args) -> None:
            voice_state = args[-1]
            events.append("download")
            voice_state["tasks"] = []

        self.library._remote_stop_synth_and_wait = stop_wait
        self.library._remote_start_md5_job = start
        self.library._remote_md5_job = get_job
        self.library._refresh_voice_tasks = refresh
        self.library._download_voice = download
        self.library._synth_voice(
            job["id"], job, {}, "http://tts", identity, state
        )
        self.assertEqual(start_count["n"], 2)
        self.assertGreaterEqual(events.count("stop_wait"), 2)
        self.assertEqual(events[0], "stop_wait")
        self.assertEqual(state["synth_chapters"], [])
        self.assertEqual(state["synth"]["status"], "done")

    def test_pause_waits_and_stops_remote_synth(self) -> None:
        job = self._job()
        stopped: list[tuple[str, str, str]] = []
        self.library._remote_stop_md5_job = (
            lambda base, md5, book_id: stopped.append((base, md5, book_id))
        )
        job["pause_requested"] = True
        result: dict = {}

        def wait() -> None:
            result["value"] = self.library._job_wait_while_paused(job["id"])

        thread = threading.Thread(target=wait)
        thread.start()
        try:
            deadline = time.time() + 3
            while time.time() < deadline and not job.get("paused"):
                time.sleep(0.02)
            self.assertTrue(job.get("paused"))
            self.assertEqual(stopped, [("http://tts", "book-md5", "remote-book")])
            job["pause_requested"] = False
            thread.join(timeout=3)
            self.assertFalse(thread.is_alive())
            self.assertTrue(result.get("value"))
            self.assertFalse(job.get("paused"))
        finally:
            job["pause_requested"] = False
            job["cancel_requested"] = True
            thread.join(timeout=3)

    def test_pause_resume_and_cancel_endpoints(self) -> None:
        job = self._job()
        stopped: list[tuple[str, str, str]] = []
        self.library._remote_stop_md5_job = (
            lambda base, md5, book_id: stopped.append((base, md5, book_id))
        )
        paused = self.library.pause_readaloud_sync("book-1", job["id"])
        self.assertTrue(paused["ok"])
        self.assertTrue(job["pause_requested"])
        self.assertTrue(paused["job"]["pausing"])
        self.assertEqual(stopped, [("http://tts", "book-md5", "remote-book")])
        job["paused"] = True

        resumed = self.library.resume_readaloud_sync("book-1", job["id"])
        self.assertTrue(resumed["ok"])
        self.assertFalse(job["pause_requested"])
        self.assertFalse(job["paused"])

        job["voices"][0]["synth"]["pause_stop_sent"] = False
        cancelled = self.library.cancel_readaloud_sync("book-1", job["id"])
        self.assertTrue(cancelled["ok"])
        self.assertTrue(job["cancel_requested"])
        self.assertEqual(len(stopped), 2)


if __name__ == "__main__":
    unittest.main()
