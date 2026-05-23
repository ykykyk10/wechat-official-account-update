"""
Cover image generation: AI-powered (Zhipu CogView-3-Flash) with gradient fallback.

API reference:
  - POST https://open.bigmodel.cn/api/paas/v4/images/generations
  - Model: cogview-3-flash (free)
  - Quality: standard (fast, 5-10s) | hd (detailed, ~20s)
  - Auth: Bearer <token> via ZHIPU_API_KEY env var

Phase 2 upgrades:
  - Content-keyword-driven prompt themes
  - Multiple gradient color schemes
  - Watermark control via config
  - Content filter response logging
  - Cover metadata cache index
  - Brand "清言日报" overlay on fallback covers
"""

import base64
import hashlib
import json
import logging
import os
import re
import time
from datetime import datetime
from io import BytesIO
from typing import Any

import requests
from PIL import Image, ImageDraw, ImageFont

from src.config import COVERS_DIR, get

logger = logging.getLogger("cover_generator")

# ── Constants ───────────────────────────────────────────────────────
COVER_WIDTH = 900
COVER_HEIGHT = 500
ZHIPU_API_URL = "https://open.bigmodel.cn/api/paas/v4/images/generations"
MAX_RETRIES = 3
RETRY_DELAY = 3  # seconds

# Gemini API config
GEMINI_MODEL = "gemini-3.1-flash-lite"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

# Cover metadata cache
CACHE_INDEX_PATH = os.path.join(COVERS_DIR, "_cache_index.json")


# ═══════════════════════════════════════════════════════════════════
# Public API
# ═══════════════════════════════════════════════════════════════════


def generate_cover(title: str, content_text: str = "") -> str | None:
    """Generate/retrieve a cover image for the article.

    Strategy:
      1. Check cache (by title hash)
      2. AI generation via CogView-3-Flash (if ZHIPU_API_KEY is set)
      3. Gradient fallback with content-matched color theme

    Args:
        title: Cleaned article title.
        content_text: Full article text for keyword extraction and prompt enrichment.

    Returns:
        Absolute path to JPEG file, or None on failure.
    """
    os.makedirs(COVERS_DIR, exist_ok=True)

    title_hash = hashlib.md5(title.encode()).hexdigest()[:12]

    # Check cache index first
    cached = _cache_lookup(title_hash)
    if cached and os.path.isfile(cached):
        logger.info("Using cached cover: %s", cached)
        return cached

    # Try AI generation first
    theme = _detect_theme(title, content_text)
    cover_path = _generate_ai_cover(title, content_text, theme, title_hash)
    if cover_path:
        _cache_save(title_hash, cover_path, "ai", theme)
        return cover_path

    # Fallback to gradient
    logger.info("AI cover unavailable, using gradient fallback")
    cover_path = _generate_fallback_cover(title, theme, title_hash)
    if cover_path:
        _cache_save(title_hash, cover_path, "fallback", theme)
    return cover_path


def cleanup_cover(cover_path: str | None) -> None:
    """Safely delete a temporary cover file."""
    if cover_path and os.path.isfile(cover_path):
        try:
            os.remove(cover_path)
            logger.debug("Cover cleaned up: %s", cover_path)
            _cache_remove(cover_path)
        except Exception as e:
            logger.warning("Failed to cleanup cover %s: %s", cover_path, e)


def cleanup_old_covers(max_age_days: int = 7) -> int:
    """Remove cover files older than max_age_days. Returns count removed."""
    if not os.path.isdir(COVERS_DIR):
        return 0
    now = time.time()
    removed = 0
    for fname in os.listdir(COVERS_DIR):
        if not fname.startswith("cover_") or fname == "_cache_index.json":
            continue
        fpath = os.path.join(COVERS_DIR, fname)
        if not os.path.isfile(fpath):
            continue
        if now - os.path.getmtime(fpath) > max_age_days * 86400:
            os.remove(fpath)
            _cache_remove(fpath)
            removed += 1
    if removed:
        logger.info("Cleaned up %d old cover(s)", removed)
    return removed


# ═══════════════════════════════════════════════════════════════════
# Content theme detection
# ═══════════════════════════════════════════════════════════════════

# Theme definitions: (keywords, prompt_suffix, gradient_name)
THEMES: dict[str, dict[str, Any]] = {
    "technology": {
        "keywords": ["AI", "人工智能", "科技", "技术", "digital", "数据", "算法", "编程", "computer"],
        "prompt": "科技感蓝紫渐变背景，极简线条装饰，现代感",
        "gradient": "tech",
    },
    "education": {
        "keywords": ["学习", "教育", "考试", "雅思", "英语", "词汇", "study", "learn", "course"],
        "prompt": "温暖书香色调，淡雅米白背景配绿色植物剪影，知性气质",
        "gradient": "edu",
    },
    "nature": {
        "keywords": ["环境", "自然", "生态", "气候", "环保", "绿色", "动物", "地球", "nature"],
        "prompt": "清新自然风格，浅绿到天蓝渐变，植物或山峦剪影",
        "gradient": "nature",
    },
    "society": {
        "keywords": ["社会", "民生", "经济", "职场", "生活", "社会", "健康", "society"],
        "prompt": "柔和暖色调背景，浅橙色到淡黄渐变，简洁几何图形装饰",
        "gradient": "society",
    },
    "culture": {
        "keywords": ["文化", "艺术", "历史", "哲学", "心理", "文学", "music", "art"],
        "prompt": "文艺雅致风格，莫兰迪色系低饱和背景，留白构图",
        "gradient": "culture",
    },
}

DEFAULT_THEME = "education"


def _detect_theme(title: str, content_text: str) -> str:
    """Detect content theme from title and body keywords (case-insensitive)."""
    combined = f"{title} {content_text[:500]}".lower()

    scores: dict[str, int] = {}
    for theme_name, theme_config in THEMES.items():
        score = 0
        for kw in theme_config["keywords"]:
            kw_lower = kw.lower()
            if kw_lower in combined:
                score += combined.count(kw_lower) * 3
        if score > 0:
            scores[theme_name] = score

    if not scores:
        return DEFAULT_THEME

    # Highest score wins; tie-break by theme order
    return max(
        sorted(scores.keys(), key=lambda t: list(THEMES.keys()).index(t)),
        key=scores.get,  # type: ignore[arg-type]
    )


def _theme_config(theme: str) -> dict[str, Any]:
    """Get theme config, falling back to default."""
    t = THEMES.get(theme) or THEMES[DEFAULT_THEME]
    return t


# ═══════════════════════════════════════════════════════════════════
# AI cover generation (multi-provider)
# ═══════════════════════════════════════════════════════════════════


def _generate_ai_cover(
    title: str, content_text: str, theme: str, title_hash: str
) -> str | None:
    """Generate cover using best available provider.

    Priority:
      1. OpenAI-compatible image API (COVER_API_*)
      2. CogView-3-Flash via ZHIPU_API_KEY
      3. None (caller falls back to gradient)
    """
    # Try generic OpenAI-compatible image API first
    cover_api_key = get("COVER_API_KEY", "")
    cover_base_url = get("COVER_API_BASE_URL", "")
    if cover_api_key and cover_base_url:
        logger.info("Trying OpenAI-compatible image API")
        cover_path = _generate_cover_via_openai_image(
            title, content_text, theme, title_hash,
            cover_api_key, cover_base_url,
        )
        if cover_path:
            return cover_path

    # Try CogView (existing ZHIPU flow)
    zhipu_key = get("ZHIPU_API_KEY", "")
    if zhipu_key:
        logger.info("Trying CogView image API")
        prompt = _build_enhanced_prompt(title, content_text, theme)
        cover_path = _generate_cover_via_cogview(
            title, theme, title_hash, prompt, zhipu_key,
        )
        if cover_path:
            return cover_path

    logger.info("No AI cover provider succeeded")
    return None


def _generate_cover_via_cogview(
    title: str, theme: str, title_hash: str, prompt: str, api_key: str,
) -> str | None:
    """Generate cover via CogView-3-Flash API with retry."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info(
                "CogView attempt %d/%d theme=%s title=%s",
                attempt, MAX_RETRIES, theme, title[:40],
            )

            body: dict[str, Any] = {
                "model": "cogview-3-flash",
                "prompt": prompt,
                "quality": "standard",
                "size": "1440x720",
            }

            watermark = get("ZHIPU_WATERMARK_ENABLED", "true")
            if watermark.lower() == "false":
                body["watermark_enabled"] = False

            resp = requests.post(
                ZHIPU_API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
                timeout=60,
            )

            if not resp.ok:
                logger.warning(
                    "CogView API error: %d %s", resp.status_code, resp.text[:300]
                )
                if attempt < MAX_RETRIES:
                    wait = RETRY_DELAY * attempt
                    logger.info("Retrying in %ds...", wait)
                    time.sleep(wait)
                    continue
                return None

            data = resp.json()

            content_filter = data.get("content_filter", [])
            if content_filter:
                for cf in content_filter:
                    logger.info(
                        "Content filter: role=%s level=%d",
                        cf.get("role", "?"), cf.get("level", -1),
                    )
                    if cf.get("level", 3) <= 1:
                        logger.warning(
                            "Content filter triggered (level<=1), "
                            "image may be affected"
                        )

            image_url = data.get("data", [{}])[0].get("url")
            if not image_url:
                logger.error("No image URL in response")
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_DELAY)
                    continue
                return None

            logger.info("Downloading CogView generated image...")
            img_resp = requests.get(image_url, timeout=120)
            img_resp.raise_for_status()

            save_path = os.path.join(COVERS_DIR, f"cover_{title_hash}.jpg")
            img = Image.open(BytesIO(img_resp.content))
            img = _center_crop(img, COVER_WIDTH, COVER_HEIGHT)
            img.save(save_path, "JPEG", quality=95)

            logger.info("CogView cover saved: %s (theme=%s)", save_path, theme)
            return save_path

        except requests.RequestException as e:
            logger.warning(
                "CogView attempt %d/%d failed: %s", attempt, MAX_RETRIES, e
            )
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY * attempt)
        except Exception as e:
            logger.error("CogView cover generation error: %s", e)
            return None

    return None


def _generate_cover_via_openai_image(
    title: str, content_text: str, theme: str, title_hash: str,
    api_key: str, base_url: str,
) -> str | None:
    """Generate cover via OpenAI-compatible image generation API.

    Supports: OpenAI DALL-E 3, OpenRouter image models, etc.
    """
    model = get("COVER_MODEL", "dall-e-3")
    size = get("COVER_SIZE", "1792x1024")
    base_url = base_url.rstrip("/")

    prompt = _build_enhanced_prompt(title, content_text, theme)

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            url = f"{base_url}/images/generations"
            body = {
                "model": model,
                "prompt": prompt,
                "n": 1,
                "size": size,
            }
            resp = requests.post(
                url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
                timeout=60,
            )
            if not resp.ok:
                logger.warning(
                    "Image API error: %d %s", resp.status_code, resp.text[:300]
                )
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_DELAY * attempt)
                    continue
                return None

            data = resp.json()
            image_url = ""
            img_data = data.get("data", [{}])[0]
            if "url" in img_data:
                image_url = img_data["url"]
            elif "b64_json" in img_data:
                img_bytes = base64.b64decode(img_data["b64_json"])
                cover_path = os.path.join(COVERS_DIR, f"cover_{title_hash}.jpg")
                os.makedirs(COVERS_DIR, exist_ok=True)
                with open(cover_path, "wb") as f:
                    f.write(img_bytes)
                logger.info("Cover saved from b64: %s", cover_path)
                return cover_path

            if not image_url:
                logger.error("No image URL in response")
                continue

            logger.info("Downloading generated image...")
            img_resp = requests.get(image_url, timeout=120)
            img_resp.raise_for_status()

            cover_path = os.path.join(COVERS_DIR, f"cover_{title_hash}.jpg")
            with open(cover_path, "wb") as f:
                f.write(img_resp.content)
            logger.info("Cover saved: %s", cover_path)
            return cover_path

        except Exception as e:
            logger.error(
                "Image generation attempt %d/%d failed: %s", attempt, MAX_RETRIES, e
            )
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY * attempt)

    return None


def _generate_gemini_prompt(title: str, content_text: str = "") -> str | None:
    """Generate a detailed cover prompt using Gemini API.

    Calls Google Gemini (gemini-3.1-flash-lite) to produce a rich,
    context-aware Chinese prompt for the image generator.

    Args:
        title: Article title.
        content_text: Full article text for context (optional).

    Returns:
        A detailed Chinese prompt string, or None on failure.
    """
    api_key = get("GEMINI_API_KEY", "")
    if not api_key:
        logger.info("GEMINI_API_KEY not set, skipping Gemini prompt")
        return None

    instruction = (
        "你是一个专业的封面设计师。根据以下文章标题，生成一段精美的AI绘图prompt"
        "（中文，100-200字），用于生成微信公众号封面图。\n\n"
        "要求：900x500比例，不使用文字排版，用抽象视觉元素表达主题，"
        "色彩搭配和谐，构图干净有层次感，传递文章核心氛围。\n\n"
        f"文章标题：{title}\n"
    )
    if content_text:
        instruction += f"\n文章内容摘要（参考主题）：{content_text[:500]}\n"
    instruction += (
        "\n请直接输出prompt本身，不要包含解释、不要加引号、不要加'prompt:'前缀。"
        "prompt应当包含：整体风格描述、主色调、构图方式、视觉主体、氛围渲染。"
    )

    try:
        resp = requests.post(
            f"{GEMINI_API_BASE}/{GEMINI_MODEL}:generateContent",
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": api_key,
            },
            json={
                "contents": [{"parts": [{"text": instruction}]}],
                "generationConfig": {
                    "temperature": 0.7,
                    "maxOutputTokens": 300,
                }
            },
            timeout=15,
        )
        if not resp.ok:
            logger.warning(
                "Gemini API error: %d %s", resp.status_code, resp.text[:200]
            )
            return None

        data = resp.json()
        prompt = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        ).strip()

        if prompt:
            logger.info(
                "Gemini prompt generated (%d chars): %.80s...",
                len(prompt), prompt,
            )
            return prompt
        logger.warning("Gemini returned empty prompt")
        return None

    except requests.RequestException as e:
        logger.warning("Gemini API request failed: %s", e)
        return None
    except Exception as e:
        logger.error("Gemini prompt generation error: %s", e)
        return None


def _generate_prompt_via_openai(title: str, content_text: str = "") -> str | None:
    """Generate cover prompt via OpenAI-compatible chat completion API.

    Calls the configured PROMPT_API_BASE_URL/chat/completions endpoint.
    Supports OpenAI, OpenRouter, Groq, DeepSeek, Together AI, etc.
    """
    api_key = get("PROMPT_API_KEY", "")
    base_url = get("PROMPT_API_BASE_URL", "")
    model = get("PROMPT_MODEL", "gpt-4o-mini")
    if not api_key or not base_url:
        return None

    base_url = base_url.rstrip("/")
    url = f"{base_url}/chat/completions"

    instruction = (
        "你是一个专业的封面设计师。根据以下文章标题，生成一段精美的AI绘图prompt"
        "（中文，100-200字），用于生成微信公众号封面图。\n\n"
        "要求：900x500比例，不使用文字排版，用抽象视觉元素表达主题，"
        "色彩搭配和谐，构图干净有层次感，传递文章核心氛围。\n\n"
        f"文章标题：{title}\n"
    )
    if content_text:
        instruction += f"\n文章内容摘要（参考主题）：{content_text[:500]}\n"
    instruction += (
        "\n请直接输出prompt本身，不要包含解释、不要加引号、不要加'prompt:'前缀。"
        "prompt应当包含：整体风格描述、主色调、构图方式、视觉主体、氛围渲染。"
    )

    try:
        resp = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": instruction}],
                "temperature": 0.7,
                "max_tokens": 300,
            },
            timeout=15,
        )
        if not resp.ok:
            logger.warning(
                "OpenAI prompt API error: %d %s", resp.status_code, resp.text[:200]
            )
            return None
        data = resp.json()
        prompt = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        ).strip()
        if prompt:
            logger.info(
                "OpenAI prompt generated (%d chars): %.80s...",
                len(prompt), prompt,
            )
            return prompt
        logger.warning("OpenAI prompt returned empty")
        return None
    except Exception as e:
        logger.warning("OpenAI prompt request failed: %s", e)
        return None


def _generate_prompt_via_anthropic(title: str, content_text: str = "") -> str | None:
    """Generate cover prompt via Anthropic Messages API."""
    api_key = get("PROMPT_API_KEY", "")
    base_url = get("PROMPT_API_BASE_URL", "")
    model = get("PROMPT_MODEL", "claude-3-haiku-20240307")
    if not api_key or not base_url:
        return None

    base_url = base_url.rstrip("/")
    url = f"{base_url}/messages"

    instruction = (
        "你是一个专业的封面设计师。根据以下文章标题，生成一段精美的AI绘图prompt"
        "（中文，100-200字），用于生成微信公众号封面图。\n\n"
        "要求：900x500比例，不使用文字排版，用抽象视觉元素表达主题，"
        "色彩搭配和谐，构图干净有层次感，传递文章核心氛围。\n\n"
        f"文章标题：{title}\n"
    )
    if content_text:
        instruction += f"\n文章内容摘要（参考主题）：{content_text[:500]}\n"
    instruction += (
        "\n请直接输出prompt本身，不要包含解释、不要加引号、不要加'prompt:'前缀。"
        "prompt应当包含：整体风格描述、主色调、构图方式、视觉主体、氛围渲染。"
    )

    try:
        resp = requests.post(
            url,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 300,
                "messages": [{"role": "user", "content": instruction}],
            },
            timeout=15,
        )
        if not resp.ok:
            logger.warning(
                "Anthropic prompt API error: %d %s", resp.status_code, resp.text[:200]
            )
            return None
        data = resp.json()
        prompt = (
            data.get("content", [{}])[0].get("text", "")
        ).strip()
        if prompt:
            logger.info(
                "Anthropic prompt generated (%d chars): %.80s...",
                len(prompt), prompt,
            )
            return prompt
        logger.warning("Anthropic prompt returned empty")
        return None
    except Exception as e:
        logger.warning("Anthropic prompt request failed: %s", e)
        return None


def _build_enhanced_prompt(title: str, content_text: str, theme: str) -> str:
    """Build enhanced prompt using best available provider.

    Priority: OpenAI-compatible → Anthropic → Gemini → template
    """
    # Try OpenAI-compatible prompt API first
    prompt = _generate_prompt_via_openai(title, content_text)
    if prompt:
        return prompt

    # Try Anthropic if base_url contains "anthropic"
    if "anthropic" in (get("PROMPT_API_BASE_URL", "") or "").lower():
        prompt = _generate_prompt_via_anthropic(title, content_text)
        if prompt:
            return prompt

    # Gemini fallback (existing)
    prompt = _generate_gemini_prompt(title, content_text)
    if prompt:
        return prompt

    # Template fallback
    return _build_template_prompt(title, content_text, theme)


def _build_template_prompt(title: str, content_text: str, theme: str) -> str:
    """Build a theme-aware template-based prompt (fallback).

    Incorporates:
      - Thematic style from detected theme
      - Title as the core subject
      - Key vocabulary from article (for visual motifs)
    """
    cfg = _theme_config(theme)
    style_desc = cfg["prompt"]

    words = re.findall(r"\b[A-Z][a-z]{3,}\b", content_text[:800])
    unique_words = list(dict.fromkeys(w.lower() for w in words))[:5]

    prompt = (
        f"公众号文章封面，标题：'{title}'。"
        f"风格：{style_desc}。"
        f"不使用文字排版，使用抽象视觉元素表达主题。"
        f"4K画质，干净利落。"
    )

    if unique_words:
        prompt += f"视觉元素提示：{', '.join(unique_words)}。"

    return prompt


# ═══════════════════════════════════════════════════════════════════
# Gradient fallback cover (with theme-matched colors)
# ═══════════════════════════════════════════════════════════════════

# Color palette per theme: (top_rgb, bottom_rgb)
GRADIENT_PALETTES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "tech":     ((20, 30, 80),   (60, 100, 180)),    # Blue-purple
    "edu":      ((60, 80, 30),   (140, 180, 100)),   # Warm green
    "nature":   ((30, 90, 60),   (100, 180, 140)),   # Teal-green
    "society":  ((120, 70, 40),  (200, 160, 100)),   # Warm orange
    "culture":  ((100, 60, 80), (170, 130, 150)),    # Muted mauve
}


def _generate_fallback_cover(title: str, theme: str, title_hash: str) -> str | None:
    """Generate a gradient fallback cover with theme-matched colors."""
    try:
        save_path = os.path.join(COVERS_DIR, f"cover_{title_hash}.jpg")

        # Map theme name to gradient palette key
        cfg = _theme_config(theme)
        gradient_key = cfg.get("gradient", DEFAULT_THEME)
        palette = GRADIENT_PALETTES.get(gradient_key, GRADIENT_PALETTES["edu"])
        img = _create_gradient(COVER_WIDTH, COVER_HEIGHT, palette)
        draw = ImageDraw.Draw(img)

        font = _load_font()
        if font is None:
            logger.warning("No suitable font, using default")
            font = ImageFont.load_default()

        # ── Brand label (top-left) ──
        brand_font = _load_font(size=20) or font
        draw.text((20, 15), "清言日报", fill=(255, 255, 255, 180), font=brand_font)

        # ── Date label (top-right) ──
        today = datetime.now().strftime("%Y.%m.%d")
        date_bbox = draw.textbbox((0, 0), today, font=brand_font)
        date_w = date_bbox[2] - date_bbox[0]
        draw.text(
            (COVER_WIDTH - date_w - 20, 15), today,
            fill=(255, 255, 255, 140), font=brand_font,
        )

        # ── Centered title ──
        max_text_width = COVER_WIDTH - 100
        lines = _wrap_text(title, font, max_text_width, draw)
        if not lines:
            lines = ["清言日报"]

        test_bbox = draw.textbbox((0, 0), "Ay汤", font=font)
        line_height = test_bbox[3] - test_bbox[1] + 12

        total_height = len(lines) * line_height
        start_y = (COVER_HEIGHT - total_height) // 2

        for i, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font)
            text_width = bbox[2] - bbox[0]
            x = (COVER_WIDTH - text_width) // 2
            y = start_y + i * line_height
            # Subtle shadow for readability
            draw.text((x + 1, y + 1), line, fill=(0, 0, 0, 60), font=font)
            draw.text((x, y), line, fill="white", font=font)

        img.save(save_path, "JPEG", quality=95)
        logger.info(
            "Fallback cover saved: %s (theme=%s)", save_path, theme
        )
        return save_path

    except Exception as e:
        logger.error("Fallback cover generation failed: %s", e)
        return None


# ═══════════════════════════════════════════════════════════════════
# Image utilities
# ═══════════════════════════════════════════════════════════════════


def _center_crop(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Center crop image to target, scaling up first if needed."""
    orig_w, orig_h = img.size
    scale = max(target_w / orig_w, target_h / orig_h)
    new_w = int(orig_w * scale)
    new_h = int(orig_h * scale)
    img = img.resize((new_w, new_h), Image.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return img.crop((left, top, left + target_w, top + target_h))


def _create_gradient(
    w: int,
    h: int,
    palette: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None,
) -> Image.Image:
    """Create a smooth vertical gradient.

    Args:
        w, h: Dimensions.
        palette: (top_color, bottom_color) as RGB tuples.
                 Defaults to education palette.
    """
    if palette is None:
        palette = GRADIENT_PALETTES["edu"]
    top_rgb, bot_rgb = palette

    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        ratio = y / h
        r = int(top_rgb[0] + ratio * (bot_rgb[0] - top_rgb[0]))
        g = int(top_rgb[1] + ratio * (bot_rgb[1] - top_rgb[1]))
        b = int(top_rgb[2] + ratio * (bot_rgb[2] - top_rgb[2]))
        draw.line([(0, y), (w - 1, y)], fill=(r, g, b))
    return img


def _wrap_text(
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    draw: ImageDraw.ImageDraw,
) -> list[str]:
    """Wrap text to fit within max_width pixels (character-level for CJK)."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        if not paragraph.strip():
            lines.append("")
            continue
        current_line = ""
        for ch in list(paragraph):
            test_line = current_line + ch
            bbox = draw.textbbox((0, 0), test_line, font=font)
            if bbox[2] - bbox[0] <= max_width:
                current_line = test_line
            else:
                if current_line:
                    lines.append(current_line)
                current_line = ch
        if current_line:
            lines.append(current_line)
    return lines[:4]


def _load_font(size: int = 36) -> ImageFont.FreeTypeFont | None:
    """Load a Chinese-supporting font from known paths."""
    candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJKsc-Regular.otf",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except (IOError, OSError):
                continue
    return None


# ═══════════════════════════════════════════════════════════════════
# Cover cache index
# ═══════════════════════════════════════════════════════════════════


def _load_cache() -> dict[str, Any]:
    """Load the cover metadata cache index."""
    if os.path.isfile(CACHE_INDEX_PATH):
        try:
            with open(CACHE_INDEX_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _save_cache(cache: dict[str, Any]) -> None:
    """Persist the cover metadata cache index."""
    try:
        with open(CACHE_INDEX_PATH, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
    except OSError as e:
        logger.warning("Failed to write cache index: %s", e)


def _cache_lookup(title_hash: str) -> str | None:
    """Check cache for existing cover path by title hash."""
    cache = _load_cache()
    entry = cache.get(title_hash)
    if entry and os.path.isfile(entry.get("path", "")):
        return entry["path"]
    return None


def _cache_save(title_hash: str, path: str, method: str, theme: str) -> None:
    """Record a cover in the cache index."""
    cache = _load_cache()
    cache[title_hash] = {
        "path": path,
        "method": method,
        "theme": theme,
        "created": datetime.now().isoformat(),
    }
    _save_cache(cache)


def _cache_remove(path: str) -> None:
    """Remove a cover path from the cache index."""
    cache = _load_cache()
    to_delete = [k for k, v in cache.items() if v.get("path") == path]
    for k in to_delete:
        del cache[k]
    if to_delete:
        _save_cache(cache)
