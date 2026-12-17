#!/usr/bin/env node
/* 与 ds2V2.html 里的分章/分句/解码函数对拍（ebook-library bookid.py 的 pytest 用）。
 *
 * 用法: node js_parity.js <input.json>
 *   输入: {"texts": [{"name": "...", "text": "..."}], "files": [{"name": "...", "base64": "..."}]}
 *   输出: {"texts": [{book_id, chapters:[{title, text, md5?}], sentences: [...]}], "files": [...]}
 *
 * 所有函数都从阅读器 HTML 里**按标记截取**，不手抄，避免两边悄悄跑偏。
 */
'use strict';

const fs = require('fs');
const path = require('path');

const htmlPath = path.join(__dirname, '..', 'ds2V2.html');
const html = fs.readFileSync(htmlPath, 'utf8');

function grab(startText, endText) {
  const start = html.indexOf(startText);
  if (start < 0) throw new Error('阅读器里找不到起始标记: ' + startText);
  const end = html.indexOf(endText, start + startText.length);
  if (end < 0) throw new Error('阅读器里找不到结束标记: ' + endText);
  return html.slice(start, end);
}

const source = [
  fs.readFileSync(path.join(__dirname, '..', 'web', 'sentence-splitter.js'), 'utf8'),
  grab('const NUM = ', 'function parseBook'),
  grab('function scoreText(t) {', 'function decodeBuffer'),
  grab('function decodeBuffer(buf) {', 'const NUM = '),
  grab('function parseBook(text) {', 'function effectiveLen'),
  grab('function splitSentences(text) {', 'function tailChar'),
  grab('function tailChar(text) {', '/* 一整章的句子'),
  grab('function chapterSentences(ch) {', '/* ========================================================='),
  grab('function cyrb53(str, seed) {', 'function bookIdFor'),
  grab('function bookIdFor(name, chapters) {', 'let toastTimer'),
  'return {parseBook, splitSentences, chapterSentences, bookIdFor, decodeBuffer, scoreText};',
].join('\n');

// eslint-disable-next-line no-new-func
const reader = new Function(source)();

function md5(text) {
  const crypto = require('crypto');
  return crypto.createHash('md5').update(text, 'utf8').digest('hex');
}

function chapterText(sentences) {
  return sentences.join('\n');
}

function bookMd5(chapters) {
  return md5(chapters.map(chapterText).join('\n\n'));
}

function chapterMd5(sentences) {
  return md5(sentences.map(s => s.trim()).join('\n'));
}

function describeText(name, text) {
  const parsed = reader.parseBook(text);
  const chapters = parsed.chapters.map(ch => {
    const sentences = reader.chapterSentences(ch);
    return {
      title: ch.title,
      text: ch.text,
      sentences,
      md5: chapterMd5(sentences),
    };
  });
  return {
    name,
    book_id: reader.bookIdFor(name, parsed.chapters),
    book_md5: bookMd5(chapters.map(ch => ch.sentences)),
    text_md5: md5(text.replace(/\r\n/g, '\n').replace(/\r/g, '\n').trim()),
    chapters,
    volumes: parsed.volumes,
  };
}

const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const out = {texts: [], files: []};
for (const item of input.texts || []) {
  out.texts.push(describeText(item.name || '', item.text || ''));
}
for (const item of input.files || []) {
  const raw = Buffer.from(item.base64 || '', 'base64');
  const buf = raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength);
  const text = reader.decodeBuffer(buf);
  out.files.push(describeText(item.name || '', text));
}
process.stdout.write(JSON.stringify(out));
