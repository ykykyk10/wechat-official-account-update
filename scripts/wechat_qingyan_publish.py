#!/usr/bin/env python3
"""
微信公众号发布脚本（兼容入口）
所有逻辑已迁移至 src/wechat_publisher.py

保留此入口以保持与旧命令和 Docker 配置的兼容性。
"""
import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.config import ensure_dirs
from src.wechat_publisher import publish


def main() -> None:
    parser = argparse.ArgumentParser(description="WeChat MP article publisher")
    parser.add_argument(
        "--headful",
        action="store_true",
        help="Run with visible browser (X11/Xephyr)",
    )
    parser.add_argument(
        "--auto-publish",
        action="store_true",
        help="Ignored (legacy flag), draft-only mode",
    )
    args = parser.parse_args()

    ensure_dirs()
    success = asyncio.run(publish(headful=args.headful))
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
