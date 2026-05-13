#!/usr/bin/env python3
import imaplib, email, os, re, sys, json, time, socket
from email.header import decode_header
from datetime import datetime
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

EMAIL = "839766330@qq.com"
PASSWORD = "hzqxzaehbedmbddd"
FOLDER = '&UXZO1mWHTvZZOQ-/&ZnqMMW4FigA-'
AUTH_FILE = os.path.expanduser("~/claude_workspace/wechat_publish/auth/mp_weixin_auth.json")
PUBLISHED_LOG = os.path.expanduser("~/claude_workspace/wechat_publish/auth/published.json")
AUTH_DIR = os.path.expanduser("~/claude_workspace/wechat_publish/auth")
INTERVAL = 8

socket.setdefaulttimeout(30)
sys.path.insert(0, os.path.expanduser("~/claude_workspace/wechat_publish/scripts"))
from wechat_qingyan_publish import (
    extract_text_from_html, parse_email_sections, build_wechat_html,
    clean_title, generate_cover_image
)

def log(msg):
    print(msg, flush=True)

def fetch_email(mail_id):
    M = imaplib.IMAP4_SSL('imap.qq.com', 993, timeout=15)
    M.login(EMAIL, PASSWORD)
    M.select(f'"{FOLDER}"')
    status, msg_data = M.fetch(str(mail_id).encode(), '(RFC822)')
    M.logout()
    raw = msg_data[0][1]
    parsed = email.message_from_bytes(raw)
    subj = ''
    for part, charset in decode_header(parsed['Subject']):
        subj += part.decode(charset or 'utf-8', errors='replace') if isinstance(part, bytes) else part
    body = ''
    if parsed.is_multipart():
        for part in parsed.walk():
            if part.get_content_type() == 'text/html':
                body = part.get_payload(decode=True).decode(errors='replace')
                break
    else:
        body = parsed.get_payload(decode=True).decode(errors='replace')
    return {'subject': subj, 'date': parsed.get('Date', ''), 'body': body}

def build_simple_html(title, text):
    """为无双语内容的旧格式邮件生成简单 HTML"""
    # 去除 AI 声明和参考文献
    text = re.sub(r'注[：:].*?AI.*?仅供参考\s*', '', text)
    text = re.sub(r'\[\d+\]', '', text)  # 去引用标号
    paragraphs = [p.strip() for p in text.split('\n') if p.strip()]
    
    style = 'font-size:15px;color:#3f3f3f;line-height:1.8;margin:0 0 12px'
    parts = ['<div style="max-width:677px;margin:0 auto;padding:10px 0">']
    for p in paragraphs[:80]:  # 限制长度
        parts.append(f'<p style="{style}">{p}</p>')
    parts.append('</div>')
    return '\n'.join(parts)

def main():
    published = set()
    if os.path.exists(PUBLISHED_LOG):
        with open(PUBLISHED_LOG) as f:
            for r in json.load(f):
                published.add(r.get('subject', ''))

    log("📧 获取邮件列表...")
    M = imaplib.IMAP4_SSL('imap.qq.com', 993, timeout=15)
    M.login(EMAIL, PASSWORD)
    M.select(f'"{FOLDER}"')
    status, data = M.search(None, 'ALL')
    all_ids = [int(x) for x in data[0].split()]
    M.logout()
    log(f"   总: {len(all_ids)}, 已处理: {len(published)}")

    log("🚀 启动浏览器...")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, args=['--no-sandbox'])
        ctx = browser.new_context(storage_state=AUTH_FILE)
        page = ctx.new_page()
        page.goto("https://mp.weixin.qq.com/", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(3000)
        m = re.search(r'token=(\d+)', page.url)
        token = m.group(1)
        log(f"🔑 Token: {token[:8]}***")

        ok = skip = fail = 0
        for i, mid in enumerate(all_ids):
            try:
                data = fetch_email(mid)
            except Exception as e:
                log(f"[{i+1}] ❌ 拉取: {e}")
                fail += 1; time.sleep(2); continue

            subj = data['subject']
            if '清言日报' not in subj: continue

            log(f"[{i+1}/{len(all_ids)}] {subj[:60]}")

            if subj in published:
                log("   ⏭️ 跳过"); skip += 1; continue

            clean = extract_text_from_html(data['body'])
            sections = parse_email_sections(clean)
            title = clean_title(subj)

            # 处理两种格式
            bilingual = sections.get('bilingual')
            if bilingual:
                html = build_wechat_html(sections, title)
            else:
                log(f"   ⏭️ 无双语"); skip += 1; continue

            if not html or len(html) < 200:
                log("   ⚠️ 内容太短"); skip += 1; continue

            try:
                url = f"https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_edit_v2&action=edit&isNew=1&type=77&token={token}&lang=zh_CN"
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                page.wait_for_timeout(4000)
                page.fill('#title', title)
                page.wait_for_timeout(500)

                # 用 Clipboard API 写入 HTML（而非纯文本）
                page.evaluate('''(h) => {
                    const blob = new Blob([h], {type: 'text/html'});
                    navigator.clipboard.write([new ClipboardItem({'text/html': blob})]);
                }''', html)

                # ProseMirror 编辑器 (微信已从 iframe 升级)
                editor = page.locator('.ProseMirror')
                editor.click()
                page.wait_for_timeout(500)
                page.keyboard.press('Control+v')
                page.wait_for_timeout(2000)

                # 封面由用户手动上传

                log(f"   ✅ {title}")
                published.add(subj); ok += 1
                with open(PUBLISHED_LOG, 'w') as f:
                    json.dump([{'subject': s} for s in published], f, ensure_ascii=False, indent=2)

            except Exception as e:
                log(f"   ❌ {e}"); fail += 1
                # 刷新 token
                try:
                    page.goto("https://mp.weixin.qq.com/", wait_until="domcontentloaded", timeout=15000)
                    page.wait_for_timeout(2000)
                    m = re.search(r'token=(\d+)', page.url)
                    if m: token = m.group(1)
                except: pass

            if ok > 0 and ok % 10 == 0:
                log(f"\n📊 ✅{ok} ⏭️{skip} ❌{fail} | 休息30s\n")
                time.sleep(30)
            else:
                time.sleep(INTERVAL)

        browser.close()

    log(f"\n{'='*40}\n✅{ok} ⏭️{skip} ❌{fail}")

if __name__ == '__main__':
    main()
