#!/usr/bin/env python3
"""WeChat MP QR code login via email — headless mode.

Captures the QR code from the WeChat login page in headless browser,
sends it to the user email, waits for scan (6 min timeout).
"""

import asyncio
import os
import re
import sys
from playwright.async_api import async_playwright

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.config import AUTH_DIR, AUTH_DATA_PATH
from src.email_sender import send_qrcode_email, send_timeout_notification

QRCODE_PATH = os.path.join(AUTH_DIR, "qrcode.png")


async def _apply_stealth(page) -> None:
    """Apply Playwright stealth to avoid bot detection."""
    try:
        from playwright_stealth import Stealth
        s = Stealth()
        await s.apply_stealth_async(page)
    except ImportError:
        pass


async def capture_auth() -> None:
    os.makedirs(AUTH_DIR, exist_ok=True)

    from src.config import setup_logging
    logger = setup_logging("wechat_auth_capture")

    logger.info("🚀 启动浏览器（headless模式）...")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        )
        page = await context.new_page()
        await _apply_stealth(page)

        logger.info("🌐 正在导航至微信公众号登录页...")
        await page.goto("https://mp.weixin.qq.com/", wait_until="networkidle")

        qr_selectors = [
            ".login_scan__qrcode",
            "img[src*=qrcode]",
            ".qrcode-container img",
        ]
        qr_element = None
        for selector in qr_selectors:
            try:
                await page.wait_for_selector(selector, timeout=5000)
                qr_element = page.locator(selector).first
                logger.info("📸 定位二维码: %s", selector)
                break
            except Exception:
                continue

        if not qr_element:
            logger.error("❌ 无法定位二维码元素")
            await browser.close()
            sys.exit(1)

        try:
            await qr_element.screenshot(path=QRCODE_PATH)
            logger.info("📸 二维码截图已保存: %s", QRCODE_PATH)
        except Exception as e:
            logger.error("❌ 二维码截图失败: %s", e)
            await browser.close()
            sys.exit(1)

        logger.info("📧 正在发送二维码邮件...")
        sent = send_qrcode_email(QRCODE_PATH)
        if not sent:
            logger.error("❌ 二维码邮件发送失败，请检查 SMTP 配置")
            print("❌ 二维码邮件发送失败，请检查 .env 中的 SMTP_SERVER / EMAIL_ACCOUNT / EMAIL_PASSWORD")
            await browser.close()
            sys.exit(1)

        from src.config import get
        user_email = get("EMAIL_ACCOUNT", "your邮箱")
        print("")
        print(f"✅ 二维码已发送至 {user_email}")
        print("📱 请用微信扫描邮件中的二维码完成登录")
        print("⏱️  二维码有效期为 6 分钟，超时后需重新运行")
        print("")

        logger.info("⏳ 等待扫码（6分钟超时）...")
        try:
            await page.wait_for_url(
                re.compile(r"/cgi-bin/home\?t=home/index"), timeout=360000
            )
            logger.info("✅ 扫码成功！")

            try:
                await context.storage_state(path=AUTH_DATA_PATH)
                logger.info("💾 登录态已保存至: %s", AUTH_DATA_PATH)
            except Exception as e:
                logger.error("保存登录态失败: %s", e)

            print("✅ 扫码成功，登录态已保存")

        except Exception:
            logger.warning("⏰ 扫码超时（6分钟）")
            send_timeout_notification()
            print(f"⏰ 二维码已过期（6分钟超时），超时通知已发送至 {user_email}")
            print("🔄 如需重新登录，请再次运行此命令")
            await browser.close()
            sys.exit(1)

        finally:
            await browser.close()

    sys.exit(0)


if __name__ == "__main__":
    asyncio.run(capture_auth())
