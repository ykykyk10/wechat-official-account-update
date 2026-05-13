import asyncio
import os
import logging
import argparse
import json
from datetime import datetime
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
async def stealth(page):
    s = Stealth()
    await s.apply_stealth_async(page)

# Configuration
BASE_DIR = "/app" if os.path.isdir("/app/scripts") else os.path.expanduser("~/claude_workspace/wechat_publish")
AUTH_DATA_PATH = os.path.join(BASE_DIR, "auth", "mp_weixin_auth.json")
HOME_URL = "https://mp.weixin.qq.com/"
# MUST match the exact User-Agent used in wechat_auth_capture.py
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("wechat_session_auditor")

async def audit_session(x11_platform: bool = True):
    """
    Verifies the health of the WeChat MP session stored in AUTH_DATA_PATH.
    Returns a status string: HEALTHY, EXPIRED, or BLOCKED.
    """
    if not os.path.exists(AUTH_DATA_PATH):
        logger.error(f"Authentication file not found: {AUTH_DATA_PATH}")
        print("[STATUS: EXPIRED] Reasoning: Auth JSON file missing.")
        print('[DIAGNOSTIC_JSON] ' + json.dumps({
            "status": "EXPIRED",
            "reason": "Auth JSON file missing",
            "url": "",
            "screenshot": "",
            "detected_keywords": [],
            "timestamp": datetime.now().isoformat()
        }))
        return "EXPIRED"

    async with async_playwright() as p:
        logger.info("Launching Chromium browser (headless=False) for audit...")
        browser = await p.chromium.launch(headless=False, args=["--ozone-platform=x11"] if x11_platform else [])
        
        try:
            # Create context with stored state and consistent fingerprint
            context = await browser.new_context(
                storage_state=AUTH_DATA_PATH,
                user_agent=USER_AGENT,
                viewport={'width': 1280, 'height': 800}
            )
            
            page = await context.new_page()
            await stealth(page)
            
            logger.info(f"Navigating to {HOME_URL} to verify session...")
            response = await page.goto(HOME_URL, wait_until="networkidle")
            
            # Give it a moment for any JS redirects to settle
            await asyncio.sleep(3)
            
            current_url = page.url
            content = await page.content()
            body_text = await page.inner_text("body")

            # Prepare diagnostic timestamp and directory
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            diag_dir = os.path.join(BASE_DIR, "auth")

            # 1. Check for Blocked indicators — three sub-types
            # 1a. Captcha interception
            captcha_keywords = ["captcha", "验证码", "security verification"]
            matched_captcha = [kw for kw in captcha_keywords if kw in content]
            if matched_captcha:
                reason = "验证码拦截"
                os.makedirs(diag_dir, exist_ok=True)
                screenshot_path = os.path.join(diag_dir, f"diagnostic_{ts}.png")
                await page.screenshot(path=screenshot_path)
                logger.warning(f"Blocked: {reason} — matched: {matched_captcha}")
                print(f"[STATUS: BLOCKED] Reasoning: {reason}.")
                print('[DIAGNOSTIC_JSON] ' + json.dumps({
                    "status": "BLOCKED",
                    "reason": reason,
                    "url": current_url,
                    "screenshot": screenshot_path,
                    "detected_keywords": matched_captcha,
                    "timestamp": datetime.now().isoformat()
                }))
                return "BLOCKED"

            # 1b. Account abnormal
            account_keywords = ["账号异常", "account abnormal"]
            matched_account = [kw for kw in account_keywords if kw in content]
            if matched_account:
                reason = "账号异常"
                os.makedirs(diag_dir, exist_ok=True)
                screenshot_path = os.path.join(diag_dir, f"diagnostic_{ts}.png")
                await page.screenshot(path=screenshot_path)
                logger.warning(f"Blocked: {reason} — matched: {matched_account}")
                print(f"[STATUS: BLOCKED] Reasoning: {reason}.")
                print('[DIAGNOSTIC_JSON] ' + json.dumps({
                    "status": "BLOCKED",
                    "reason": reason,
                    "url": current_url,
                    "screenshot": screenshot_path,
                    "detected_keywords": matched_account,
                    "timestamp": datetime.now().isoformat()
                }))
                return "BLOCKED"

            # 1c. Login timeout (may not trigger URL-based login detection)
            timeout_keywords = ["Login timeout", "Please log in again"]
            matched_timeout = [kw for kw in timeout_keywords if kw in body_text]
            if matched_timeout:
                reason = "登录超时"
                os.makedirs(diag_dir, exist_ok=True)
                screenshot_path = os.path.join(diag_dir, f"diagnostic_{ts}.png")
                await page.screenshot(path=screenshot_path)
                logger.warning(f"Blocked: {reason} — matched: {matched_timeout}")
                print(f"[STATUS: BLOCKED] Reasoning: {reason}.")
                print('[DIAGNOSTIC_JSON] ' + json.dumps({
                    "status": "BLOCKED",
                    "reason": reason,
                    "url": current_url,
                    "screenshot": screenshot_path,
                    "detected_keywords": matched_timeout,
                    "timestamp": datetime.now().isoformat()
                }))
                return "BLOCKED"

            # 2. Check for Healthy indicators (Elements present only when logged in)
            healthy_selectors = [".top_bar", ".user-info", "#userName", ".nav-item"]
            is_healthy = False
            healthy_matched = []
            for selector in healthy_selectors:
                if await page.query_selector(selector):
                    is_healthy = True
                    healthy_matched.append(selector)
                    break

            if is_healthy:
                logger.info("Session is healthy. Dashboard elements detected.")
                print("[STATUS: HEALTHY] Reasoning: User session is active and dashboard is accessible.")
                print('[DIAGNOSTIC_JSON] ' + json.dumps({
                    "status": "HEALTHY",
                    "reason": "User session is active and dashboard is accessible.",
                    "url": current_url,
                    "screenshot": "",
                    "detected_keywords": healthy_matched,
                    "timestamp": datetime.now().isoformat()
                }))
                return "HEALTHY"

            # 3. Check for Expired indicators (Redirect to login or login keywords)
            expired_keywords = ["login", "qrcode", "扫码登录"]
            expired_matched = [kw for kw in expired_keywords
                               if kw in current_url or kw in content]
            if expired_matched:
                logger.info("Session expired. Redirected to login page.")
                os.makedirs(diag_dir, exist_ok=True)
                screenshot_path = os.path.join(diag_dir, f"diagnostic_{ts}.png")
                await page.screenshot(path=screenshot_path)
                print("[STATUS: EXPIRED] Reasoning: Redirected to login page or login prompts detected.")
                print('[DIAGNOSTIC_JSON] ' + json.dumps({
                    "status": "EXPIRED",
                    "reason": "Redirected to login page or login prompts detected.",
                    "url": current_url,
                    "screenshot": screenshot_path,
                    "detected_keywords": expired_matched,
                    "timestamp": datetime.now().isoformat()
                }))
                return "EXPIRED"

            # Fallback: if none of the above, but we aren't on the dashboard, mark as expired
            logger.info("No healthy indicators found. Session considered expired.")
            os.makedirs(diag_dir, exist_ok=True)
            screenshot_path = os.path.join(diag_dir, f"diagnostic_{ts}.png")
            await page.screenshot(path=screenshot_path)
            print("[STATUS: EXPIRED] Reasoning: Session state invalid or dashboard inaccessible.")
            print('[DIAGNOSTIC_JSON] ' + json.dumps({
                "status": "EXPIRED",
                "reason": "Session state invalid or dashboard inaccessible.",
                "url": current_url,
                "screenshot": screenshot_path,
                "detected_keywords": [],
                "timestamp": datetime.now().isoformat()
            }))
            return "EXPIRED"

        except Exception as e:
            logger.exception(f"An unexpected error occurred during audit: {e}")
            print(f"[STATUS: ERROR] Reasoning: {str(e)}")
            return "ERROR"
        finally:
            logger.info("Closing browser...")
            await browser.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="WeChat MP session health auditor")
    parser.add_argument("--headful", action="store_true", help="Run with visible browser (X11/Xephyr), no --ozone-platform=x11")
    args = parser.parse_args()

    try:
        asyncio.run(audit_session(x11_platform=not args.headful))
    except KeyboardInterrupt:
        logger.info("Audit interrupted by user.")
    except Exception as e:
        logger.error(f"Auditor failed: {e}")
        exit(1)
