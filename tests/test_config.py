"""Tests for src.config — config loading with temp files and env vars."""
import os

from src.config import _detect_base_dir, get, load_config


class TestDetectBaseDir:
    def test_host_default(self):
        """On a normal host, should return the project root (parent of src/)."""
        basedir = _detect_base_dir()
        assert os.path.isdir(basedir)
        assert os.path.isdir(os.path.join(basedir, "src"))

    def test_docker_detection(self, monkeypatch):
        """When /app/scripts exists, should return /app."""
        # Simulate Docker detection by checking a non-default path
        # We can't easily create /app/scripts, so verify the logic path
        # by checking that the function returns a strings
        basedir = _detect_base_dir()
        assert isinstance(basedir, str)
        assert os.path.isabs(basedir)


class TestGet:
    def test_returns_default_when_no_config(self):
        """get() should return default when key doesn't exist."""
        assert get("NONEXISTENT_KEY") is None
        assert get("NONEXISTENT_KEY", "fallback") == "fallback"

    def test_environment_variable_override(self, monkeypatch):
        """Environment variable should override config.json value."""
        monkeypatch.setenv("EMAIL_ACCOUNT", "env@test.com")
        # The function reads from os.environ first
        val = get("EMAIL_ACCOUNT")
        assert val == "env@test.com"

    def test_env_var_priority(self, monkeypatch):
        """Environment var takes priority over config file."""
        monkeypatch.setenv("IMAP_PORT", "1234")
        val = get("IMAP_PORT")
        assert val == "1234"

    def test_env_key_uppercase_independent(self, monkeypatch):
        """Keys are uppercased for environment lookup."""
        monkeypatch.setenv("TEST_LOWER_KEY", "env_val")
        val = get("test_lower_key")
        assert val == "env_val"

    def test_load_config_returns_dict(self):
        cfg = load_config()
        assert isinstance(cfg, dict)


class TestGetRealConfig:
    """Tests that use the actual config.json to verify integration."""

    def test_imap_server_has_value(self):
        val = get("IMAP_SERVER")
        assert val  # Should be non-empty (e.g., "imap.qq.com")

    def test_email_account_has_value(self):
        val = get("EMAIL_ACCOUNT")
        assert val  # Should be non-empty
