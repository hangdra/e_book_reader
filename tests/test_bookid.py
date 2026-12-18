# -*- coding: utf-8 -*-
"""bookid（内容指纹）单元测试 + 与阅读器 JS 对拍。

跑法：
    python -m unittest discover -s tests -v
    python -m pytest tests -q          # 装了 pytest 也行
有 Node 时会自动跑 tests/js_parity.js 做逐字节对拍；没有就跳过。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bookid  # noqa: E402
from tests._tempdirs import temp_root  # noqa: E402


def _expected_book_md5(chapter_sentences: list[list[str]]) -> str:
    texts = ["\n".join(sentences) for sentences in chapter_sentences]
    return hashlib.md5("\n\n".join(texts).encode("utf-8")).hexdigest()


class Md5FormulaTests(unittest.TestCase):
    def test_sentence_and_chapter_md5(self) -> None:
        self.assertEqual(
            bookid.sentence_md5("  你好。 "), hashlib.md5("你好。".encode()).hexdigest()
        )
        self.assertEqual(
            bookid.chapter_md5(["甲乙。", "丙丁。"]),
            hashlib.md5("甲乙。\n丙丁。".encode()).hexdigest(),
        )

    def test_book_md5_join_rule(self) -> None:
        chapters = {"0": {"sentences": ["甲。", "乙。"]}, "1": {"sentences": ["丙。"]}}
        expected = hashlib.md5("甲。\n乙。\n\n丙。".encode()).hexdigest()
        # bookid 用 chapter_texts 拼；与服务端 identity.book_md5 的规则一致
        self.assertEqual(
            bookid.book_md5_from_chapter_texts(["甲。\n乙。", "丙。"]), expected
        )
        self.assertEqual(bookid.text_md5("x\r\ny\r\n"), hashlib.md5(b"x\ny").hexdigest())

    def test_identity_summary(self) -> None:
        text = "第一章 开始\n第一句。第二句！\n"
        result = bookid.book_identity_for(text, "测试书", "f" * 32)
        summary = result["summary"]
        self.assertEqual(summary["md5_version"], bookid.MD5_VERSION)
        self.assertEqual(summary["file_md5"], "f" * 32)
        self.assertEqual(len(summary["chapters"]), 1)
        self.assertEqual(summary["chapters"][0]["sentences"], 2)
        self.assertEqual(
            summary["book_md5"],
            _expected_book_md5([["第一句。", "第二句！"]]),
        )
        self.assertTrue(summary["book_md5"] == bookid.md5_text("第一句。\n第二句！"))


class SplitSentenceTests(unittest.TestCase):
    def test_basic_punctuation(self) -> None:
        self.assertEqual(
            bookid.split_sentences("他抬头看天，风很大。远处有人喊了一声！"),
            ["他抬头看天，风很大。", "远处有人喊了一声！"],
        )

    def test_tail_quotes_follow_sentence(self) -> None:
        # R1：引号内的句号不切；引号外的“他说。”与引号同属一个韵律单元
        self.assertEqual(bookid.split_sentences("“走吧。”他说。"), ["“走吧。”他说。"])

    def test_ellipsis_is_a_boundary_but_keeps_no_empty_segment(self) -> None:
        # R5：省略号是边界标点，连续的省略号整体保留在句尾
        self.assertEqual(bookid.split_sentences("等……"), ["等……"])
        self.assertEqual(
            bookid.split_sentences("前半句……后半句。"),
            ["前半句……", "后半句。"],
        )

    def test_empty(self) -> None:
        self.assertEqual(bookid.split_sentences(""), [])
        self.assertEqual(bookid.chapter_sentences({"text": " \n \n"}), [])


class ParseBookTests(unittest.TestCase):
    def test_volumes_and_chapters(self) -> None:
        text = (
            "第一卷 起\n"
            "第一章 开端\n"
            "第一段。\n"
            "第二章 承接\n"
            "第二段。\n"
            "第二卷 承\n"
            "第三章 转折\n"
            "第三段。\n"
        )
        parsed = bookid.parse_book(text)
        self.assertEqual([ch["title"] for ch in parsed["chapters"]], [
            "第一章 开端", "第二章 承接", "第三章 转折",
        ])
        self.assertEqual([vol["title"] for vol in parsed["volumes"]], ["第一卷 起", "第二卷 承"])
        self.assertEqual(parsed["volumes"][0]["count"], 2)
        identity = bookid.parse_book_identity(text)
        self.assertEqual(identity["summary"]["chapters"][0]["volume_title"], "第一卷 起")
        self.assertEqual(identity["summary"]["chapters"][2]["volume_title"], "第二卷 承")

    def test_volume_with_body(self) -> None:
        text = "第一卷 起\n卷首正文。\n第一章 开端\n正文。\n"
        parsed = bookid.parse_book(text)
        self.assertEqual(parsed["chapters"][0]["title"], "卷首")
        self.assertIn("卷首正文。", parsed["chapters"][0]["text"])

    def test_no_chapter_heading(self) -> None:
        parsed = bookid.parse_book("就是一段普通正文。\n没有章节。\n")
        self.assertEqual(len(parsed["chapters"]), 1)
        self.assertEqual(parsed["chapters"][0]["title"], "正文")

    def test_crlf(self) -> None:
        parsed = bookid.parse_book("第一章 甲\r\n他来了。\r\n")
        self.assertEqual(parsed["chapters"][0]["title"], "第一章 甲")
        self.assertEqual(bookid.chapter_sentences(parsed["chapters"][0]), ["他来了。"])

    def test_indented_paragraphs_define_volume_and_chapter(self) -> None:
        text = (
            "第一部\n"
            "序言（节选）\n"
            "\n"
            "    这些文字本来应该叫历史的，可笔者能依靠的，只有自己的记忆了。\n"
            "    写出来缺乏历史的严谨。\n"
            "\n"
            "第二部\n"
            "后记\n"
            "\n"
            "    另一段正文。\n"
        )
        parsed = bookid.parse_book(text)
        self.assertEqual([vol["title"] for vol in parsed["volumes"]], ["第一部", "第二部"])
        self.assertEqual([ch["title"] for ch in parsed["chapters"]], ["序言（节选）", "后记"])
        self.assertEqual([ch["vol"] for ch in parsed["chapters"]], [0, 1])
        self.assertEqual(
            bookid.chapter_sentences(parsed["chapters"][0]),
            [
                "这些文字本来应该叫历史的，可笔者能依靠的，只有自己的记忆了。",
                "写出来缺乏历史的严谨。",
            ],
        )

    def test_indented_single_heading_is_chapter(self) -> None:
        text = "开场白\n\n    第一段。\n    第二段。\n"
        parsed = bookid.parse_book(text)
        self.assertEqual([ch["title"] for ch in parsed["chapters"]], ["开场白"])
        self.assertEqual(parsed["volumes"], [])

    def test_indented_short_excerpt_keeps_original_titles(self) -> None:
        # 短摘录里缩进正文比标题短，也应该识别“连续顶格 = 卷 + 章”。
        text = "卷一 起\n序言\n\n    短。\n"
        parsed = bookid.parse_book(text)
        self.assertEqual([vol["title"] for vol in parsed["volumes"]], ["卷一 起"])
        self.assertEqual([ch["title"] for ch in parsed["chapters"]], ["序言"])

    def test_mostly_unindented_text_keeps_regex_structure(self) -> None:
        # 正文大多顶格：不能把普通段落当章节标题，继续用“第x章”规则。
        text = (
            "第一章 甲\n"
            "    一句缩进的开头。\n"
            + "普通段落很长" * 80
            + "。\n"
            "第二章 乙\n普通正文。\n"
        )
        parsed = bookid.parse_book(text)
        self.assertEqual([ch["title"] for ch in parsed["chapters"]], ["第一章 甲", "第二章 乙"])

    def test_indented_structure_keeps_long_unindented_line_as_body(self) -> None:
        long_line = "这是一行没有缩进的长正文" + "字" * 60 + "。"
        text = (
            "第一章 甲\n"
            + "    " + "正文" * 80 + "。\n"
            + long_line + "\n"
            + "    " + "后续" * 20 + "。\n"
            + "《全书完》\n"
            + "\n"
            + "    后记：收尾\n"
            + "    结尾正文。\n"
        )
        parsed = bookid.parse_book(text)
        self.assertEqual([ch["title"] for ch in parsed["chapters"]], ["第一章 甲", "后记：收尾"])
        self.assertIn(long_line, parsed["chapters"][0]["text"])


class DecodeTests(unittest.TestCase):
    def test_utf8_bom(self) -> None:
        self.assertEqual(bookid.decode_book_bytes(b"\xef\xbb\xbf" + "中文".encode()), "中文")

    def test_utf16(self) -> None:
        raw = "中文".encode("utf-16-le")
        self.assertEqual(bookid.decode_book_bytes(b"\xff\xfe" + raw), "中文")

    def test_gbk(self) -> None:
        self.assertEqual(bookid.decode_book_bytes("中文测试".encode("gbk")), "中文测试")

    def test_utf8_plain(self) -> None:
        self.assertEqual(bookid.decode_book_bytes("中文测试".encode("utf-8")), "中文测试")


class BookIdTests(unittest.TestCase):
    def test_known_vector_from_reader(self) -> None:
        """book_id = bk_ + 整书内容 md5（与阅读器 JS 对拍固定向量）。"""
        text = (
            "第一卷 起\n第一章 开端\n他抬头看天，风很大。远处……有人喊了一声！\n"
            "“走吧。”他说。\n第二章 承接\n没有标点的一行\n"
        )
        result = bookid.book_identity_for(text, "测试书")
        self.assertEqual(result["book_id"], "bk_62f72b72a79b7dcdfddce1e7844a4808")
        self.assertEqual(
            result["book_id"], "bk_" + result["summary"]["book_md5"]
        )
        # 书名不参与 book_id，改名得到同一个 ID
        renamed = bookid.book_identity_for(text, "另一个书名")
        self.assertEqual(renamed["book_id"], result["book_id"])
        # 分句规则升级到 R1–R7 后，章节 / 书本 md5 随之更新
        self.assertEqual(result["summary"]["book_md5"], "62f72b72a79b7dcdfddce1e7844a4808")
        self.assertEqual(result["summary"]["text_md5"], "87fb54e620277f9a66a9e34e8b40f339")


JS_MARKERS = ("function parseBook", "function splitSentences", "function decodeBuffer")


def _node_path() -> str | None:
    node = shutil.which("node")
    if node:
        return node
    for candidate in (r"F:\code\Nodejs\node.exe", "/usr/local/bin/node", "/usr/bin/node"):
        if Path(candidate).exists():
            return candidate
    return None


class JsParityTests(unittest.TestCase):
    """把同一批文本同时喂给 Python 与阅读器 JS，逐字段比较。"""

    TEXTS = [
        (
            "volumes",
            "第一卷 起\n第一章 开端\n他抬头看天，风很大。远处……有人喊了一声！\n"
            "“走吧。”他说。\n第二章 承接\n没有标点的一行\n",
        ),
        (
            "ellipsis",
            "第一章 甲\n短的……\n这一句足够长了十二个字还要多……然后继续。\n"
            "引号里的句子：“真的吗？”他问。\n",
        ),
        ("crlf", "第一章 甲\r\n第一句。\r\n第二句！\r\n\r\n第二章 乙\r\n第三句？\r\n"),
        ("longline", "第一章 甲\n" + "很长的句子没有标点" * 6 + "\n"),
        ("blank", ""),
        ("no-heading", "只是一段正文。\n还有一行。\n"),
        (
            "chapter-tail",
            "番外 一\n第一段。\n第二段……未完\n",
        ),
        (
            "indented-volume-chapter",
            "第一部\n序言（节选）\n\n"
            "    这些文字本来应该叫历史的，可笔者能依靠的，只有自己的记忆了。\n"
            "    写出来缺乏历史的严谨。\n"
            "第二部\n后记\n\n    另一段正文。\n",
        ),
        ("indented-single-chapter", "开场白\n\n    第一段。\n    第二段。\n"),
        (
            "indented-long-unindented-body",
            "第一章 甲\n"
            + "    " + "正文" * 80 + "。\n"
            + "这是一行没有缩进的长正文" + "字" * 60 + "。\n"
            + "    " + "后续" * 20 + "。\n"
            + "《全书完》\n"
            + "\n"
            + "    后记：收尾\n"
            + "    结尾正文。\n",
        ),
    ]

    FILES = [
        ("gbk", "第一章 甲\n中文内容，测试 GBK。\n".encode("gbk")),
        ("utf8-bom", b"\xef\xbb\xbf" + "第一章 乙\nUTF8 BOM 文本。\n".encode("utf-8")),
        ("utf16le", b"\xff\xfe" + "第一章 丙\nUTF16 文本。\n".encode("utf-16-le")),
    ]

    def setUp(self) -> None:
        node = _node_path()
        if not node:
            self.skipTest("没有 Node，跳过与阅读器 JS 的对拍")
        self.node = node
        self.script = ROOT / "tests" / "js_parity.js"
        if not self.script.exists():
            self.skipTest("缺少 tests/js_parity.js")

    def _run_js(self, payload: dict) -> dict:
        fd, path = tempfile.mkstemp(suffix=".json", dir=str(temp_root()))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False)
            result = subprocess.run(
                [self.node, str(self.script), path],
                capture_output=True,
                cwd=str(ROOT),
                timeout=60,
            )
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        if result.returncode != 0:
            self.fail(f"node 执行失败：{result.stderr.decode('utf-8', 'replace')[:800]}")
        return json.loads(result.stdout.decode("utf-8"))

    @staticmethod
    def _py_describe(name: str, text: str) -> dict:
        result = bookid.book_identity_for(text, name)
        chapters = []
        for chapter in result["parsed"]["chapters"]:
            sentences = bookid.chapter_sentences(chapter)
            chapters.append(
                {
                    "title": chapter.get("title") or "",
                    "text": chapter.get("text") or "",
                    "sentences": sentences,
                    "md5": bookid.chapter_md5(sentences),
                }
            )
        return {
            "name": name,
            "book_id": result["book_id"],
            "book_md5": result["summary"]["book_md5"],
            "text_md5": result["summary"]["text_md5"],
            "chapters": chapters,
            "volumes": result["parsed"]["volumes"],
        }

    def test_text_parity(self) -> None:
        payload = {
            "texts": [{"name": name, "text": text} for name, text in self.TEXTS],
            "files": [],
        }
        js = self._run_js(payload)
        self.assertEqual(len(js["texts"]), len(self.TEXTS))
        for name, text in self.TEXTS:
            with self.subTest(name=name):
                self.assertEqual(self._py_describe(name, text), next(
                    row for row in js["texts"] if row["name"] == name
                ))

    def test_file_decode_parity(self) -> None:
        payload = {
            "texts": [],
            "files": [
                {"name": name, "base64": base64.b64encode(raw).decode("ascii")}
                for name, raw in self.FILES
            ],
        }
        js = self._run_js(payload)
        for name, raw in self.FILES:
            with self.subTest(name=name):
                text = bookid.decode_book_bytes(raw)
                self.assertEqual(self._py_describe(name, text), next(
                    row for row in js["files"] if row["name"] == name
                ))


if __name__ == "__main__":
    unittest.main()
