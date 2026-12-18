# -*- coding: utf-8 -*-
"""测试临时目录工具。

测试直接使用 ``tempfile.mkdtemp()`` / ``TemporaryDirectory()`` 有两个隐患：

* 系统临时目录不可用时，tempfile 会回退到当前目录，把测试临时目录建进项目根目录；
* 清理写在 ``tearDown`` 或 ``ignore_errors=True`` 里时，setUp 中途失败或清理失败都会
  静默留下空目录。

这里统一处理：拒绝回退到项目目录、创建后立即注册清理、清理失败重试并最终报错。
"""

from __future__ import annotations

import os
import shutil
import stat
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parents[1]


def temp_root() -> Path:
    root = Path(tempfile.gettempdir())
    if root.resolve() in (Path.cwd().resolve(), ROOT.resolve()):
        raise RuntimeError(
            "系统临时目录不可用：tempfile 已回退到项目目录 "
            f"({root})；请检查 TEMP/TMP 是否可写，而不是在项目里建临时目录"
        )
    return root


def _retry_remove(func, name, exc_info) -> None:
    exc = exc_info[1] if isinstance(exc_info, tuple) else exc_info
    try:
        os.chmod(name, stat.S_IWRITE)
    except OSError:
        pass
    try:
        func(name)
    except OSError as retry_exc:
        raise exc from retry_exc


def remove_temp_dir(path: Path) -> None:
    """删除临时目录；失败时重试，仍失败则抛出带路径的错误，而不是静默忽略。"""
    path = Path(path)
    last_error: OSError | None = None
    for attempt in range(5):
        try:
            if sys.version_info >= (3, 12):
                shutil.rmtree(path, onexc=_retry_remove)
            else:
                shutil.rmtree(path, onerror=lambda f, p, e: _retry_remove(f, p, e))
            return
        except FileNotFoundError:
            return
        except OSError as exc:
            last_error = exc
            if attempt < 4:
                time.sleep(0.1 * (attempt + 1))
    raise RuntimeError(f"测试临时目录清理失败，请手动检查残留：{path}") from last_error


def make_temp_dir(case, prefix: str, *, directory: str | Path | None = None) -> Path:
    """创建临时目录并立即注册清理。

    ``case`` 为 TestCase 实例时注册到 ``addCleanup``，为 TestCase 类时注册到
    ``addClassCleanup``，因此即使 setUp / setUpClass 中途失败也会执行清理。
    """
    base = Path(directory) if directory is not None else temp_root()
    base.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix=prefix, dir=str(base)))
    if isinstance(case, type):
        case.addClassCleanup(remove_temp_dir, path)
    else:
        case.addCleanup(remove_temp_dir, path)
    return path


@contextmanager
def temporary_directory(prefix: str) -> Iterator[Path]:
    path = Path(tempfile.mkdtemp(prefix=prefix, dir=str(temp_root())))
    try:
        yield path
    finally:
        remove_temp_dir(path)
