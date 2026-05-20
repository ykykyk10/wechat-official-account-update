"""
WeChat Official Account article publisher using Playwright automation.

Core flow:
  1. Extract email content (or fallback to local file)
  2. Generate cover image (AI → gradient fallback)
  3. Launch headless Chromium, log into MP.weixin.qq.com
  4. Fill title + HTML body into the editor
  5. Upload cover image
  6. Save as draft
  7. Verify draft exists in the article list
"""

import asyncio
import json
import os
from datetime import datetime

from typing import Any

from playwright.async_api import async_playwright

from src.config import (
    AUTH_DATA_PATH,
    AUTH_DIR,
    COVERS_DIR,
    setup_logging,
)
from src.content_processor import build_wechat_html, clean_body, clean_title
from src.cover_generator import cleanup_old_covers, generate_cover
from src.email_extractor import extract_latest_qingyan, fallback_to_local_file

logger = setup_logging("wechat_publisher")

# ── Constants ───────────────────────────────────────────────────────
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)


# ── Entry point ─────────────────────────────────────────────────────


async def publish(headful: bool = False, cover_only: bool = False) -> bool:
    """Run the full publish workflow.

    Args:
        headful: Run with visible browser (X11/Xephyr).
        cover_only: Only generate cover, log diagnostics, then return early.

    Returns True on success.
    """
    # ── Diagnostics ─────────────────────────────────────────────────
    _log_config_diagnostics()

    # ── Step 1: Extract content ─────────────────────────────────────
    logger.info("[Step 1/6] Extracting content...")
    email_data = extract_latest_qingyan()
    if not email_data["success"]:
        logger.warning("Email extraction failed: %s", email_data.get("error"))
        logger.warning("Attempting fallback to local file...")
        try:
            email_data = fallback_to_local_file()
        except Exception as e:
            logger.error("Fallback also failed: %s", e)
            return False

    subject = clean_title(email_data["subject"])
    content_text = clean_body(email_data["content_text"])
    logger.info("Title: %s", subject)

    # ── Step 2: Generate cover ──────────────────────────────────────
    logger.info("[Step 2/6] Generating cover image...")
    cleanup_old_covers()
    # Pass full content text for theme/keyword detection
    cover_path = generate_cover(subject, content_text=content_text)
    if cover_path:
        logger.info("Cover generated: %s", cover_path)
    else:
        logger.warning("Cover generation returned None, proceeding without cover")

    # ── Cover-only mode: print report and return ────────────────────
    if cover_only:
        _print_cover_report(cover_path, subject)
        return cover_path is not None

    # ── Step 3-7: Playwright automation ─────────────────────────────
    try:
        success = await _publish_with_playwright(
            subject=subject,
            content_text=content_text,
            cover_path=cover_path,
            headful=headful,
        )
        return success
    except Exception as e:
        logger.error("Publish workflow failed: %s", e)
        return False


# ── Playwright automation ──────────────────────────────────────────


def _log_config_diagnostics() -> None:
    """Check and log configuration state at startup."""
    api_key = os.environ.get("ZHIPU_API_KEY")
    if api_key:
        logger.info("Diag: ZHIPU_API_KEY is set (AI cover enabled)")
    else:
        logger.info("Diag: ZHIPU_API_KEY not set (AI cover disabled, gradient fallback)")

    if os.path.exists(AUTH_DATA_PATH):
        size = os.path.getsize(AUTH_DATA_PATH)
        logger.info("Diag: auth data found (%d bytes)", size)
    else:
        logger.warning("Diag: auth data NOT found at %s", AUTH_DATA_PATH)

    if os.path.isdir(COVERS_DIR):
        count = len(
            [f for f in os.listdir(COVERS_DIR) if f.startswith("cover_") and f.endswith(".jpg")]
        )
        logger.info("Diag: %d cached cover(s) in %s", count, COVERS_DIR)


def _print_cover_report(cover_path: str | None, subject: str) -> None:
    """Print a cover generation report for cover-only mode."""
    print()
    print("=" * 60)
    print("📸 COVER GENERATION REPORT (cover-only mode)")
    print("=" * 60)
    print(f"  Title:      {subject}")
    print(f"  Cover path: {cover_path or '(none)'}")
    if cover_path and os.path.isfile(cover_path):
        from PIL import Image

        img = Image.open(cover_path)
        print(f"  Dimensions: {img.size[0]}x{img.size[1]}")
        print(f"  File size:  {os.path.getsize(cover_path)} bytes")
    print("=" * 60)
    print()


async def _publish_with_playwright(
    subject: str,
    content_text: str,
    cover_path: str | None,
    headful: bool = False,
) -> bool:
    """Core Playwright automation for article creation."""
    async with async_playwright() as p:
        # Browser launch
        launch_args: list[str] = []
        if not headful:
            launch_args.append("--ozone-platform=x11")
        browser = await p.chromium.launch(headless=False, args=launch_args)

        # Load auth state
        cookies: list[dict] = []
        origins: list[dict] = []
        if os.path.exists(AUTH_DATA_PATH):
            with open(AUTH_DATA_PATH) as f:
                state = json.load(f)
            cookies = state.get("cookies", [])
            origins = state.get("origins", [])

        context = await browser.new_context(
            user_agent=USER_AGENT, viewport={"width": 1280, "height": 1024}
        )
        if cookies:
            await context.add_cookies(cookies)

        page = await context.new_page()
        await _apply_stealth(page)

        # Inject localStorage
        if origins:
            await page.goto(
                "https://mp.weixin.qq.com/", wait_until="domcontentloaded"
            )
            for o in origins:
                for item in o.get("localStorage", []):
                    await page.evaluate(
                        "([k, v]) => localStorage.setItem(k, v)",
                        [item["name"], item["value"]],
                    )

        try:
            # ── Step 3: Authenticate & obtain token ─────────────────
            logger.info("[Step 3/6] Authenticating...")
            await page.goto(
                "https://mp.weixin.qq.com/", wait_until="networkidle"
            )
            await page.wait_for_timeout(2000)

            token = await _extract_token(page)
            if not token:
                await _take_diagnostic_screenshot(page, "token_extract_failed")
                raise Exception("Failed to extract token from home page")
            logger.info("Token extracted: %s...", token[:6])

            # ── Step 4: Navigate to editor ─────────────────────────
            logger.info("[Step 4/6] Navigating to editor...")
            editor_url = (
                "https://mp.weixin.qq.com/cgi-bin/appmsg"
                "?t=media/appmsg_edit_v2&action=edit&isNew=1"
                f"&type=77&token={token}&lang=zh_CN"
            )
            await page.goto(editor_url, wait_until="domcontentloaded")
            await page.wait_for_timeout(4000)

            # Fill title
            await _three_tier_fill(page, ".title-editor__input", subject)
            # Sync hidden #title field
            await page.evaluate(
                """(val) => {
                    const ta = document.querySelector("#title");
                    if (ta) {
                        ta.value = val;
                        ta.dispatchEvent(new Event("input", { bubbles: true }));
                        ta.dispatchEvent(new Event("change", { bubbles: true }));
                    }
                }""",
                subject,
            )

            # Fill HTML body
            await _paste_html_to_editor(page, content_text)

            # ── Step 5: Upload cover ────────────────────────────────
            logger.info("[Step 5/6] Uploading cover image...")
            if cover_path:
                await _upload_cover_to_wechat(page, cover_path)
            else:
                logger.warning("No cover to upload, skipping")

            # ── Step 6: Save draft ──────────────────────────────────
            logger.info("[Step 6/6] Saving to draft...")
            await page.evaluate(
                """() => {
                    const btns = document.querySelectorAll("button");
                    for (const btn of btns) {
                        if (btn.textContent.includes("保存为草稿")) {
                            btn.click();
                            break;
                        }
                    }
                }"""
            )
            await asyncio.sleep(5)

            # ── Step 7: Verify ──────────────────────────────────────
            found = await _verify_draft(page, subject, token)
            if found:
                logger.info("SUCCESS: Article found in draft list.")
                return True
            else:
                await _take_diagnostic_screenshot(page, "verify_failed")
                raise Exception(
                    "Verification failed: Article not found in draft list."
                )

        finally:
            await browser.close()


# ── Support functions ──────────────────────────────────────────────


async def _apply_stealth(page) -> None:
    """Apply Playwright stealth to avoid bot detection."""
    try:
        from playwright_stealth import Stealth

        s = Stealth()
        await s.apply_stealth_async(page)
    except ImportError:
        logger.debug("playwright_stealth not available, skipping")


async def _extract_token(page) -> str | None:
    """Extract token from the current page URL or scripts."""
    token = await page.evaluate(
        """() => {
            const m = window.location.href.match(/token=(\\d+)/);
            if (m) return m[1];
            for (const s of document.querySelectorAll('script')) {
                const mt = (s.textContent || '').match(
                    /token\\s*[:=]\\s*["']?(\\d{5,})["']?/
                );
                if (mt) return mt[1];
            }
            return null;
        }"""
    )
    return token


async def _three_tier_fill(page, selector: str, text: str) -> None:
    """Three-tier fill strategy for different element types."""
    # Tier 1: Playwright native fill
    try:
        await page.fill(selector, text)
        logger.debug("Tier 1 (fill) succeeded for: %s", selector)
        return
    except Exception as e:
        logger.debug("Tier 1 (fill) failed for %s: %s", selector, e)

    # Tier 2: JS dispatch based on element type
    await page.evaluate(
        """([selector, text]) => {
            const el = document.querySelector(selector);
            if (!el) return;
            const tag = el.tagName.toLowerCase();
            const isContentEditable =
                el.isContentEditable || el.getAttribute('contenteditable') === 'true';

            if (tag === 'input' || tag === 'textarea') {
                el.value = text;
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            } else if (isContentEditable) {
                el.textContent = text;
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            } else if (el.classList.contains('ProseMirror')) {
                const view = el._proseMirror || el.view;
                if (view) {
                    const { tr } = view.state;
                    view.dispatch(
                        tr.replaceWith(0, tr.doc.content.size, view.state.schema.text(text))
                    );
                }
            } else {
                el.innerText = text;
                el.dispatchEvent(new Event('input', { bubbles: true }));
            }
        }""",
        [selector, text],
    )
    logger.debug("Tier 2 (JS evaluate) applied for: %s", selector)

    # Tier 3: trigger input event for framework rebinding
    try:
        await page.type(selector, "", delay=10)
    except Exception:
        pass


async def _paste_html_to_editor(page, content_text: str) -> None:
    """Paste formatted HTML into the ProseMirror editor via clipboard."""
    await page.locator(".ProseMirror").first.click()
    await page.wait_for_timeout(500)

    # Clear existing content
    await page.evaluate(
        """() => {
            const el = document.querySelector(".ProseMirror");
            if (!el) return;
            el.focus();
            const sel = window.getSelection();
            const range = document.createRange();
            range.selectNodeContents(el);
            sel.removeAllRanges();
            sel.addRange(range);
        }"""
    )
    await page.keyboard.press("Delete")
    await page.wait_for_timeout(300)

    # Build HTML
    formatted_html = build_wechat_html(content_text)
    logger.info("[DIAGNOSTIC] Generated HTML (first 3000 chars):\n%s", formatted_html[:3000])

    # Paste via clipboard
    await page.evaluate(
        """(html) => {
            const el = document.querySelector(".ProseMirror");
            if (!el) return;
            el.focus();
            const clipboardData = new DataTransfer();
            clipboardData.setData("text/html", html);
            clipboardData.setData("text/plain", html.replace(/<[^>]+>/g, ''));
            const pasteEvent = new ClipboardEvent("paste", {
                clipboardData: clipboardData,
                bubbles: true,
                cancelable: true,
            });
            el.dispatchEvent(pasteEvent);
        }""",
        formatted_html,
    )
    await page.wait_for_timeout(1000)

    # Diagnostic: check editor content after paste
    pm_html = await page.evaluate(
        """() => {
            const el = document.querySelector(".ProseMirror");
            return el ? el.innerHTML.substring(0, 5000) : "NULL";
        }"""
    )
    logger.info("[DIAGNOSTIC] ProseMirror after paste (first 5000 chars):\n%s", pm_html)


async def _upload_cover_to_wechat(page, cover_path: str) -> bool:
    """Upload cover image to the WeChat editor with multi-strategy + diagnostics.

    Tries up to 3 strategies per attempt, with 3 retry rounds.
    Takes diagnostic screenshots on each attempt.
    """
    logger.info("Uploading cover: %s", cover_path)

    for attempt in range(1, 4):
        logger.info("Cover upload attempt %d/3", attempt)

        strategies: list[tuple[str, Any]] = [
            ("click_button", _upload_via_click_button),
            ("file_input", _upload_via_file_input),
            ("js_injection", _upload_via_js),
        ]

        for strat_name, strat_fn in strategies:
            try:
                result = await strat_fn(page, cover_path)
                if result:
                    await _take_diagnostic_screenshot(page, f"cover_{strat_name}")
                    logger.info("Cover upload succeeded via: %s", strat_name)
                    verified = await _verify_cover_set(page)
                    if verified:
                        logger.info("Cover verified in editor")
                        return True
                    logger.warning("Cover upload reported success but verification failed")
            except Exception as e:
                logger.debug("Strategy %s failed: %s", strat_name, e)
                continue

        logger.warning("All strategies failed on attempt %d", attempt)
        if attempt < 3:
            await asyncio.sleep(3)

    logger.error("Cover upload failed after 3 attempts")
    await _take_diagnostic_screenshot(page, "cover_upload_fail")
    return False


async def _upload_via_click_button(page, cover_path: str) -> bool:
    """Strategy 1: Click cover button → file input → confirm."""
    selectors = [
        ".js_cover_btn_area",
        ".add_cover",
        '[class*="cover_btn"]',
        "a:has-text('封面')",
        "button:has-text('封面')",
        '[class*="upload_cover"]',
    ]
    clicked = False
    for sel in selectors:
        btn = page.locator(sel).first
        if await btn.count() > 0:
            await btn.click(force=True, timeout=5000)
            clicked = True
            logger.info("Cover button clicked via: %s", sel)
            break
    if not clicked:
        return False

    await page.wait_for_timeout(2000)
    try:
        await page.wait_for_selector('input[type="file"]', timeout=10000)
        await page.set_input_files('input[type="file"]', cover_path)
    except Exception:
        return False

    await page.wait_for_timeout(3000)
    for text in ["确定", "保存", "上传"]:
        btn = page.locator(f"button:has-text('{text}')").first
        if await btn.count() > 0:
            await btn.click(timeout=5000)
            await page.wait_for_timeout(1000)
            break
    return True


async def _upload_via_file_input(page, cover_path: str) -> bool:
    """Strategy 2: Direct file input set without clicking."""
    try:
        fi = page.locator('input[type="file"]')
        if await fi.count() > 0:
            await fi.first.set_input_files(cover_path)
            await page.wait_for_timeout(3000)
            for text in ["确定", "保存"]:
                btn = page.locator(f"button:has-text('{text}')").first
                if await btn.count() > 0:
                    await btn.click(timeout=5000)
                    await page.wait_for_timeout(1000)
                    return True
    except Exception:
        pass
    return False


async def _upload_via_js(page, cover_path: str) -> bool:
    """Strategy 3: JS injection to find and use file input + confirm dialog."""
    try:
        count = await page.evaluate(
            "document.querySelectorAll('input[type=\"file\"]').length"
        )
        logger.info("File inputs found via JS: %d", count)
        if count > 0:
            await page.locator('input[type="file"]').first.set_input_files(cover_path)
            await page.wait_for_timeout(3000)
            # Click confirm button in the upload dialog
            for text in ["确定", "保存", "上传", "完成"]:
                btn = page.locator(f'button:has-text("{text}")').first
                if await btn.count() > 0 and await btn.is_visible():
                    await btn.click(timeout=5000)
                    await page.wait_for_timeout(2000)
                    logger.info("Confirm button clicked via JS strategy: %s", text)
                    break
            return True
    except Exception as e:
        logger.debug("JS upload strategy failed: %s", e)
    return False


async def _verify_cover_set(page) -> bool:
    """Verify that a cover image was set on the article."""
    try:
        for sel in [
            ".js_cover_preview_area img",
            ".cover-preview img",
            ".preview_cover img",
            ".cover_info",
            ".cover_show_img",
            ".cover_edit_area img",
            ".js_cover_preview img",
        ]:
            loc = page.locator(sel).first
            if await loc.count() > 0:
                visible = await loc.is_visible()
                if visible:
                    logger.info("Cover verified via visible element: %s", sel)
                    return True
                src = await loc.get_attribute("src")
                if src:
                    logger.info("Cover verified via %s: src=%.80s...", sel, src)
                    return True

        has_cover = await page.evaluate(
            """() => {
                const coverArea = document.querySelector('.js_cover_preview_area');
                if (coverArea) {
                    const bg = window.getComputedStyle(coverArea).backgroundImage;
                    if (bg && bg !== 'none') return true;
                }
                const imgs = document.querySelectorAll(
                    'img[src*="cover"], img[src*="mmbiz"], img[src*="image"]'
                );
                if (imgs.length > 0) return true;
                const delBtns = document.querySelectorAll(
                    '.js_cover_del_btn, .js_cover_edit_btn, .js_cover_delete_btn'
                );
                return delBtns.length > 0;
            }"""
        )
        return bool(has_cover)
    except Exception:
        return False


async def _verify_draft(page, subject: str, token: str | None = None) -> bool:
    """Verify that the draft appears in the article list (3 retries)."""
    for attempt in range(3):
        # Re-extract token in case it expired
        try:
            live_token = await _extract_token(page)
            t = live_token if live_token else (token or "***")
        except Exception:
            t = token or "***"

        list_url = (
            "https://mp.weixin.qq.com/cgi-bin/appmsg"
            "?begin=0&count=10&type=77&action=list_card"
            f"&token={t}&lang=zh_CN"
        )
        await page.goto(list_url, wait_until="networkidle")
        await page.wait_for_timeout(5000)

        if await page.get_by_text(subject, exact=True).count() > 0:
            return True
        logger.warning("Verification attempt %d/3 failed, retrying...", attempt + 1)

    return False


async def _take_diagnostic_screenshot(page, label: str) -> str:
    """Save a diagnostic screenshot on error."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs(AUTH_DIR, exist_ok=True)
    path = os.path.join(AUTH_DIR, f"diagnostic_{label}_{ts}.png")
    await page.screenshot(path=path)
    logger.warning("Diagnostic screenshot saved: %s", path)
    logger.warning("  URL at capture: %s", page.url)
    return path
