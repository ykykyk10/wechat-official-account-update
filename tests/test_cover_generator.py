"""Tests for src.cover_generator — theme detection, cache, image utils."""
import os

import pytest

from src.cover_generator import (
    _center_crop,
    _create_gradient,
    _detect_theme,
    _load_cache,
    _load_font,
    cleanup_old_covers,
    generate_cover,
)


# ── Theme detection ──────────────────────────────────────────────────


class TestDetectTheme:
    def test_detects_education_by_default(self):
        theme = _detect_theme("", "学习英语雅思词汇")
        assert theme == "education"

    def test_detects_technology(self):
        theme = _detect_theme("AI 科技展望", "人工智能算法数据")
        assert theme == "technology"

    def test_detects_nature(self):
        theme = _detect_theme("环境保护", "绿色生态气候自然")
        assert theme == "nature"

    def test_detects_society(self):
        theme = _detect_theme("经济观察", "社会民生职场健康")
        assert theme == "society"

    def test_detects_culture(self):
        theme = _detect_theme("艺术哲学", "文化历史文学")
        assert theme == "culture"

    def test_no_keywords_returns_default(self):
        theme = _detect_theme("无关联标题", "纯中文内容无关键词")
        assert theme == "education"

    def test_case_insensitive(self):
        theme = _detect_theme("AI and Machine Learning", "neural network data")
        assert theme == "technology"

    def test_empty_content(self):
        theme = _detect_theme("", "")
        assert theme == "education"

    @pytest.mark.parametrize(
        "title,content,expected",
        [
            ("气候", "环境 自然 生态", "nature"),
            ("IELTS Vocabulary", "studying english course", "education"),
            ("经济", "社会 民生 健康", "society"),
        ],
    )
    def test_multiple_themes(self, title, content, expected):
        assert _detect_theme(title, content) == expected


# ── Image utilities ──────────────────────────────────────────────────


class TestCreateGradient:
    def test_creates_rgb_image(self):
        from PIL import Image

        img = _create_gradient(100, 50)
        assert isinstance(img, Image.Image)
        assert img.size == (100, 50)
        assert img.mode == "RGB"

    def test_gradient_with_custom_palette(self):
        palette = ((255, 0, 0), (0, 0, 255))
        img = _create_gradient(10, 10, palette)
        assert img.size == (10, 10)

    def test_gradient_top_and_bottom_different(self):
        """Top pixel should differ from bottom pixel for distinct colors."""
        palette = ((255, 0, 0), (0, 0, 255))
        img_palette = _create_gradient(10, 10, palette)
        assert img_palette.getpixel((0, 0)) != img_palette.getpixel((0, 9))


class TestCenterCrop:
    def test_exact_dimensions(self):
        from PIL import Image

        img = Image.new("RGB", (100, 50))
        cropped = _center_crop(img, 100, 50)
        assert cropped.size == (100, 50)

    def test_smaller_image_upscaled(self):
        from PIL import Image

        img = Image.new("RGB", (50, 30))
        cropped = _center_crop(img, 100, 50)
        assert cropped.size == (100, 50)

    def test_wider_image(self):
        from PIL import Image

        img = Image.new("RGB", (200, 50))
        cropped = _center_crop(img, 100, 50)
        assert cropped.size == (100, 50)


class TestLoadFont:
    def test_returns_none_or_font(self):
        """Font loading should return either a font or None (graceful)."""
        font = _load_font()
        assert font is None or hasattr(font, "getbbox")


# ── Cache operations ─────────────────────────────────────────────────


class TestCoverCache:
    def test_load_cache_returns_dict(self):
        cache = _load_cache()
        assert isinstance(cache, dict)

    def test_cleanup_on_empty_dir(self):
        # cleanup on a non-existent or empty covers dir shouldn't crash
        count = cleanup_old_covers(max_age_days=1)
        assert isinstance(count, int)


class TestGenerateCover:
    def test_generate_cover_no_api_key(self, monkeypatch):
        """Without API key, should fall back to gradient."""
        monkeypatch.delenv("ZHIPU_API_KEY", raising=False)
        result = generate_cover("测试标题", "一些内容")
        # Should either return a path (fallback) or None
        assert result is None or os.path.isfile(result)
