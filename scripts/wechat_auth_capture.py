#!/usr/bin/env python3
"""
微信公众号扫码登录凭据抓取脚本
"""

import asyncio
import os
import logging
from playwright.async_api import async_playwright

# Configuration
if os.path.isdir("/app/scripts"):
    BASE_DIR = "/app"
else:
    BASE_DIR = os.path.expanduser("~/.hermes/workspace-dev/wechat_publish")
AUTH_DATA_DIR = os.path.join(BASE_DIR, "auth")
AUTH_DATA_PATH = os.path.join(AUTH_DATA_DIR, "mp_weixin_auth.json")
QRCODE_PATH = os.path.join(AUTH_DATA_DIR, "qrcode.png")
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("wechat_auth_capture")

async def capture_auth():
    os.makedirs(AUTH_DATA_DIR, exist_ok=True)
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False) # 需要可视化扫码
        context = await browser.new_context(user_agent=USER_AGENT)
        page = await context.new_page()
        
        # stealth 反检测
        from playwright_stealth import Stealth
        s = Stealth()
        await s.apply_stealth_async(page)
        
        logger.info("正在导航至微信公众号登录页...")
        await page.goto("https://mp.weixin.qq.com/")
        
        # 增加多种可能的二维码选择器，提高鲁棒性
        qr_selectors = [".login_scan__qrcode", "img[src*='qrcode']", ".qrcode-container img"]
        qr_element = None
        for selector in qr_selectors:
            try:
                await page.wait_for_selector(selector, timeout=5000)
                qr_element = page.locator(selector).first
                logger.info(f"使用选择器 {selector} 成功定位二维码")
                break
            except Exception:
                continue
        
        if not qr_element:
            logger.error("所有尝试的选择器均未能定位到二维码")
            await browser.close()
            return

        try:
            # 截图保存二维码
            await qr_element.screenshot(path=QRCODE_PATH)
            logger.info(f"二维码已保存至: {QRCODE_PATH}")
            
            # 简单验证二维码文件大小
            if os.path.getsize(QRCODE_PATH) < 1000:
                logger.warning("警告: 二维码图片大小异常，可能未正确捕获。")
            
        except Exception as e:
            logger.error(f"保存二维码图片失败: {e}")
            await browser.close()
            return

        logger.info("请使用手机扫描二维码。监控登录成功中...")
        
        # 轮询检查是否登录成功 (URL 从 login 变为主页)
        try:
            await page.wait_for_url("**/cgi-bin/home?t=home/index**", timeout=300000) # 5分钟超时
            logger.info("扫码成功，正在保存登录状态...")
            
            # 保存存储状态
            await context.storage_state(path=AUTH_DATA_PATH)
            logger.info(f"登录态已保存至: {AUTH_DATA_PATH}")
            
        except Exception as e:
            logger.error(f"登录失败或超时: {e}")
        
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(capture_auth())
