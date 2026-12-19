# ebook-library · 电子书书库服务

为 `ds2V2.html` 小说阅读器配套的本地 Python 服务。它把书架、每本书对应的朗读数据目录、朗读服务地址、阅读进度和书签从浏览器 `localStorage` 搬到 `data/` 下的 JSON 文件，并提供书库管理页和批量合成页。

- 书库为每本书计算与服务端一致的**电子书 / 章节 / 句子三级 md5**，按内容关联同一本书的不同 AI 音色语料；支持按音色下载、缺失章节确认后合成并边合成边下载，任务可暂停 / 继续 / 取消。
- `/batch` 可上传 TXT 或选择书库已有电子书，按音色、语料类型（Opus、M4A、MP3、FLAC、WAV 等）和章节一键合成下载，实时显示字数、块进度、预计耗时与 RTF。
- **书库不是朗读服务**：novel-tts 等朗读服务仍单独运行（默认 `http://127.0.0.1:8787`），书库负责保存服务地址、管理本地语料并代理请求。
- 数据都在 `data/`，直接复制即可备份 / 迁移。

> **朗读服务端接口文档（合成语料等）**
>
> 文件：[接口文档.md](/Users/hangliu/Code/novel-tts-mac/docs/接口文档.md)
> （mac本机路径：`/Users/hangliu/Code/novel-tts-mac/docs/接口文档.md`）
> 
> 文件：[接口文档.md](file:///F:/code/voice_project/docs/接口文档.md)
> （windows本机路径：`F:\code\voice_project\docs\接口文档.md`）
>
> 包含登记书 / 章节、按 md5 关联语料、触发与轮询合成任务、下载音频与 manifest、导出和音色列表等完整接口。
> 该文档不在本仓库内，上面是本机绝对路径。
> 后续需要实现或调整本服务与朗读服务端的交互时，以该文档为准；建议先看「消费端接入速览」、§5.17（内容指纹与按 md5 关联）和 §8（ebook-library 接入）。

---

## 1. 快速开始

```bash
cd /Users/hangliu/Code/e_book

./start.sh    # 后台启动，默认监听 0.0.0.0:8000（本机 http://127.0.0.1:8000）
./stop.sh     # 停止
```

| 页面 | 地址 | 说明 |
| --- | --- | --- |
| 阅读器 | <http://127.0.0.1:8000/> | 由服务托管的 `ds2V2.html` |
| 书库管理 | <http://127.0.0.1:8000/manage> | 管理电子书、朗读数据目录、朗读服务 |
| 批量合成 | <http://127.0.0.1:8000/batch> | 上传 TXT → 选音色 / 语料类型 → 一键合成，显示字数进度 |
| 健康检查 | <http://127.0.0.1:8000/api/health> | 返回 `{"status":"ok", ...}` |

同一路由器下的手机 / 平板 / 另一台电脑，用启动日志里的「局域网」地址打开 `http://<本机IP>:8000/manage`
即可（管理页顶部也会显示该地址）。默认监听 `0.0.0.0`，只在本机用时加 `--host 127.0.0.1`。

**Windows**：解压发布包后双击 `start.bat`（或执行 `start.bat`），服务在前台运行，按 `Ctrl+C` 或关闭窗口停止；
需已安装 Python 3.8+（勾选 “Add Python to PATH”），脚本会自动查找 `py -3` / `python`，也可用 `PYTHON` 指定。

常用参数：

```bash
./start.sh --port 8123            # 换端口
./start.sh --host 127.0.0.1       # 只允许本机访问
./start.sh --data-dir ~/eBookData # 换数据目录
./start.sh --open                 # 启动后自动打开管理页
./start.sh --foreground           # 前台运行，Ctrl-C 停止
```

Windows 下把 `./start.sh` 换成 `start.bat`，参数相同（Windows 默认前台运行）。也可用环境变量
`HOST` / `PORT` / `DATA_DIR` / `PYTHON` / `LOG_LEVEL`（Windows 用 `set PORT=8123` 后再执行，PowerShell 用 `$env:PORT=8123`）。

打包发布（只含运行必需文件，不含 `tests/`、`data/`、日志和环境）：

```bash
./pack.sh                          # 生成 dist/ebook-library-<时间戳>.zip
./pack.sh -o ~/Desktop/e_book.zip  # 指定输出位置
```

日志：`logs/server.log`；PID：`run/server.pid`；运行信息：`run/server.json`。

---

## 2. 项目结构

```text
e_book/
├── ds2V2.html              # 阅读器（已做轻量书库集成，见 §4.4）
├── server.py               # Python 标准库实现的书库服务
├── bookid.py               # 分章/分句 + 电子书/章节/句子 md5（与阅读器逐字节一致）
├── start.sh / stop.sh      # 启动 / 停止（macOS、Linux）
├── start.bat / stop.bat    # 启动 / 停止（Windows）
├── pack.sh                 # 打包运行文件（不含数据与环境）
├── web/
│   ├── manage.html         # 书库管理页
│   ├── batch.html          # 批量合成页
│   ├── chapter-utils.js    # 章节编号 / 括号编号缺漏校验
│   ├── sentence-splitter.js # 与朗读服务共用的 R1–R7 分句纯函数
│   └── pause-settings.js   # 句末停顿默认表 / 符号表（阅读器与管理页共用）
├── tests/                  # 单元测试 / 与阅读器 JS 对拍 / 端到端测试
├── data/                   # 运行时生成，核心数据都在这里
│   ├── library.json        # 书架：书名、电子书路径、朗读数据路径、内容指纹缓存
│   ├── services.json       # 朗读服务地址列表 + 默认服务
│   ├── progress.json       # 阅读进度
│   ├── bookmarks.json      # 书签（按 id 合并，跨浏览器/设备）
│   ├── settings.json       # 默认目录、朗读停顿等设置
│   ├── books/              # 通过“上传 TXT”存入的电子书
│   ├── readaloud/          # 默认朗读数据（.readaloud）目录，可包含多个音色
│   └── backups/            # 导入前 JSON 备份、临时导出文件
├── run/ logs/ dist/        # PID / 日志 / 发布包（自动生成）
└── README.md
```

> `data/`、`run/`、`logs/`、`dist/` 已加入 `.gitignore`。

---

## 3. 数据模型

### 3.1 `data/*.json`

| 文件 | 内容 |
| --- | --- |
| `library.json` | 书架：`books[]`（`id / name / book_path / audio_dir / note / content / remote_books`）与 `book_order` 排序 |
| `services.json` | 朗读服务列表：`id / name / url / is_default` 及最近探测结果 |
| `progress.json` | 阅读进度，按 `lib:<book_id>` 存 `chapter + frac`；阅读器同时仍写 `localStorage` |
| `bookmarks.json` | 每本书的书签；服务端与阅读器都按书签 id 合并写入，只有显式删除才删除 |
| `settings.json` | 默认目录与 `reader` 朗读停顿设置（见 §4.2） |

`book_path` / `audio_dir` 的路径规则：

* 相对于**数据目录**（如 `books/三体.txt`）——推荐，迁移整个 `data/` 后仍有效；
* 绝对路径（如 `/Users/you/Books/三体.txt`）——适合引用数据目录之外的书；
* 支持 `~` 开头；保存时若路径在 `data/` 内会自动转成相对路径。

`library.json` 节选：

```json
{
  "version": 1,
  "book_order": ["bk_7880f3eb0d"],
  "books": [
    {
      "id": "bk_7880f3eb0d",
      "name": "三体",
      "book_path": "books/三体.txt",
      "audio_dir": "readaloud/三体.readaloud",
      "note": "",
      "content": {
        "book_md5": "9c1f...",
        "file_md5": "1a2b...",
        "text_md5": "0f1e...",
        "chapters": [{"index": 0, "title": "第一章 ...", "md5": "6e5f..."}]
      },
      "remote_books": {"http://127.0.0.1:8787": {"book_id": "bk_...", "md5": "9c1f..."}}
    }
  ]
}
```

`services.json` / `progress.json` / `bookmarks.json` / `settings.json` 的字段可直接查看 `data/` 下自动生成的文件。

### 3.2 多音色朗读语料

同一本书、同一章可以保存多个 AI 音色的朗读数据。旧版平铺目录仍然有效，被视为“默认音色”：

```text
三体.readaloud/
├── index.json                  # 旧版/默认音色
├── c0000-000.wav
├── c0000-000.json
└── voices/                     # 新增音色都放在这里，互不覆盖
    ├── v_20261214_858d/
    │   ├── index.json
    │   ├── c0000-000.wav
    │   └── c0000-000.json
    └── v_20261214_b805/
        └── ...
```

* 目录内仍是 `index.json + cXXXX-XXX.wav/.json` 格式；音频接口用 `?voice=<key>` 选择目录。
* 旧版平铺目录的 key 是 `legacy`；`voices/<目录名>` 的 key 是 `voices/<目录名>`。
* 从朗读服务同步时按服务端当前音色决定写入目录：同音色继续写原目录，不同音色自动写入 `voices/`；
  「重新同步」只删除目标音色的章节。`index.json` 额外记录 `book_md5 / file_md5 / text_md5 / variant_id`，章节带 `md5`。
* 音频接口支持 HTTP `Range`，浏览器 `<audio>` 可拖动进度。

### 3.3 内容指纹（电子书 / 章节 / 句子 md5）

书库计算与服务端（novel-tts）**完全一致**的三级 md5，用来按内容关联同一本书的不同音色语料。
规则（UTF-8 后取 md5，全部小写 32 位）：

| 级别 | 字段 | 计算方式 |
|---|---|---|
| 句子 | `sentence_md5` | `md5(sentence.strip())` |
| 章节 | `chapter_md5` | `md5("\n".join(s.strip() for s in sentences))` |
| 电子书 | `book_md5` | `md5("\n\n".join(chapter_text))`，`chapter_text = "\n".join(sentences)` |
| 整本文本 | `text_md5` | `md5(normalize(整本书解码后的文本))`（换行统一、strip） |
| 源文件 | `file_md5` | `md5(文件原始字节)` |

`bookid.py` 的分章 / 分句 / 解码是阅读器 `ds2V2.html` 同名 JS 函数的逐行移植，`tests/js_parity.js` 会拿真实 HTML 做对拍。
分章除识别“第x卷 / 第x章”外，还支持“正文段落行首缩进、标题顶格”的结构：顶格单行是章，连续两行顶格则前一行是卷、后一行是章，标题保留原文。缩进结构下，顶格但超过 60 字符的长行按漏了缩进的正文处理；缩进行若命中默认卷 / 章正则仍作为标题；没有非空正文的章块（如“全书完”占位行）不生成章节。
分句规则由 `web/sentence-splitter.js` 提供（R1–R7，浏览器与 Node 共用），阅读器、`bookid.py` 与朗读服务后端使用同一套规则。
`book_id = bk_ + book_md5`（整书正文按章节句子拼接后的 md5），与阅读器、朗读服务使用同一公式；书名不参与计算，正文变化时 `book_id` 与 `book_md5` 同步变化。历史 cyrb53 ID 仍保留为兼容别名。句子缓存另有基于“缓存规范化 + MD5”的 L1 键
（`bookid.cache_sentence_md5` / JS `SentenceSplitter.sentenceCacheMd5`），只用于新缓存匹配，不改写上面的内容指纹。

指纹缓存在 `library.json` 的 `books[].content`（按文件 `size + mtime` 失效重算）；
`remote_books` 缓存“这本书在某个朗读服务端对应哪本”，换服务端互不影响。
加入书架 / 修改路径时立即计算并写回；老数据由服务启动时后台线程补算。
电子书文件暂时不可访问时，会退回 `library.json` 缓存，再不行从本地朗读语料的 `index.json` 恢复 md5。

> 分句规则与朗读服务 `segment.SENT_END` 一致：只在 `。！？!?…‥；;.` 切句，逗号 / 顿号 / 冒号属于句内停顿。
> 阅读器句子序号、manifest 的 `segments[].index` 与分块 `first/count` 是同一套编号。指纹版本为 `md5_version=3`，旧缓存自动重算，旧 `.readaloud` 语料仍可读取。

---

## 4. 功能与用法

### 4.1 书库管理（`/manage`）

* **新增书籍**：填写书名、电子书路径、朗读数据目录（可留空，默认 `readaloud/书名.readaloud`）、备注。
  卡片上可「打开」「复制路径」「继续阅读」；「移动到项目」会把电子书和 `.readaloud` 真实移动到
  `data/books/`、`data/readaloud/` 并改为相对路径。
* **朗读服务**：「朗读服务」页签可新增 / 编辑地址、「测试连接」（由书库服务端请求 `{url}/healthz`，不受浏览器 CORS 限制）、
  设为默认；支持局域网 IP 与带路径的反向代理地址（如 `https://example.com/tts`）。
* **朗读数据状态**：绿色 = 本地所有音色合并覆盖全书每一章每一句；黄色 = 远端服务有本地缺少的语料
  （绿色优先）。后台线程定时检查远端服务，不阻塞书架首屏。
* **上传 TXT**：保存到 `data/books/` 并自动加入书架，也可把 TXT 拖进页面。若与书架已有电子书的
  `book_md5 / file_md5 / text_md5` 一致，不会重复登记，直接按已有本地电子书处理。
  若记录被删但旧 `.readaloud` 目录还在，重新上传/登记时会按 md5 找回旧语料目录并接回记录。
* **扫描目录**：最多 3 层，找出 `.txt` / `.text` / `.md`，自动配对同级 `书名.readaloud`，已在书架的书跳过。
* **书架排序**：卡片左侧 ⠿ 拖动调整，顺序保存到 `library.json` 的 `book_order`。
* **删除记录**：会真实删除记录、电子书文件、本地朗读数据目录（所有音色/章节）、进度和书签；
  若其他记录仍引用同一路径会跳过文件并警告。删除不可恢复。
* **导出 / 导入**：支持仅元数据 ZIP（5 个 JSON）与完整 ZIP（含 `books/`、`readaloud/`）；
  导入分“合并 / 替换”，导入前自动备份当前 JSON 到 `data/backups/import-时间戳/`。
  也可以直接复制 `data/` 到新机器，用 `./start.sh --data-dir /path/to/data` 启动。
* **打开数据文件夹**：右上角「打开数据文件夹」或数据目录卡片上的按钮会在 Finder 中打开 `data/`。

### 4.2 朗读数据管理

书籍卡片「朗读数据」区域可打开管理对话框：

* **按章节**：左侧选章，右侧列出该章各音色的本地数据（块数、大小、时长），可单独删除。
* **按 AI 音色**：先按 `book_md5 → file_md5 → text_md5` 查朗读服务，整本没命中时退回**批量章节 md5** 匹配；
  左侧列出服务端音色库（「可下载」/「需合成」），右侧显示每章 md5 与服务端覆盖情况。
  勾选多个音色 + 章节后点「下载所选音色」：
  * 服务端已有数据的音色直接逐块下载（支持 `?voice=<variant_id>`），已完整在本地则跳过；
  * 服务端缺数据的音色弹窗确认「是否现在合成并下载？」。确认后**先下载已有章节**，再登记缺失章节、
    按 `<voice_id> + 章节 md5` 触发合成；合成中新完成的章节自动下载；不确认则什么都不做。
  * 任务进度区分「合成中 / 下载中」，支持**暂停 / 继续 / 取消**；继续前会先停止服务端上一轮合成再按剩余章节重发。
    失败的音色/章节保留错误明细，不影响其它音色。
  * 第一个音色写旧版平铺目录（`legacy`），其它写入 `<书名>.readaloud/voices/<音色>/`。
  * 服务端同音色多版本（不同语速）时默认选已生成章节最多的一版，并显示 `variant_id`。
* **浏览朗读服务端**：「朗读服务」页签每张服务卡片有「查看」，可不依赖本地书浏览服务端书籍、音色和逐章覆盖；
  「下载到本地」按章节 md5 对齐后下载，「仅下载」不触发合成，「删除所选」只删本地所选。
  服务端书单按 `book_id`（`bk_<book_md5>`，与本地内容指纹一致）判断是否已在本地；
  本地没有的书会在书卡上显示「下载全部内容到本地服务」按钮：一键从朗读服务下载电子书正文
  （`GET /api/v1/reader/books/{book_id}/ebook`）保存到 `data/books/` 并登记书库，再把服务端
  已有的全部音色朗读数据下载到本地（只下载已有数据，不触发合成）；服务端没有朗读数据时只下载电子书。
  左侧书单会把本地还缺语料的书排在前面，并在书卡上显示可下载章数、预计音频时长和需要下载的数据量（MB）。
  「仅下载」和不需要合成的「下载所选」可以同时提交多本书并行下载；需要合成语料的任务一次只跑一个，
  后提交的任务进入排队等待，对话框底部「下载中」列表和提示里会显示排队顺序与进度。
  关闭对话框、点击遮罩或按 Esc 都不会打断后台任务，可以随时重新打开「查看」继续查看或暂停 / 取消。
* **压缩本机历史数据**：仅向更小格式压缩（Opus 24k / M4A 32k / MP3 48k / FLAC / WAV），后台用本机 ffmpeg
  逐块转码并更新 manifest 与 `index.json`；已全部符合所选格式时不创建任务、不改文件。
  没有系统 ffmpeg 时自动使用 `imageio-ffmpeg`（`pip install imageio-ffmpeg`），也可用 `EBOOK_FFMPEG` / `FFMPEG_BINARY` 指定。
* **朗读停顿**（`settings.json` 的 `reader`）：选择**依照服务端数据**（manifest 的 `segments[].pause_after_ms`）
  或**书库自定义覆盖**；每个符号（`。！？!?…‥；;，,、：:.`、`default`、`empty`）都有独立的「书库」开关。
  `pause_source` 为 `server` / `custom`；旧设置无 `pause_overrides` 时按 `pause_source` 推导。
  未保存过时按 `web/pause-settings.js` 默认值处理。旧语料（`pause_in_audio` 缺失或 `true`）音频内已含静音，不会重复加停顿。
  阅读器开始播放时会重新拉取 `/api/library/settings`，保存后无需重启。

后台任务会在书籍卡片上显示进度条（合成中 / 下载中 / 已暂停 / 百分比、当前章节，以及预计剩余时间和已执行时间），
关掉对话框或刷新页面后仍可恢复；任务详情也可通过 `GET /api/library/sync/active` 查询。

阅读器预生成面板不再提供「覆盖已生成」开关：预生成始终按**当前音色 + 当前语速**创建或补齐服务端独立版本，
不同音色 / 语速的语料在服务端和本地 `voices/<音色>/` 目录中并存，互不覆盖；切换音色后点击「生成本章」
只会为当前音色补缺失块，不会重写其它音色已有的数据。

### 4.3 批量合成页（`/batch`）

上传 TXT 后自动登记书库，也可直接选择书库已有电子书；与本地电子书签名一致时按本地书处理，不重复登记。
选择朗读服务 / 音色 / 语料类型（Opus、M4A、MP3、FLAC、WAV 等）和章节（默认全选）后一键合成下载。页面显示：

* 当前音色、章节 / 块进度、“已合成多少字 / 共多少字 / 百分比”、预估总时间、预估剩余时间、实际已执行时间；
* 「每千字耗时」（预计 / 实际）与「实时率 RTF」——按朗读服务最近 5 条真实合成记录先分别求和再相除
  （总耗时 ÷ 总播放时长），缓存命中不计入；接口 `GET /api/library/synth-stats?service_id=...&limit=5`，
  数据来自朗读服务 `/api/v1/reader/synth-stats`；
* 每章有「选择此章节及以后」；章节标题含“第N章”或末尾 (1)/(2) 时提示可能缺漏的编号；
* 每行显示服务端该音色合成百分比与本地已下载百分比；服务端已 100% 但本地未下载的章节标为「待下载」，
  启动任务时直接下载，不再调用 TTS 合成。

### 4.4 阅读器集成说明

`server.py` 返回 `ds2V2.html` 时会在 `</head>` 前注入 `window.__LIBRARY_BOOT__`（服务、默认服务、书架、进度、数据目录、阅读设置）。阅读器侧扩展：

1. **默认服务**：优先使用书库标记为默认的服务地址；URL 的 `?api=` 参数优先。
2. **服务列表**：书库里的服务合并进阅读器的快捷地址 / 历史下拉；手动切换时通过 `/api/library/services/touch` 写回并设为默认。
3. **书架合并**：欢迎页同时显示书库书籍与朗读服务返回的书；书库条目带「书库」标记和进度。
4. **从书库打开**：通过 `/api/library/books/<id>/text` 读取原文，不依赖朗读服务。
5. **进度 / 书签同步**：滚动时约 0.7 秒防抖保存 `chapter + frac`，再次打开优先恢复服务端进度；
   书签按 id 合并，删除才调用 DELETE。
6. **朗读数据直读**：登记的 `audio_dir` 有 `index.json`（或分段 JSON）时，阅读器直接通过
   `/api/library/books/<id>/readaloud/...` 播放，不需要连接朗读服务。
   Safari / iPadOS 无法可靠播放旧语料的 Ogg Opus（`canPlayType` 仍会返回 `probably`），
   阅读器会自动在本地音频 URL 上带 `format=m4a`；书库按需用 ffmpeg 转成 M4A 后缓存在
   `data/.cache/readaloud-audio/`，不修改原语料和 manifest。旧页面还没刷新时，书库也会按
   User-Agent 兜底返回 M4A。Chrome / Edge / Firefox 仍播放原格式；
   本机没有 ffmpeg 时会回退浏览器语音。
7. **多音色切换**：下拉列出本地全部音色（标注章数与本章是否有数据），选中即切换对应语料目录。
   「AI 音色（预生成）」分组只显示当前朗读服务可选、或本地已有语料的音色；其它朗读服务记住的历史音色不再混入。
   本章没有该音色数据时不混播其它音色：自动选择的本地音色改用浏览器语音；手动选择的 AI 音色会先检查并下载服务端语料，
   服务端也没有时逐段实时合成。手动选择会保持到后续章节，不会因换章被自动改回。
8. **音色优先级**：手动选过则沿用；没有手动选择时，每次开始朗读优先使用当前章有本地语料的音色，
   否则自动换到有本章数据的本地音色；本章没有任何本地语料时回退浏览器语音。
   整本书都找不到可识别音色时，下拉框显示「（本地还没有朗读数据）」。
9. **句末停顿**：新语料（`pause_in_audio:false`）按书库「朗读停顿」设置在文件播放的句末停顿；
   旧语料（缺失 / `true`）不重复添加。
10. **局域网友好**：用 `http://192.168.x.x:8000/` 打开时，boot 会把登记成 `127.0.0.1` 的朗读服务地址改写成当前访问主机（端口不变）。
11. **预生成预估**：选择音色、语速或生成类型时，读取 `/api/v1/reader/books/<book_id>/estimate`，
    显示本章待生成部分与整书剩余部分的预计耗时和语料大小；首次使用音色时服务端会评估校准，并提示「音色评估中」。
12. **逐段实时合成 / 语料下载**：选定 AI 音色后点击任意一句开始朗读：
    * 本地有该音色这一句的音频：直接播放本地语料；
    * 本地没有、服务端有该音色语料：先下载服务端已有语料（不触发整章合成），完成后立即朗读；
    * 服务端也没有：从该句起按**段落**切块（不跨段落，单块不超过 `/api/v1/system/info` 返回的 `max_chars`），
    调用 `POST /api/v1/tts` 合成；当前段完成即播放，同时合成下一段，直到本章末尾。
    需要下载或等待第一段合成时提示「正在下载/合成<音色>音色朗读语料，完成后会立即开始朗读。」。
    单次合成带超时保护；朗读服务无响应时提示音色名称并自动改用浏览器语音续读，不会一直卡住。
    本章整章合成完毕时检查当前位置：剩余未读语音 **> 60 秒**则把下一章整章交给服务端后台合成；
    进入下一章并开始读第一句时，若本章已合成完，再提交下下章；最多提前合成两章。由预生成面板的
    「播放时自动预取下一章」开关控制。
13. **本地优先与回退提示**：点击句子时先等本地语料载入完成再按第 8 项选音色；没有可用 AI 音色 / 朗读服务时
    改用浏览器语音，并在本次朗读条会话首次触发时提示「没找到本地朗读数据，使用浏览器语音，如需断网流畅朗读，请下载本书的离线语音。」。
    朗读条关闭后会话重置；自动读到下一章或主动切换章节时沿用本次朗读条会话已确定的设置，不重复提示。
14. **管理入口 / 深链**：设置面板新增「书库 / 管理书库」按钮，欢迎页新增「书库管理 / 数据文件夹」入口；
    `/ds2V2.html?book=<book_id>` 直接打开指定书库书籍。

朗读数据目录格式兼容阅读器原来的 `.readaloud`：`index.json`（可选；没有时会按 `cXXXX-XXX.json` 自动重建）
加 `cXXXX-XXX.wav` 与 `cXXXX-XXX.json`。音频接口支持 `Range`。

> 如果朗读服务（novel-tts）实际把音频写在别的位置，需要在管理页把「朗读数据目录」改成那个位置，
> 阅读器才能直读书库音频。书库不会自动移动 / 生成 TTS 音频。

---

## 5. API 速查

所有接口都在 `/api/library` 下（另有 `/api/health`），默认同源、无鉴权。

| 分组 | 接口 |
| --- | --- |
| 健康 / 状态 | `GET /api/health`、`GET /api/library/state`、`GET /api/library/sync/active` |
| 书目 | `GET/POST /api/library/books`、`GET/PUT/DELETE /api/library/books/<id>`、`POST /api/library/books/order` |
| 书籍文件 | `GET .../books/<id>/text`、`GET .../books/<id>/file`、`POST .../books/<id>/open`、`POST .../books/<id>/consolidate` |
| 上传 / 扫描 | `POST /api/library/upload?filename=x.txt`、`POST /api/library/scan`、`POST /api/library/scan/import` |
| 内容指纹 | `GET .../books/<id>/identity?refresh=1` |
| 朗读数据（本地） | `GET .../books/<id>/readaloud/voices`、`GET .../readaloud/index.json?voice=<key>`、`GET .../readaloud/<file>?voice=<key>`（Safari 可带 `&format=m4a` 按需转码）、`POST .../readaloud/delete` |
| 按 md5 关联 / 下载合成 | `GET .../books/<id>/readaloud/corpora?service_id=…&refresh=1`、`POST .../readaloud/voices/sync` |
| 旧同步接口 | `GET .../readaloud/sync/preview`、`POST .../readaloud/sync`、`GET .../sync/status`、`POST .../sync/cancel`、`POST .../sync/pause`、`POST .../sync/resume` |
| 压缩 | `GET .../readaloud/compact/preview?format=opus`、`POST .../readaloud/compact` |
| 朗读服务管理 | `GET/POST /api/library/services`、`PUT/DELETE .../services/<id>`、`POST .../services/<id>/probe`、`POST /api/library/services/touch` |
| 浏览服务端 | `GET .../services/<id>/browse`、`GET .../services/<id>/browse/<book_id>?local_book_id=…&voice=…`、`POST .../services/<id>/browse/<book_id>/download-all` |
| 合成统计 | `GET /api/library/synth-stats?service_id=…&limit=5`、`GET /api/library/remote-availability?refresh=1` |
| 进度 / 书签 | `GET/POST /api/library/progress`、`DELETE .../progress/<key>`、`GET/POST /api/library/bookmarks`、`DELETE .../bookmarks/<key>/<id>`、`GET/POST .../books/<id>/bookmarks` |
| 设置 / 导入导出 | `GET/PUT /api/library/settings`、`POST /api/library/open-data`、`GET /api/library/export?full=0｜1`、`POST /api/library/import?mode=merge｜replace` |

常用示例：

```bash
# 新增一本书
curl -X POST http://127.0.0.1:8000/api/library/books \
  -H 'content-type: application/json' \
  -d '{"name":"三体","book_path":"/Users/me/Books/三体.txt","audio_dir":"readaloud/三体.readaloud"}'

# 看状态 / 导出完整包 / 合并导入
curl http://127.0.0.1:8000/api/library/state | python3 -m json.tool
curl -o ebook-full.zip 'http://127.0.0.1:8000/api/library/export?full=1'
curl -X POST 'http://127.0.0.1:8000/api/library/import?mode=merge' \
  -H 'content-type: application/zip' --data-binary @ebook-full.zip
```

> 与朗读服务端的交互（登记 / 触发合成 / 轮询 / 下载 / 导出）说明见本文档顶部链接的
> [接口文档.md](/Users/hangliu/Code/voice_project_real/novel-tts-mac/docs/接口文档.md)。

---

## 6. 开发与验证

除压缩功能可选使用 ffmpeg 外，服务只依赖 Python 3 标准库（已在 3.11 验证；Windows 需 3.8+）。

```bash
python3 -m py_compile server.py bookid.py
node --check <(sed -n '/<script>/,/<\/script>/p' web/manage.html | sed '1d;$d')

# 单元测试 + 与阅读器 JS 对拍（有 node 时自动跑）
python3 -m unittest discover -s tests -v

# 端到端：启动 novel-tts（mock 引擎）和书库，跑 按 md5 发现 → 确认合成 → 多音色下载
python3 -m unittest tests.test_integration -v
```

> 端到端测试默认从 `NOVEL_TTS_PROJECT`（缺省 `F:\code\voice_project`）找朗读服务项目；
> 找不到、或没装 `fastapi/uvicorn` 时自动跳过。

健康检查与阅读器数据验证：

```bash
curl http://127.0.0.1:8000/api/health
curl http://127.0.0.1:8000/api/library/state | python3 -m json.tool

BID=$(curl -s http://127.0.0.1:8000/api/library/books | python3 -c 'import sys,json;print(json.load(sys.stdin)["books"][0]["id"])')
curl -s "http://127.0.0.1:8000/api/library/books/$BID/readaloud/index.json" | python3 -m json.tool
curl -s -H 'Range: bytes=0-99' -D - -o /dev/null "http://127.0.0.1:8000/api/library/books/$BID/readaloud/c0000-000.wav"
```

脚本细节（`start.sh` / `stop.sh` / `stop.bat` / `pack.sh`）：启动脚本会检查 Python、创建 `run/ logs/ data/`、
端口被占用时提示、最多等 12 秒探测 `/api/health`；停止脚本优先读取 `run/server.pid` / `run/server.json`，
找不到时按端口和项目 `server.py` 进程兜底，并校验证命令行与工作目录后先 `SIGTERM` 再 `SIGKILL`；
`pack.sh` 只打包运行必需文件并保留脚本可执行位。

---

## 7. 安全与常见问题

* **监听与鉴权**：默认 `0.0.0.0`（所有网卡）、**没有登录鉴权**，任何能访问 8000 端口的人都能读写书库数据。
  只建议在可信的家庭 / 办公网络使用；公共网络请用 `./start.sh --host 127.0.0.1`，或放到有鉴权的反向代理后面。
* 路由器开了访客网络 / AP 隔离会导致设备间无法访问；朗读服务默认也监听 `0.0.0.0`，连不上先「测试连接」再查防火墙。
* 「打开文件夹」会在服务所在机器调用 `open`（macOS）/ `xdg-open`（Linux）/ `explorer`（Windows），只对已登记路径操作。
* 导入 ZIP 时做路径穿越检查、文件数量和总大小限制，仍建议只导入自己导出的包。
* 删除书目会真实删除记录、文件和本地语料（见 §4.1）；删除不可恢复。
* 导出 / 迁移：复制 `data/` 目录，或在管理页导出 ZIP；`data/*.json.bak` 是每次写入前的自动备份。
* 完全重置：停止服务后删除 `data/`，再启动会重新生成空的 JSON 文件。

**Q：阅读器显示“服务未连接”，但书库正常？**
书库服务不是朗读服务；朗读服务地址应填 novel-tts 的地址（默认 `http://127.0.0.1:8787`），可在管理页添加并测试。
书库的书仍可从欢迎页打开，登记的朗读数据也能直接播放。

**Q：改了默认服务，阅读器还是旧地址？**
阅读器启动时优先使用书库默认服务，但 URL 的 `?api=` 参数优先；清掉参数或刷新页面。

**Q：换电脑后书能打开但音频不播放？**
若 `library.json` 保存的是绝对路径，换机器后可能不存在。把书和 `.readaloud` 放到 `data/` 下再导入 / 迁移，
或在管理页「编辑」改成新路径。

**Q：有朗读数据，音色下拉却显示「（未找到朗读数据）」？**
确认 `.readaloud` 内有 `index.json` 或 `c0000-000.json`，且分段 JSON 记录了 `voice_id` / `voice_name`；
当前章没有数据时会用整本音色兜底，整本都找不到才显示该提示。

---

## 8. 版本

* `1.7.0`：管理页「查看朗读服务」按 `book_id` 判断本地是否有书；服务端独有的书新增
  「下载全部内容到本地服务」一键下载电子书与全部已有朗读数据（不触发合成）。
  新增 `POST /api/library/services/<id>/browse/<book_id>/download-all`。
* `1.6.0`（2026-12-15）：管理页新增「压缩历史数据」（只能向更小格式压缩，已符合时不创建任务）；阅读器
  「压缩历史数据…」先选格式再压缩；无系统 ffmpeg 时自动使用 `imageio-ffmpeg`，也可用 `EBOOK_FFMPEG` 指定。
* `1.5.0`（2026-12-14）：默认监听 `0.0.0.0`；加入书架时立即计算内容 md5 / 后台补算；电子书不可访问时从缓存恢复；
  「朗读服务 → 查看」可浏览服务端并按章 md5 下载；多音色对话框改双列布局并显示后台任务进度。
* `1.4.0`（2026-12-14）：新增 `bookid.py` 三级 md5；按 md5 关联多音色语料，缺失可确认合成再下载；
  新增 `GET .../identity`、`GET .../readaloud/corpora`、`POST .../readaloud/voices/sync` 及测试。
* 更早版本（1.0–1.3）记录见 git 历史。
