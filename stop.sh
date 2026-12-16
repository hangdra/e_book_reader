#!/usr/bin/env bash
# 停止 ebook-library 服务
#
# 用法：./stop.sh [--port 8000]
# 会综合 run/server.pid、run/server.json、监听端口和本项目 server.py 进程来
# 定位服务（PID 文件丢失或被其它实例覆盖时也能停掉），先发 SIGTERM，
# 10 秒内没退出再 SIGKILL。

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$ROOT/run/server.pid"
STATE_FILE="$ROOT/run/server.json"
PORT="${PORT:-8000}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port)
      PORT="${2:?--port 需要参数}"; shift 2 ;;
    --port=*)
      PORT="${1#*=}"; shift ;;
    -h|--help)
      sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *)
      echo "未知参数：$1（可用 --port <端口>）"
      exit 2 ;;
  esac
done

# 去掉字符串前导空白（空格/制表符）的辅助函数
strip_lead_ws() {
  local s="$1"
  s="${s#"${s%%[![:space:]]*}"}"
  printf '%s' "$s"
}

# server.json 里可能记录了实际启动端口（start.sh 支持 --port）
STATE_PORT=""
STATE_PID=""
if [[ -f "$STATE_FILE" ]]; then
  STATE_PORT="$(sed -n 's/.*"port"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$STATE_FILE" 2>/dev/null | head -n 1 || true)"
  STATE_PID="$(sed -n 's/.*"pid"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$STATE_FILE" 2>/dev/null | head -n 1 || true)"
fi

cwd_of() {
  lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -n 1 || true
}

is_project_server() {
  local pid="$1" cmd="" cwd="" exe=""
  case "$pid" in ''|*[!0-9]*) return 1 ;; esac
  kill -0 "$pid" 2>/dev/null || return 1

  cmd="$(ps -p "$pid" -o command= 2>/dev/null || true)"
  # 修复：macOS 的 BSD ps 输出 command 字段带前导空格（右对齐），
  # 不处理会让下面的 exe 为空而误判为非本项目服务。
  cmd="$(strip_lead_ws "$cmd")"
  if [[ -n "$cmd" ]]; then
    exe="${cmd%% *}"
    exe="${exe##*/}"
    case "$exe" in
      python*|py|py3*) ;;
      *) return 1 ;;
    esac
    [[ "$cmd" == *"server.py"* ]] || return 1
    if [[ "$cmd" == *"$ROOT/server.py"* ]]; then
      return 0
    fi
    # 相对路径启动（如 python3 server.py）：用工作目录确认是本项目
    cwd="$(cwd_of "$pid")"
    [[ "$cwd" == "$ROOT" ]]
    return
  fi

  # ps 不可用（受限环境）时退回 lsof：工作目录必须是本项目，且进程是 Python
  cwd="$(cwd_of "$pid")"
  [[ "$cwd" == "$ROOT" ]] || return 1
  exe="$(lsof -a -p "$pid" -d txt -Fn 2>/dev/null | sed -n 's/^n//p' | head -n 1 || true)"
  exe="${exe##*/}"
  case "$exe" in
    python*|py|py3*) return 0 ;;
    *) return 1 ;;
  esac
}

PIDS=" "
add_pid() {
  local pid="$1"
  [[ -n "$pid" ]] || return 0
  if [[ "$PIDS" != *" $pid "* ]]; then
    PIDS="$PIDS$pid "
  fi
}

# 1) PID 文件
if [[ -f "$PID_FILE" ]]; then
  FILE_PID="$(tr -d '[:space:]' < "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$FILE_PID" ]] && is_project_server "$FILE_PID"; then
    add_pid "$FILE_PID"
  fi
fi

# 2) 运行状态文件
if [[ -n "$STATE_PID" ]] && is_project_server "$STATE_PID"; then
  add_pid "$STATE_PID"
fi

# 3) 当前端口（以及状态文件里记录的端口）上的监听进程
for p in "$PORT" "$STATE_PORT"; do
  [[ -n "$p" ]] || continue
  while IFS= read -r pid; do
    [[ -n "$pid" ]] || continue
    if is_project_server "$pid"; then
      add_pid "$pid"
    fi
  done < <(lsof -nP -t -iTCP:"$p" -sTCP:LISTEN 2>/dev/null || true)
done

# 4) 本项目所有 server.py 进程（覆盖前台启动、换了端口、PID 文件丢失等情况）
while IFS= read -r line; do
  # 修复：macOS 的 `ps -axo pid=,command=` 每行可能带前导空格，
  # 不处理会让下面 `pid="${line%% *}"` 得到空串，整段兜底逻辑被跳过。
  line="$(strip_lead_ws "$line")"
  [[ -n "$line" ]] || continue
  pid="${line%% *}"
  cmd="${line#* }"
  cmd="$(strip_lead_ws "$cmd")"
  [[ -n "$pid" ]] || continue
  case "$cmd" in
    *server.py*) ;;
    *) continue ;;
  esac
  if [[ "$cmd" == *"$ROOT/server.py"* ]]; then
    if is_project_server "$pid"; then
      add_pid "$pid"
    fi
  else
    cwd="$(cwd_of "$pid")"
    if [[ "$cwd" == "$ROOT" ]] && is_project_server "$pid"; then
      add_pid "$pid"
    fi
  fi
done < <(ps -axo pid=,command= 2>/dev/null || true)

TARGETS="${PIDS# }"
TARGETS="${TARGETS% }"

if [[ -z "$TARGETS" ]]; then
  if [[ -f "$PID_FILE" ]]; then
    FILE_PID="$(tr -d '[:space:]' < "$PID_FILE" 2>/dev/null || true)"
    if [[ -n "$FILE_PID" ]] && kill -0 "$FILE_PID" 2>/dev/null; then
      echo "PID 文件里的进程 ${FILE_PID} 不是本项目服务，未执行停止。"
      echo "如确认要清理，请手动删除 ${PID_FILE}。"
      exit 1
    fi
  fi
  echo "没有发现正在运行的书库服务。"
  rm -f "$PID_FILE" "$STATE_FILE" 2>/dev/null || true
  exit 0
fi

echo "正在停止书库服务（PID ${TARGETS// /、}）…"
for pid in $TARGETS; do
  kill -TERM "$pid" 2>/dev/null || true
done

alive_pids() {
  local out="" pid
  for pid in "$@"; do
    if kill -0 "$pid" 2>/dev/null; then
      out="$out $pid"
    fi
  done
  printf '%s' "${out# }"
}

ALIVE=""
for _ in $(seq 1 50); do
  ALIVE="$(alive_pids $TARGETS)"
  if [[ -z "$ALIVE" ]]; then
    break
  fi
  sleep 0.2
done

if [[ -n "$ALIVE" ]]; then
  echo "10 秒内没有退出，发送 SIGKILL：${ALIVE}"
  for pid in $ALIVE; do
    kill -KILL "$pid" 2>/dev/null || true
  done
  for _ in $(seq 1 10); do
    ALIVE="$(alive_pids $TARGETS)"
    if [[ -z "$ALIVE" ]]; then
      break
    fi
    sleep 0.2
  done
fi

if [[ -n "$ALIVE" ]]; then
  echo "无法停止进程：${ALIVE}"
  echo "请检查是否有权限结束这些进程，或手动执行：kill -9 ${ALIVE}"
  exit 1
fi

rm -f "$PID_FILE" "$STATE_FILE"
echo "已停止。"