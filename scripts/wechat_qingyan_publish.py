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
import re
from datetime import datetime
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
async def stealth(page):
    s = Stealth()
    await s.apply_stealth_async(page)
from qingyan_daily import extract_latest_qingyan
# cover_generator import removed — manual cover upload only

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


def clean_title(raw_subject: str) -> str:
    """清理标题：去除【清言日报】前缀和日期后缀"""
    title = re.sub(r'[【\[]\s*清言日报\s*[】\]]\s*', '', raw_subject)
    title = re.sub(r'#\s*清言日报\s*', '', title)
    title = re.sub(r'[_＿]?\d{4}[-_]\d{2}[-_]\d{2}\s*$', '', title)
    return title.strip()


def clean_body(content_text: str) -> str:
    """清理正文：去除AI声明等非内容行"""
    lines = content_text.split('\n')
    cleaned = []
    for line in lines:
        if re.match(r'^\s*注\s*[:：]\s*本文', line):
            continue
        if '注:本文部分内容由AI生成' in line:
            continue
        cleaned.append(line)
    while cleaned and not cleaned[-1].strip():
        cleaned.pop()
    return '\n'.join(cleaned)


def _parse_vocabulary_line(line: str) -> tuple | None:
    """Parse vocabulary entry. Supports three formats:
    Format 1: Word (n.) - 释义           → dash separator
    Format 2: Word [adj.] 释义            → no separator, brackets for POS
    Format 3 (fallback): Word 释义        → split on first CJK char
    """
    stripped = line.strip()

    # Format 1: Word (n.) - 释义
    m = re.match(r'^(.+?)\s*[-–—]\s*(.+)$', stripped)
    if m:
        word = m.group(1).strip()
        defn = m.group(2).strip()
        if re.search(r'\w', word) and re.search(r'[\u4e00-\u9fff]', defn):
            return (word, defn)

    # Format 2: Word [adj.] 释义 (no dash, first CJK char is the split point)
    # e.g. "Ubiquitous [adj.] 无处不在的，普遍的"
    m2 = re.match(r'^([\w\s\[\]\(\)\.,;:/]+?)\s{2,}([\u4e00-\u9fff].+)$', stripped)
    if m2:
        word = m2.group(1).strip()
        defn = m2.group(2).strip()
        if re.search(r'\w', word) and re.search(r'[\u4e00-\u9fff]', defn):
            return (word, defn)

    # Format 3 (fallback): split on first CJK character
    m3 = re.match(r'^([\w\s\[\]\(\)\.,;:/]+?)([\u4e00-\u9fff][\u4e00-\u9fff\s，,、；;。．·]+)$', stripped)
    if m3:
        word = m3.group(1).strip()
        defn = m3.group(2).strip()
        if re.search(r'\w', word):
            return (word, defn)

    return None


def build_wechat_html(content_text: str) -> str:
    """将清理后的纯文本转换为微信编辑器友好的 HTML"""
    import html as html_mod

    lines = content_text.split('\n')
    html_parts = ['<div>']
    in_table = False
    vocab_rows = []
    table_labels = {"📝", "核心雅思词汇", "词汇总结表", "词汇表"}

    def flush_table():
        nonlocal vocab_rows, in_table
        if not vocab_rows:
            return
        html_parts.append('<p><strong>📝 词汇 | 释义</strong></p>')
        for word, defn in vocab_rows:
            html_parts.append(
                f'<p><strong>{html_mod.escape(word)}</strong> — {html_mod.escape(defn)}</p>'
            )
        vocab_rows = []
        in_table = False

    is_english_title = re.compile(r'^[A-Z][a-zA-Z\s\-—,]+[a-zA-Z)]$')
    starts_with_chinese = re.compile(r'^[\u4e00-\u9fff]')

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush_table()
            continue

        # Check for vocabulary table marker
        is_table_marker = any(label in stripped for label in table_labels)
        if is_table_marker:
            flush_table()
            in_table = True
            continue

        # Try to parse as vocabulary entry if in table
        if in_table:
            parsed = _parse_vocabulary_line(stripped)
            if parsed:
                vocab_rows.append(parsed)
                continue
            else:
                # Non-vocab line while in table: flush and treat as normal
                flush_table()

        # Normal paragraph processing
        escaped = html_mod.escape(stripped)
        if is_english_title.match(stripped) and len(stripped) < 60:
            html_parts.append(f'<h3>{escaped}</h3>')
        elif starts_with_chinese.match(stripped):
            # blockquote 渲染为灰色左边框样式（中文翻译段）
            html_parts.append(f'<blockquote>{escaped}</blockquote>')
        elif re.search(r'\w', stripped):
            html_parts.append(f'<p><strong>{escaped}</strong></p>')
        else:
            html_parts.append(f'<p>{escaped}</p>')

    flush_table()
    html_parts.append('</div>')
    return '\n'.join(html_parts)


async def paste_html_to_editor(page, content_text):
    """通过剪贴板粘贴格式化 HTML 到 ProseMirror 编辑器"""
    await page.locator(".ProseMirror").first.click()
    await page.wait_for_timeout(500)

    # 清空现有内容
    await page.evaluate('''() => {
        const el = document.querySelector(".ProseMirror");
        if (!el) return;
        el.focus();
        const sel = window.getSelection();
        const range = document.createRange();
        range.selectNodeContents(el);
        sel.removeAllRanges();
        sel.addRange(range);
    }''')
    await page.keyboard.press("Delete")
    await page.wait_for_timeout(300)

    # 生成格式化 HTML
    formatted_html = build_wechat_html(content_text)

    logger.info("=" * 60)
    logger.info("[DIAGNOSTIC] Generated HTML for paste (first 3000 chars):")
    logger.info(formatted_html[:3000])
    logger.info("=" * 60)

    # 通过剪贴板粘贴 HTML
    await page.evaluate('''(html) => {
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
    }''', formatted_html)

    await page.wait_for_timeout(1000)

    pm_html = await page.evaluate('''() => {
        const el = document.querySelector(".ProseMirror");
        return el ? el.innerHTML.substring(0, 5000) : "NULL";
    }''')
    logger.info("-" * 40)
    logger.info("[DIAGNOSTIC] ProseMirror innerHTML after paste (first 5000 chars):")
    logger.info(pm_html)
    logger.info("-" * 40)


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


async def upload_cover_to_wechat(page, cover_path):
    """上传封面图到微信公众号编辑器，带异常保护，不阻断主流程"""
    try:
        # 1. 点击封面区域打开上传弹窗
        cover_selectors = [".js_cover_btn_area", ".add_cover", '[class*="cover_btn"]']
        clicked = False
        for sel in cover_selectors:
            btn = page.locator(sel).first
            if await btn.count() > 0:
                await btn.click(force=True, timeout=5000)
                clicked = True
                logger.info(f"Clicked cover button via: {sel}")
                break
        if not clicked:
            logger.warning("No cover button found, skipping upload")
            return False

        # 2. 等待弹窗内 file input 出现
        await page.wait_for_selector('input[type="file"]', timeout=10000)

        # 3. 注入文件
        await page.set_input_files('input[type="file"]', cover_path)

        # 4. 轮询等待上传完成（最长 15 秒，每 2 秒检查一次）
        preview_selectors = [
            ".js_cover_preview_area img",
            ".cover-preview img",
            ".preview_cover img",
            '[class*="preview"] img',
        ]
        uploaded = False
        for _ in range(8):  # 15s / 2s ≈ 8 次
            await page.wait_for_timeout(2000)
            # 检查预览图是否出现
            for ps in preview_selectors:
                if await page.locator(ps).first.count() > 0:
                    uploaded = True
                    break
            if uploaded:
                break
            # 或检查确定/保存按钮是否可用
            confirm_sel = page.locator(
                ".weui-dialog__btn_primary, button:has-text('确定'), button:has-text('保存')"
            ).first
            if await confirm_sel.count() > 0:
                uploaded = True
                break

        if not uploaded:
            logger.warning("Cover upload did not confirm completion within timeout")

        # 5. 确认弹窗 — 点击确定/保存
        for text in ["确定", "保存"]:
            btn = page.locator(f"button:has-text('{text}')").first
            if await btn.count() > 0:
                await btn.click(timeout=5000)
                await page.wait_for_timeout(1000)
                logger.info(f"Cover dialog confirmed via: {text}")
                break

        logger.info(f"Cover image uploaded: {cover_path}")
        return True

    except Exception as e:
        logger.warning(f"Cover upload failed (non-blocking): {e}")
        return False


async def publish_process(args):
    # 1. 提取内容
    logger.info("[Step 1/5] Extracting content from email...")
    email_data = extract_latest_qingyan()
    if not email_data["success"]:
        logger.warning(f"Email extraction failed: {email_data.get('error')}")
        logger.warning("Attempting fallback to local file...")
        email_data = fallback_to_local_file()

    # 清理标题和正文
    email_data["subject"] = clean_title(email_data["subject"])
    email_data["content_text"] = clean_body(email_data["content_text"])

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

            # 填入格式化正文 HTML
            await paste_html_to_editor(page, email_data["content_text"])

            # 封面手动上传 — 跳过自动化封面（微信编辑器 UI 不兼容 file input）
            logger.info("[Step 3.5/5] Skipping automated cover upload (manual).")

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
            await browser.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="WeChat MP article publisher")
    parser.add_argument("--headful", action="store_true", help="Run with visible browser (X11/Xephyr), no --ozone-platform=x11")
    parser.add_argument("--auto-publish", action="store_true", help="Auto-publish after saving draft (experimental)")
    args = parser.parse_args()
    asyncio.run(publish_process(args))
