#!/bin/bash
# 清言日报发布包装脚本 (v2 — workspace-dev)
# 任务驱动模式：可被 cron job 或开发管线调用
#
# 成功 → 静默退出(空输出=不通知)
# 失败 → 输出错误详情(非空输出=触发通知/告警)
#
# 用法:
#   bash scripts/publish_wrapper.sh                    # 默认（Docker headless）
#   bash scripts/publish_wrapper.sh --headful          # 本地开发/调试
#   bash scripts/publish_wrapper.sh --cover-only       # 仅测试封面生成
#
# Cron job 集成（no_agent watchdog 模式）:
#   cronjob action=create \
#     script=scripts/publish_wrapper.sh \
#     schedule="every 24h" \
#     no_agent=True

set -euo pipefail

# 项目根目录（脚本放在 scripts/ 下，所以取上一级）
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKDIR="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$WORKDIR" || {
    echo "清言日报发布失败 — 无法进入工作目录: $WORKDIR"
    exit 1
}

# 默认参数（Docker headless）
EXTRA_ARGS=""

# 解析参数
while [[ $# -gt 0 ]]; do
    case "$1" in
        --headful|--cover-only)
            EXTRA_ARGS="$EXTRA_ARGS $1"
            shift
            ;;
        --docker-args)
            DOCKER_ARGS="$2"
            shift 2
            ;;
        *)
            echo "未知参数: $1"
            echo "用法: $(basename "$0") [--headful] [--cover-only] [--docker-args \"...\"]"
            exit 1
            ;;
    esac
done

TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

# 兜底杀进程：timeout 未能终止时强杀整个 docker-compose 进程树
# 用 -9 (SIGKILL) 确保进程无法忽略
(sleep 310; sudo pkill -9 -f "docker compose.*publish\\.py" 2>/dev/null) &
KILLER_PID=$!

set +e  # 临时关闭 -e，允许 timeout 非零退出不终止脚本
# --kill-after=30: 先 SIGTERM，30s 后 SIGKILL，防止进程忽略 SIGTERM
OUTPUT=$(sudo timeout --kill-after=30 300 docker compose run --rm ${DOCKER_ARGS:-} wechat-publisher \
    python3 /app/scripts/publish.py $EXTRA_ARGS 2>&1)
EXIT_CODE=$?
set -e

# 清理兜底杀进程
kill $KILLER_PID 2>/dev/null || true

# 清理孤儿容器：timeout 可能杀死 docker compose run 但未执行 --rm
sudo docker compose rm -f -s wechat-publisher 2>/dev/null || true

if [ $EXIT_CODE -eq 0 ]; then
    # 成功 — 完全静默，不发送任何通知
    # （配合 cron job no_agent=True，空输出 = 静默）
    exit 0
else
    # 失败 — 输出错误信息，触发通知
    echo "清言日报发布失败 — $TIMESTAMP"
    echo ""
    echo "退出码: $EXIT_CODE"
    echo ""
    echo "--- 运行输出 ---"
    echo "$OUTPUT"
    exit $EXIT_CODE
fi
