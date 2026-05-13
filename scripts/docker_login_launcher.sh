#!/bin/bash
# 1. 运行容器执行登录脚本
# 挂载脚本目录、认证目录和内容目录
docker run --rm \
  -v "$HOME/claude_workspace/wechat_publish/scripts":/app/scripts \
  -v "$HOME/claude_workspace/wechat_publish/auth":/app/auth \
  -e AUTH_DIR=/app/auth \
  playwright-docker-publisher:latest \
  python3 /app/scripts/wechat_auth_capture.py

