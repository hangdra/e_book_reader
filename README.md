# ebook-library · 电子书书库服务

为 `ds2V2.html` 小说阅读器配套的本地 Python 服务。它把**书架信息**、**每本电子书对应的朗读数据目录**、**朗读服务地址列表**和**阅读进度**从浏览器 `localStorage` 搬到磁盘上的普通 JSON 文件里，并提供书库管理页，方便打开文件夹、批量扫描、导出和导入。

1.4.0 起，书库会为每本电子书计算**与阅读器一致的三级内容 md5**（电子书 / 章节 / 句子），
并用它去朗读服务端关联"同一本书的不同 AI 音色语料"：管理页可以一次选多个音色下载，
服务端已有数据的章节会先下载；缺失章节弹窗确认后再在服务端合成，并边合成边下载，
任务可暂停 / 继续 / 取消。

`/batch` 是专门给"直接出一套语料"的后台页：上传 TXT 后自动登记书库，
也可以直接选择书库里已经收录的本地电子书；如果上传的 TXT 与本地电子书签名一致
（书籍内容 md5 / 文件 md5 / 文本 md5），会直接按本地电子书处理，不重复登记；
选择朗读服务 / 音色 / 语料类型（Opus、M4A、MP3、FLAC、WAV 等），
可按章节勾选（默认全选）一键合成并下载；页面会显示当前音色、章节 / 块进度，
"已合成多少字 / 共多少字 / 百分比"，以及预估总时间、预估剩余时间和实际已执行时间。
进度区还会显示"每千字耗时"（预计 / 实际），"实际"按任务已执行时间与已合成字数换算。
进度区还会显示"实时率 RTF"（合成朗读花费时间 ÷ 语料可播放时长）：按朗读服务最近 5 条
真实合成记录先分别求和再相除（总耗时 ÷ 总播放时长），缓存命中不计入；旁边的 ? 鼠标悬停
会解释指标含义。接口为 `/api/library/synth-stats?service_id=...&limit=5`，数据来自朗读服务的
`/api/v1/reader/synth-stats`。
每章还有「选择此章节及以后」按钮；章节标题含"第N章"或末尾 (1)/(2) 括号编号时，
页面会在章节列表下方的提示框里提示可能缺漏的编号。章节行同时显示朗读服务端该音色的
合成百分比和本地已下载百分比；服务端已 100% 但本地未下载的章节标为"待下载"，
启动任务时直接下载，不会再次调用 TTS 合成。

如果一本书的记录被删过、但旧 `.readaloud` 目录还留在 `data/readaloud/`（或电子书旁边），
重新上传/登记时会按书籍 md5、文件 md5、文本 md5 和章节 md5 找回旧语料目录并自动接回记录，
不会因为书名或上传文件名变了而丢掉已下载数据。

新版朗读服务只把句末停顿写进语料清单（`segments[].pause_after_ms` + `pause_in_audio:false`），
不再把句末静音拼进音频；阅读器在文件播放时按书库的「朗读停顿」设置自己停顿。
可在管理页的「朗读停顿」标签页选择**依照服务端数据**或**书库自定义覆盖**，并按符号设置毫秒值。

> 目标很简单：数据都在 `data/` 里，直接复制这个目录就能备份 / 迁移；在管理页点一下就能在 Finder 里打开对应的电子书或朗读数据文件夹。

---

## 1. 快速开始

```bash
cd /Users/hangliu/Code/e_book

./start.sh          # 后台启动，默认监听 0.0.0.0:8000（本机 http://127.0.0.1:8000）
./stop.sh           # 停止
```

启动后：

| 页面 | 地址 | 说明 |
| --- | --- | --- |
| 阅读器 | <http://127.0.0.1:8000/> | 由服务托管的 `ds2V2.html` |
| 书库管理 | <http://127.0.0.1:8000/manage> | 管理电子书、朗读数据目录、朗读服务 |
| 批量合成 | <http://127.0.0.1:8000/batch> | 上传 TXT → 选音色/语料类型 → 一键合成，显示字数进度 |
| 健康检查 | <http://127.0.0.1:8000/api/health> | 返回 `{"status":"ok", ...}` |

同一个路由器下的手机 / 平板 / 另一台电脑，用启动日志里打印的「局域网」地址打开
`http://<本机IP>:8000/manage` 即可；管理页顶部也会显示这个地址。
服务默认监听所有网卡（`0.0.0.0`），不需要额外配置；只在本机用时可以加 `--host 127.0.0.1`。

**Windows**：解压发布包后进入 `ebook-library` 目录，双击 `start.bat`（或在 CMD / PowerShell 里执行
`start.bat`）即可。Windows 下服务在前台运行，按 `Ctrl+C` 或直接关闭窗口停止；
如果另开窗口启动，也可以执行 `stop.bat`。需要先安装 Python 3.8+（安装时勾选 “Add Python to PATH”），
脚本会自动查找 `py -3` 或 `python`，也可以用环境变量 `PYTHON` 指定解释器。

常用参数：

```bash
./start.sh --port 8123            # 换端口
./start.sh --host 127.0.0.1       # 只允许本机访问（公共网络/不需要局域网时用）
./start.sh --data-dir ~/eBookData # 换数据目录
./start.sh --open                 # 启动后自动打开管理页
./start.sh --foreground           # 前台运行，Ctrl-C 停止
./stop.sh                         # 读取 run/server.pid，优雅停止
```

Windows 下把 `./start.sh` 换成 `start.bat` 即可，支持同样的 `--port` / `--host` / `--data-dir` / `--open` 参数
（Windows 默认就是前台运行，`--foreground` 会被忽略）：

```bat
start.bat --port 8123
start.bat --host 127.0.0.1
start.bat --data-dir D:\eBookData
start.bat --open
start.bat --foreground
```

也可以用环境变量：`HOST`、`PORT`、`DATA_DIR`、`PYTHON`、`LOG_LEVEL`。

```bash
PORT=8123 PYTHON=/usr/bin/python3 ./start.sh
```

Windows 下对应的写法是 `set PORT=8123` 后再执行 `start.bat`（PowerShell 用 `$env:PORT=8123`）。

打包发布（只含运行必需文件，不含 `tests/`、`data/`、日志和环境）：

```bash
./pack.sh                          # 生成 dist/ebook-library-<时间戳>.zip
./pack.sh -o ~/Desktop/e_book.zip  # 指定输出位置
```

日志：`logs/server.log`  
PID：`run/server.pid`  
运行信息：`run/server.json`

---

## 2. 项目结构

```text
e_book/
├── ds2V2.html              # 阅读器（已做轻量书库集成，见第 5 节）
├── server.py               # Python 标准库实现的书库服务
├── bookid.py               # 内容指纹：分章/分句 + 电子书/章节/句子 md5（与阅读器逐字节一致）
├── start.sh                # 后台启动脚本（macOS / Linux）
├── stop.sh                 # 停止脚本（macOS / Linux）
├── start.bat               # 前台启动脚本（Windows）
├── stop.bat                # 停止脚本（Windows）
├── pack.sh                 # 打包运行文件（生成 dist/*.zip，不含数据与环境）
├── web/
│   ├── manage.html         # 书库管理页
│   ├── batch.html          # 上传 TXT → 选音色/语料类型 → 一键合成与字数进度
│   ├── chapter-utils.js    # 章节编号 / 括号编号缺漏校验
│   ├── sentence-splitter.js # 与朗读服务共用的 R1–R7 分句纯函数
│   └── pause-settings.js   # 句末停顿默认表 / 符号表（阅读器与管理页共用）
├── tests/                  # 单元测试 / 与阅读器 JS 对拍 / 端到端测试
├── data/                   # 运行时生成，核心数据都在这里
│   ├── library.json        # 书架：书名、电子书路径、朗读数据路径、备注
│   ├── services.json       # 朗读服务地址列表 + 默认服务
│   ├── progress.json       # 阅读进度
│   ├── bookmarks.json      # 每本书的书签（按书签 id 合并，跨浏览器/设备）
│   ├── settings.json       # 默认目录等设置
│   ├── books/              # 通过“上传 TXT”存入的电子书
│   ├── readaloud/          # 默认的朗读数据（.readaloud）目录，可包含多个音色
│   └── backups/            # 导入前 JSON 备份、临时导出文件
├── run/                    # PID / 运行状态（自动生成）
├── logs/                   # server.log（自动生成）
├── dist/                   # pack.sh 生成的压缩包（自动生成）
└── README.md
```

> `data/`、`run/`、`logs/`、`dist/` 已加入 `.gitignore`，避免把个人书库、运行日志和发布包提交到 Git。

---

## 3. 数据模型

### 3.1 `data/library.json`

```json
{
  "version": 1,
  "books": [
    {
      "id": "bk_7880f3eb0d",
      "name": "三体",
      "book_path": "books/三体.txt",
      "audio_dir": "readaloud/三体.readaloud",
      "note": "示例备注",
      "created_at": "2026-12-14T12:39:07+08:00",
      "updated_at": "2026-12-14T12:39:07+08:00",
      "last_opened_at": null
    }
  ]
}
```

路径规则（`book_path` / `audio_dir` 相同）：

* 相对于**数据目录**的路径（例如 `books/三体.txt`）——推荐，迁移整个 `data/` 后仍然有效；
* 绝对路径（例如 `/Users/you/Books/三体.txt`）——适合引用数据目录之外的书；
* 支持 `~` 开头；保存时如果路径在 `data/` 内，会自动转成相对路径。

### 3.2 `data/services.json`

```json
{
  "version": 1,
  "services": [
    {
      "id": "svc_local",
      "name": "本机朗读服务",
      "url": "http://127.0.0.1:8787",
      "note": "novel-tts 默认端口",
      "is_default": true,
      "created_at": "2026-12-14T12:38:52+08:00",
      "updated_at": "2026-12-14T12:38:52+08:00",
      "last_used_at": null,
      "last_probe_at": null,
      "last_probe_ok": null,
      "last_probe_status": null
    }
  ]
}
```

* 书库服务**不是**朗读服务本身。朗读服务（novel-tts 等）仍然单独运行，默认地址 `http://127.0.0.1:8787`。
* 在管理页可以新增、编辑、测试、设默认；阅读器设置面板里的地址历史也会合并展示。
* 阅读器里手动切换服务时，会通过 `/api/library/services/touch` 自动写回列表并设为默认。

### 3.3 `data/progress.json`

```json
{
  "version": 1,
  "items": {
    "lib:bk_7880f3eb0d": {
      "key": "lib:bk_7880f3eb0d",
      "book_id": "bk_7880f3eb0d",
      "book_name": "三体",
      "chapter": 12,
      "frac": 0.42,
      "updated_at": "2026-12-14T12:39:09+08:00"
    }
  }
}
```

* 通过书库打开的书使用 `lib:<book_id>` 作为 key。
* 阅读器滚动时约 0.7 秒防抖保存一次；服务端对短时间内的重复进度也会做一次去重。
* 同时仍会写浏览器 `localStorage`，服务端进度作为跨浏览器/跨设备的版本。

### 3.4 `data/bookmarks.json`

```json
{
  "version": 1,
  "items": {
    "lib:bk_7880f3eb0d": [
      {
        "id": "bm_mxniiw9g_3tslz",
        "chapter": 77,
        "chapterTitle": "第71章 变起萧墙(2)",
        "sentence": 23,
        "text": "故而这‘分茶’之法，也是‘小团龙’独有的吃法。",
        "createdAt": "2026-12-14T16:54:23.955Z"
      }
    ]
  }
}
```

* 书签仍会写浏览器 `localStorage`，同时写入服务端 `bookmarks.json`，换浏览器 / 设备也能加载。
* 服务端和阅读器的写入都是**按书签 id 合并**，不会用某个页面手里的旧列表整表覆盖，从而避免历史书签被误删。
* 只有用户明确点“删除书签”才会删除：阅读器会调用 `DELETE /api/library/bookmarks/<key>/<id>`。
* 读取损坏 / 被截断的 `localStorage` 内容时会尽量捞出完整的书签对象，并把原始内容留到 `novel.bookmarksBackup.<key>`。

### 3.5 `data/settings.json`

```json
{
  "version": 1,
  "default_book_dir": "books",
  "default_audio_dir": "readaloud",
  "created_at": "2026-12-14T12:38:52+08:00",
  "reader": {
    "pause_source": "server",
    "pauses": {
      "。": 420, "！": 380, "？": 380, "，": 180,
      "…": 600, "；": 350, "default": 220, "empty": 200
    },
    "pause_overrides": {
      "。": true, "！": false, "？": false, "，": true,
      "…": false, "；": false, "default": false, "empty": false
    }
  }
}
```

`reader.pause_source` 为 `server` 时阅读器使用 manifest 的 `segments[].pause_after_ms`；
`reader.pause_overrides` 按符号逐项决定：为 `true` 的符号用 `reader.pauses` 的“符号 → 毫秒”表
覆盖服务端值，为 `false` 的符号继续使用服务端 `pause_after_ms`。旧设置没有
`pause_overrides` 时按 `pause_source` 推导（`custom` = 全部打开，`server` = 全部关闭）。
未保存过 `reader` 时按 `web/pause-settings.js` 的默认值处理（默认值与朗读服务
`说明.md` §5.2 逐符号规则总表一致）；管理页保存时会补齐全部符号并限制在 0–10000 毫秒。

### 3.6 多音色朗读语料

同一本书、同一章可以保存多个 AI 音色的朗读数据。旧版平铺目录仍然有效，被视为一个“默认音色”：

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
        ├── index.json
        └── ...
```

* 每个语料目录内部仍然是原来的 `index.json + cXXXX-XXX.wav/.json` 格式，音频接口按 `?voice=<key>` 选择目录。
* 旧版平铺目录的 key 是 `legacy`；`voices/<目录名>` 的 key 是 `voices/<目录名>`。
* 从朗读服务同步时，会按服务端当前音色决定写入哪个目录：同音色继续写原目录，不同音色自动写入 `voices/`，
  不会覆盖其它音色的数据；「重新同步」也只删除目标音色的章节。
* 阅读器的音色下拉会把本地已有的音色列在「本地朗读数据（按音色切换）」里，选中哪个音色就播放哪个语料；
  该音色在本章没有数据时，不会拿别的音色顶替，会改用实时合成或浏览器语音。

### 3.7 内容指纹（电子书 / 章节 / 句子 md5）

书库为每本电子书计算与服务端（novel-tts）**完全一致**的三级 md5，用来关联同一本书的不同音色语料，
不靠书名猜。规则（UTF-8 后取 md5，全部小写 32 位）：

| 级别 | 字段 | 计算方式 |
|---|---|---|
| 句子 | `sentence_md5` | `md5(sentence.strip())` |
| 章节 | `chapter_md5` | `md5("\n".join(s.strip() for s in sentences))` |
| 电子书 | `book_md5` | `md5("\n\n".join(chapter_text))`，`chapter_text = "\n".join(sentences)` |
| 整本文本 | `text_md5` | `md5(normalize(整本书解码后的文本))`（换行统一、strip） |
| 源文件 | `file_md5` | `md5(文件原始字节)` |

`bookid.py` 里的分章 / 分句 / 解码是阅读器 `ds2V2.html` 里同名 JS 函数的逐行移植，
所以同一本书在阅读器里登记、在书库里计算，`book_md5` 完全一致；`tests/js_parity.js` 会拿真实 HTML 里的
函数做对拍。分句规则现在由独立纯函数 `web/sentence-splitter.js` 提供（R1–R7，
浏览器与 Node 共用），阅读器 HTML、`bookid.py` 与朗读服务后端使用同一套规则。
`book_id` 也复刻了阅读器的 `cyrb53`（`bk_<hash>`），替用户登记到朗读服务时不会多出一本重复的书。

> 朗读服务句子缓存的 L1 键使用另一套“缓存规范化 + MD5”
> （`bookid.cache_sentence_md5` / JS `SentenceSplitter.sentenceCacheMd5`）；
> 它只用于新缓存匹配，不改写上面的内容指纹，避免既有书籍 / 语料 md5 集体失效。

> 分句规则与朗读服务 `segment.SENT_END` 保持一致：只在 `。！？!?…‥；;.` 切句，
> 逗号 / 顿号 / 冒号属于句内停顿（不切句）。这样阅读器显示的句子序号、朗读 manifest 的
> `segments[].index` 与分块 `first/count` 是同一套编号，句末高亮不会错位。
> 指纹版本已升级到 `md5_version=2`，旧缓存会自动重算；旧 `.readaloud` 语料仍可读取。

算出来的指纹缓存在 `library.json` 的 `books[].content`（跟着文件 `size + mtime` 失效重算）：

```json
{
  "content": {
    "identity_version": 1,
    "book_md5": "9c1f...",
    "file_md5": "1a2b...",
    "text_md5": "0f1e...",
    "file_size": 3443789,
    "file_mtime_ns": 1765000000000000000,
    "file_name": "昆仑（全集）.txt",
    "sentences": 128340,
    "chars": 1689500,
    "book_id_candidate": "bk_a078eef568fcf",
    "chapters": [
      {"index": 0, "title": "第一章 蜀道难", "md5": "6e5f...", "chars": 11295, "sentences": 544}
    ],
    "updated_at": "2026-12-14T13:00:00+08:00"
  },
  "remote_books": {
    "http://127.0.0.1:8787": {"book_id": "bk_a078eef568fcf", "md5": "9c1f...", "chapters": 304}
  }
}
```

> 句子不落进 `library.json`，只存 md5 和统计；合成／登记时才重新解析一次原文。
> `remote_books` 是"这本书在某个朗读服务端对应哪本"的缓存，换服务端互不影响。
>
> 加入书架 / 修改路径时会**立即计算**并写回，管理页第一次加载就能显示 md5；
> 老数据由服务启动时的后台线程补算（页面首屏也会限时补一部分）。
> 万一手边的电子书文件暂时不可访问（换电脑、路径失效），会退回 `library.json` 里的缓存，
> 再不行就从本地朗读语料的 `index.json`（同步时写了 `book_md5` / 章节 `md5`）恢复，
> 多音色对话框仍能按 md5 列出/下载已有语料，只是不能再合成新章节。

---

## 4. 管理页怎么用

打开 <http://127.0.0.1:8000/manage>。

### 4.1 新增书籍

点「＋ 新增书籍」，填写：

* **书名**：显示名称；
* **电子书路径**：绝对路径、`~` 路径，或相对 `data/` 的路径；
* **朗读数据目录**：可以留空，自动使用 `readaloud/书名.readaloud`；也可以填已有的 `.readaloud` 目录；
* **备注**：可选。

保存后卡片上会显示两个路径，各自带：

* **打开**：在 Finder 中显示电子书 / 打开朗读数据目录（音频目录不存在时会自动创建）；
* **复制**：复制绝对路径；
* **继续阅读**：跳到 `/ds2V2.html?book=<id>`。

如果电子书或朗读数据还在项目目录外，卡片上会有「移动到项目」按钮：
它会把电子书移到 `data/books/`、把 `.readaloud` 目录移到 `data/readaloud/`，
并自动把书库里的路径改成相对路径。移动是真实移动（原位置文件会消失），
如果阅读器正在播放，移动后刷新阅读器即可。两边都已在 `data/` 下时会显示「已在项目内」。

### 4.2 上传 TXT

点「上传 TXT」，文件会保存到 `data/books/`，并自动加入书架；朗读目录默认是 `data/readaloud/书名.readaloud`。也可以直接把 TXT 拖进页面。
如果上传的电子书与书架中已有电子书签名一致（`book_md5` / `file_md5` / `text_md5`），
不会重复创建第二本，而是直接按已有本地电子书处理。

书架卡片左侧的 ⠿ 手柄可以拖动调整书籍顺序，顺序保存到 `library.json` 的 `book_order`
字段中，刷新页面或重启服务后仍然保留。

### 4.3 扫描目录

点「扫描目录」，填一个服务器上的目录（最多扫描 3 层），服务会：

* 找出 `.txt` / `.text` / `.md`；
* 自动配对同级的 `书名.readaloud` 目录；
* 已在书架里的书自动跳过；
* 在弹窗里勾选后批量加入。

### 4.4 打开数据文件夹

右上角「打开数据文件夹」或数据目录卡片上的「在 Finder 中打开」，会直接打开 `data/`。

### 4.5 导出 / 导入

* **导出 → 仅元数据 ZIP**：`library.json`、`services.json`、`progress.json`、`bookmarks.json`、`settings.json`。体积小，适合备份书库结构。
* **导出 → 完整 ZIP**：额外包含 `books/` 与 `readaloud/` 里的文件，适合整库迁移。文件可能很大，导出期间不要关闭页面。
* **导入**：
  * **合并**：保留现有记录，跳过重复书目，补入缺少的记录/服务；进度按 `updated_at` 新的覆盖旧的；文件只补不覆盖。
  * **替换**：用包内记录覆盖当前书目和服务，文件按包内内容覆盖。
  * 导入前会自动把当前 JSON 备份到 `data/backups/import-时间戳/`。

> 也可以完全不用 ZIP：直接复制 `data/` 到新机器，再用 `./start.sh --data-dir /path/to/data` 启动即可。

### 4.6 朗读服务

「朗读服务」页签：

* 新增 / 编辑服务地址；
* 「测试连接」由 Python 服务端请求 `{url}/healthz`，不受浏览器 CORS 限制；
* 「设为默认」后，阅读器启动时会优先使用它；
* 支持局域网 IP、带路径的反向代理地址（例如 `https://example.com/tts`）。

### 4.7 朗读数据管理（查看 / 下载 / 删除）

书籍卡片的「朗读数据」一栏会显示这本书的本地朗读数据总大小，整块区域都可以点击打开
（和「查看」按钮一致）。
对话框支持两种管理方式：

* **按章节**：左侧单选一章，右侧列出这一章各音色在本地的朗读数据（块数、大小、时长），
  每一行可以单独删除（只删除这一章在这个音色下的音频和分段索引）。
* **按 AI 音色**：本地有数据的音色排在前面；左侧多选音色，右侧多选章节；可以「下载所选音色」
  （服务端没有的数据会先确认再合成，然后自动下载），也可以「删除本地」（弹确认后只删除
  所选音色 × 所选章节在本地已有的数据，不影响其它章节、其它音色）。

书籍卡片上不再保留旧的「多音色朗读 / 同步朗读 / 重新同步」三个按钮，相关能力都在
「朗读数据 → 查看」里完成。后台任务仍会显示在卡片上的进度条中，可以取消；失败的章节保留
错误明细，不影响其它章节。下载的音频格式跟随服务端（wav / opus / ogg / mp3 / m4a / flac），
并同步写入分段 manifest 和 `index.json`，阅读器刷新后即可直接播放。

`POST /api/library/books/<id>/readaloud/delete` 接受
`{"chapters":[...], "voices":[{"key":"legacy"} 或 {"voice_id":"..."}]}`，
返回删除的章节数 / 文件数 / 释放字节数，以及更新后的书籍信息。

### 4.8 按 md5 关联多音色语料（缺数据可合成）

「朗读数据 → 查看」的「按 AI 音色」标签页：

1. 打开对话框时，书库先算本地 `book_md5 / chapter_md5`，再按
   `book_md5 → file_md5 → text_md5` 的顺序查朗读服务；整本没命中时自动退到
   **批量章节 md5** 匹配（服务端多了序章、换了版本也能对上的章节）。
2. 左侧列出**服务端音色库**：服务端已有数据的显示「可下载」，没有的显示「需合成」；
   右侧是章节列表，每章显示章节 md5 和该章在服务端各音色下的覆盖情况。
3. 勾选多个音色 + 章节后点「下载所选音色」：
   * 服务端有数据的音色：直接逐块下载（支持 `?voice=<variant_id>` 的多音色接口）；
     已在本地的完整章节会直接跳过，不会重新进入下载任务；
   * 有音色在服务端没有数据：先弹出确认框「服务端还没有这些音色的朗读数据 … 是否现在合成并下载？」。
     确认后**先下载服务端已有的章节**，再把缺失章节登记到朗读服务、按 `<voice_id> + 章节 md5`
     触发合成；合成过程中新完成的章节会持续自动下载；不确认则什么都不做。
4. 任务进度里会区分「合成中」和「下载中」，支持 **暂停 / 继续**，也可以取消
   （立即请求服务端停止当前合成任务，当前下载分块结束后停止）；任务在后台运行时可以重新
   打开这本书的朗读数据对话框继续查看、暂停或取消；
   继续前会先停止服务端上一轮合成并等它真正停止，再按当前剩余章节重新发起，避免服务端
   返回仍在运行的旧任务、沿用旧的章节顺序；
   进度和卡片还会显示预计剩余时间与任务已执行时间；如果同时有「直接下载」和「合成」两部分，
   预计剩余时间会分别显示。
   失败的音色/章节保留错误明细，不影响其它音色。
5. 每个音色保存到自己的语料目录：第一个音色写旧版平铺目录（`legacy`），其它音色写
   `<书名>.readaloud/voices/<音色>/`；`index.json` 里额外记录 `book_md5 / file_md5 / text_md5 /
   variant_id`，章节带 `md5`，方便下次继续按 md5 对齐。

> 跨版本按章节 md5 对齐时，服务端章节号可能和本地章节号不同：书库会用服务端章节号取数据、
> 用本地章节号落盘，并改写 manifest 里的 `chapter` 字段；阅读器播放不受影响。
>
> 同一音色在服务端有多个版本（不同语速）时，默认选已生成章节最多的那一版；
> 对话框里会显示选中的 `variant_id`。

对话框是左右两列（音色 / 章节），两列各自滚动，底部按钮固定可见；窄屏会自动上下排列。
任务开始时，**对应书籍卡片上会出现一条后台进度条**（合成中 / 下载中、百分比、当前章节），
关掉对话框甚至刷新页面后进度仍然在；暂停时也会显示「已暂停」，任务结束自动消失并刷新卡片。

### 4.9 查看朗读服务端（浏览 + 下载）

「朗读服务」页签每张服务卡片上的「查看」按钮可以直接浏览该服务端的数据，不依赖本地书：

* 左侧是服务端已登记的书（`GET /api/v1/reader/books`），标出本地是否有同名书；
* 右侧显示这本书的 book_id / md5 / 全部音色版本（生成章数、块数）和逐章音色覆盖；
* 「下载到本地」选择一个本地书，书库按 **章节 md5** 对齐，列出每章对应的本地章节；
  对不上的章节会禁用并标明「章节 md5 未对上」；
* 勾选音色 + 章节后：
  * 「下载所选」：服务端没有的章节会先弹窗确认合成，然后下载到本地书；
  * 「仅下载」：只下载服务端已经有的音频/分块，不触发任何合成；服务端没有数据的章节直接跳过；
  * 「删除所选」：删除所选音色 × 所选章节在本地已有的朗读数据（不影响服务端和其它音色/章节）。

> 这个入口也用来排查"换了一个朗读服务端，可下载列表看起来没变"：切换服务/书后，
> 顶部会显示当前服务与书籍的 md5、章数和音色数，确认读的是哪个服务端。

### 4.10 压缩本机历史朗读数据

书籍卡片「朗读数据」块的「本地朗读数据总大小」右边有「压缩历史数据…」按钮：

* 点击后弹出格式选择：Opus (Ogg) 24 kbps、AAC / M4A 32 kbps、MP3 48 kbps、FLAC、WAV；
* 先扫描本地实际文件并显示每种格式的块数 / 体积，告诉你需要转换多少块、预计节省多少；
* **只能向更小的格式压缩**：只会转换比目标格式更大的块，已经是更小格式的块原样保留，
  不会反向转成更高码率；没有可压缩块的目标格式在下拉框里不可选（已全部压到 Opus 时，
  其它更高码率格式都不可选）；
* 开始后在后台用本机 ffmpeg 逐块转码（不重新合成，不依赖朗读服务），
  新音频先写入，再更新分段 manifest 与 `index.json`，最后才删除旧文件；
* **如果本地已经没有比所选目标更大的块，不会创建任务、不会改动任何文件**；
  部分块已符合时只转换其余块，并清理同名旧格式残留。

压缩在后台进行，完成后刷新阅读器页面即可直接播放新格式（旧音频在收尾时才删除）。

转码需要 ffmpeg。系统 PATH 里没有 ffmpeg 时，可在启动书库服务的 Python 环境执行：

```bash
python3 -m pip install imageio-ffmpeg
```

服务会自动使用 imageio-ffmpeg 自带的二进制；也可以用环境变量 `EBOOK_FFMPEG`（或
`FFMPEG_BINARY`）指定 ffmpeg 路径。阅读器预生成面板里的「压缩历史数据…」按钮改成先选
朗读服务端的生成类型再压缩，历史数据已经符合所选类型时同样不会执行任何操作。

### 4.11 朗读停顿

管理页的「朗读停顿」标签页：

* **依照服务端数据**：播放带 `pause_in_audio:false` 的新语料时，使用 manifest 的
  `segments[].pause_after_ms`。
* **使用书库自定义**：用下方“符号 → 毫秒”表覆盖服务端值，适合想让朗读节奏与服务端页面不同的人。
* 每个符号（`。！？!?…‥；;，,、：:.`，以及 `default` 对应其他结束符、`empty` 对应去闭引号后为空）
  都有独立的「书库」开关：打开时使用书库填写的毫秒值，关闭时使用朗读服务传输过来的
  `pause_after_ms`。也可以直接点上方来源单选切换全部打开 / 全部关闭；点「恢复默认值」只把
  输入框填回默认，仍需点保存生效。
* 浏览器语音兜底（本章还没有预生成音频时）始终使用这张自定义表（默认值与服务端默认值一致）。
* 旧语料的 manifest 没有 `pause_in_audio:false`：它们的音频里已经包含句末静音，阅读器不会重复加停顿；
  若想用新的停顿设置，请让朗读服务按新版本重新生成对应块。
* 阅读器在开始播放时会重新拉取 `/api/library/settings`，所以管理页保存后无需重启服务。

---

## 5. 阅读器集成说明

`ds2V2.html` 仍然是单文件阅读器，`server.py` 在返回它时会于 `</head>` 前注入：

```html
<script>window.__LIBRARY_BOOT__={...}</script>
```

其中包含服务地址列表、默认服务、书架、阅读进度、数据目录和书库阅读设置（`settings`）。阅读器侧做了这些轻量扩展：

1. **默认朗读服务**：优先使用书库中标记为默认的服务地址。
2. **服务地址列表**：书库里的服务合并进阅读器的「服务」快捷地址 / 历史下拉。
3. **书架合并**：欢迎页书架同时显示书库里的书和朗读服务返回的书；书库条目带「书库」标记和阅读进度。
4. **从书库打开**：点书库条目直接从 `/api/library/books/<id>/text` 读取原文，不依赖朗读服务。
5. **进度同步**：通过书库打开的书，滚动时把 `chapter + frac` 写到 `progress.json`；再次打开时优先恢复服务端进度。
6. **书签同步**：打开书时从服务端加载并合并书签；新增 / 修改只做按 id 合并，删除才调用 DELETE 接口。
7. **朗读数据直读**：如果登记的 `audio_dir` 里有 `index.json`（或只有 `c0000-000.json` 分段），阅读器会通过
   `/api/library/books/<id>/readaloud/...` 直接播放，**不需要连接朗读服务**，也不需要再手动选目录。
8. **句末停顿**：新语料（`pause_in_audio:false`）按书库「朗读停顿」设置，在文件播放的句末停顿；
   支持依照 manifest 的 `pause_after_ms` 或书库自定义符号表，旧语料（缺失 / `true`）不会重复添加。
9. **管理入口**：设置面板新增「书库 / 管理书库」按钮，欢迎页新增「书库管理 / 数据文件夹」入口。
10. **深链**：`/ds2V2.html?book=<book_id>` 直接打开指定书库书籍。
11. **多音色切换**：朗读条的音色下拉会列出本地已有的全部音色（「本地朗读数据（按音色切换）」分组，
   标注每个音色的章数和本章是否有数据）。选中某个音色时，阅读器切换到对应的本地语料目录；
   本章没有该音色的数据时不会播放别的音色，而是改用实时合成或浏览器语音。手动选择会保持到后续章节，
   不会因为换章被自动改回其它音色。
12. **朗读音色优先级**：有上次选择时沿用 `novel.serviceVoice`；从未选择过时，自动使用当前章有数据的
    本地音色，没有本地数据再用远程音色。整本书都找不到可识别音色时，下拉框显示「（本地还没有朗读数据）」。
13. **局域网自动改写服务地址**：用 `http://192.168.x.x:8000/` 在手机/另一台电脑打开阅读器时，
    服务端注入的 boot 会把登记成 `127.0.0.1` 的朗读服务地址改写成当前访问主机（端口不变），
    阅读器不会去连设备自己的 localhost；登记成局域网 IP/域名的服务保持原样。
14. **预生成耗时 / 语料体积预估**：预生成面板选择音色、语速或「生成类型」时，会读取朗读服务
    `/api/v1/reader/books/<book_id>/estimate`，显示本章待生成部分的预计耗时与语料大小，以及整书
    剩余（还没有语料）部分的预计耗时与语料大小；音色第一次使用时朗读服务会按历史样本或一次
    简单合成评估校准，真实合成后自动修正，界面会提示「音色评估中」并自动刷新。
15. **实时逐句朗读**：点击某个句子开始朗读或自动跳到新章节第一句时，如果该句所在块还没有预生成音频，
    且朗读服务在线并选中了 AI 音色，阅读器会从该句起逐句调用 `POST /api/v1/tts` 合成并播放
    （播放当前句时预取后两句），直到本章结束；没有朗读服务时回退浏览器语音。
    播放已完整预生成的章节时，会按「本章剩余音频」决定下一章怎么准备：剩余 **> 30 秒**时把下一章
    整章交给朗读服务后台合成；剩余 **≤ 30 秒**时改为逐句预热下一章开头（不在后台整章合成），
    当前章播完后可立刻接着逐句合成播放。该自动预取由预生成面板的「播放时自动预取下一章」开关控制。

朗读数据目录格式兼容阅读器原来的 `.readaloud`：

```text
三体.readaloud/
├── index.json          # 可选；没有时会按 cXXXX-XXX.json 自动重建索引
├── c0000-000.wav
├── c0000-000.json
├── c0000-001.wav
├── c0000-001.json
└── ...
```

音频接口支持 HTTP `Range`，浏览器的 `<audio>` 可以正常拖动进度。

> 注意：如果朗读服务（novel-tts）实际把音频写在别的位置，需要在管理页把「朗读数据目录」改成那个位置，阅读器才能直读书库音频。书库不会自动移动/生成 TTS 的音频。

---

## 6. API 速查

所有接口都在 `/api/library` 下，默认同源，无需鉴权。服务默认监听所有网卡（`0.0.0.0`），
同一局域网设备可直接访问；只在本机用请加 `--host 127.0.0.1`（见第 8 节）。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查；含 `host / port / lan_urls`（局域网地址） |
| GET | `/api/library/state` | 全部状态：书目、服务、进度、设置、统计 |
| GET | `/api/library/books` | 书目列表 |
| POST | `/api/library/books` | 新增书目 `{name, book_path, audio_dir, note}` |
| GET | `/api/library/books/<id>` | 单本详情 |
| PUT | `/api/library/books/<id>` | 更新书目 |
| DELETE | `/api/library/books/<id>` | 删除记录（不删文件） |
| GET | `/api/library/books/<id>/text` | 原始 TXT 字节 |
| GET | `/api/library/books/<id>/file` | 下载原始 TXT |
| POST | `/api/library/books/<id>/open` | `{target:"book"｜"bookdir"｜"audio"}`，在系统中打开 |
| POST | `/api/library/books/<id>/consolidate` | 把电子书/朗读数据移动到 `data/` 下（body `{book,audio}`） |
| GET | `/api/library/books/<id>/identity?refresh=1` | 本地内容指纹：`book_md5 / file_md5 / text_md5` + 每章 md5 |
| GET | `/api/library/books/<id>/readaloud/voices` | 本地音色列表：每个音色的 key、名称、章节/分块数 |
| GET | `/api/library/books/<id>/readaloud/corpora?service_id=…&refresh=1` | 按 md5 发现服务端章节 × 音色矩阵 + 可合成音色库 |
| POST | `/api/library/books/<id>/readaloud/voices/sync` | 多音色下载；body `{service_id, mode, confirm_synth, voices:[{voice_id, chapters}]}` |
| GET | `/api/library/books/<id>/readaloud/index.json?voice=<key>` | 某个音色的朗读索引（无 index 时自动扫描重建） |
| GET | `/api/library/books/<id>/readaloud/<file>?voice=<key>` | 某个音色的音频 / manifest，支持 Range |
| GET | `/api/library/books/<id>/readaloud/sync/preview?service_id=…&remote_book_id=…` | 对比本地与服务端章节，返回同步预览 |
| POST | `/api/library/books/<id>/readaloud/sync` | 启动同步任务，body `{service_id, remote_book_id, mode:"missing"｜"resync", chapters:[…]}` |
| GET | `/api/library/books/<id>/readaloud/sync/status?job_id=…` | 同步任务进度、错误；不传 `job_id` 返回这本书最近的任务 |
| POST | `/api/library/books/<id>/readaloud/sync/cancel` | 取消同步任务，body `{job_id}` |
| POST | `/api/library/books/<id>/readaloud/sync/pause` | 暂停同步任务（含朗读服务端合成），body `{job_id}` |
| POST | `/api/library/books/<id>/readaloud/sync/resume` | 继续已暂停的同步任务，body `{job_id}` |
| GET | `/api/library/books/<id>/readaloud/compact/preview?format=opus` | 统计本地各格式；返回需转换块数、已符合块数、保留的更小块数、各目标格式可压缩块数、是否 `noop`、ffmpeg 是否可用 |
| POST | `/api/library/books/<id>/readaloud/compact` | 启动本机压缩任务，body `{format}`；已经全部符合时不创建任务，返回 `{"noop":true,"job":null}` |
| GET | `/api/library/sync/active` | 当前正在跑的后台任务（卡片进度恢复用），没有则 `{"job":null}` |
| POST | `/api/library/upload?filename=x.txt` | 原始请求体上传 TXT；与书库已有电子书签名一致时返回 `reused:true`，按本地电子书处理 |
| POST | `/api/library/books/order` | 保存书架顺序，body `{ids:[…]}` |
| POST | `/api/library/scan` | `{dir}` 扫描目录 |
| POST | `/api/library/scan/import` | `{items:[...]}` 批量加入 |
| GET | `/api/library/services` | 服务列表 |
| POST | `/api/library/services` | 新增服务 |
| PUT | `/api/library/services/<id>` | 更新服务 |
| DELETE | `/api/library/services/<id>` | 删除服务 |
| POST | `/api/library/services/<id>/probe` | 服务端探测 `/healthz` |
| GET | `/api/library/services/<id>/browse` | 浏览服务端书单（含本地同名书候选、本地书列表） |
| GET | `/api/library/services/<id>/browse/<book_id>?local_book_id=…&voice=…` | 服务端某本书的音色版本 / 逐章覆盖 / 本地章节 md5 对齐 |
| POST | `/api/library/services/touch` | 阅读器写回最近使用的服务 |
| GET | `/api/library/progress` | 全部进度 |
| POST | `/api/library/progress` | 写入进度 |
| DELETE | `/api/library/progress/<key>` | 删除某条进度 |
| GET | `/api/library/bookmarks?key=…` | 某本书（或全部）书签 |
| POST | `/api/library/bookmarks` | 按 id 合并写入书签 `{key｜book_id, bookmarks}` |
| DELETE | `/api/library/bookmarks/<key>/<id>` | 删除一条书签 |
| GET | `/api/library/books/<id>/bookmarks` | 某本书的书签 |
| POST | `/api/library/books/<id>/bookmarks` | 按 id 合并写入某本书的书签 |
| GET | `/api/library/settings` | 设置 |
| PUT | `/api/library/settings` | 更新设置 |
| POST | `/api/library/open-data` | 在系统中打开数据目录 |
| GET | `/api/library/export?full=0｜1` | 导出 ZIP |
| POST | `/api/library/import?mode=merge｜replace` | 导入 ZIP（原始请求体） |

示例：

```bash
# 新增一本书
curl -X POST http://127.0.0.1:8000/api/library/books \
  -H 'content-type: application/json' \
  -d '{"name":"三体","book_path":"/Users/me/Books/三体.txt","audio_dir":"readaloud/三体.readaloud"}'

# 看状态
curl http://127.0.0.1:8000/api/library/state | python3 -m json.tool

# 导出完整包
curl -o ebook-full.zip 'http://127.0.0.1:8000/api/library/export?full=1'

# 合并导入
curl -X POST 'http://127.0.0.1:8000/api/library/import?mode=merge' \
  -H 'content-type: application/zip' --data-binary @ebook-full.zip
```

---

## 7. 脚本细节

### `start.sh`

* 解析 `--port`、`--host`、`--data-dir`、`--open`、`--foreground`；
* 检查 Python、创建 `run/ logs/ data/`；
* 已有 PID 存活则直接提示已在运行；
* 端口被占用会提示换端口；
* `nohup python3 server.py ... >> logs/server.log 2>&1 &` 后台运行；
* 最多等 12 秒访问 `/api/health`，失败时输出日志尾部并清理 PID。

### `stop.sh`

* 优先读取 `run/server.pid` / `run/server.json`；如果 PID 文件丢失、为空或过期，会再按监听端口（默认 8000，可用 `--port` 或 `PORT` 指定）和本项目正在运行的 `server.py` 进程兜底查找，避免"服务还在跑但 stop.sh 说没运行"；
* 先检查目标进程命令与工作目录是否指向本项目的 `server.py`，避免 PID 被系统复用后误杀无关进程；
* 先发 `SIGTERM`，10 秒未退出再 `SIGKILL`；
* 确认进程确实退出后才清理 PID / 运行状态文件；如果停止失败会返回非零退出码并给出仍存活的 PID。

### `start.bat`

* 与 `start.sh` 对应，供 Windows 使用：自动查找 `py -3` / `python`（需要 Python 3.8+），也支持 `PYTHON` 环境变量；
* 支持 `HOST` / `PORT` / `DATA_DIR` / `LOG_LEVEL` 环境变量，参数直接透传给 `server.py`；
* 前台运行，按 `Ctrl+C` 或关闭窗口停止；`run/server.pid` 由服务自己写入，所以另开窗口也能用 `stop.bat` 停止；
* 设置 `PYTHONUTF8=1`，避免中文路径和日志在 Windows 控制台乱码。

### `stop.bat`

* 读取 `run/server.pid`，用 PowerShell 确认目标进程命令行包含 `server.py` 后才结束，避免误杀；
* 先尝试正常结束，10 秒内未退出再强制结束，并清理 PID / 运行状态文件。

### `pack.sh`

* 只打包运行必需的文件：`server.py`、`bookid.py`、`ds2V2.html`、`web/manage.html`、`web/batch.html`、`web/sentence-splitter.js`、`web/chapter-utils.js`、`web/pause-settings.js`、`start.sh`、`stop.sh`、`start.bat`、`stop.bat`、`README.md`；
* 不打包 `tests/`、`data/`、`run/`、`logs/`、`__pycache__/`、虚拟环境和 `.DS_Store`；
* 默认输出 `dist/ebook-library-<时间戳>.zip`，包内是单层 `ebook-library/` 目录：macOS / Linux 解压后执行 `./start.sh`，Windows 解压后执行 `start.bat`；
* 保留 `start.sh` / `stop.sh` 的可执行位；打包前检查必要文件，打包后校验没有混入测试/数据/日志目录；
* 参数：`-o/--output <文件>` 指定输出位置，`--name <目录名>` 指定包内顶层目录名；
* 新机器上首次启动会自动创建空的 `data/`，不需要随包分发数据。

---

## 8. 安全说明

* 默认监听 `0.0.0.0`（所有网卡），同一局域网里的设备可以直接打开管理页 / 阅读器和全部 API，
  包括 AI 音色朗读数据的浏览与下载接口。这是为了"手机、平板、另一台电脑都能听/看/下载"。
* 服务**没有登录鉴权**：任何能访问这台机器 8000 端口的人都能读写书库数据。
  **只建议在可信的家庭/办公网络使用**；公共网络（咖啡馆、酒店、公司访客网）请用
  `./start.sh --host 127.0.0.1` 收回本机，或放到有鉴权的反向代理后面。
* 路由器如果开了"访客网络/AP 隔离"，设备之间互相访问会被拦；关掉或换主网络即可。
* 朗读服务（novel-tts）同样默认监听 `0.0.0.0`，并自带 Windows 防火墙放行逻辑；
  如果另一台设备连不上 8787，先在管理页「朗读服务 → 测试连接」，再检查防火墙/安全软件。
* 「打开文件夹」会在运行服务的机器上调用 `open`（macOS）/ `xdg-open`（Linux）/ `explorer`（Windows），只对已登记的书目路径或数据目录操作。
* 导入 ZIP 时会做路径穿越检查、文件数量和总大小限制；仍建议只导入自己导出的包。
* 删除书目只删除 JSON 记录，不删除电子书/朗读数据文件。

---

## 9. 常见问题

**Q：阅读器显示“服务未连接”，但书库正常？**  
书库服务不是朗读服务。阅读器里的朗读服务地址应填 novel-tts 的地址（默认 `http://127.0.0.1:8787`）。可在管理页「朗读服务」里添加并测试；书库的书仍然可以从欢迎页书架打开，登记的朗读数据也能直接播放。

**Q：朗读服务在另一台机器 / 局域网，地址怎么写？**  
在管理页新增 `http://192.168.1.23:8787` 并设为默认。朗读服务（novel-tts）默认监听 `0.0.0.0`，
管理页会由书库服务端代理探测/读取（不受浏览器 CORS 限制）；如果连不上，先「测试连接」，
再检查对方防火墙有没有放行 8787。书库页只负责保存地址和发起请求。

**Q：手机 / 平板能打开管理页和阅读器吗？**  
可以。书库默认监听 `0.0.0.0`，用启动日志里的「局域网：http://192.168.x.x:8000/」打开即可；
管理页顶部也会显示这个地址。不要用 `localhost` / `127.0.0.1`（那是设备自己）。
如果打不开，先确认两台设备在同一网段、路由器没开访客隔离，再检查本机防火墙。

**Q：改了默认服务，阅读器还是旧地址？**  
阅读器启动时优先使用书库里的默认服务；如果浏览器 URL 带了 `?api=` 参数会优先用 URL 参数。清掉 `?api=` 或刷新页面即可。

**Q：换电脑后书能打开但音频不播放？**  
如果 `library.json` 里保存的是绝对路径，换机器后路径可能不存在。把书和 `.readaloud` 放到 `data/` 下（相对路径）再导入/迁移，或者在新机器用管理页「编辑」改成新路径。

**Q：明明有朗读数据，音色下拉却显示「（未找到朗读数据）」？**  
先确认这份 `.readaloud` 目录里有 `index.json` 或 `c0000-000.json`，并且分段 JSON 里记录了 `voice_id`/`voice_name`。
如果当前章节正好没有数据（比如整本只生成了一部分），阅读器会尝试用整本书的数据音色兜底；
整本都找不到音色信息时才会显示这个提示。把朗读数据目录登记到书库后，移动/刷新页面会重新识别。

**Q：怎么把外部电子书和朗读数据都收进项目？**  
管理页每本书卡片上的「移动到项目」会真实移动文件到 `data/books/` 与 `data/readaloud/`，
并更新 `library.json`；也可以在新增/编辑时直接把路径写成 `books/...`、`readaloud/...`。

**Q：端口 8000 被占用怎么办？**  
`./start.sh --port 8123`，然后访问 `http://127.0.0.1:8123/`。管理页里的接口都是同源相对路径，不需要改代码。

**Q：数据怎么备份？**  
直接复制 `data/` 目录；或在管理页导出 ZIP。`data/*.json.bak` 是每次写入前的自动备份。

**Q：如何完全重置？**  
停止服务后删除 `data/`，再启动会重新生成空的 `library.json` / `services.json` / `progress.json` / `bookmarks.json` / `settings.json`。

---

## 10. 开发与验证

除「压缩本机历史朗读数据」可选使用的 ffmpeg（PATH 或 `imageio-ffmpeg`）外，
服务只依赖 Python 3 标准库（已在 Python 3.11 验证）；Windows 需要 Python 3.8+。

```bash
python3 -m py_compile server.py bookid.py
node --check <(sed -n '/<script>/,/<\/script>/p' web/manage.html | sed '1d;$d')

# 单元测试 + 与阅读器 JS 对拍（有 node 时自动跑）
python3 -m unittest discover -s tests -v

# 端到端：真实启动 novel-tts（mock 引擎）和书库，跑 按 md5 发现 → 确认合成 → 多音色下载
python3 -m unittest tests.test_integration -v
```

> 端到端测试默认从 `NOVEL_TTS_PROJECT`（缺省 `F:\code\voice_project`）找朗读服务项目；
> 找不到、或没装 `fastapi/uvicorn` 时会自动跳过。

健康检查与基本 API：

```bash
curl http://127.0.0.1:8000/api/health
curl http://127.0.0.1:8000/api/library/state | python3 -m json.tool
```

阅读器与朗读数据：

```bash
BID=$(curl -s http://127.0.0.1:8000/api/library/books | python3 -c 'import sys,json;print(json.load(sys.stdin)["books"][0]["id"])')
curl -s "http://127.0.0.1:8000/api/library/books/$BID/readaloud/index.json" | python3 -m json.tool
curl -s -H 'Range: bytes=0-99' -D - -o /dev/null "http://127.0.0.1:8000/api/library/books/$BID/readaloud/c0000-000.wav"
```

---

## 11. 版本

* `1.6.0`（2026-12-15）
  * 管理页书籍卡片「本地朗读数据总大小」右边新增「压缩历史数据…」：选择 Opus / M4A / MP3 / FLAC / WAV，
    本机 ffmpeg 逐块转码，同步更新 manifest 与 `index.json`，已符合格式时不创建任务、不改文件
  * 压缩任务复用后台任务进度条；支持部分块已符合时只转换其余块，并清理同名旧格式残留
  * 压缩只能向更小的格式进行：已更小的块保留，不会反向转成更高码率；不可压缩的目标格式在下拉框禁用
  * 新增 `GET .../readaloud/compact/preview`、`POST .../readaloud/compact`
  * 阅读器「压缩历史数据…」不再因为当前生成类型已符合而置灰：点击先弹出格式选择，
    历史数据已经符合所选类型时提示并不执行
  * 没有系统 ffmpeg 时自动使用 `imageio-ffmpeg` 自带二进制；也可用 `EBOOK_FFMPEG` 指定

* `1.5.0`（2026-12-14）
  * 默认监听 `0.0.0.0`：同路由器的手机 / 平板 / 其它电脑可直接打开管理页、阅读器和全部接口
  * 加入书架时立即计算内容 md5 并在卡片显示；老数据由后台线程补算，页面首屏限时补一部分
  * 电子书文件暂时不可访问时，从 `library.json` 缓存或本地 `index.json` 恢复 md5，多音色对话框不再整页失败
  * 「朗读服务」新增「查看」：浏览服务端书籍 / AI 音色 / 章节，按章节 md5 对齐后可下载
  * 多音色对话框改为左右两列、列表内部滚动、底栏固定；卡片显示后台任务进度条
  * 新增 `GET /api/library/sync/active`、`GET /api/library/services/<id>/browse` 等接口

* `1.4.0`（2026-12-14）
  * 新增 `bookid.py`：与阅读器逐字节一致的分章/分句，计算电子书 / 章节 / 句子三级 md5
  * 管理页新增「多音色朗读」：按 `book_md5 → file_md5/text_md5 → 章节 md5` 关联服务端语料
  * 支持一次下载多个 AI 音色；服务端缺数据的音色会弹窗确认，确认后自动合成并下载
  * 新增 `GET .../identity`、`GET .../readaloud/corpora`、`POST .../readaloud/voices/sync`
  * 同步索引记录 `book_md5 / file_md5 / text_md5 / variant_id` 与章节 md5；跨版本章节按 md5 对齐落盘
  * 书籍卡片在算过内容 md5 后显示 `book_md5`（打开「多音色朗读」或首次计算后）
  * 新增 `tests/`（单元、与阅读器 JS 对拍、端到端）

* `1.3.0`（2026-12-14）
  * 同一本书/同一章支持多个 AI 音色朗读语料：`voices/<音色>/` 独立目录，互不覆盖
  * 新增 `/readaloud/voices` 和 `?voice=<key>` 索引/音频接口
  * 阅读器音色下拉列出全部本地音色，选中即切换对应语料；本章缺该音色时不混播其它音色
  * 同步/重新同步按服务端音色写入独立目录，只对目标音色执行删除和更新
  * 新增 `pack.sh`：打包运行所需项目文件（不含数据、日志和环境）

* `1.2.0`（2026-12-14）
  * 管理页新增「同步朗读」和「重新同步」：从朗读服务端补缺、删除后重下，支持选择服务端/服务端书籍/章节
  * 服务端新增同步预览、后台同步任务、进度查询与取消接口
  * 同步支持 wav / opus / ogg / mp3 / m4a / flac，按服务端实际格式落盘并维护 `index.json`

* `1.1.0`（2026-12-14）
  * 音色下拉：有朗读数据的音色（本地/远程）优先并默认选中；整本都找不到音色数据时显示「（未找到朗读数据）」
  * 管理页新增「移动到项目」：把电子书和 `.readaloud` 真实移动到 `data/` 下并更新路径
  * 朗读条/预生成面板会区分「当前朗读数据」与「书库朗读数据」，并提示当前章节是否缺少该音色

* `1.0.0`（2026-12-14）
  * 初始版本：Python 书库服务、管理页、启动/停止脚本
  * JSON 持久化：书架、朗读数据路径、朗读服务列表、阅读进度
  * 阅读器集成：书库书架、默认服务、进度同步、朗读数据直读
  * ZIP 导出/导入、目录扫描、上传 TXT、打开数据文件夹
