#!/usr/bin/env bash
# 启动 ebook-library（后台运行）
#
# 用法：
#   ./start.sh                     # 0.0.0.0:8000，数据目录 ./data
#   ./start.sh --port 8123         # 换端口
#   ./start.sh --host 0.0.0.0      # 局域网可访问（注意安全）
#   ./start.sh --data-dir ~/Books  # 换数据目录
#   ./start.sh --open              # 启动后打开管理页
#
# 也可以用环境变量：HOST / PORT / DATA_DIR / PYTHON / LOG_LEVEL

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8000}"
DATA_DIR="${DATA_DIR:-$ROOT/data}"
PYTHON="${PYTHON:-python3}"
LOG_LEVEL="${LOG_LEVEL:-INFO}"
OPEN_BROWSER=0
EXTRA_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port)
      PORT="${2:?--port 需要参数}"; shift 2 ;;
    --port=*)
      PORT="${1#*=}"; shift ;;
    --host)
      HOST="${2:?--host 需要参数}"; shift 2 ;;
    --host=*)
      HOST="${1#*=}"; shift ;;
    --data-dir)
      DATA_DIR="${2:?--data-dir 需要参数}"; shift 2 ;;
    --data-dir=*)
      DATA_DIR="${1#*=}"; shift ;;
    --open)
      OPEN_BROWSER=1; shift ;;
    --foreground)
      FOREGROUND=1; shift ;;
    -h|--help)
      sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *)
      EXTRA_ARGS+=("$1"); shift ;;
  esac
done

FOREGROUND="${FOREGROUND:-0}"
PID_FILE="$ROOT/run/server.pid"
LOG_FILE="$ROOT/logs/server.log"

if ! command -v "$PYTHON" >/dev/null 2>&1; then
  echo "找不到 Python：$PYTHON"
  echo "可以用 PYTHON=/path/to/python3 ./start.sh 指定。"
  exit 1
fi

mkdir -p "$ROOT/run" "$ROOT/logs" "$DATA_DIR"

# 已有实例？
if [[ -f "$PID_FILE" ]]; then
  OLD_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$OLD_PID" ]] && kill -0 "$OLD_PID" 2>/dev/null; then
    OLD_CMD="$(ps -p "$OLD_PID" -o command= 2>/dev/null || true)"
    if [[ -z "$OLD_CMD" || "$OLD_CMD" == *"server.py"* ]]; then
      echo "书库服务已经在运行（PID ${OLD_PID}）。"
      echo "  阅读器：  http://127.0.0.1:$PORT/"
      echo "  书库管理：http://127.0.0.1:$PORT/manage"
      echo "如需重启：./stop.sh && ./start.sh"
      exit 0
    fi
  fi
  rm -f "$PID_FILE"
fi

# 端口占用检查（127.0.0.1；监听 0.0.0.0 时也能发现冲突）
if "$PYTHON" - "$PORT" <<'PY'
import socket, sys
port = int(sys.argv[1])
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.settimeout(0.35)
try:
    ok = s.connect_ex(("127.0.0.1", port)) == 0
finally:
    s.close()
sys.exit(0 if ok else 1)
PY
then
  echo "端口 $PORT 已被占用。"
  echo "可以换一个端口：./start.sh --port 8123"
  echo "或者查看占用：lsof -nP -iTCP:$PORT -sTCP:LISTEN"
  exit 1
fi

echo "===== start $(date '+%Y-%m-%d %H:%M:%S') =====" >> "$LOG_FILE"
SERVER_ARGS=(--host "$HOST" --port "$PORT" --data-dir "$DATA_DIR" --log-level "$LOG_LEVEL")
if [[ "$OPEN_BROWSER" == "1" ]]; then
  SERVER_ARGS+=(--open)
fi
if [[ ${#EXTRA_ARGS[@]} -gt 0 ]]; then
  SERVER_ARGS+=("${EXTRA_ARGS[@]}")
fi

if [[ "$FOREGROUND" == "1" ]]; then
  echo "前台运行：http://127.0.0.1:$PORT/"
  exec "$PYTHON" "$ROOT/server.py" "${SERVER_ARGS[@]}"
fi

cd "$ROOT"
nohup "$PYTHON" "$ROOT/server.py" "${SERVER_ARGS[@]}" >> "$LOG_FILE" 2>&1 &
PID=$!
printf '%s\n' "$PID" > "$PID_FILE"

# 等健康检查
HEALTH_URL="http://127.0.0.1:$PORT/api/health"
READY=0
for _ in $(seq 1 60); do
  if curl --noproxy '*' -fsS --max-time 1 "$HEALTH_URL" >/dev/null 2>&1; then
    READY=1
    break
  fi
  if ! kill -0 "$PID" 2>/dev/null; then
    break
  fi
  sleep 0.2
done

if [[ "$READY" != "1" ]]; then
  echo "启动失败，最近日志："
  tail -n 30 "$LOG_FILE" 2>/dev/null || true
  if kill -0 "$PID" 2>/dev/null; then
    kill "$PID" 2>/dev/null || true
  fi
  rm -f "$PID_FILE"
  exit 1
fi

DISPLAY_HOST="$HOST"
if [[ "$HOST" == "0.0.0.0" || "$HOST" == "::" || -z "$HOST" ]]; then
  DISPLAY_HOST="127.0.0.1"
fi

echo "书库服务已启动（PID ${PID}）"
echo "  阅读器：   http://$DISPLAY_HOST:$PORT/"
echo "  书库管理： http://$DISPLAY_HOST:$PORT/manage"
echo "  数据目录： $DATA_DIR"
echo "  日志：     $LOG_FILE"
if [[ "$HOST" == "0.0.0.0" || "$HOST" == "::" ]]; then
  LAN_IP="$("$PYTHON" - <<'PY' 2>/dev/null || true
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    s.connect(("8.8.8.8", 80))
    print(s.getsockname()[0])
finally:
    s.close()
PY
)"
  if [[ -n "$LAN_IP" ]]; then
    echo "  局域网：   http://$LAN_IP:$PORT/"
  fi
  echo "  （当前监听所有网卡，请只在可信局域网使用）"
fi
echo "停止服务：./stop.sh"
