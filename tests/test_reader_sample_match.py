# -*- coding: utf-8 -*-
"""书库朗读数据“首句和当前小说不一致”的比对不能误报：sample 会被截断、数字写法可能不同。"""

from __future__ import annotations

import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests._tempdirs import temporary_directory  # noqa: E402


class ReaderSampleMatchTests(unittest.TestCase):
    def test_truncated_and_number_variant_samples_match(self) -> None:
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            self.skipTest("没有 Node")
        source = r"""
'use strict';
const fs = require('fs');
const html = fs.readFileSync(process.argv[2], 'utf8');
function grab(startText, endText) {
  const start = html.indexOf(startText);
  const end = html.indexOf(endText, start + startText.length);
  if (start < 0 || end < 0) throw new Error('missing marker: ' + startText + ' / ' + endText);
  return html.slice(start, end);
}
const src = grab('/* 粗比对首句', 'async function importFromNovelDir() {');
const api = new Function(src +
  ';return { sampleMatchesFirstSentence };')();
function assert(cond, msg) { if (!cond) throw new Error(msg); }

/* index.json 的 sample 是首段前 200 字，首句更长时不能报不一致 */
const longFirst = '秦伯符嗔目大怒，' + '甲'.repeat(300) + '。';
assert(api.sampleMatchesFirstSentence(longFirst.slice(0, 200), longFirst) === true,
  '200 字截断的 sample 应当匹配完整长句');

/* TTS 语料里数字常写成中文，和正文里的阿拉伯数字只是写法差异 */
assert(api.sampleMatchesFirstSentence(
  '危机纪年第三 年，三体舰队距太阳系四.二十一 光年',
  '危机纪年第3 年，三体舰队距太阳系4.21 光年'
) === true, '中文数字 / 阿拉伯数字写法差异不应误报');

/* 真正串章的 sample 仍然要能发现 */
assert(api.sampleMatchesFirstSentence(
  '这是完全不同的另一段开头内容。',
  '秦伯符嗔目大怒，一拍大腿腾地站起。'
) === false, '真正不一致的首句要报出来');
process.stdout.write('ok');
"""
        with temporary_directory("ebook-reader-sample-") as tmp:
            script = Path(tmp) / "check.js"
            script.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [node, str(script), str(ROOT / "ds2V2.html")],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(result.returncode, 0, result.stderr[:2000])
            self.assertEqual(result.stdout, "ok")


if __name__ == "__main__":
    unittest.main()
