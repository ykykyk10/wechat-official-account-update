#!/usr/bin/env python3
"""
Cover image generator — compatibility wrapper for the old scripts/ entry point.
All logic lives in src/cover_generator.py.

Usage:
    from scripts.cover_generator import generate_cover  # re-export
    python3 scripts/cover_generator.py                   # direct run
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.cover_generator import (  # noqa: E402, F401 — re-export for backward compat
    cleanup_cover,
    cleanup_old_covers,
    generate_cover,
)
