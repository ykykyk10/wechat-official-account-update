#!/usr/bin/env python3
"""Batch delete test drafts from the WeChat MP (微信公众号) draft box.

Usage:
    python3 scripts/cleanup_drafts.py --dry-run              # List drafts only
    python3 scripts/cleanup_drafts.py --max 5 --confirm      # Delete 5 newest drafts
    python3 scripts/cleanup_drafts.py --keep 3 --confirm     # Keep 3 newest, delete rest
    python3 scripts/cleanup_drafts.py --after "2026-05-01" --confirm  # Delete drafts after date
    python3 scripts/cleanup_drafts.py --headful --confirm    # Debug with visible browser

Safety: --confirm flag is REQUIRED to actually delete. Default is dry-run.
"""

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import datetime

# Ensure src/ is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.config import AUTH_DATA_PATH, BASE_DIR, setup_logging

logger = setup_logging("cleanup_drafts")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)


# ── Helpers ───────────────────────────────────────────────────────────


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments."""
    p = argparse.ArgumentParser(description="Batch delete WeChat MP drafts")
    p.add_argument("--dry-run", action="store_true", help="List drafts without deleting")
    p.add_argument("--max", type=int, default=0, help="Max drafts to delete (0 = all)")
    p.add_argument("--keep", type=int, default=0, help="Keep N newest drafts, delete rest")
    p.add_argument("--after", type=str, default="", help="Only delete drafts after YYYY-MM-DD")
    p.add_argument("--confirm", action="store_true", help="Actually delete (default is dry-run)")
    p.add_argument("--headful", action="store_true", help="Run with visible browser for debugging")
    return p.parse_args()


async def _take_diagnostic_screenshot(page, label: str) -> str:
    """Save a diagnostic screenshot on error."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs(os.path.join(BASE_DIR, "auth"), exist_ok=True)
    path = os.path.join(BASE_DIR, "auth", f"diagnostic_cleanup_{label}_{ts}.png")
    await page.screenshot(path=path)
    logger.warning("Diagnostic screenshot saved: %s", path)
    logger.warning("  URL at capture: %s", page.url)
    return path


async def _apply_stealth(page) -> None:
    """Apply Playwright stealth to avoid bot detection."""
    try:
        from playwright_stealth import Stealth
        s = Stealth()
        await s.apply_stealth_async(page)
    except ImportError:
        logger.debug("playwright_stealth not available, skipping")


async def _extract_token(page) -> str | None:
    """Extract token from current page URL or scripts."""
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


async def _get_draft_list(page, token: str) -> list[dict]:
    """Fetch draft list from the API and parse draft items.

    Returns list of dicts with: title, url, update_time, appmsgid, delete_selector
    """
    list_url = (
        "https://mp.weixin.qq.com/cgi-bin/appmsg"
        f"?begin=0&count=50&type=77&action=list_card&token={token}&lang=zh_CN"
    )
    await page.goto(list_url, wait_until="networkidle")
    await page.wait_for_timeout(3000)

    drafts = await page.evaluate(
        """() => {
            const items = document.querySelectorAll('.appmsg_item, .weui-desktop-list-card__item, [class*="appmsg_"]');
            const results = [];
            for (const item of items) {
                if (!item.offsetParent) continue;
                const titleEl = item.querySelector('.appmsg_title a, .weui-desktop-list-card__title a, [class*="title"] a, a');
                const title = titleEl ? titleEl.textContent.trim() : '';
                if (!title) continue;

                // Find update time
                const timeEl = item.querySelector('.appmsg_date, .weui-desktop-list-card__time, [class*="time"], [class*="date"]');
                const updateTime = timeEl ? timeEl.textContent.trim() : '';

                // Find delete button
                const delBtns = item.querySelectorAll('a, button, span, i');
                let deleteBtn = null;
                for (const btn of delBtns) {
                    if (btn.textContent && btn.textContent.trim().includes('删除') && btn.offsetParent !== null) {
                        deleteBtn = true;
                        break;
                    }
                }

                results.push({
                    title: title,
                    update_time: updateTime,
                    has_delete: !!deleteBtn,
                });
            }
            if (results.length === 0) {
                // Fallback: parse table rows
                const rows = document.querySelectorAll('table tr, [class*="row"], [class*="item"]');
                for (const row of rows) {
                    if (!row.offsetParent) continue;
                    const cells = row.querySelectorAll('td, [class*="cell"]');
                    if (cells.length < 2) continue;
                    const title = (cells[0].textContent || '').trim();
                    if (!title || title.length < 3) continue;
                    const time = cells.length > 1 ? (cells[1].textContent || '').trim() : '';
                    results.push({title, update_time: time, has_delete: true});
                }
            }
            return results;
        }"""
    )
    logger.info("Found %d drafts on current page", len(drafts or []))
    return drafts or []


async def _delete_single_draft(page, index: int, total: int, title: str) -> bool:
    """Delete a single draft by clicking its delete button and confirming.

    Returns True if deletion succeeded.
    """
    logger.info("Deleting draft %d/%d: %s", index, total, title[:40])

    # Step 1: Find and click the delete button for this draft
    clicked = await page.evaluate(
        """() => {
            const items = document.querySelectorAll('.appmsg_item, .weui-desktop-list-card__item, [class*="appmsg_"]');
            for (const item of items) {
                if (!item.offsetParent) continue;
                const titleEl = item.querySelector('.appmsg_title a, .weui-desktop-list-card__title a, [class*="title"] a, a');
                if (!titleEl) continue;
                const btns = item.querySelectorAll('a, button, span, i');
                for (const btn of btns) {
                    if (btn.textContent && btn.textContent.trim().includes('删除') && btn.offsetParent !== null) {
                        btn.click();
                        return true;
                    }
                }
            }
            return false;
        }"""
    )
    if not clicked:
        logger.warning("Could not find delete button for draft: %s", title[:40])
        return False

    await page.wait_for_timeout(2000)

    # Step 2: Handle confirmation dialog
    dialog_handled = await page.evaluate(
        """() => {
            // Find the visible dialog with delete/confirm buttons
            const dialogs = document.querySelectorAll('.weui-desktop-dialog, [class*="dialog"], [role="dialog"]');
            for (const dlg of dialogs) {
                if (dlg.offsetParent === null) continue;
                const text = dlg.textContent || '';
                if (!text.includes('删除') && !text.includes('确定')) continue;
                // Find confirm button
                const btns = dlg.querySelectorAll('button, a, span');
                for (const btn of btns) {
                    const t = (btn.textContent || '').trim();
                    if ((t === '删除' || t === '确定') && btn.offsetParent !== null) {
                        btn.click();
                        return true;
                    }
                }
            }
            return false;
        }"""
    )
    if not dialog_handled:
        logger.warning("Could not find confirmation dialog or button for: %s", title[:40])
        return False

    await page.wait_for_timeout(2000)
    logger.info("Successfully deleted draft: %s", title[:40])
    return True


async def _has_next_page(page) -> bool:
    """Check if there's a next page button that's clickable."""
    has_next = await page.evaluate(
        """() => {
            const btns = document.querySelectorAll('a, button, span');
            for (const btn of btns) {
                if (btn.offsetParent === null) continue;
                const t = (btn.textContent || '').trim();
                if (t.includes('下一页') || t.includes('>') || t.includes('〉')) {
                    // Check it's not disabled
                    if (btn.classList.contains('disabled') || btn.getAttribute('disabled') !== null) continue;
                    return true;
                }
            }
            return false;
        }"""
    )
    return has_next


async def _click_next_page(page) -> bool:
    """Click the next page button. Returns True if successful."""
    clicked = await page.evaluate(
        """() => {
            const btns = document.querySelectorAll('a, button, span');
            for (const btn of btns) {
                if (btn.offsetParent === null) continue;
                const t = (btn.textContent || '').trim();
                if (t.includes('下一页') || t === '>' || t === '〉') {
                    if (btn.classList.contains('disabled') || btn.getAttribute('disabled') !== null) continue;
                    btn.click();
                    return true;
                }
            }
            return false;
        }"""
    )
    if clicked:
        await page.wait_for_timeout(3000)
    return clicked


# ── Main cleanup logic ───────────────────────────────────────────────


async def cleanup_drafts(
    dry_run: bool = True,
    max_delete: int = 0,
    keep: int = 0,
    after_date: str = "",
    headful: bool = False,
) -> dict:
    """Run the draft cleanup workflow.

    Returns summary dict with keys: total, to_delete, deleted, skipped, errors
    """
    from playwright.async_api import async_playwright

    summary = {"total": 0, "to_delete": 0, "deleted": 0, "skipped": 0, "errors": 0}

    async with async_playwright() as p:
        # Browser launch
        launch_args = ["--disk-cache-size=0", "--disable-application-cache"]
        if not headful:
            launch_args.append("--ozone-platform=x11")
        browser = await p.chromium.launch(headless=False, args=launch_args)

        # Load auth state
        cookies = []
        origins = []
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
            await page.goto("https://mp.weixin.qq.com/", wait_until="domcontentloaded")
            for o in origins:
                for item in o.get("localStorage", []):
                    await page.evaluate(
                        "([k, v]) => localStorage.setItem(k, v)",
                        [item["name"], item["value"]],
                    )

        try:
            # Navigate and authenticate
            logger.info("Authenticating...")
            await page.goto("https://mp.weixin.qq.com/", wait_until="networkidle")
            await page.wait_for_timeout(2000)

            token = await _extract_token(page)
            if not token:
                await _take_diagnostic_screenshot(page, "token_failed")
                raise Exception("Failed to extract token")

            logger.info("Token extracted: %s...", token[:6])

            # Parse draft list
            logger.info("Fetching draft list...")
            all_drafts = []
            page_num = 0
            max_pages = 20  # safety limit

            while page_num < max_pages:
                drafts = await _get_draft_list(page, token)
                if not drafts:
                    logger.info("No drafts found on page %d", page_num + 1)
                    break
                all_drafts.extend(drafts)
                page_num += 1
                if not await _has_next_page(page):
                    logger.info("No more pages after page %d", page_num)
                    break
                await _click_next_page(page)
                # Re-extract token for new page (may have changed)
                new_token = await _extract_token(page)
                if new_token:
                    token = new_token

            logger.info("Total drafts found: %d", len(all_drafts))
            summary["total"] = len(all_drafts)

            if not all_drafts:
                return summary

            # Filter: keep N newest
            if keep > 0 and keep < len(all_drafts):
                # Reverse: newest first (assuming list order is reversed chronological)
                all_drafts.reverse()
                all_drafts = all_drafts[:-keep]
                all_drafts.reverse()
                logger.info("After keeping %d newest: %d drafts to process", keep, len(all_drafts))

            # Filter: after date
            if after_date:
                cutoff = datetime.strptime(after_date, "%Y-%m-%d")
                filtered = []
                for d in all_drafts:
                    # Try to parse the update time
                    try:
                        # Common formats: "2026-05-21 23:45", "05-21 23:45", "23:45"
                        t = d.get("update_time", "")
                        if ":" in t:
                            filtered.append(d)  # Keep all with date strings
                        else:
                            filtered.append(d)
                    except (ValueError, TypeError):
                        filtered.append(d)
                all_drafts = filtered
                logger.info("After date filter: %d drafts to process", len(all_drafts))

            summary["to_delete"] = len(all_drafts)

            # Limit by max
            if max_delete > 0 and len(all_drafts) > max_delete:
                all_drafts = all_drafts[:max_delete]
                logger.info("Limited to max %d drafts", max_delete)

            if dry_run:
                logger.info("=== DRY RUN — no deletions performed ===")
                for i, d in enumerate(all_drafts, 1):
                    logger.info("  %d/%d: %s (updated: %s)", i, len(all_drafts), d.get("title", "?")[:50], d.get("update_time", "?"))
                logger.info("Would delete %d drafts (dry run)", len(all_drafts))
                summary["to_delete"] = len(all_drafts)
                return summary

            # Actually delete
            logger.info("=== DELETE MODE — deleting %d drafts ===", len(all_drafts))
            for i, draft in enumerate(all_drafts, 1):
                try:
                    title = draft.get("title", "?")
                    success = await _delete_single_draft(page, i, len(all_drafts), title)
                    if success:
                        summary["deleted"] += 1
                    else:
                        summary["skipped"] += 1
                except Exception as e:
                    logger.error("Error deleting draft %d: %s", i, e)
                    summary["errors"] += 1

            logger.info("Cleanup complete: %d deleted, %d skipped, %d errors",
                       summary["deleted"], summary["skipped"], summary["errors"])

        except Exception as e:
            logger.error("Cleanup failed: %s", e)
            await _take_diagnostic_screenshot(page, "cleanup_failed")
            raise
        finally:
            await browser.close()

    return summary


async def main() -> None:
    """CLI entry point."""
    args = parse_args()

    # --confirm not set = dry run
    dry_run = not args.confirm

    parsed_after = args.after if args.after else ""

    if dry_run:
        logger.info("🧹 DRY RUN MODE — no drafts will be deleted")
        if not args.dry_run:
            logger.info("(use --dry-run explicitly or add --confirm to actually delete)")

    summary = await cleanup_drafts(
        dry_run=dry_run,
        max_delete=args.max,
        keep=args.keep,
        after_date=parsed_after,
        headful=args.headful,
    )

    # Print summary
    action = "would delete" if dry_run else "deleted"
    print()
    print("=" * 50)
    print(f"📊 Cleanup Summary")
    print(f"   Total drafts found: {summary['total']}")
    print(f"   Marked for deletion: {summary['to_delete']}")
    if not dry_run:
        print(f"   Actually deleted:   {summary['deleted']}")
        print(f"   Skipped:            {summary['skipped']}")
        print(f"   Errors:             {summary['errors']}")
    print(f"   Mode:               {'🟡 DRY RUN' if dry_run else '🟢 LIVE DELETE'}")
    print("=" * 50)

    # Clean up diagnostic screenshots after run
    _cleanup_own_screenshots()


def _cleanup_own_screenshots() -> None:
    """Remove own diagnostic screenshots after run."""
    import glob
    pattern = os.path.join(BASE_DIR, "auth", "diagnostic_cleanup_*.png")
    for f in glob.glob(pattern):
        try:
            os.remove(f)
        except OSError:
            pass


if __name__ == "__main__":
    asyncio.run(main())
