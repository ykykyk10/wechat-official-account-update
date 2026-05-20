#!/usr/bin/env python3
"""
批量回填历史清言日报邮件到微信公众号草稿箱。

逻辑引用 src/ 下的核心模块，避免代码重复。
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.config import AUTH_DATA_PATH, AUTH_DIR, setup_logging
from src.content_processor import build_wechat_html, clean_title
from src.email_extractor import extract_text_from_html, fetch_email_by_id, list_all_email_ids

logger = setup_logging("batch_drafts")

# ── Config ──────────────────────────────────────────────────────────
INTERVAL = 8

PUBLISHED_LOG = os.path.join(AUTH_DIR, "published.json")


# ── Main Batch Logic ────────────────────────────────────────────────
def main():
    published = set()
    existing_published = []
    if os.path.exists(PUBLISHED_LOG):
        with open(PUBLISHED_LOG) as f:
            existing_published = json.load(f)
        for r in existing_published:
            published.add(r.get("subject", ""))
    existing_subjects = {r.get("subject", "") for r in existing_published}

    logger.info("📧 获取邮件列表...")
    try:
        all_ids = list_all_email_ids()
    except Exception as e:
        logger.error("❌ 获取邮件列表失败: %s", e)
        all_ids = []
        logger.warning("⚠️ 降级为空列表，无邮件可处理")
    logger.info("    总: %d, 已处理: %d", len(all_ids), len(published))

    logger.info("🚀 启动浏览器...")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, args=["--no-sandbox"])
        ctx = browser.new_context(storage_state=AUTH_DATA_PATH)
        page = ctx.new_page()
        page.goto("https://mp.weixin.qq.com/", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(3000)
        m = re.search(r"token=(\d+)", page.url)
        token = m.group(1) if m else ""
        logger.info("🔑 Token: %s***", token[:8] if token else "N/A")

        ok = skip = fail = 0
        for i, mid in enumerate(all_ids):
            try:
                data = fetch_email_by_id(mid)
            except Exception as e:
                logger.error("[%d] ❌ 拉取: %s", i + 1, e)
                fail += 1
                time.sleep(2)
                continue

            subj = data["subject"]
            if "清言日报" not in subj:
                continue

            logger.info("[%d/%d] %s", i + 1, len(all_ids), subj[:60])

            if subj in published:
                logger.info("   ⏭️ 跳过")
                skip += 1
                continue

            clean = extract_text_from_html(data["body"])
            title = clean_title(subj)

            # Only process bilingual-style emails (has English content)
            has_english = bool(re.search(r"[A-Z][a-z]{3,}", clean))
            if not has_english:
                logger.info("   ⏭️ 无双语")
                skip += 1
                continue

            html = build_wechat_html(clean)
            if not html or len(html) < 200:
                logger.info("   ⚠️ 内容太短")
                skip += 1
                continue

            try:
                url = (
                    "https://mp.weixin.qq.com/cgi-bin/appmsg"
                    "?t=media/appmsg_edit_v2&action=edit&isNew=1"
                    f"&type=77&token={token}&lang=zh_CN"
                )
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                page.wait_for_timeout(4000)
                page.fill("#title", title)
                page.wait_for_timeout(500)

                # Paste HTML into ProseMirror
                page.evaluate(
                    """(h) => {
                        const blob = new Blob([h], {type: 'text/html'});
                        navigator.clipboard.write(
                            [new ClipboardItem({'text/html': blob})]
                        );
                    }""",
                    html,
                )
                editor = page.locator(".ProseMirror")
                editor.click()
                page.wait_for_timeout(500)
                page.keyboard.press("Control+v")
                page.wait_for_timeout(2000)

                # Record success
                logger.info("   ✅ %s", title)
                published.add(subj)
                ok += 1
                # Read existing, merge, write back preserving all fields
                existing_records = []
                existing_subjects = set()
                if os.path.exists(PUBLISHED_LOG):
                    with open(PUBLISHED_LOG) as f:
                        existing_records = json.load(f)
                    existing_subjects = {r.get("subject", "") for r in existing_records}
                merged = list(existing_records)
                for s in sorted(published):
                    if s not in existing_subjects:
                        merged.append({"subject": s})
                with open(PUBLISHED_LOG, "w") as f:
                    json.dump(merged, f, ensure_ascii=False, indent=2)

            except Exception as e:
                logger.error("   ❌ %s", e)
                fail += 1
                try:
                    page.goto(
                        "https://mp.weixin.qq.com/",
                        wait_until="domcontentloaded",
                        timeout=15000,
                    )
                    page.wait_for_timeout(2000)
                    m = re.search(r"token=(\d+)", page.url)
                    if m:
                        token = m.group(1)
                except Exception:
                    pass

            if ok > 0 and ok % 10 == 0:
                logger.info("\n📊 ✅%d ⏭️%d ❌%d | 休息30s\n", ok, skip, fail)
                time.sleep(30)
            else:
                time.sleep(INTERVAL)

        browser.close()

    logger.info("\n%s\n✅%d ⏭️%d ❌%d", "=" * 40, ok, skip, fail)


if __name__ == "__main__":
    main()
