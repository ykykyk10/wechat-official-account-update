#!/usr/bin/env python3
"""
Publish entry point — runs the full WeChat article publish workflow.

Usage:
    python scripts/publish.py                        # headless (Docker/Xvfb)
    python scripts/publish.py --headful              # visible browser (dev)

Dependencies: playwright, playwright-stealth, Pillow, requests
"""
import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.config import ensure_dirs, setup_logging
from src.wechat_publisher import publish

logger = setup_logging("publish")


def main() -> None:
    parser = argparse.ArgumentParser(description="WeChat MP article publisher")
    parser.add_argument(
        "--headful",
        action="store_true",
        help="Run with visible browser (X11/Xephyr), no --ozone-platform=x11",
    )
    parser.add_argument(
        "--cover-only",
        action="store_true",
        help="Only generate cover image, log diagnostics, then exit",
    )
    args = parser.parse_args()

    ensure_dirs()
    success = asyncio.run(publish(headful=args.headful, cover_only=args.cover_only))

    if success:
        logger.info("✅ Publish completed successfully.")
        sys.exit(0)
    else:
        logger.error("❌ Publish failed.")
        sys.exit(1)


if __name__ == "__main__":
    main()
