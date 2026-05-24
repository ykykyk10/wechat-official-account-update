#!/bin/bash
# Batch cleanup WeChat MP drafts
# Usage: bash scripts/cleanup_drafts.sh [--dry-run] [--max N] [--keep N] [--after YYYY-MM-DD] [--confirm] [--headful]

cd "$(dirname "$0")/.."

# 兜底杀进程：先启动，与 timeout 并发执行；-9 (SIGKILL) 绕过 SIGTERM 忽略
(sleep 310; pkill -9 -f "docker compose.*cleanup_drafts" 2>/dev/null) &
KILLER_PID=$!

# --kill-after=30: 先 SIGTERM，30 秒后 SIGKILL，防止进程忽略 SIGTERM 导致 timeout 自身挂起
timeout --kill-after=30 300 docker compose run --rm wechat-publisher python3 /app/scripts/cleanup_drafts.py "$@"
EXIT_CODE=$?

# 清理兜底杀进程
kill $KILLER_PID 2>/dev/null || true

# 清理孤儿容器：timeout 可能杀死 docker compose run 但未执行 --rm
docker compose rm -f -s wechat-publisher 2>/dev/null || true

exit $EXIT_CODE
