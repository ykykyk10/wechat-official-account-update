import asyncio
from playwright.async_api import async_playwright
import os

async def debug_wechat():
    BASE_DIR = os.path.expanduser("~/claude_workspace/wechat_publish")
    AUTH_DATA_PATH = os.path.join(BASE_DIR, "auth", "mp_weixin_auth.json")
    USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=USER_AGENT,
            storage_state=AUTH_DATA_PATH if os.path.exists(AUTH_DATA_PATH) else None
        )
        page = await context.new_page()
        
        print("Navigating to WeChat MP...")
        await page.goto("https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_list", wait_until="networkidle")
        
        print("Current URL:", page.url)
        
        # Check for login requirement
        if "login" in page.url:
            print("DETECTED: On login page!")
        
        # List all buttons and their text
        print("\n--- Buttons found ---")
        buttons = await page.query_selector_all("button")
        for i, btn in enumerate(buttons):
            text = await btn.inner_text()
            print(f"[{i}] Button text: '{text.strip()}'")
            
        # List all links and their text
        print("\n--- Links found ---")
        links = await page.query_selector_all("a")
        for i, link in enumerate(links):
            text = await link.inner_text()
            print(f"[{i}] Link text: '{text.strip()}'")

        # Search for common "New" keywords
        print("\n--- Searching for '新建' in all text ---")
        all_text = await page.content()
        if "新建" in all_text:
            print("Found '新建' in page content.")
        else:
            print("Did NOT find '新建' in page content.")

        await browser.close()

if __name__ == "__main__":
    asyncio.run(debug_wechat())
