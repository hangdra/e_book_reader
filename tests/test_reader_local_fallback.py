# -*- coding: utf-8 -*-
"""阅读器本地语料优先、浏览器语音回退和一次性提示的行为。"""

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


class ReaderLocalFallbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.html = (ROOT / "ds2V2.html").read_text(encoding="utf-8")

    def test_prompt_text_and_hooks_exist(self) -> None:
        self.assertIn(
            "没找到本地朗读数据，使用浏览器语音，如需断网流畅朗读，请下载本书的离线语音。",
            self.html,
        )
        for marker in (
            "function localCorpusForChapter",
            "function beginReadingSession",
            "function resetReadingSession",
            "function notifyLocalFallback",
            "tts.libraryAudioTask",
            "beginReadingSession(idx)",
            "resetReadingSession();",
            "notifyLocalFallback();",
        ):
            self.assertIn(marker, self.html)

    def test_prompt_resets_when_tts_bar_closes(self) -> None:
        close_handler = re.search(
            r"\$\('#ttsClose'\)\.addEventListener\('click', \(\) => \{(.*?)\n  \}\);",
            self.html,
            re.S,
        )
        self.assertIsNotNone(close_handler)
        self.assertIn("resetReadingSession()", close_handler.group(1))
        sound_handler = re.search(
            r"\$\('#btnTts'\)\.addEventListener\('click', \(\) => \{(.*?)\n  \}\);",
            self.html,
            re.S,
        )
        self.assertIsNotNone(sound_handler)
        self.assertIn("resetReadingSession()", sound_handler.group(1))

    def test_voice_selection_and_prompt_session_behavior(self) -> None:
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            self.skipTest("没有 Node")
        node_src = r"""
'use strict';
const fs = require('fs');
const html = fs.readFileSync(process.argv[2], 'utf8');
function grab(startText, endText) {
  const start = html.indexOf(startText);
  const end = html.indexOf(endText, start + startText.length);
  if (start < 0 || end < 0) throw new Error('missing marker: ' + startText + ' / ' + endText);
  return html.slice(start, end);
}
const localSrc = grab('function localCorpora() {', 'function activateLocalCorpus');
const sessionSrc = grab('function resetReadingSession() {', 'function openTtsBar()');
const pre = { local: null, voices: new Map() };
const svc = { voiceId: '' };
const tts = {
  readMode: '', hintAllowed: false, fallbackHintShown: false,
  browserPicked: false, voicePinned: false, pinnedKind: ''
};
const NO_LOCAL_READALOUD_HINT = 'hint';
const toasts = [];
function toast(msg) { toasts.push(msg); }
function findLocalCorpus(id) {
  if (!id) return null;
  if (pre.local && String(pre.local.voiceId || '') === String(id)) return pre.local;
  for (const c of pre.voices.values()) {
    if (String(c.voiceId || '') === String(id)) return c;
  }
  return null;
}
function activateLocalCorpus(corpus) {
  if (!corpus) return false;
  pre.local = corpus;
  return true;
}
const api = new Function(
  'pre', 'svc', 'tts', 'toast', 'findLocalCorpus', 'activateLocalCorpus', 'NO_LOCAL_READALOUD_HINT',
  localSrc + '\n' + sessionSrc + '\n' +
  'return { localCorpusForChapter, resetReadingSession, notifyLocalFallback, beginReadingSession };'
)(pre, svc, tts, toast, findLocalCorpus, activateLocalCorpus, NO_LOCAL_READALOUD_HINT);

function resetSession() {
  api.resetReadingSession();
  tts.browserPicked = false;
  tts.voicePinned = false;
  tts.pinnedKind = '';
  svc.voiceId = '';
  toasts.length = 0;
  pre.local = null;
  pre.voices = new Map();
}
function corpus(key, voiceId, chapters) {
  return { key, voiceId, voiceName: voiceId, chapters: new Map(chapters.map(i => [i, {}])) };
}
function assert(cond, msg) { if (!cond) throw new Error(msg); }

/* 未手动选择：本章有数据的本地音色优先；当前章没有数据时自动换到有数据的音色。 */
resetSession();
const a = corpus('a', 'va', [0]);
const b = corpus('b', 'vb', [1]);
pre.local = a;
pre.voices.set('a', a);
pre.voices.set('b', b);
svc.voiceId = 'va';
api.beginReadingSession(1);
assert(tts.readMode === 'local', '自动选择本地模式');
assert(pre.local === b, '应切换到本章有数据的本地音色');
assert(tts.hintAllowed === true, '本地优先时允许后续浏览器回退提示');

/* 手动选择的本地音色即使本章没有数据也保持，播放层再回退浏览器。 */
resetSession();
pre.local = b;
pre.voices.set('a', a);
pre.voices.set('b', b);
svc.voiceId = 'va';
tts.voicePinned = true;
tts.pinnedKind = 'local';
api.beginReadingSession(1);
assert(tts.readMode === 'local', '手动音色保持本地模式');
assert(pre.local === a, '手动选择的本地音色不被别的音色顶替');

/* 手动选择浏览器语音：不显示回退提示。 */
resetSession();
pre.local = a;
pre.voices.set('a', a);
tts.browserPicked = true;
api.beginReadingSession(0);
assert(tts.readMode === 'browser', '手动浏览器语音');
assert(tts.hintAllowed === false, '手动浏览器语音不提示');

/* 本章没有任何本地语料：浏览器模式 + 首次提示。 */
resetSession();
api.beginReadingSession(0);
assert(tts.readMode === 'browser', '无本地语料回退浏览器');
assert(tts.hintAllowed === true, '无本地语料允许提示');
api.notifyLocalFallback();
assert(toasts.length === 1, '首次触发应提示');
api.notifyLocalFallback();
assert(toasts.length === 1, '同一会话不重复提示');
api.resetReadingSession();
tts.hintAllowed = true;
api.notifyLocalFallback();
assert(toasts.length === 2, '关闭朗读条后再次触发应重新提示');

/* 自动续读 / 换章：readMode 已确定时 beginReadingSession 不再改写设置。 */
resetSession();
pre.local = a;
pre.voices.set('a', a);
api.beginReadingSession(1);
api.beginReadingSession(0);
assert(tts.readMode === 'browser', '换章沿用本次朗读会话来源');
assert(toasts.length === 0, '换章不重复提示');

process.stdout.write('ok');
"""
        with temporary_directory("ebook-reader-fallback-") as tmp:
            script = Path(tmp) / "check.js"
            script.write_text(node_src, encoding="utf-8")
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
