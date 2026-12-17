# -*- coding: utf-8 -*-
"""电子书内容指纹：分章 / 分句 + 三级 md5，与阅读器 ``ds2V2.html`` 逐字节一致。

为什么要在书库服务里再算一遍？

* 朗读服务（novel-tts）按**内容 md5**关联语料：电子书 md5 / 章节 md5 / 句子 md5。
* 消费端（本项目）只拿到电子书文件，要自己算出同样的 md5 才能命中同一批音色语料，
  而不是靠书名猜。
* 因此这里的 `parse_book` / `split_sentences` 是阅读器里同名 JS 函数的**逐行移植**，
  同一本书在阅读器里登记、在书库里计算，得到的 `book_md5` 完全一致。
  ``tests/js_parity.js`` 会把两边的结果对拍（有 Node 时自动跑）。

计算规则（与 ``novel-tts/services/identity.py`` 一致，写进接口文档）：

- ``sentence_md5 = md5(utf-8(sentence.strip()))``
- ``chapter_md5  = md5(utf-8("\\n".join(s.strip() for s in sentences)))``
- ``book_md5     = md5(utf-8("\\n\\n".join(chapter_text)))``，``chapter_text = "\\n".join(sentences)``
- ``text_md5     = md5(utf-8(normalize(整本书解码后的文本)))``，normalize = 换行统一后 strip
- ``file_md5     = md5(文件原始字节)``

另外提供 ``book_id_for``：与阅读器的 ``bookIdFor`` 完全一致（cyrb53），
这样书库替用户登记到朗读服务时，用的是阅读器本来会用的 book_id，不会多出一本重复的书。
"""

from __future__ import annotations

import hashlib
import re

MD5_VERSION = 2

#: 章 / 卷标题里允许的数字（与阅读器一致）
NUM = "0-9零一二三四五六七八九十百千万两〇"
_VOLUME_RE = re.compile(r"^(第[" + NUM + r"]{1,12}[卷集部篇]|[上中下序终]卷)([^\n]{0,30})\Z")
_CHAPTER_RE = re.compile(
    r"^(第[" + NUM + r"]{1,12}[章节回话幕]|序章|楔子|引子|前言|序言|后记|尾声|终章|番外|正文)"
    r"([^\n]{0,30})\Z"
)

#: JS 的 String.prototype.trim 去掉的字符集（比 Python str.strip 严格一点）
_JS_WS = (
    "\t\n\v\f\r \u00a0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_JS_SPACE_RE = re.compile(r"[\t\n\v\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]+")

#: 分句规则与 web/sentence-splitter.js（R1–R7）保持一致
_SPLIT_MAX = 160
_OPEN_TO_CLOSE = {
    "“": "”", "‘": "’", "「": "」", "『": "』", "《": "》",
    "〈": "〉", "【": "】", "〔": "〕", "（": "）", "(": ")",
    "[": "]", "{": "}",
}
_CLOSERS = {v: k for k, v in _OPEN_TO_CLOSE.items()}
_SPLIT_BOUNDARY = set("。！？!?…‥；;.")
_SPLIT_PARTICLES = "的了着"
_ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc",
    "fig", "no", "vol", "inc", "ltd", "co", "corp", "e.g", "i.e", "a.m", "p.m",
}

_CHAPTER_VERSION_RE = re.compile(r"\r\n|\r|\n")


# --------------------------------------------------------------------------- #
# md5 / 文本归一
# --------------------------------------------------------------------------- #
def md5_hex(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def md5_text(text: str) -> str:
    return md5_hex((text or "").encode("utf-8"))


def normalize_text(text: str) -> str:
    """换行统一成 ``\\n`` 后去掉首尾空白（服务端 identity.normalize_text）。"""
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def sentence_md5(text: str) -> str:
    return md5_text((text or "").strip())


#: 缓存 L1 规范化（与 novel-tts/services/tts_cache.py 及 web/sentence-splitter.js 一致）
_CACHE_QUOTES = str.maketrans(
    {
        "“": '"', "”": '"', "„": '"', "‟": '"', "«": '"', "»": '"',
        "「": '"', "」": '"', "『": '"', "』": '"', "＂": '"',
        "‘": "'", "’": "'", "‚": "'", "‛": "'", "＇": "'",
    }
)
_CACHE_INVISIBLE = re.compile(
    "[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f"
    "\u200b-\u200f\u202a-\u202e\u2060\ufeff]"
)
_CACHE_WS = re.compile(r"\s+")


def cache_normalize_text(text: str) -> str:
    """句子缓存键用规范化：换行、不可见字符、引号样式、连续空白。"""
    out = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    out = _CACHE_INVISIBLE.sub("", out)
    out = out.translate(_CACHE_QUOTES)
    return _CACHE_WS.sub(" ", out).strip()


def cache_sentence_md5(text: str) -> str:
    """L1 缓存摘要；与内容指纹 sentence_md5 分开，避免改写既有语料 md5。"""
    return md5_text(cache_normalize_text(text))


def chapter_md5(sentences) -> str:
    return md5_text("\n".join((item or "").strip() for item in (sentences or [])))


def book_md5_from_chapter_texts(texts) -> str:
    return md5_text("\n\n".join(texts or []))


def text_md5(text: str) -> str:
    return md5_text(normalize_text(text))


# --------------------------------------------------------------------------- #
# JS 兼容小工具
# --------------------------------------------------------------------------- #
def js_trim(text: str) -> str:
    return (text or "").strip(_JS_WS)


def utf16_units(text: str) -> list[int]:
    """把字符串拆成 UTF-16 code unit（对应 JS 的 charCodeAt / .length）。"""
    raw = (text or "").encode("utf-16-le", "surrogatepass")
    return [raw[i] | (raw[i + 1] << 8) for i in range(0, len(raw), 2)]


def utf16_len(text: str) -> int:
    return len((text or "").encode("utf-16-le", "surrogatepass")) // 2


def _imul(a: int, b: int) -> int:
    return ((a & 0xFFFFFFFF) * (b & 0xFFFFFFFF)) & 0xFFFFFFFF


def cyrb53(text: str, seed: int = 0) -> int:
    """阅读器里的 cyrb53（53 位字符串哈希），逐位移植。"""
    h1 = 0xDEADBEEF ^ seed
    h2 = 0x41C6CE57 ^ seed
    for unit in utf16_units(text):
        h1 = _imul(h1 ^ unit, 2654435761)
        h2 = _imul(h2 ^ unit, 1597334677)
    h1 = _imul(h1 ^ (h1 >> 16), 2246822507) ^ _imul(h2 ^ (h2 >> 13), 3266489909)
    h2 = _imul(h2 ^ (h2 >> 16), 2246822507) ^ _imul(h1 ^ (h1 >> 13), 3266489909)
    return 4294967296 * (2097151 & h2) + (h1 & 0xFFFFFFFF)


def book_id_for(name: str, chapters) -> str:
    """与阅读器 bookIdFor 一致：``bk_`` + cyrb53(书名|章数|字数|首章标题)。"""
    chapters = list(chapters or [])
    total_chars = sum(utf16_len(ch.get("text") or "") for ch in chapters)
    first = (chapters[0].get("title") or "") if chapters else ""
    seed = 0x9E3779B9
    return "bk_" + format(cyrb53(f"{name}|{len(chapters)}|{total_chars}|{first}", seed), "x")


# --------------------------------------------------------------------------- #
# 解码（与阅读器 decodeBuffer 一致）
# --------------------------------------------------------------------------- #
def _score_text(text: str) -> float:
    if not text:
        return 0.0
    units = utf16_units(text)
    good = 0.0
    bad = 0.0
    step = max(1, len(units) // 200000)
    for i in range(0, len(units), step):
        code = units[i]
        if code == 0xFFFD:
            bad += 3
        elif code in (9, 10, 13):
            good += 0.1
        elif code < 128:
            good += 0.2
        elif 0x4E00 <= code <= 0x9FFF:
            good += 1
        elif 0x3000 <= code <= 0x303F:
            good += 1
        elif 0xFF00 <= code <= 0xFFEF:
            good += 1
        elif 0x0400 <= code <= 0x04FF:
            bad += 0.5
        else:
            bad += 0.15
    return good - bad * 2


def decode_book_bytes(data: bytes) -> str:
    """按阅读器同样的顺序识别编码：BOM → UTF-8 → GBK / UTF-8 打分。"""
    data = data or b""
    if len(data) > 3 and data[0] == 0xEF and data[1] == 0xBB and data[2] == 0xBF:
        return data[3:].decode("utf-8", "replace")
    if len(data) > 1 and data[0] == 0xFF and data[1] == 0xFE:
        return data[2:].decode("utf-16-le", "replace")
    if len(data) > 1 and data[0] == 0xFE and data[1] == 0xFF:
        return data[2:].decode("utf-16-be", "replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    gbk = None
    try:
        gbk = data.decode("gb18030", "replace")
    except (UnicodeDecodeError, LookupError):
        gbk = None
    utf8 = data.decode("utf-8", "replace")
    if gbk is not None and utf8:
        return gbk if _score_text(gbk) >= _score_text(utf8) else utf8
    return gbk if gbk is not None else utf8


# --------------------------------------------------------------------------- #
# 分章 / 分句（与阅读器 parseBook / splitSentences / chapterSentences 一致）
# --------------------------------------------------------------------------- #
def parse_book(text: str) -> dict:
    """返回 ``{"chapters": [{title, text, vol}], "volumes": [...]}``（同阅读器）。"""
    text = text or ""
    lines = _CHAPTER_VERSION_RE.split(text)
    blocks: list[dict] = []
    cur: dict | None = None
    for raw in lines:
        t = js_trim(raw)
        if t and utf16_len(t) <= 40:
            norm = _JS_SPACE_RE.sub(" ", t)
            if _VOLUME_RE.match(norm):
                cur = {"type": "vol", "title": norm, "lines": []}
                blocks.append(cur)
                continue
            if _CHAPTER_RE.match(norm):
                cur = {"type": "chap", "title": norm, "lines": []}
                blocks.append(cur)
                continue
        if cur is None:
            cur = {"type": "chap", "title": "", "lines": []}
            blocks.append(cur)
        cur["lines"].append(raw)

    chapters: list[dict] = []
    volumes: list[dict] = []
    for i, block in enumerate(blocks):
        if block["type"] == "vol":
            volume = {"title": block["title"], "from": len(chapters), "count": 0}
            volumes.append(volume)
            body = "\n".join(block["lines"])
            if js_trim(body):
                next_is_chap = i + 1 < len(blocks) and blocks[i + 1]["type"] == "chap"
                chapters.append(
                    {
                        "title": "卷首" if next_is_chap else block["title"],
                        "text": body,
                        "vol": len(volumes) - 1,
                    }
                )
                volume["count"] += 1
        else:
            chapters.append(
                {
                    "title": block["title"] or ("正文" if not chapters else "卷首"),
                    "text": "\n".join(block["lines"]),
                    "vol": len(volumes) - 1 if volumes else -1,
                }
            )
            if volumes:
                volumes[-1]["count"] += 1

    if not chapters:
        chapters.append({"title": "正文", "text": text, "vol": -1})
    return {"chapters": chapters, "volumes": volumes}


def _ascii_alnum(ch: str | None) -> bool:
    return bool(ch) and ch.isascii() and ch.isalnum()


def _digit(ch: str | None) -> bool:
    return bool(ch) and "0" <= ch <= "9"


def _space(ch: str | None) -> bool:
    return bool(ch) and ch.isspace()


def _apostrophe(chars: list[str], i: int, stack: list[dict]) -> bool:
    ch = chars[i]
    prev = chars[i - 1] if i > 0 else None
    nxt = chars[i + 1] if i + 1 < len(chars) else None
    if ch == "’":
        if _ascii_alnum(prev) and _ascii_alnum(nxt):
            return True
        if stack and stack[-1]["ch"] == "‘":
            return False
        return _ascii_alnum(prev) or _ascii_alnum(nxt)
    if ch != "'":
        return False
    if _ascii_alnum(prev) and _ascii_alnum(nxt):
        return True
    if stack and stack[-1]["ch"] == "'":
        return False
    return _ascii_alnum(prev) and not stack


def _scan_structure(chars: list[str]) -> dict:
    stack: list[dict] = []
    depth_before = [0] * len(chars)
    depth_after = [0] * len(chars)
    max_depth = 0
    for i, ch in enumerate(chars):
        depth_before[i] = len(stack)
        if ch in {'"', "'"}:
            if _apostrophe(chars, i, stack):
                depth_after[i] = len(stack)
                continue
            if stack and stack[-1]["ch"] == ch:
                stack.pop()
            else:
                stack.append({"ch": ch, "expected": ch})
        elif ch in _OPEN_TO_CLOSE:
            stack.append({"ch": ch, "expected": _OPEN_TO_CLOSE[ch]})
        elif ch in _CLOSERS:
            if ch == "’" and _apostrophe(chars, i, stack):
                depth_after[i] = len(stack)
                continue
            if not stack or stack[-1]["expected"] != ch:
                return {
                    "balanced": False,
                    "depthBefore": depth_before,
                    "maxDepth": max(max_depth, len(stack)),
                }
            stack.pop()
        depth_after[i] = len(stack)
        max_depth = max(max_depth, len(stack))
    return {
        "balanced": not stack,
        "depthBefore": depth_before,
        "depthAfter": depth_after,
        "maxDepth": max_depth,
    }


def _word_before(chars: list[str], dot_index: int) -> str:
    i = dot_index - 1
    out = ""
    while i >= 0 and chars[i].isascii() and (chars[i].isalpha() or chars[i] == "."):
        out = chars[i] + out
        i -= 1
    return out


def _abbreviation(chars: list[str], i: int) -> bool:
    if chars[i] != "." or i == 0:
        return False
    word = _word_before(chars, i)
    if not word:
        return False
    if word.lower() in _ABBREVIATIONS:
        return True
    if re.fullmatch(r"([A-Za-z]\.)+[A-Za-z]", word):
        return True
    if re.fullmatch(r"[A-Z]", word):
        nxt = chars[i + 1] if i + 1 < len(chars) else None
        return not nxt or _space(nxt) or nxt in {'"', "“"}
    return False


def _protected_split(chars: list[str], i: int) -> bool:
    ch = chars[i]
    prev = chars[i - 1] if i > 0 else None
    nxt = chars[i + 1] if i + 1 < len(chars) else None
    if ch == ".":
        if _ascii_alnum(prev) and _ascii_alnum(nxt):
            return True
        if _digit(nxt) and (not prev or _space(prev) or prev in {"(", "（"}):
            return True
        if _abbreviation(chars, i):
            return True
    if ch == "," and _digit(prev) and _digit(nxt):
        return True
    if ch == ":" and _digit(prev) and _digit(nxt):
        return True
    if ch == ":" and nxt == "/" and i + 2 < len(chars) and chars[i + 2] == "/":
        return True
    if ch == ":" and _ascii_alnum(prev) and nxt in {"\\", "/"}:
        return True
    return False


def _soft_split_segment(chars: list[str], max_chars: int) -> list[tuple[list[str], bool]]:
    if len(chars) <= max_chars:
        return [(chars, False)]
    parts: list[tuple[list[str], bool]] = []
    start = 0
    while len(chars) - start > max_chars:
        part = chars[start:]
        info = _scan_structure(part)
        cut = -1
        for k in range(min(max_chars, len(part) - 1), 0, -1):
            if not info.get("balanced"):
                break
            if info["depthBefore"][k] != 0:
                continue
            nxt = part[k]
            prev = part[k - 1]
            if _space(nxt):
                cut = k
                break
            if prev in _SPLIT_PARTICLES and nxt and not _ascii_alnum(nxt):
                cut = k
                break
        if cut <= 0:
            break
        piece = js_trim("".join(part[:cut]))
        if piece:
            parts.append((list(piece), True))
        start += cut
    rest = js_trim("".join(chars[start:]))
    if rest:
        parts.append((list(rest), bool(parts)))
    return parts or [(chars, False)]


def split_sentences(text: str) -> list[str]:
    """按 R1–R7 分句；与阅读器 ``SentenceSplitter``（web/sentence-splitter.js）一致。"""
    chars = list(text or "")
    if not js_trim(text or ""):
        return []
    structure = _scan_structure(chars)
    if not structure["balanced"]:
        # 引号 / 括号不成对：整段返回，由调用方决定是否提示或整段合成
        trimmed = js_trim(text or "")
        return [trimmed] if trimmed else []

    raw_segments: list[str] = []
    buf: list[str] = []
    cursor = 0
    n = len(chars)
    while cursor < n:
        ch = chars[cursor]
        if ch in {"\n", "\r"} and structure["depthBefore"][cursor] == 0:
            if buf:
                raw_segments.append(js_trim("".join(buf)))
                buf = []
            cursor += 1
            continue
        buf.append(ch)
        if (
            structure["depthBefore"][cursor] == 0
            and ch in _SPLIT_BOUNDARY
            and not _protected_split(chars, cursor)
        ):
            j = cursor + 1
            while (
                j < n
                and structure["depthBefore"][j] == 0
                and chars[j] in _SPLIT_BOUNDARY
                and not _protected_split(chars, j)
            ):
                buf.append(chars[j])
                j += 1
            raw_segments.append(js_trim("".join(buf)))
            buf = []
            cursor = j
            continue
        cursor += 1
    if buf:
        raw_segments.append(js_trim("".join(buf)))

    out: list[str] = []
    for raw in raw_segments:
        if not raw or not any(ch.isalnum() for ch in raw):
            continue
        for part_chars, _soft in _soft_split_segment(list(raw), _SPLIT_MAX):
            part = js_trim("".join(part_chars))
            if part and any(ch.isalnum() for ch in part):
                out.append(part)
    return out


def chapter_sentences(chapter: dict) -> list[str]:
    """一整章的句子（先按行切，再按标点切，与阅读器 chapterSentences 一致）。"""
    lines = _CHAPTER_VERSION_RE.split((chapter or {}).get("text") or "")
    sentences: list[str] = []
    for line in lines:
        t = js_trim(line)
        if not t:
            continue
        for sentence in split_sentences(t):
            s = js_trim(sentence)
            if s:
                sentences.append(s)
    return sentences


# --------------------------------------------------------------------------- #
# 对外：一本书的完整指纹
# --------------------------------------------------------------------------- #
def parse_book_identity(text: str, file_digest: str = "") -> dict:
    """算一本书的三级 md5，同时保留登记朗读服务需要的章节句子。

    返回：:

        {
          "summary": {book_md5, text_md5, file_md5, md5_version, chapters:[...], ...},
          "chapters": [{index, title, sentences}],   # 给服务端 PUT /books 用
          "parsed": {"chapters": [...], "volumes": [...]},
          "book_id": "bk_xxx",
        }
    """
    text = text or ""
    parsed = parse_book(text)
    chapter_rows: list[dict] = []
    register_rows: list[dict] = []
    chapter_texts: list[str] = []
    total_sentences = 0
    total_chars = 0
    for index, chapter in enumerate(parsed["chapters"]):
        sentences = chapter_sentences(chapter)
        chapter_text = "\n".join(sentences)
        chapter_texts.append(chapter_text)
        char_count = sum(len(item) for item in sentences)
        total_sentences += len(sentences)
        total_chars += char_count
        title = chapter.get("title") or ""
        volume_index = chapter.get("vol", -1)
        volume_title = ""
        volumes = parsed.get("volumes") or []
        if isinstance(volume_index, int) and 0 <= volume_index < len(volumes):
            volume_title = str(volumes[volume_index].get("title") or "")
        chapter_rows.append(
            {
                "index": index,
                "title": title,
                "md5": chapter_md5(sentences),
                "chars": char_count,
                "sentences": len(sentences),
                "text_chars": utf16_len(chapter.get("text") or ""),
                "vol": volume_index,
                "volume_title": volume_title,
            }
        )
        register_rows.append({"index": index, "title": title, "sentences": sentences})
    summary = {
        "md5_version": MD5_VERSION,
        "book_md5": book_md5_from_chapter_texts(chapter_texts),
        "file_md5": str(file_digest or ""),
        "text_md5": text_md5(text),
        "chapters": chapter_rows,
        "chapter_count": len(chapter_rows),
        "sentences": total_sentences,
        "chars": total_chars,
    }
    return {
        "summary": summary,
        "chapters": register_rows,
        "parsed": parsed,
        "book_id": book_id_for("", parsed["chapters"]),
    }


def book_identity_for(text: str, name: str, file_digest: str = "") -> dict:
    """``parse_book_identity`` 的便利版本：book_id 用书名参与计算（同阅读器）。"""
    result = parse_book_identity(text, file_digest)
    result["summary"]["book_id"] = book_id_for(name or "", result["parsed"]["chapters"])
    result["book_id"] = result["summary"]["book_id"]
    return result
