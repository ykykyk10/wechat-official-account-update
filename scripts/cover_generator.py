#!/usr/bin/env python3
"""
Cover image generator for WeChat article publishing.
Generates AI-powered or fallback cover images via Zhipu CogView-3-Flash API.
"""

import os
import logging
from io import BytesIO
from datetime import datetime

import requests
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger("cover_generator")

ZHIPU_API_URL = "https://open.bigmodel.cn/api/paas/v4/images/generations"
COVER_WIDTH = 900
COVER_HEIGHT = 500


def generate_ai_cover(title: str, output_dir: str) -> str | None:
    """Generate cover image using Zhipu AI CogView-3-Flash API.

    Returns absolute path to the cropped JPEG, or None on failure.
    """
    api_key = os.environ.get("ZHIPU_API_KEY")
    if not api_key:
        logger.warning("ZHIPU_API_KEY not set, skipping AI cover generation")
        return None

    prompt = (
        f"A professional, clean, minimalist editorial cover image for "
        f"'{title}', high quality, 4k, suitable for WeChat official "
        f"account article cover"
    )

    try:
        logger.info("Calling Zhipu AI image generation API...")
        resp = requests.post(
            ZHIPU_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={"model": "cogview-3-flash", "prompt": prompt},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()

        image_url = data.get("data", [{}])[0].get("url")
        if not image_url:
            logger.error(f"No image URL in API response: {data}")
            return None

        logger.info("Downloading generated image...")
        img_resp = requests.get(image_url, timeout=120)
        img_resp.raise_for_status()

        os.makedirs(output_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_path = os.path.join(output_dir, f"cover_tmp_{timestamp}.jpg")

        img = Image.open(BytesIO(img_resp.content))
        img = _center_crop(img, COVER_WIDTH, COVER_HEIGHT)
        img.save(save_path, "JPEG", quality=95)

        logger.info(f"AI cover saved: {save_path}")
        return save_path

    except Exception as e:
        logger.error(f"AI cover generation failed: {e}")
        return None


def generate_fallback_cover(title: str, output_dir: str) -> str:
    """Generate a gradient fallback cover when AI generation fails."""
    os.makedirs(output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    save_path = os.path.join(output_dir, f"cover_tmp_{timestamp}.jpg")

    img = _create_gradient(COVER_WIDTH, COVER_HEIGHT)
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 36
        )
    except (IOError, OSError):
        font = ImageFont.load_default()
        logger.warning("DejaVu font unavailable, using PIL default")

    # Wrap text to fit within cover width (with 40px padding each side)
    max_text_width = COVER_WIDTH - 80
    lines = _wrap_text(title, font, max_text_width, draw)
    if not lines:
        lines = ["清言日报"]

    # Measure line height from rendered text
    test_bbox = draw.textbbox((0, 0), "Ay", font=font)
    line_height = test_bbox[3] - test_bbox[1] + 10

    total_height = len(lines) * line_height
    start_y = (COVER_HEIGHT - total_height) // 2

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font)
        text_width = bbox[2] - bbox[0]
        x = (COVER_WIDTH - text_width) // 2
        y = start_y + i * line_height
        draw.text((x, y), line, fill="white", font=font)

    img.save(save_path, "JPEG", quality=95)
    logger.info(f"Fallback cover saved: {save_path}")
    return save_path


def cleanup_cover(path: str | None) -> None:
    """Safely delete a temporary cover file."""
    if path and os.path.isfile(path):
        try:
            os.remove(path)
            logger.debug(f"Cover cleaned up: {path}")
        except Exception as e:
            logger.warning(f"Failed to cleanup cover {path}: {e}")


def _center_crop(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Center crop image to target dimensions, scaling up if needed."""
    orig_w, orig_h = img.size
    scale = max(target_w / orig_w, target_h / orig_h)
    new_w = int(orig_w * scale)
    new_h = int(orig_h * scale)
    img = img.resize((new_w, new_h), Image.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return img.crop((left, top, left + target_w, top + target_h))


def _create_gradient(w: int, h: int) -> Image.Image:
    """Create a smooth dark-to-light blue gradient background."""
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        ratio = y / h
        r = int(25 + ratio * 45)
        g = int(45 + ratio * 65)
        b = int(95 + ratio * 85)
        draw.line([(0, y), (w - 1, y)], fill=(r, g, b))
    return img


def _wrap_text(
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    draw: ImageDraw.ImageDraw,
) -> list[str]:
    """Wrap text to fit within max_width pixels, respecting newlines."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        if not paragraph.strip():
            lines.append("")
            continue
        words = paragraph.split()
        current_line = ""
        for word in words:
            test_line = f"{current_line} {word}".strip()
            bbox = draw.textbbox((0, 0), test_line, font=font)
            if bbox[2] - bbox[0] <= max_width:
                current_line = test_line
            else:
                if current_line:
                    lines.append(current_line)
                current_line = word
        if current_line:
            lines.append(current_line)

    # Limit to 4 lines max (cover real estate)
    return lines[:4]
