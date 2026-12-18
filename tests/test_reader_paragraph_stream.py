# -*- coding: utf-8 -*-
"""阅读器逐段合成：段落切块、提示文案和 60 秒整章预取阈值。"""

from __future__ import annotations

import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests._tempdirs import temporary_directory  # noqa: E402


class ReaderParagraphStreamTests(unittest.TestCase):
    def test_paragraph_chunks_respect_limit_and_paragraph_boundaries(self) -> None:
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
const chunkSrc = grab('function liveTextChars(text) {', 'function liveVoiceName') +
  grab('function chapterParagraphs(chapterIdx) {', 'function liveChunkEstimateMs');
const state = {
  chapters: [
    { text: '一二三。四五六。\n\n七八九。' },
    { text: '甲'.repeat(12) + '。' + '乙'.repeat(12) + '。' }
  ]
};
function splitSentences(t) {
  return t.split(/(?<=。)/).map(s => s.trim()).filter(Boolean);
}
const svc = { ttsMaxChars: 10 };
const api = new Function(
  'state', 'splitSentences', 'svc', 'LIVE_TTS_MAX_CHARS_FALLBACK', chunkSrc +
  ';return { chapterParagraphs, buildLiveParagraphChunks, liveTextLimit };'
)(state, splitSentences, svc, 4096);

function assert(cond, msg) { if (!cond) throw new Error(msg); }
const paras = api.chapterParagraphs(0);
assert(paras.length === 2, '一行一个段落');
assert(paras[1].first === 2, '第二段从第 3 句开始');

const chunks = api.buildLiveParagraphChunks(0, 0, 10);
assert(chunks.length === 2, '短段落各自成块，不跨段合并');
assert(chunks[0].text === '一二三。四五六。', '第一段两句合并成一块');
assert(chunks[1].text === '七八九。', '第二段单独一块');
assert(chunks.every(c => Array.from(c.text).length <= 10), '字符数不超过上限');

const fromSecond = api.buildLiveParagraphChunks(0, 1, 10);
assert(fromSecond.length === 2, '从中间一句开始');
assert(fromSecond[0].first === 1 && fromSecond[0].text === '四五六。', '首块从点击的句子开始');

const longChunks = api.buildLiveParagraphChunks(1, 0, 10);
assert(longChunks.length >= 3, '超长句要硬切成多块');
assert(longChunks.every(c => Array.from(c.text).length <= 10), '硬切后也不超过上限');
assert(longChunks[0].first === 0 && longChunks[longChunks.length - 1].last === 1,
  '超长句切块仍映射到原来的句子');

svc.ttsMaxChars = 12;
assert(api.liveTextLimit() === 12, '优先使用服务端 max_chars');
process.stdout.write('ok');
"""
        with temporary_directory("ebook-reader-paragraph-") as tmp:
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

    def test_wait_prompt_and_sixty_second_prefetch(self) -> None:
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
function assert(cond, msg) { if (!cond) throw new Error(msg); }

/* 提示文案：包含音色名，且音色名已以“音色”结尾时不重复 */
const promptSrc = grab('function liveVoiceName(voiceId) {', 'function showCorpusWaitPrompt');
const known = new Map([['v1', { voice_id: 'v1', voice_name: '测试' }],
                       ['v2', { voice_id: 'v2', voice_name: '我的音色' }]]);
const tts1 = { knownAiVoices: known };
function findLocalCorpus() { return null; }
const promptApi = new Function('tts', 'findLocalCorpus', promptSrc +
  ';return { voiceCorpusWaitText };')(tts1, findLocalCorpus);
assert(promptApi.voiceCorpusWaitText('v1') ===
  '正在下载/合成测试音色朗读语料，完成后会立即开始朗读。', '提示包含音色名');
assert(promptApi.voiceCorpusWaitText('v2') ===
  '正在下载/合成我的音色朗读语料，完成后会立即开始朗读。', '不重复“音色”');

/* 本章末尾合成完毕时，剩余未读 >60 秒才提交下一章整章预取 */
const durSrc = grab('function liveChunkEstimateMs', 'function resetLiveParagraphState');
const restSrc = grab('function liveRemainingMs', 'async function playLiveParagraphChunk');
const tts = {
  mode: 'live', liveKind: 'ai', liveReady: true, liveChunkId: 0,
  livePlan: null, idx: 0, playing: true, paused: false
};
const player = { currentTime: 5 };
const state = { current: 0, chapters: [{}, {}] };
const requested = [];
function requestWholeChapterPrefetch(idx) { requested.push(idx); return Promise.resolve(); }
function autoPrefetchEnabled() { return true; }
const plan = {
  chapter: 0,
  chunks: [{ id: 0, first: 0, last: 0, text: '测试', durationMs: 70000 }],
  synthDone: true
};
tts.livePlan = plan;
tts.idx = 0;
const api = new Function(
  'tts', 'player', 'state', 'LIVE_PREFETCH_REMAIN_MS',
  'requestWholeChapterPrefetch', 'autoPrefetchEnabled',
  durSrc + '\n' + restSrc +
  ';return { liveRemainingMs, onLiveChapterSynthesized };'
)(tts, player, state, 60000, requestWholeChapterPrefetch, autoPrefetchEnabled);

player.currentTime = 5;
api.onLiveChapterSynthesized(plan);
assert(requested.length === 1 && requested[0] === 1, '剩余 65 秒要预取下一章');
player.currentTime = 15;
api.onLiveChapterSynthesized(plan);
assert(requested.length === 1, '剩余 55 秒不预取');
process.stdout.write('ok');
"""
        with temporary_directory("ebook-reader-prefetch-") as tmp:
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

    def test_paragraph_live_mode_never_restarts_from_stale_pregen(self) -> None:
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
function assert(cond, msg) { if (!cond) throw new Error(msg); }
const src = grab('function maybeSwitchToPregen() {', 'function audioFallback');
const tts = {
  readMode: 'ai', mode: 'live', liveKind: 'ai', livePlan: { chapter: 0, chunks: [{}] },
  playing: true, paused: false, noSwitchUntil: 0, idx: 0
};
const svc = { voiceId: 'v1' };
const pre = { chapters: new Map([[0, { chunks: [{ first: 0, count: 2, ready: true }] }]]) };
let restarts = 0;
function chunkForSentence() { return { first: 0, count: 2, ready: true }; }
function playFrom() { restarts++; }
function logGen() {}
const api = new Function('tts', 'pre', 'chunkForSentence', 'playFrom', 'state', 'logGen', 'svc', src +
  ';return { maybeSwitchToPregen };')(
  tts, pre, chunkForSentence, playFrom, { current: 0 }, logGen, svc
);
api.maybeSwitchToPregen();
assert(restarts === 0, '逐段实时合成中不能被旧的预生成块打断重播');

tts.livePlan = null;
tts.liveKind = 'browser';
api.maybeSwitchToPregen();
assert(restarts === 1, '浏览器语音兜底仍可在后台有块后切换');
process.stdout.write('ok');
"""
        with temporary_directory("ebook-reader-switch-") as tmp:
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

    def test_chapter_cache_rejects_server_default_voice_fallback(self) -> None:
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
function assert(cond, msg) { if (!cond) throw new Error(msg); }
const src = grab('async function refreshChapterChunks(idx, force) {', 'function refreshCurrentChunks');
const pre = { chapters: new Map() };
const svc = { online: true, voiceId: 'v2' };
const state = { bookId: 'bk' };
let payload = { voice_id: 'v1', chunks: [{ index: 0, first: 0, count: 2, ready: true }],
  chunks_total: 1, ready: true, sentences: 2 };
async function apiJson() { return payload; }
function chapterUrl() { return '/chapter'; }
function remoteVoiceMatchesSelection() { return true; }
function chapterRow() { return { chunks_done: 1 }; }
function localChapter() { return null; }
const api = new Function(
  'pre', 'svc', 'state', 'apiJson', 'chapterUrl',
  'remoteVoiceMatchesSelection', 'chapterRow', 'localChapter', src +
  ';return { refreshChapterChunks };'
)(pre, svc, state, apiJson, chapterUrl, remoteVoiceMatchesSelection, chapterRow, localChapter);

(async () => {
  const wrong = await api.refreshChapterChunks(0, true);
  assert(wrong === null, '服务端回退到默认音色时不能使用');
  assert(!pre.chapters.has(0), '不能把默认音色的块缓存到当前音色下');
  payload = Object.assign({}, payload, { voice_id: 'v2' });
  const ok = await api.refreshChapterChunks(0, true);
  assert(ok && pre.chapters.has(0), '返回音色匹配时正常缓存');
  process.stdout.write('ok');
})().catch(err => { console.error(err); process.exit(1); });
"""
        with temporary_directory("ebook-reader-voice-cache-") as tmp:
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

    def test_ai_voice_list_only_shows_service_or_local_voices(self) -> None:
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
function assert(cond, msg) { if (!cond) throw new Error(msg); }
const src = grab('function aiVoiceList() {', '/* ---------- 本地多音色语料') +
  grab('function localVoiceList() {', 'function findLocalCorpus');
const svc = { voices: [{ voice_id: 'v_service', name: '服务音色', source: 'random' }] };
const localCorpus = {
  key: 'voices/v_local', voiceId: 'v_local', voiceName: '本地音色',
  chapters: new Map([[0, {}]])
};
const pre = { local: null, voices: new Map([[localCorpus.key, localCorpus]]) };
const tts = {
  knownAiVoices: new Map([
    ['v_service', { voice_id: 'v_service', voice_name: '服务音色' }],
    ['v_local', { voice_id: 'v_local', voice_name: '本地音色' }],
    ['v_stale', { voice_id: 'v_stale', voice_name: '旧服务音色' }],
    ['v_remote_stale', { voice_id: 'v_remote_stale', voice_name: '只有远程数据' }]
  ]),
  dataVoiceIds: new Set(['v_remote_stale'])
};
function dataVoiceRank() { return []; }
function aiVoiceName(id) { return String(id || ''); }
const api = new Function(
  'svc', 'pre', 'tts', 'dataVoiceRank', 'aiVoiceName', src +
  ';return { aiVoiceList };'
)(svc, pre, tts, dataVoiceRank, aiVoiceName);
const ids = api.aiVoiceList().map(v => v.voice_id);
assert(ids.indexOf('v_service') >= 0, '当前合成服务可选的音色要显示');
assert(ids.indexOf('v_local') >= 0, '本地有语料的音色要显示');
assert(ids.indexOf('v_stale') < 0, '其它服务记住的旧音色不显示');
assert(ids.indexOf('v_remote_stale') < 0, '既不在当前服务也没有本地语料的音色不显示');
process.stdout.write('ok');
"""
        with temporary_directory("ebook-reader-voice-list-") as tmp:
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
