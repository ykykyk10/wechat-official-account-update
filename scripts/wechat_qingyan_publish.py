#!/usr/bin/env python3
"""
微信公众号发布脚本 (工业级重构版)
"""

import asyncio
import os
import json
import logging
import argparse
import glob
from datetime import datetime
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
async def stealth(page):
    s = Stealth()
    await s.apply_stealth_async(page)
from qingyan_daily import extract_latest_qingyan
from cover_generator import generate_ai_cover, generate_fallback_cover, cleanup_cover

# Configuration
BASE_DIR = "/app" if os.path.isdir("/app/scripts") else os.path.expanduser("~/claude_workspace/wechat_publish")
AUTH_DATA_PATH = os.path.join(BASE_DIR, "auth", "mp_weixin_auth.json")
AUTH_DIR = os.path.join(BASE_DIR, "auth")
# 必须与 wechat_auth_capture.py 保持绝对一致
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("wechat_publish")

async def three_tier_fill(page, selector, text):
    """三级填入策略，根据元素类型使用不同的填充方式"""
    # Tier 1: Playwright 原生 fill（适用于 input/textarea）
    try:
        await page.fill(selector, text)
        logger.debug(f"Tier 1 (fill) succeeded for: {selector}")
        return
    except Exception as e:
        logger.debug(f"Tier 1 (fill) failed for {selector}: {e}")

    # Tier 2: JS 根据元素类型分发
    await page.evaluate(f'''([selector, text]) => {{
        const el = document.querySelector(selector);
        if (!el) return;
        const tag = el.tagName.toLowerCase();
        const isContentEditable = el.isContentEditable || el.getAttribute('contenteditable') === 'true';

        if (tag === 'input' || tag === 'textarea') {{
            el.value = text;
            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
            el.dispatchEvent(new Event('change', {{ bubbles: true }}));
        }} else if (isContentEditable) {{
            el.textContent = text;
            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
            el.dispatchEvent(new Event('change', {{ bubbles: true }}));
        }} else if (el.classList.contains('ProseMirror')) {{
                const view = el._proseMirror || el.view; if (view) {{
                    const {{tr}} = view.state;
                    view.dispatch(tr.replaceWith(0, tr.doc.content.size, view.state.schema.text(text)));
                }}
            }} else {{
            el.innerText = text;
            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
        }}
    }}''', [selector, text])
    logger.debug(f"Tier 2 (JS evaluate) applied for: {selector}")

    # Tier 3: 额外触发一次 input 事件确保框架捕获
    try:
        await page.type(selector, "", delay=10)  # 触发框架重新绑定
    except Exception:
        pass


def fallback_to_local_file():
    """当邮件提取失败时，从 qingyan_output/ 读取最新的 .txt 文件作为降级"""
    output_dir = os.path.join(BASE_DIR, "qingyan_output")
    if not os.path.isdir(output_dir):
        raise Exception(f"qingyan_output directory not found: {output_dir}")

    txt_files = sorted(glob.glob(os.path.join(output_dir, "qingyan_daily_*.txt")))
    if not txt_files:
        raise Exception("No local .txt fallback files found in qingyan_output/")

    latest = txt_files[-1]
    logger.info(f"Falling back to local file: {latest}")

    with open(latest, "r", encoding="utf-8") as f:
        content = f.read()

    # Parse subject from first line: "# 【清言日报】xxx_日期"
    lines = content.strip().split("\n", 2)
    subject = lines[0].lstrip("# ").strip() if lines else "清言日报"

    return {
        "success": True,
        "subject": subject,
        "content": content,
        "content_text": content,
    }


async def take_diagnostic_screenshot(page, label):
    """异常时截图保存，用于诊断"""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    diag_dir = os.path.join(BASE_DIR, "auth")
    os.makedirs(diag_dir, exist_ok=True)
    path = os.path.join(diag_dir, f"diagnostic_{label}_{ts}.png")
    await page.screenshot(path=path)
    logger.warning(f"Diagnostic screenshot saved: {path}")
    logger.warning(f"  URL at capture: {page.url}")
    return path

async def publish_process(args):
    # 1. 提取内容
    logger.info("[Step 1/5] Extracting content from email...")
    email_data = extract_latest_qingyan()
    if not email_data["success"]:
        logger.warning(f"Email extraction failed: {email_data.get('error')}")
        logger.warning("Attempting fallback to local file...")
        email_data = fallback_to_local_file()

    async with async_playwright() as p:
        # headless=False (容器内 Xvfb 处理虚拟显示)，--headful 时跳过 x11 参数
        launch_args = [] if args.headful else ["--ozone-platform=x11"]
        browser = await p.chromium.launch(headless=False, args=launch_args)
        
        # 加载凭据 — 从 JSON 读取 cookies 注入，避免 storage_state 导致的浏览器指纹不匹配
        cookies = []
        if os.path.exists(AUTH_DATA_PATH):
            with open(AUTH_DATA_PATH) as f:
                state = json.load(f)
            cookies = state.get("cookies", [])
            origins = state.get("origins", [])

        context = await browser.new_context(user_agent=USER_AGENT, viewport={"width": 1280, "height": 1024})
        if cookies:
            await context.add_cookies(cookies)

        page = await context.new_page()
        await stealth(page)
        
        # 注入 localStorage（必须先导航到目标 origin 才能设置）
        if origins:
            await page.goto("https://mp.weixin.qq.com/", wait_until="domcontentloaded")
            for o in origins:
                for item in o.get("localStorage", []):
                    await page.evaluate("([k, v]) => localStorage.setItem(k, v)", [item["name"], item["value"]])
            logger.debug(f"Injected {sum(len(o.get('localStorage',[])) for o in origins)} localStorage items")

        cover_path = None
        try:
            # 2. 登录/导航到首页获取 token
            logger.info("[Step 2/5] Authenticating and obtaining token...")
            await page.goto("https://mp.weixin.qq.com/", wait_until="networkidle")
            await page.wait_for_timeout(2000)

            # 3. 提取 token → 直接导航到编辑器
            logger.info("[Step 3/5] Navigating to editor...")
            token = await page.evaluate('''() => {
                const m = window.location.href.match(/token=(\\d+)/);
                if (m) return m[1];
                for (const s of document.querySelectorAll('script')) {
                    const mt = (s.textContent || '').match(/token\\s*[:=]\\s*["']?(\\d{5,})["']?/);
                    if (mt) return mt[1];
                }
                return null;
            }''')
            if not token:
                await take_diagnostic_screenshot(page, "token_extract_failed")
                raise Exception("Failed to extract token from home page")
            logger.info(f"Token extracted: {token[:6]}...")

            editor_url = (
                f"https://mp.weixin.qq.com/cgi-bin/appmsg"
                f"?t=media/appmsg_edit_v2&action=edit&isNew=1"
                f"&type=77&token={token}&lang=zh_CN"
            )
            await page.goto(editor_url, wait_until="domcontentloaded")
            await page.wait_for_timeout(4000)

            # 三级填入标题（#title 已隐藏，新编辑器为 .title-editor__input）
            await three_tier_fill(page, ".title-editor__input", email_data["subject"])
            # 同步隐藏的 #title 确保后端接收
            await page.evaluate('''(val) => {
                const ta = document.querySelector("#title");
                if (ta) {
                    ta.value = val;
                    ta.dispatchEvent(new Event("input", { bubbles: true }));
                    ta.dispatchEvent(new Event("change", { bubbles: true }));
                }
            }''', email_data["subject"])

            # 编辑器处理（ProseMirror，已从 UEditor iframe 升级）
            await page.locator(".ProseMirror").first.click()
            await page.wait_for_timeout(500)
            await three_tier_fill(page, ".ProseMirror", email_data["content_text"])

            # [Step 3.5/5] Generating and uploading cover...
            logger.info("[Step 3.5/5] Generating and uploading cover...")
            cover_path = generate_ai_cover(email_data["subject"], AUTH_DIR)
            if not cover_path:
                logger.warning("AI cover generation failed, using fallback...")
                cover_path = generate_fallback_cover(email_data["subject"], AUTH_DIR)
            await page.set_input_files('input[type="file"]', cover_path)
            await page.wait_for_timeout(3000)
            logger.info(f"Cover image uploaded: {cover_path}")

            # 4. 保存（通过 JS 点击，绕过视口限制）
            logger.info("[Step 4/5] Saving to draft...")
            await page.evaluate('''() => {
                const btns = document.querySelectorAll("button");
                for (const btn of btns) {
                    if (btn.textContent.includes("保存为草稿")) {
                        btn.click();
                        break;
                    }
                }
            }''')
            await asyncio.sleep(5)
            
            # 5. 闭环验证（重试 3 次，等待列表渲染）
            logger.info("[Step 5/5] Verifying...")
            found = False
            for attempt in range(3):
                await page.goto(f"https://mp.weixin.qq.com/cgi-bin/appmsg?begin=0&count=10&type=77&action=list_card&token={token}&lang=zh_CN", wait_until="networkidle")
                await page.wait_for_timeout(5000)  # 额外等待列表渲染
                if await page.locator(f"text={email_data['subject']}").count() > 0:
                    found = True
                    break
                logger.warning(f"Verification attempt {attempt + 1}/3 failed, retrying...")

            if found:
                logger.info("SUCCESS: Article found in draft list.")
            else:
                await take_diagnostic_screenshot(page, "verify_failed")
                raise Exception("Verification failed after 3 attempts: Article not found in list.")
                
        finally:
            cleanup_cover(cover_path)
            await browser.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="WeChat MP article publisher")
    parser.add_argument("--headful", action="store_true", help="Run with visible browser (X11/Xephyr), no --ozone-platform=x11")
    parser.add_argument("--auto-publish", action="store_true", help="Auto-publish after saving draft (experimental)")
    args = parser.parse_args()
    asyncio.run(publish_process(args))
