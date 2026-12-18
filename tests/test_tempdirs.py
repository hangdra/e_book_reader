# -*- coding: utf-8 -*-
"""测试临时目录工具本身：拒绝项目目录回退、创建即注册清理、清理失败不静默。"""

from __future__ import annotations

import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import _tempdirs  # noqa: E402


class TempDirHelperTests(unittest.TestCase):
    def test_rejects_tempdir_fallback_to_project(self) -> None:
        case = unittest.TestCase()
        with mock.patch.object(_tempdirs.tempfile, "gettempdir", return_value=str(ROOT)):
            with self.assertRaises(RuntimeError) as ctx:
                _tempdirs.make_temp_dir(case, "ebook-guard-")
        self.assertIn("项目目录", str(ctx.exception))
        self.assertFalse(list(ROOT.glob("ebook-guard-*")))

    def test_cleanup_is_registered_immediately(self) -> None:
        case = unittest.TestCase()
        path = _tempdirs.make_temp_dir(case, "ebook-helper-")
        try:
            (path / "leftover.txt").write_text("x", encoding="utf-8")
            case.doCleanups()
            self.assertFalse(path.exists())
        finally:
            shutil.rmtree(path, ignore_errors=True)

    def test_cleanup_failure_is_not_silently_ignored(self) -> None:
        case = unittest.TestCase()
        path = _tempdirs.make_temp_dir(case, "ebook-fail-")
        try:
            with mock.patch.object(_tempdirs.shutil, "rmtree", side_effect=PermissionError("denied")), \
                    mock.patch.object(_tempdirs.time, "sleep"):
                with self.assertRaises(RuntimeError) as ctx:
                    _tempdirs.remove_temp_dir(path)
            self.assertIn(str(path), str(ctx.exception))
        finally:
            shutil.rmtree(path, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
