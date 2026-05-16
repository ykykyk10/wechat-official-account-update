#!/bin/bash
# 清言日报发布包装脚本
# 成功→静默退出(空输出=不通知)
# 失败→输出错误详情(非空输出=发送通知到飞书)

WORKDIR="$HOME/claude_workspace/wechat_publish"
cd "$WORKDIR" || {
    echo "清言日报发布失败 — 无法进入工作目录: $WORKDIR"
    exit 1
}

OUTPUT=$(sudo docker compose run --rm wechat-publisher python3 /app/scripts/wechat_qingyan_publish.py --headful 2>&1)
EXIT_CODE=$?
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

if [ $EXIT_CODE -eq 0 ]; then
    # 成功—完全静默，不发送任何通知
    exit 0
else
    # 失败—输出错误信息，触发通知
    echo "清言日报发布失败 — $TIMESTAMP"
    echo ""
    echo "退出码: $EXIT_CODE"
    echo ""
    echo "--- 运行输出 ---"
    echo "$OUTPUT"
    exit $EXIT_CODE
fi
