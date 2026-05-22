"""
WeChat Official Account article publisher using Playwright automation.

Core flow:
  1. Extract email content (or fallback to local file)
  2. Generate cover image (AI → gradient fallback)
  3. Launch headless Chromium, log into MP.weixin.qq.com
  4. Fill title + HTML body into the editor
  5. Upload cover image
  6. Set article collection (album/tag)
  7. Set original declaration with quick reprint toggle + author name
  8. Save as draft
  9. Verify draft exists in the article list
"""

import asyncio
import glob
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
    logger.info("[Step 1/8] Extracting content...")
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
    logger.info("[Step 2/8] Generating cover image...")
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
    finally:
        # ── Cleanup: remove generated files after publish ────
        if cover_path:
            cleanup_old_covers(max_age_days=0)
            logger.info("Cleaned up cover files after publish")
        _cleanup_diagnostic_covers()


# ── Playwright automation ──────────────────────────────────────────


def _cleanup_diagnostic_covers() -> None:
    """Remove diagnostic_cover*.png screenshots from auth dir after publish."""
    pattern = os.path.join(AUTH_DIR, "diagnostic_cover*.png")
    files = sorted(glob.glob(pattern))
    for f in files:
        try:
            os.remove(f)
            logger.debug("Removed diagnostic screenshot: %s", f)
        except OSError as e:
            logger.warning("Failed to remove %s: %s", f, e)
    if files:
        logger.info("Cleaned up %d diagnostic cover screenshot(s)", len(files))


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
            logger.info("[Step 3/8] Authenticating...")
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
            logger.info("[Step 4/8] Navigating to editor...")
            editor_url = (
                "https://mp.weixin.qq.com/cgi-bin/appmsg"
                "?t=media/appmsg_edit_v2&action=edit&isNew=1"
                f"&type=77&token={token}&lang=zh_CN"
            )
            await page.goto(editor_url, wait_until="networkidle", timeout=60000)
            await page.wait_for_timeout(2000)
            # Wait for ProseMirror editor to be fully initialized
            await page.wait_for_selector(".ProseMirror", timeout=30000)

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

            # ── Step 5: Upload cover image via body → cover-from-body flow ──
            #
            # Flow:
            #   1. Upload cover image into editor body (正文) via toolbar 图片 → 本地上传
            #   2. Click cover settings → "从正文选择" → pick image → set as cover
            logger.info("[Step 5/8] Setting cover image via body upload...")
            if cover_path:
                # Step 5a: Upload image to editor body
                body_ok = await _upload_image_to_body(page, cover_path)
                if body_ok:
                    logger.info("Image uploaded to body, now setting cover from body...")
                    # Step 5b: Set cover from body images
                    cover_ok = await _set_cover_from_body(page)
                    if cover_ok:
                        logger.info("Cover set successfully via body upload + cover-from-body!")
                    else:
                        logger.warning("Cover-from-body selection failed, article will save without cover")
                else:
                    logger.warning("Body image upload failed, skipping cover")
            else:
                logger.warning("No cover to upload, skipping")

            # ── Step 6: Collection setup ─────────────────────────────
            logger.info("[Step 6/9] Collection setup...")
            await _set_collection(page)

            # ── Step 7: Original declaration ──────────────────────────
            logger.info("[Step 7/9] Original declaration...")
            await _set_original_article(page)

            # ── Step 8: Save draft ──────────────────────────────────
            logger.info("[Step 8/9] Saving to draft...")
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

            # ── Step 9: Verify ──────────────────────────────────────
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


async def _upload_image_to_body(page, image_path: str) -> bool:
    """Upload an image into the editor body via toolbar '图片' → '本地上传'.

    This is used to insert the cover image into the article body so it can
    later be selected via '从正文选择' as the article cover.
    """
    logger.info("Uploading image to editor body: %s", image_path)

    # Step 1: Click '图片' button in the editor toolbar
    try:
        clicked = await page.evaluate(
            """() => {
                const allEls = document.querySelectorAll('button, a, span, div');
                for (const el of allEls) {
                    if (el.textContent && el.textContent.trim() === '图片' && el.offsetParent !== null) {
                        el.click();
                        return true;
                    }
                }
                return false;
            }"""
        )
        if not clicked:
            logger.warning("Could not find '图片' button in toolbar")
            return False
        logger.info("Clicked toolbar '图片'")
    except Exception as e:
        logger.warning("Failed to click '图片' button: %s", e)
        return False

    await page.wait_for_timeout(1000)

    # Step 2: Click '本地上传' in the submenu
    try:
        clicked = await page.evaluate(
            """() => {
                const allEls = document.querySelectorAll('button, a, li, span, div');
                for (const el of allEls) {
                    if (el.textContent && el.textContent.trim() === '本地上传' && el.offsetParent !== null) {
                        el.click();
                        return true;
                    }
                }
                return false;
            }"""
        )
        if not clicked:
            logger.warning("Could not find '本地上传' option")
            return False
        logger.info("Clicked '本地上传'")
    except Exception as e:
        logger.warning("Failed to click '本地上传': %s", e)
        return False

    await page.wait_for_timeout(1000)

    # Step 3: Set file input
    try:
        await page.wait_for_selector('input[type="file"]', timeout=10000)
        await page.locator('input[type="file"]').first.set_input_files(image_path)
        logger.info("Image file set: %s", image_path)
    except Exception as e:
        logger.warning("Failed to set file input: %s", e)
        return False

    # Step 4: Wait for image to upload and render in the editor
    await page.wait_for_timeout(5000)

    # Step 5: Click confirm if an upload dialog appears
    try:
        for text in ["确定", "保存", "完成", "上传"]:
            btn = page.locator(f"button:has-text('{text}')").first
            if await btn.count() > 0 and await btn.is_visible():
                await btn.click(timeout=3000)
                await page.wait_for_timeout(1000)
                logger.info("Clicked confirm after image upload: %s", text)
                break
    except Exception:
        pass

    await page.wait_for_timeout(3000)
    logger.info("Image upload to body completed")
    return True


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
    logger.info("Cover upload strategy: click_button succeeded")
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
                    logger.info("Cover upload strategy: file_input succeeded")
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
            logger.info("Cover upload strategy: js_injection succeeded")
            return True
    except Exception as e:
        logger.debug("JS upload strategy failed: %s", e)
    return False


async def _set_cover_from_body(page) -> bool:
    """Set article cover by selecting body image via '从正文选择'.

    Flow:
      1. Click the cover settings button (right panel) → opens dropdown
      2. Click '从正文选择' (Select from body) option → opens image picker dialog
      3. Select the first body image in the dialog
      4. Click 下一步 → dialog closes, cover is set automatically
      5. Verify cover preview appears in the right panel
    """
    logger.info("Setting cover from body images...")

    # Step 1: Click cover settings button in the right panel
    cover_settings = page.locator(".setting-group__cover_primary").first
    if await cover_settings.count() == 0:
        logger.warning("Cover settings panel not found")
        return False

    try:
        await cover_settings.click(force=True, timeout=5000)
    except Exception as e:
        logger.warning("Cover settings button click failed: %s", e)
        return False
    await page.wait_for_timeout(3000)
    logger.info("Cover settings dropdown opened")

    # Step 2: Click '从正文选择' option via JS (bypass dropdown visibility)
    try:
        clicked = await page.evaluate(
            """() => {
                const el = document.querySelector('.js_selectCoverFromContent');
                if (el) {
                    el.click();
                    return true;
                }
                return false;
            }"""
        )
        if not clicked:
            logger.warning("Could not find '从正文选择' option")
            return False
        logger.info("Clicked '从正文选择' via JS evaluate")
    except Exception as e:
        logger.warning("Failed to click '从正文选择': %s", e)
        return False

    # Step 3: Wait for WeUI image picker dialog, then select the first image
    await page.wait_for_timeout(3000)
    logger.info("Image picker dialog opened, selecting body image...")

    # Step 3a: Find and click the image selection item
    image_selected = False
    try:
        selected = await page.evaluate(
            """() => {
                // Find the VISIBLE WeUI dialog (filter out hidden account-switch dialogs)
                const allDialogs = document.querySelectorAll('.weui-desktop-dialog');
                let dlg = null;
                for (const d of allDialogs) {
                    if (d.offsetParent !== null) { dlg = d; break; }
                }
                if (!dlg) return false;
                const dialogBody = dlg.querySelector('.weui-desktop-dialog__bd');
                if (!dialogBody) return false;

                // Strategy 1: click any visible clickable item with background-image style
                const clickable = dialogBody.querySelectorAll('li, [class*="item"], [class*="media"]');
                for (const el of clickable) {
                    if (el.offsetParent !== null) {
                        const hasImg = el.querySelector('[style*="background-image"], img');
                        if (hasImg) {
                            el.click();
                            return true;
                        }
                    }
                }

                // Strategy 2: click any visible element with background-image
                const items = dialogBody.querySelectorAll('[style*="background-image"]');
                for (const item of items) {
                    if (item.offsetParent !== null) {
                        // Click the closest clickable ancestor
                        let target = item;
                        while (target && target !== dialogBody) {
                            if (target.tagName === 'LI' || target.tagName === 'DIV' || target.tagName === 'SPAN') {
                                target.click();
                                return true;
                            }
                            target = target.parentElement;
                        }
                    }
                }
                return false;
            }"""
        )
        if selected:
            logger.info("Selected dialog image item successfully")
            image_selected = True
    except Exception as e:
        logger.warning("Image item selection failed: %s", e)

    if not image_selected:
        logger.warning("Could not select any body image in dialog")
        return False

    # Step 3b: Wait for 下一步 button to become enabled
    logger.info("等待'下一步'按钮变为可用...")
    try:
        await page.wait_for_function(
            """() => {
                const btn = document.querySelector('.weui-desktop-btn_primary');
                if (!btn) return false;
                // Verify this is the 下一步 button, not the login/logout button
                const parent = btn.closest('.weui-desktop-dialog__ft');
                return parent && !btn.disabled && parent.offsetParent !== null;
            }""",
            timeout=5000,
        )
        logger.info("下一步按钮已变为可用")
    except Exception:
        logger.warning("下一步按钮未在5秒内变为可用，尝试继续")

    await page.wait_for_timeout(500)

    # Step 4: Click 下一步 button in the dialog footer
    logger.info("点击'下一步'按钮...")
    next_clicked = False

    # Strategy 1: Use JS to find and click the 下一步 button within the dialog footer
    try:
        clicked = await page.evaluate(
            """() => {
                // Find the dialog footer that contains 下一步 button
                const footers = document.querySelectorAll('.weui-desktop-dialog__ft');
                for (const ft of footers) {
                    if (ft.offsetParent === null) continue;
                    const btn = ft.querySelector('.weui-desktop-btn_primary');
                    if (btn && btn.textContent && btn.textContent.trim() === '下一步') {
                        btn.click();
                        return true;
                    }
                }
                return false;
            }"""
        )
        if clicked:
            logger.info("Clicked 下一步 via JS on .weui-desktop-dialog__ft .weui-desktop-btn_primary")
            next_clicked = True
    except Exception as e:
        logger.warning("JS click on 下一步 failed: %s", e)

    # Strategy 2: Playwright locator scoped to dialog footer
    if not next_clicked:
        try:
            # Get the visible dialog footer
            dialog_ft = page.locator('.weui-desktop-dialog__ft').first
            if await dialog_ft.count() > 0:
                next_btn = dialog_ft.locator("button:has-text('下一步')").first
                if await next_btn.count() > 0:
                    await next_btn.click(timeout=3000)
                    next_clicked = True
                    logger.info("Clicked 下一步 via Playwright scoped locator")
        except Exception as e:
            logger.warning("Playwright scoped click failed: %s", e)

    # Strategy 3: Text locator
    if not next_clicked:
        try:
            next_btn = page.locator("text=下一步").first
            if await next_btn.count() > 0:
                await next_btn.click(timeout=3000)
                next_clicked = True
                logger.info("Clicked 下一步 via text locator")
        except Exception:
            pass

    if not next_clicked:
        logger.warning("Could not click 下一步 button")
        return False

    # ── Step 5: Handle dialog transition after clicking 下一步 ─────
    # After clicking 下一步 on the image picker, a crop dialog (编辑封面)
    # may appear with "确认"/"取消" buttons. Must click "确认" to commit.
    await _take_diagnostic_screenshot(page, "cover_after_next")
    await page.wait_for_timeout(2000)

    logger.info("检查弹窗状态，处理裁剪弹窗...")
    crop_handled = False
    for dw in range(12):  # poll up to 12s
        await page.wait_for_timeout(1000)
        try:
            dialog_state = await page.evaluate(
                """() => {
                    const dialogs = document.querySelectorAll('.weui-desktop-dialog');
                    for (const d of dialogs) {
                        if (d.offsetParent === null) continue;
                        const text = d.textContent || '';
                        const hasConfirm = text.includes('确认');
                        const hasCancel = text.includes('取消');
                        const hasNext = text.includes('下一步');
                        if (hasConfirm && hasCancel && !hasNext) {
                            return 'crop';
                        }
                        if (hasNext && hasCancel) {
                            return 'picker';
                        }
                    }
                    return 'none';
                }"""
            )
            logger.info("Dialog state at %ds: %s", dw + 1, dialog_state)

            if dialog_state == 'crop':
                logger.info("编辑封面 dialog detected")
                await _take_diagnostic_screenshot(page, "cover_crop_dialog_open")
                # Wait for dialog to fully render (image loads, buttons appear)
                await page.wait_for_timeout(2000)

                # Click confirm button within the dialog footer only
                # Find the crop dialog by its title, then scope to its footer
                visible_dlg = page.locator('.weui-desktop-dialog').filter(has_text='编辑封面')
                dialog_ft = visible_dlg.locator('.weui-desktop-dialog__ft')
                for pw_attempt in range(3):
                    for confirm_text in ["确认", "确定", "完成"]:
                        try:
                            btn = dialog_ft.locator(f"button:has-text('{confirm_text}')")
                            if await btn.count() > 0:
                                await btn.first.click(timeout=3000)
                                crop_handled = True
                                logger.info("Clicked %s in dialog footer", confirm_text)
                                break
                        except Exception as e:
                            logger.debug("Confirm button click failed: %s", e)
                    if crop_handled:
                        break
                    await page.wait_for_timeout(1000)

                if not crop_handled:
                    # If only 上一步 is available, the dialog might be loading
                    # Try clicking 上一步 then re-do the selection
                    logger.warning("No confirm button found in crop dialog, checking state...")
                    await _take_diagnostic_screenshot(page, "cover_crop_no_confirm")

                if crop_handled:
                    await page.wait_for_timeout(2000)
                    break

            elif dialog_state == 'none':
                logger.info("No dialog visible, cover may already be committed")
                break

            elif dialog_state == 'picker':
                logger.info("Still on picker dialog, waiting for transition...")
        except Exception as e:
            logger.warning("Dialog poll error: %s", e)

    if not crop_handled:
        logger.warning("Crop dialog was not detected or handled; cover may not be committed")

    await _take_diagnostic_screenshot(page, "cover_after_crop_check")

    # ── Step 6: Verify cover is set ────────────────────────────────
    logger.info("验证封面是否已设置...")
    cover_set = False
    for verify_poll in range(8):
        await page.wait_for_timeout(1500)
        try:
            has_cover = await page.evaluate(
                """() => {
                    const coverArea = document.querySelector('.setting-group__cover_primary');
                    if (!coverArea) return false;
                    const hasPreview = coverArea.querySelector('img') !== null;
                    const hasCoverBg = coverArea.querySelector('[style*="background-image"]') !== null;
                    const hasCoverClass = coverArea.querySelector('.cover_drop_inner_wrp') !== null;
                    return hasPreview || hasCoverBg || hasCoverClass;
                }"""
            )
            if has_cover:
                cover_set = True
                logger.info("Cover preview detected in right panel - cover set successfully!")
                await _take_diagnostic_screenshot(page, "cover_set_success")
                break
            logger.info("Polling cover verification... %d/8", verify_poll + 1)
        except Exception as e:
            logger.warning("Cover verification poll error: %s", e)

    if not cover_set:
        logger.warning("Cover not detected after verification")
        await _take_diagnostic_screenshot(page, "cover_not_set")

    await page.wait_for_timeout(2000)

    logger.info("Cover selection from body completed (cover_set=%s)", cover_set)
    return cover_set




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


async def _set_collection(page, collection_name: str | None = None) -> bool:
    """Set article collection (album/tag) in the right panel.

    Must be called BEFORE opening the 原创声明 dialog (while page is clear).
    Steps:
    1. Click "未添加" next to 合集
    2. Click the "请选择合集" input in the popup to open dropdown
    3. Select the target collection name from the dropdown
    4. Click "确认" to close the popup

    Failure is non-fatal: logs warning, proceeds without setting.
    """
    from src.config import COLLECTION_NAME

    collection = collection_name or COLLECTION_NAME
    logger.info("[合集] Setting collection: %s", collection)

    # ── Step 1: Click "未添加" next to 合集 ─────────────────────────
    logger.info("[合集] Step 1: Clicking 未添加...")
    not_added_clicked = False

    for sel in [
        '#js_article_tags_area span:has-text("未添加")',
        '#js_article_tags_area label div span:has-text("未添加")',
        'span.lbl_content_after.lbl_content_desc:has-text("未添加")',
    ]:
        try:
            el = page.locator(sel).first
            if await el.count() > 0 and await el.is_visible(timeout=3000):
                await el.click(force=True, timeout=3000)
                not_added_clicked = True
                logger.info("[合集] Clicked 未添加 via Playwright: %s", sel)
                break
        except Exception as e:
            logger.warning("[合集] Selector %s failed: %s", sel, e)

    if not not_added_clicked:
        not_added_clicked = await page.evaluate("""() => {
            const sel = document.querySelector('#js_article_tags_area .js_article_tags_content');
            if (sel && sel.offsetParent !== null && sel.textContent.trim() === '未添加') {
                sel.click(); return true;
            }
            const all = document.querySelectorAll('span, div, label');
            for (const el of all) {
                if (el.offsetParent !== null && el.textContent.trim() === '未添加') {
                    el.click(); return true;
                }
            }
            return false;
        }""")
        if not_added_clicked:
            logger.info("[合集] Clicked 未添加 via JS evaluate")

    if not not_added_clicked:
        logger.warning("[合集] Could not find 未添加, proceeding without collection")
        return False

    await page.wait_for_timeout(1000)

    # ── Step 2: Click "请选择合集" input in popup ───────────────────
    logger.info("[合集] Step 2: Clicking 请选择合集 input...")
    input_clicked = False

    try:
        inp = page.locator('input[placeholder="请选择合集"]').first
        if await inp.count() > 0 and await inp.is_visible(timeout=3000):
            await inp.click(force=True, timeout=3000)
            await page.wait_for_timeout(500)
            input_clicked = True
            logger.info("[合集] Clicked 请选择合集 via Playwright")
    except Exception as e:
        logger.warning("[合集] Input selector failed: %s", e)

    if not input_clicked:
        input_clicked = await page.evaluate("""() => {
            const inp = document.querySelector('input[placeholder="请选择合集"]');
            if (inp && inp.offsetParent !== null) {
                inp.focus(); inp.click();
                return true;
            }
            return false;
        }""")
        if input_clicked:
            await page.wait_for_timeout(500)
            logger.info("[合集] Clicked 请选择合集 via JS evaluate")

    if not input_clicked:
        logger.warning("[合集] Could not find 请选择合集 input, proceeding")
        return False

    await page.wait_for_timeout(500)

    # ── Step 3: Select collection from dropdown ────────────────────
    logger.info("[合集] Step 3: Selecting %s from dropdown...", collection)
    selected = False

    try:
        opt = page.locator(f'li.select-opt-li:has-text("{collection}")').first
        if await opt.count() > 0 and await opt.is_visible(timeout=3000):
            await opt.click(force=True, timeout=3000)
            selected = True
            logger.info("[合集] Selected %s via Playwright", collection)
    except Exception as e:
        logger.warning("[合集] Option selector failed: %s", e)

    if not selected:
        selected = await page.evaluate("""(name) => {
            const items = document.querySelectorAll('li.select-opt-li');
            for (const item of items) {
                if (item.textContent.trim() === name && item.offsetParent !== null) {
                    item.click(); return true;
                }
            }
            const all = document.querySelectorAll('li');
            for (const item of all) {
                if (item.textContent.trim() === name && item.offsetParent !== null) {
                    item.click(); return true;
                }
            }
            return false;
        }""", collection)
        if selected:
            logger.info("[合集] Selected %s via JS evaluate", collection)

    if not selected:
        logger.warning("[合集] Could not find '%s' in dropdown, proceeding", collection)
        return False

    await page.wait_for_timeout(500)

    # ── Step 4: Click 确认 ─────────────────────────────────────────
    logger.info("[合集] Step 4: Clicking 确认...")
    confirmed = False

    for sel in [
        'button.weui-desktop-btn_primary',  # The confirm button in popup
        'button:has-text("确认")',
    ]:
        try:
            btn = page.locator(sel).first
            if await btn.count() > 0 and await btn.is_visible(timeout=3000):
                await btn.click(force=True, timeout=3000)
                confirmed = True
                logger.info("[合集] Clicked 确认 via Playwright: %s", sel)
                break
        except Exception as e:
            logger.warning("[合集] Confirm selector %s failed: %s", sel, e)

    if not confirmed:
        confirmed = await page.evaluate("""() => {
            // Scope to the collection popup (an mp-image-product-dialog)
            const dialogs = document.querySelectorAll('mp-image-product-dialog');
            for (const d of dialogs) {
                if (d.offsetParent === null) continue;
                if ((d.textContent || '').includes('合集')) {
                    const btn = d.querySelector('.weui-desktop-btn_primary, button');
                    if (btn && btn.textContent.trim() === '确认') {
                        btn.click(); return true;
                    }
                }
            }
            // Fallback
            const btns = document.querySelectorAll('button');
            for (const btn of btns) {
                if (btn.textContent.trim() === '确认' && btn.offsetParent !== null) {
                    btn.click(); return true;
                }
            }
            return false;
        }""")
        if confirmed:
            logger.info("[合集] Clicked 确认 via JS evaluate")

    if confirmed:
        logger.info("[合集] ✅ Collection set to: %s", collection)
        return True
    else:
        logger.warning("[合集] Could not click 确认, proceeding anyway")
        return False


async def _set_original_article(page, author: str | None = None) -> bool:
    """Toggle 原创声明 on and fill author name.

    Does NOT click "确定" / close the dialog — the WeChat editor captures
    the declaration state (toggle + checkbox + author name) directly into
    the form, even with the dialog still open. Saving the draft preserves it.

    Returns True if declaration was successfully applied.
    Failure is non-fatal: logs warning, proceeds without declaration.
    """
    from src.config import AUTHOR_NAME

    author = author or AUTHOR_NAME

    # ── Step 1: Find and click 原创 toggle ───────────────────────────
    logger.info("[原创声明] Step 1: Finding 原创 toggle...")
    toggle_clicked = False

    # Strategy A: Playwright locators
    toggle_selectors = [
        '#js_original',                           # WeChat MP 原创 section ID
        '#js_original .setting-group__switch',     # Switch toggle within section
        '#js_original .weui-desktop-switch',       # WeUI switch component
        '.setting-group__title:has-text("原创")',
        'span:has-text("声明原创")',
        'label:has-text("原创声明")',
        'button:has-text("声明原创")',
    ]
    for sel in toggle_selectors:
        try:
            el = page.locator(sel).first
            if await el.count() > 0 and await el.is_visible():
                await el.click(force=True, timeout=5000)
                logger.info("[原创声明] Clicked 原创 via Playwright: %s", sel)
                await _take_diagnostic_screenshot(page, "original_toggle_clicked")
                toggle_clicked = True
                break
        except Exception as e:
            logger.warning("[原创声明] Toggle selector %s failed: %s", sel, e)

    # Strategy B: JS evaluate broad search (fallback)
    if not toggle_clicked:
        toggle_clicked = await page.evaluate("""() => {
            // Priority 1: Click the #js_original section directly
            const jsOrig = document.querySelector('#js_original');
            if (jsOrig && jsOrig.offsetParent !== null) {
                // Try to find a switch/checkbox inside
                const sw = jsOrig.querySelector('.setting-group__switch, .weui-desktop-switch, input[type="checkbox"]');
                if (sw && sw.offsetParent !== null) { sw.click(); return true; }
                // Otherwise click the title
                const title = jsOrig.querySelector('.setting-group__title');
                if (title && title.offsetParent !== null) { title.click(); return true; }
                // Fallback: click the section itself
                jsOrig.click();
                return true;
            }
            // Priority 2: Exact text match for "原创" in setting-group__title
            const titles = document.querySelectorAll('.setting-group__title');
            for (const el of titles) {
                if (el.textContent.trim() === '原创' && el.offsetParent !== null) {
                    el.click();
                    return true;
                }
            }
            // Priority 3: Exact text match for "声明原创" / "原创声明"
            const texts = ['声明原创', '原创声明'];
            for (const t of texts) {
                const els = document.querySelectorAll('span, label, div, button, a');
                for (const el of els) {
                    if (el.textContent.trim() === t && el.offsetParent !== null) {
                        el.click();
                        return true;
                    }
                }
            }
            // Priority 4: Tag-whitelisted exact match
            const allEls = document.querySelectorAll('button, label, span, div');
            for (const el of allEls) {
                const txt = (el.textContent || '').trim();
                if (el.offsetParent !== null
                    && (txt === '声明原创' || txt === '原创声明' || txt === '原创')
                    && (el.tagName === 'BUTTON' || el.tagName === 'LABEL' || el.tagName === 'SPAN' || el.tagName === 'DIV')
                    && txt.length < 20) {
                    el.click();
                    return true;
                }
            }
            return false;
        }""")
        if toggle_clicked:
            logger.info("[原创声明] Clicked 原创 via JS evaluate")

    if not toggle_clicked:
        await _take_diagnostic_screenshot(page, "original_toggle_not_found")
        logger.warning("[原创声明] Could not find 原创 toggle, proceeding without declaration")
        return False

    # ── Step 2: Check the original declaration agreement ─────────────
    logger.info("[原创声明] Step 2: Checking original agreement...")
    await page.wait_for_timeout(800)
    agreement_checked = False

    # Strategy A: Playwright locator - click the actual checkbox icon
    for ag_sel in [
        'mp-image-product-dialog i.weui-desktop-icon-checkbox',
        '.claim__original-dialog i.weui-desktop-icon-checkbox',
        'i.weui-desktop-icon-checkbox',
        'mp-image-product-dialog .original_agreement label',
        '.claim__original-dialog .original_agreement label',
        'label:has-text("我已阅读并同意")',
    ]:
        try:
            el = page.locator(ag_sel).first
            if await el.count() > 0 and await el.is_visible(timeout=3000):
                await el.click(force=True, timeout=3000)
                logger.info("[原创声明] Agreement checkbox clicked via Playwright: %s", ag_sel)
                await _take_diagnostic_screenshot(page, "original_agreement_checked")
                agreement_checked = True
                await page.wait_for_timeout(500)
                break
        except Exception as e:
            logger.warning("[原创声明] Agreement selector %s failed: %s", ag_sel, e)

    # Strategy B: JS evaluate - direct checkbox manipulation
    if not agreement_checked:
        agreement_checked = await page.evaluate("""() => {
            const selectors = ['mp-image-product-dialog', '.claim__original-dialog', '.original_dialog', '.weui-desktop-dialog'];
            for (const sel of selectors) {
                const dialogs = document.querySelectorAll(sel);
                for (const d of dialogs) {
                    if (d.offsetParent === null) continue;
                    const icon = d.querySelector('i.weui-desktop-icon-checkbox');
                    if (icon && icon.offsetParent !== null) {
                        icon.click();
                        icon.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
                        const label = icon.closest('label');
                        if (label) {
                            label.click();
                            label.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
                        }
                        return true;
                    }
                    const label = d.querySelector('.original_agreement label');
                    if (label && label.offsetParent !== null) {
                        label.click();
                        return true;
                    }
                }
            }
            return false;
        }""")
        if agreement_checked:
            await page.wait_for_timeout(500)
            logger.info("[原创声明] Agreement checkbox clicked via JS evaluate")

    if not agreement_checked:
        logger.warning("[原创声明] Could not find agreement checkbox, proceeding anyway")

    # ── Step 2b: Fill author name (AFTER agreement, to avoid React reset) ──
    logger.info("[原创声明] Step 2b: Filling author name: %s", author)
    await page.wait_for_timeout(500)

    author_filled = False

    # Strategy A: Use locator.fill() with force=True to bypass overlay
    try:
        inp = page.locator('input.js_author').first
        if await inp.count() > 0:
            await inp.wait_for(state='visible', timeout=5000)
            await page.wait_for_timeout(300)
            await inp.fill(author, force=True)
            await page.wait_for_timeout(500)
            actual_value = await inp.input_value()
            if actual_value == author:
                author_filled = True
                logger.info("[原创声明] Author name filled via fill(force=True), verified: %s", actual_value)
            else:
                logger.warning("[原创声明] fill() mismatch: '%s' vs '%s'", actual_value, author)
        else:
            logger.warning("[原创声明] input.js_author not found")
    except Exception as e:
        logger.warning("[原创声明] fill(force=True) failed: %s", e)

    # Strategy B: JS + InputEvent (if fill failed)
    if not author_filled:
        logger.warning("[原创声明] fill() failed, trying InputEvent approach...")
        result = await page.evaluate("""(author) => {
            const inp = document.querySelector('input.js_author');
            if (!inp) return JSON.stringify({ok: false, reason: 'input not found'});
            // Focus first to ensure React is listening
            inp.focus();
            // Set value with native setter + InputEvent
            const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
            setter.call(inp, author);
            inp.dispatchEvent(new Event('input', { bubbles: true }));
            inp.dispatchEvent(new Event('change', { bubbles: true }));
            inp.dispatchEvent(new Event('blur', { bubbles: true }));
            // Wait for React to process
            return new Promise(resolve => {
                setTimeout(() => {
                    const finalValue = inp.value;
                    const rendered = inp.getAttribute('value') || inp.value;
                    resolve(JSON.stringify({ok: finalValue === author, actual: finalValue, rendered: rendered}));
                }, 200);
            });
        }""" , author)
        parsed = json.loads(result)
        if parsed.get('ok'):
            author_filled = True
            logger.info("[原创声明] Author name filled via InputEvent, verified: %s", parsed.get('actual'))
        else:
            logger.warning("[原创声明] InputEvent approach failed: %s", parsed)

    if author_filled:
        await _take_diagnostic_screenshot(page, "original_author_filled")

    # ── Step 3: Toggle on 快捷转载 (quick reprint) ─────────────────
    logger.info("[原创声明] Step 3: Toggling 快捷转载...")
    reprint_toggled = False

    for rp_sel in [
        'mp-image-product-dialog .weui-desktop-switch',
        'mp-image-product-dialog .weui-desktop-switch__box',
        'mp-image-product-dialog label > div.weui-desktop-switch__box',
    ]:
        try:
            el = page.locator(rp_sel).first
            if await el.count() > 0 and await el.is_visible(timeout=3000):
                await el.click(force=True, timeout=3000)
                reprint_toggled = True
                logger.info("[原创声明] 快捷转载 toggled via Playwright: %s", rp_sel)
                break
        except Exception as e:
            logger.warning("[原创声明] 快捷转载 selector %s failed: %s", rp_sel, e)

    if not reprint_toggled:
        reprint_toggled = await page.evaluate("""() => {
            const dlg = document.querySelector('mp-image-product-dialog');
            if (!dlg || dlg.offsetParent === null) return false;
            const box = dlg.querySelector('.weui-desktop-switch__box');
            if (box && box.offsetParent !== null) { box.click(); return true; }
            // Broader search: find labels with "转载" text
            const labels = dlg.querySelectorAll('label');
            for (const label of labels) {
                const txt = label.textContent || '';
                if (txt.includes('转载') && label.offsetParent !== null) {
                    const d = label.querySelector('div');
                    if (d) { d.click(); return true; }
                    label.click(); return true;
                }
            }
            return false;
        }""")
        if reprint_toggled:
            logger.info("[原创声明] 快捷转载 toggled via JS evaluate")

    if not reprint_toggled:
        logger.warning("[原创声明] Could not toggle 快捷转载, proceeding anyway")

    # ── Done: dialog stays open, state is already captured ─────────
    # WeChat editor stores the declaration state on the form even while
    # the <mp-image-product-dialog> is still visible, so we proceed
    # directly to saving the draft.
    ok = toggle_clicked and agreement_checked and author_filled
    if ok:
        logger.info("[原创声明] ✅ Original declaration applied (dialog kept open, state captured)")
    else:
        logger.warning("[原创声明] ⚠️ Incomplete declaration (toggle=%s, agreement=%s, author=%s)",
                       toggle_clicked, agreement_checked, author_filled)
    return ok


async def _take_diagnostic_screenshot(page, label: str) -> str:
    """Save a diagnostic screenshot on error."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs(AUTH_DIR, exist_ok=True)
    path = os.path.join(AUTH_DIR, f"diagnostic_{label}_{ts}.png")
    await page.screenshot(path=path)
    logger.warning("Diagnostic screenshot saved: %s", path)
    logger.warning("  URL at capture: %s", page.url)
    return path
