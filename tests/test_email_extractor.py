"""Tests for src.email_extractor — with mocked IMAP connections."""
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from src.email_extractor import (
    decode_subject,
    extract_latest_qingyan,
    fallback_to_local_file,
    save_output,
)


class TestDecodeSubject:
    def test_plain_ascii_subject(self):
        assert decode_subject("Test Subject") == "Test Subject"

    def test_none_subject_returns_empty(self):
        assert decode_subject(None) == ""

    def test_empty_string(self):
        assert decode_subject("") == ""


class TestExtractLatestQingyan:
    def test_no_credentials_returns_error(self, monkeypatch):
        monkeypatch.setattr("src.email_extractor.EMAIL_ACCOUNT", "")
        monkeypatch.setattr("src.email_extractor.EMAIL_PASSWORD", "")
        monkeypatch.setattr("src.email_extractor.QINGYAN_FOLDER", "")
        result = extract_latest_qingyan()
        assert result["success"] is False
        assert "Missing email config" in result["error"]

    def test_returns_dict_with_expected_keys(self, monkeypatch):
        # Set valid-looking config but mock IMAP to fail
        monkeypatch.setattr("src.email_extractor.EMAIL_ACCOUNT", "test@qq.com")
        monkeypatch.setattr("src.email_extractor.EMAIL_PASSWORD", "password")
        monkeypatch.setattr("src.email_extractor.QINGYAN_FOLDER", "INBOX")

        with patch("src.email_extractor.imaplib.IMAP4_SSL") as mock_imap:
            mock_imap.side_effect = ConnectionError("No network")
            result = extract_latest_qingyan()
        assert isinstance(result, dict)
        assert "success" in result
        assert "error" in result or result["success"]

    def test_imap_connection_error_returns_error(self, monkeypatch):
        monkeypatch.setattr("src.email_extractor.EMAIL_ACCOUNT", "test@qq.com")
        monkeypatch.setattr("src.email_extractor.EMAIL_PASSWORD", "password")
        monkeypatch.setattr("src.email_extractor.QINGYAN_FOLDER", "INBOX")

        with patch("src.email_extractor.imaplib.IMAP4_SSL") as mock_imap:
            mock_imap.side_effect = Exception("IMAP error")
            result = extract_latest_qingyan()
            assert result["success"] is False
            assert result["error"]


class TestSaveOutput:
    def test_saves_txt_and_html_files(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr("src.email_extractor.OUTPUT_DIR", str(tmp_path))
        data = {
            "subject": "【清言日报】测试 2025-03-15",
            "date": "Sat, 15 Mar 2025 10:00:00 +0800",
            "content_text": "测试内容",
            "content": "<p>测试内容</p>",
        }
        result_path = save_output(data)
        assert os.path.isfile(result_path)
        assert result_path.endswith(".txt")
        # Verify .html was also created
        html_path = result_path.replace(".txt", ".html")
        assert os.path.isfile(html_path)
        # Verify latest.txt
        latest_path = os.path.join(tmp_path, "latest.txt")
        assert os.path.isfile(latest_path)


class TestFallbackToLocalFile:
    def test_raises_when_directory_missing(self, monkeypatch):
        monkeypatch.setattr("src.email_extractor.OUTPUT_DIR", "/nonexistent/dir")
        with pytest.raises(FileNotFoundError):
            fallback_to_local_file()

    def test_raises_when_no_files(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr("src.email_extractor.OUTPUT_DIR", str(tmp_path))
        with pytest.raises(FileNotFoundError, match="No local .txt"):
            fallback_to_local_file()

    def test_reads_latest_file(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr("src.email_extractor.OUTPUT_DIR", str(tmp_path))
        # Create a test file
        test_file = tmp_path / "qingyan_daily_2025-03-15.txt"
        test_file.write_text("# 测试标题\n日期: test\n=\n\n内容正文", encoding="utf-8")
        result = fallback_to_local_file()
        assert result["success"] is True
        assert result["subject"] == "测试标题"
        assert "内容正文" in result["content_text"]
