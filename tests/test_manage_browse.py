# -*- coding: utf-8 -*-
"""书库管理页“查看朗读服务”切换服务端书籍时要重新匹配本地书。"""

from __future__ import annotations

import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests._tempdirs import temporary_directory  # noqa: E402


class ManageBrowseTests(unittest.TestCase):
    def test_no_local_book_selector(self) -> None:
        html = (ROOT / "web" / "manage.html").read_text(encoding="utf-8")
        self.assertNotIn('id="browseLocalBook"', html)
        self.assertNotIn("下载到本地 <select", html)
        self.assertIn("本地书库有内容 md5 匹配的书时可以直接下载", html)

    def test_browse_refreshes_local_match_after_delete(self) -> None:
        html = (ROOT / "web" / "manage.html").read_text(encoding="utf-8")
        # 重新打开同一服务的「查看朗读服务」时必须重新拉书单，不能沿用旧本地匹配
        self.assertIn("loadBrowseBooks(true);", html)
        self.assertIn("loadBrowseDetail(!!preserveSelection)", html)
        # 删除本地记录后清空缓存的本地匹配
        self.assertIn("S.browse.books = [];", html)
        self.assertIn("S.browse.localBooks = [];", html)

    def test_browse_downloads_can_run_concurrently_and_show_queue(self) -> None:
        html = (ROOT / "web" / "manage.html").read_text(encoding="utf-8")
        self.assertIn('id="browseTasks"', html)
        self.assertIn("已加入排队", html)
        self.assertIn("排队中：", html)
        self.assertIn("browse-book-hint", html)
        self.assertIn("downloadable_chapters", html)
        self.assertIn("可下载 ", html)
        self.assertNotIn("下载任务还在后台运行（会继续下载/合成）", html)
        self.assertNotIn("if (S.browse.running) return;", html)

    def test_switching_remote_book_repicks_local_book(self) -> None:
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            self.skipTest("没有 Node")
        source = r"""
'use strict';
const fs = require('fs');
const html = fs.readFileSync(process.argv[2], 'utf8');
const start = html.indexOf('async function selectBrowseBook(');
const end = html.indexOf('async function loadBrowseDetail(', start);
if (start < 0 || end < 0) throw new Error('missing selectBrowseBook');
const src = html.slice(start, end);
function assert(cond, msg) { if (!cond) throw new Error(msg); }
const S = {
  browse: {
    books: [
      { book_id: 'r1', local_candidates: [
        { id: 'l1_other', identity_cached: true },
        { id: 'l1', identity_cached: true, content_match: true }
      ] },
      { book_id: 'r2', local_candidates: [{ id: 'l2', identity_cached: true }] }
    ],
    localBooks: [{ id: 'l1' }, { id: 'l2' }],
    localBookId: '',
    bookId: ''
  }
};
let detailCalls = [];
function renderBrowseBooks() {}
function renderBrowseLocalOptions() {}
async function loadBrowseDetail() { detailCalls.push(S.browse.localBookId); }
const api = new Function(
  'S', 'renderBrowseBooks', 'renderBrowseLocalOptions', 'loadBrowseDetail', src +
  ';return { selectBrowseBook };'
)(S, renderBrowseBooks, renderBrowseLocalOptions, loadBrowseDetail);

(async () => {
  await api.selectBrowseBook('r1');
  assert(S.browse.localBookId === 'l1', '优先按内容 md5 自动匹配本地 l1');
  await api.selectBrowseBook('r2');
  assert(S.browse.localBookId === 'l2', '切换服务端书籍后应重新匹配本地 l2，不能沿用 l1');
  assert(detailCalls.join(',') === 'l1,l2', '每次切换都用对应的本地书重新对齐章节 md5');
  process.stdout.write('ok');
})().catch(err => { console.error(err); process.exit(1); });
"""
        with temporary_directory("ebook-manage-browse-") as tmp:
            script = Path(tmp) / "check.js"
            script.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [node, str(script), str(ROOT / "web" / "manage.html")],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(result.returncode, 0, result.stderr[:2000])
            self.assertEqual(result.stdout, "ok")


if __name__ == "__main__":
    unittest.main()
