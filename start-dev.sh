#!/usr/bin/env bash
# work-maxtech 一键启动脚本（Git Bash 版）
# 后端 8000 / 前端 5173，后台启动，稍后自动打开浏览器；Ctrl+C 停止。

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_PORT=8000
FRONTEND_PORT=5173
URL="http://localhost:${FRONTEND_PORT}"

port_in_use() {
  netstat -ano 2>/dev/null | grep -E "[:.]$1[[:space:]]" | grep -q "LISTENING"
}

PIDS=()
cleanup() {
  for pid in "${PIDS[@]:-}"; do
    [ -n "$pid" ] && kill "$pid" 2>/dev/null || true
  done
}
trap cleanup INT TERM EXIT

echo "============================================================"
echo "  work-maxtech 一键启动（后端 ${BACKEND_PORT} / 前端 ${FRONTEND_PORT}）"
echo "============================================================"
echo

if port_in_use "$BACKEND_PORT"; then
  echo "[后端] 端口 ${BACKEND_PORT} 已被占用，可能已在运行，跳过启动。"
else
  echo "[后端] 端口 ${BACKEND_PORT} 空闲，正在后台启动后端..."
  (cd "$ROOT/backend" && exec uv run uvicorn maxtech_backend.main:app --port "$BACKEND_PORT" --reload) &
  PIDS+=("$!")
fi

if port_in_use "$FRONTEND_PORT"; then
  echo "[前端] 端口 ${FRONTEND_PORT} 已被占用，可能已在运行，跳过启动。"
else
  echo "[前端] 端口 ${FRONTEND_PORT} 空闲，正在后台启动前端..."
  echo "[前端] 检查依赖 (pnpm install)..."
  if ! (cd "$ROOT/frontend" && pnpm install); then
    echo "[前端] pnpm install 失败，已中止启动，请检查上面的错误信息。" >&2
    exit 1
  fi
  (
    cd "$ROOT/frontend" || exit 1
    exec pnpm dev
  ) &
  PIDS+=("$!")
fi

echo
echo "等待几秒后自动打开浏览器：${URL}"
sleep 5
if command -v cmd.exe >/dev/null 2>&1; then
  cmd.exe //c start "" "$URL" >/dev/null 2>&1 || true
elif command -v start >/dev/null 2>&1; then
  start "$URL" >/dev/null 2>&1 || true
fi
echo "已打开浏览器。按 Ctrl+C 停止服务。"
echo

# 有后台服务时保持前台运行，Ctrl+C 时由 cleanup 结束子进程
if [ "${#PIDS[@]}" -gt 0 ]; then
  wait
fi
