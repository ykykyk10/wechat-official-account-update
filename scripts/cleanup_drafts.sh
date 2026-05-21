#!/bin/bash
# Batch cleanup WeChat MP drafts
# Usage: bash scripts/cleanup_drafts.sh [--dry-run] [--max N] [--keep N] [--after YYYY-MM-DD] [--confirm] [--headful]

cd "$(dirname "$0")/.."
exec docker compose run --rm wechat-publisher python3 /app/scripts/cleanup_drafts.py "$@"
