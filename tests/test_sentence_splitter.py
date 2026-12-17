# -*- coding: utf-8 -*-
"""R1–R7 分句规则：Node 侧 40 条用例 + bookid 与阅读器 JS 对拍。"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bookid  # noqa: E402


def _node() -> str | None:
    node = shutil.which("node") or shutil.which("node.exe")
    if node:
        return node
    for candidate in (r"F:\code\Nodejs\node.exe", "/usr/local/bin/node", "/usr/bin/node"):
        if Path(candidate).is_file():
            return candidate
    return None


class SentenceSplitterRuleTests(unittest.TestCase):
    CASES = [
        "他说：“你好，世界。”然后离开了。",
        "“第一句。第二句。”",
        "“未闭合",
        "版本 3.14，时间 12:30，文件 a.py 和 README.md。",
        "Mr. Smith went home. Dr. Lee, come here!",
        "“外层‘内层’文本”后面。",
        "don't stop, it's fine. \"Hello, world.\"",
        "这是" + "字" * 100 + "的" + "字" * 100,
    ]

    def test_js_suite_has_at_least_30_cases(self) -> None:
        node = _node()
        if not node:
            self.skipTest("没有 Node，跳过分句 JS 用例")
        result = subprocess.run(
            [node, str(ROOT / "tests" / "sentence_splitter.test.js")],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("passed: 44 cases", result.stdout)

    def test_python_js_parity(self) -> None:
        node = _node()
        if not node:
            self.skipTest("没有 Node，跳过分句对拍")
        code = (
            "const S=require("
            + json.dumps(str(ROOT / "web" / "sentence-splitter.js"))
            + "); const cases="
            + json.dumps(self.CASES, ensure_ascii=False)
            + "; process.stdout.write(JSON.stringify(cases.map(c=>S.splitTextToStrings(c))));"
        )
        result = subprocess.run(
            [node, "-e", code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        js = json.loads(result.stdout)
        py = [bookid.split_sentences(text) for text in self.CASES]
        self.assertEqual(js, py)

    def test_unbalanced_keeps_whole_paragraph(self) -> None:
        self.assertEqual(bookid.split_sentences("“未闭合"), ["“未闭合"])
        self.assertEqual(bookid.split_sentences("“交叉）文本”"), ["“交叉）文本”"])

    def test_quotes_inside_do_not_split(self) -> None:
        self.assertEqual(
            bookid.split_sentences("他说：“第一句。第二句。”"),
            ["他说：“第一句。第二句。”"],
        )
        self.assertEqual(bookid.split_sentences("“走吧。”他说。"), ["“走吧。”他说。"])

    def test_cache_normalization_matches_js(self) -> None:
        node = _node()
        if not node:
            self.skipTest("没有 Node，跳过缓存规范化对拍")
        samples = ["  你好。 ", "  “你好”\t\n世界\u200b  ", "a  b,\u3000c"]
        code = (
            "const S=require("
            + json.dumps(str(ROOT / "web" / "sentence-splitter.js"))
            + "); const cases="
            + json.dumps(samples, ensure_ascii=False)
            + "; process.stdout.write(JSON.stringify(cases.map(c=>[S.normalizeCacheText(c),S.sentenceCacheMd5(c)])));"
        )
        result = subprocess.run(
            [node, "-e", code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        js = json.loads(result.stdout)
        py = [
            [bookid.cache_normalize_text(text), bookid.cache_sentence_md5(text)]
            for text in samples
        ]
        self.assertEqual(js, py)


if __name__ == "__main__":
    unittest.main()
