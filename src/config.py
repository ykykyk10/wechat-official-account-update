"""Unified project configuration loader.

Load priority: environment variable > config.json > default value
BASE_DIR auto-detection: Docker container (/app) vs host machine.
"""

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any


def _detect_base_dir() -> str:
    """Detect the project root directory.

    Docker container: /app (identified by /app/scripts existence)
    Host machine: parent directory of the src/ package
    """
    if os.path.isdir("/app/scripts"):
        return "/app"
    return str(Path(__file__).resolve().parent.parent)


# ── Base paths (auto-detected) ──────────────────────────────────────
BASE_DIR = _detect_base_dir()

AUTH_DIR = os.path.join(BASE_DIR, "auth")
AUTH_DATA_PATH = os.path.join(AUTH_DIR, "mp_weixin_auth.json")
PUBLISHED_LOG = os.path.join(AUTH_DIR, "published.json")
COVERS_DIR = os.path.join(AUTH_DIR, "covers")
OUTPUT_DIR = os.path.join(BASE_DIR, "qingyan_output")
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")


# ── Config cache ────────────────────────────────────────────────────
_config_cache: dict[str, Any] | None = None


def _load_config_file() -> dict[str, Any]:
    """Load config.json from project root. Returns {} on failure."""
    config_path = os.path.join(BASE_DIR, "config.json")
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        logging.getLogger("config").warning("config.json not found at %s", config_path)
        return {}
    except json.JSONDecodeError as e:
        logging.getLogger("config").error("config.json parse error: %s", e)
        return {}


def load_config() -> dict[str, Any]:
    """Get the full config dict (cached after first load)."""
    global _config_cache
    if _config_cache is None:
        _config_cache = _load_config_file()
    return _config_cache


def get(key: str, default: Any = None) -> Any:
    """Get a configuration value.

    Priority: environment variable (uppercase key) → config.json key → default.
    """
    env_key = key.upper()
    if env_key in os.environ:
        return os.environ[env_key]
    return load_config().get(key, default)


# ── Backward compatibility: override OUTPUT_DIR from config.json ────
_cfg_output = load_config().get("OUTPUT_DIR")
if _cfg_output and os.path.isdir(_cfg_output):
    OUTPUT_DIR = _cfg_output

# ── Author name for original article declaration ────────────────────
AUTHOR_NAME: str = get("AUTHOR_NAME", "铁拳无敌孙南山")

# ── Collection (article tag) name ────────────────────────────────────
COLLECTION_NAME: str = get("COLLECTION_NAME", "雅思英文文章")

# ── AI / Cover generation ───────────────────────────────────────────
ZHIPU_API_KEY: str = get("ZHIPU_API_KEY", "")
GEMINI_API_KEY: str = get("GEMINI_API_KEY", "")

# ── Prompt generation (OpenAI-compatible / Anthropic / Gemini) ───────
PROMPT_API_BASE_URL: str = get("PROMPT_API_BASE_URL", "")
PROMPT_API_KEY: str = get("PROMPT_API_KEY", "")
PROMPT_MODEL: str = get("PROMPT_MODEL", "gpt-4o-mini")
PROMPT_PROVIDER: str = get("PROMPT_PROVIDER", "")

# ── Cover image generation (OpenAI-compatible / CogView) ─────────────
COVER_API_BASE_URL: str = get("COVER_API_BASE_URL", "")
COVER_API_KEY: str = get("COVER_API_KEY", "")
COVER_MODEL: str = get("COVER_MODEL", "dall-e-3")
COVER_SIZE: str = get("COVER_SIZE", "1792x1024")

# ── SMTP for email sending (login QR code, notifications) ────────────
SMTP_SERVER: str = get("SMTP_SERVER", "")
SMTP_PORT: str = get("SMTP_PORT", "465")


# ── Directory assurance ─────────────────────────────────────────────
def ensure_dirs() -> None:
    """Create all required directories if they don't exist."""
    for d in (AUTH_DIR, OUTPUT_DIR, COVERS_DIR):
        os.makedirs(d, exist_ok=True)


# ── Logging helper ──────────────────────────────────────────────────
_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(name: str, level: int = logging.INFO) -> logging.Logger:
    """Create a logger with consistent format.

    Usage:
        logger = setup_logging("my_module")
        logger.info("message")
    """
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_LOG_DATE_FORMAT))
        logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return logger
