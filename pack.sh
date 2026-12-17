#!/usr/bin/env bash
# 打包 ebook-library 运行所需的项目文件（zip）
#
# 只打包运行必需的文件，不包含测试、个人数据、运行状态、日志、缓存和 Python 虚拟环境：
#   server.py  bookid.py  ds2V2.html  web/manage.html
#   start.sh  stop.sh  start.bat  stop.bat  README.md
#
# 用法：
#   ./pack.sh                        # 生成 dist/ebook-library-<时间戳>.zip
#   ./pack.sh -o ~/Desktop/e.zip     # 指定输出文件
#   ./pack.sh --name mybook          # 指定压缩包内的顶层目录名
#
# 解压后：
#   macOS / Linux：进入目录执行 ./start.sh
#   Windows：进入目录双击 start.bat（或执行 start.bat）
# data/、run/、logs/ 会在首次启动时自动创建。

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CALLER_PWD="$PWD"
NAME="ebook-library"
OUT=""

usage() {
  sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -o|--output)
      OUT="${2:?--output 需要参数}"; shift 2 ;;
    --output=*)
      OUT="${1#*=}"; shift ;;
    --name)
      NAME="${2:?--name 需要参数}"; shift 2 ;;
    --name=*)
      NAME="${1#*=}"; shift ;;
    -h|--help)
      usage; exit 0 ;;
    *)
      echo "未知参数：$1" >&2
      echo "用 ./pack.sh --help 查看用法。" >&2
      exit 2 ;;
  esac
done

# 压缩包内的顶层目录名要安全、可读
if [[ ! "$NAME" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  echo "目录名不合法：${NAME}（只允许字母、数字、点、下划线、短横线，且不能以符号开头）" >&2
  exit 2
fi
case "$NAME" in
  data|run|logs|__pycache__|.venv|venv|node_modules)
    echo "目录名不能与运行目录同名：${NAME}" >&2
    exit 2 ;;
esac

# 只打这些文件；需要新增运行文件时改这里
FILES=(
  server.py
  bookid.py
  ds2V2.html
  web/manage.html
  web/batch.html
  web/sentence-splitter.js
  web/chapter-utils.js
  web/pause-settings.js
  start.sh
  stop.sh
  start.bat
  stop.bat
  README.md
)

MISSING=()
for f in "${FILES[@]}"; do
  [[ -f "$ROOT/$f" ]] || MISSING+=("$f")
done
if [[ ${#MISSING[@]} -gt 0 ]]; then
  echo "缺少必要文件，已取消打包：" >&2
  printf '  - %s\n' "${MISSING[@]}" >&2
  exit 1
fi

for tool in zip unzip; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "找不到 ${tool} 命令，无法打包。" >&2
    exit 1
  fi
done

if [[ -z "$OUT" ]]; then
  OUT="$ROOT/dist/ebook-library-$(date '+%Y%m%d-%H%M%S').zip"
elif [[ "$OUT" != /* ]]; then
  OUT="$CALLER_PWD/$OUT"
fi
mkdir -p "$(dirname "$OUT")"

# 先删旧包，避免 zip 把上一次的条目留在包里
rm -f "$OUT"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/ebook-pack.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
STAGE="$TMP/$NAME"
mkdir -p "$STAGE"

for f in "${FILES[@]}"; do
  mkdir -p "$STAGE/$(dirname "$f")"
  cp -p "$ROOT/$f" "$STAGE/$f"
done
# 保证解压后脚本仍可直接执行（zip 会保留可执行位；Windows 不看这个位）
chmod +x "$STAGE/start.sh" "$STAGE/stop.sh" "$STAGE/start.bat" "$STAGE/stop.bat"

( cd "$TMP" && zip -r -X -q "$OUT" "$NAME" -x '*.DS_Store' )

# 兜底检查：包里不应出现测试、数据、运行状态、日志或缓存
if unzip -Z1 "$OUT" | cut -d/ -f2- | grep -Eq '^(tests|data|run|logs|__pycache__|\.venv|venv|node_modules)/'; then
  echo "打包结果里混入了不该发布的目录，已删除：$OUT" >&2
  rm -f "$OUT"
  exit 1
fi

SIZE="$(du -h "$OUT" | awk '{print $1}')"
echo "已生成：${OUT}（${SIZE}）"
echo "包含："
unzip -Z1 "$OUT" | sed 's/^/  /'
echo
echo "macOS / Linux：cd ${NAME} && ./start.sh"
echo "Windows：       cd ${NAME} && start.bat"
