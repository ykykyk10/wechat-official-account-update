#!/usr/bin/env python3
"""Debug v2: dig into editor DOM structure."""
import asyncio, re, json
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
async def stealth(page):
    s = Stealth()
    await s.apply_stealth_async(page)

AUTH_PATH = "/app/auth/mp_weixin_auth.json"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=["--no-sandbox", "--disable-setuid-sandbox", "--ozone-platform=x11"]
        )
        ctx = await browser.new_context(
            user_agent=USER_AGENT,
            viewport={"width": 1280, "height": 800},
            device_scale_factor=1,
            storage_state=AUTH_PATH,
        )
        page = await ctx.new_page()
        await stealth(page)

        # Home → get token
        await page.goto("https://mp.weixin.qq.com/", wait_until="networkidle", timeout=60000)
        m = re.search(r'token=(\d+)', page.url)
        token = m.group(1) if m else ""

        # Editor
        editor_url = f"https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_edit_v2&action=edit&isNew=1&type=77&token={token}&lang=zh_CN"
        await page.goto(editor_url, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(3000)

        # Screenshot
        await page.screenshot(path="/tmp/editor_debug2.png", full_page=True)
        print("SCREENSHOT_OK")

        # Collect console errors
        errors = []
        page.on("console", lambda msg: errors.append(f"[{msg.type}] {msg.text[:200]}"))

        # Check page errors
        js_errors = []
        page.on("pageerror", lambda err: js_errors.append(str(err)[:200]))

        await page.wait_for_timeout(2000)

        print("--- CONSOLE MESSAGES ---")
        for e in errors:
            print(e)
        print("--- JS ERRORS ---")
        for e in js_errors:
            print(e)
        
        # Deep dive into editor area
        print("--- EDITOR AREA HTML ---")
        editor_html = await page.evaluate("""() => {
            // Try various potential editor selectors
            const selectors = [
                '.appmsg_edit_box', '.appmsg_input_area', 
                '.appmsg_editor_wrp', '.appmsg_content',
                '#js_editor_insertimage', '.editing',
                '.main_bd', '.page_appmsg_new',
                '[contenteditable]', '.rich_media',
                '.weui-desktop-layout__main__bd'
            ];
            const results = {};
            selectors.forEach(sel => {
                const el = document.querySelector(sel);
                if (el) {
                    const rect = el.getBoundingClientRect();
                    results[sel] = {
                        tag: el.tagName,
                        id: el.id,
                        cls: el.className.slice(0,100),
                        visible: rect.width > 0 && rect.height > 0,
                        w: Math.round(rect.width),
                        h: Math.round(rect.height),
                        html: el.innerHTML.substring(0, 1000)
                    };
                }
            });
            return JSON.stringify(results, null, 2);
        }""")
        print(editor_html[:5000])

        # Check if there's a different editor URL pattern
        print(f"--- CURRENT URL ---")
        print(page.url)

        await browser.close()

asyncio.run(main())
