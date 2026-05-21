"""Shared fixtures for wechat_publish tests."""
import json
import tempfile
from collections.abc import Generator
from pathlib import Path

import pytest


@pytest.fixture
def temp_dir() -> Generator[Path, None, None]:
    """Provide a temporary directory, cleaned up after the test."""
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


@pytest.fixture
def temp_config(temp_dir: Path) -> Generator[Path, None, None]:
    """Create a temporary config.json with test values."""
    cfg = {
        "EMAIL_ACCOUNT": "test@qq.com",
        "EMAIL_PASSWORD": "test_password",
        "IMAP_SERVER": "imap.test.com",
        "IMAP_PORT": 993,
        "QINGYAN_FOLDER": "INBOX",
    }
    path = temp_dir / "config.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    yield path


@pytest.fixture
def mock_env_zhipu_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set a dummy ZHIPU_API_KEY in environment."""
    monkeypatch.setenv("ZHIPU_API_KEY", "test_key_12345")
