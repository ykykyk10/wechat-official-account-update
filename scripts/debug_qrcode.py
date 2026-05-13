"""
Deep diagnostic script for WeChat MP login page QR code.
Dumps full page state: HTML, iframes, canvases, imgs, and interactive elements.
"""
import asyncio
import os
import json
from playwright.async_api import async_playwright
from playwright_stealth import Stealth

BASE_DIR = os.path.expanduser("~/claude_workspace/wechat_publish")
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"

QR_WAIT_TIMEOUT = 15000
POLL_INTERVAL = 500


async def qr_debug():
    os.makedirs(os.path.join(BASE_DIR, "debug"), exist_ok=True)

    async with async_playwright() as p:
        # ========== 1. WITH stealth ==========
        for label, use_stealth in [("WITH_STEALTH", True), ("WITHOUT_STEALTH", False)]:
            print(f"\n{'='*60}")
            print(f"  RUN {label}")
            print(f"{'='*60}")

            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent=USER_AGENT,
                viewport={'width': 1280, 'height': 800}
            )
            page = await context.new_page()

            if use_stealth:
                stealth_obj = Stealth()
                await stealth_obj.apply_stealth_async(page)

            print("[1] Navigating to https://mp.weixin.qq.com/ ...")
            await page.goto("https://mp.weixin.qq.com/", wait_until="networkidle")
            await asyncio.sleep(3)  # let JS settle

            print(f"\n[2] Current URL: {page.url}")
            print(f"[3] Page title: {await page.title()}")

            # ---- Screenshot: full page ----
            await page.screenshot(path=os.path.join(BASE_DIR, "debug", f"fullpage_{label}.png"))

            # ---- Dump frames ----
            print(f"\n[4] Frames ({len(page.frames)} total):")
            for i, f in enumerate(page.frames):
                print(f"  Frame[{i}]: url={f.url[:120]} name='{f.name}'")

            # ---- Dump all img elements in main frame ----
            print(f"\n[5] All <img> elements in main frame:")
            imgs = await page.evaluate("""
                () => {
                    const imgs = document.querySelectorAll('img');
                    return Array.from(imgs).map((img, i) => ({
                        idx: i,
                        src: (img.src || '').substring(0, 200),
                        alt: img.alt || '',
                        complete: img.complete,
                        naturalWidth: img.naturalWidth,
                        naturalHeight: img.naturalHeight,
                        rect: img.getBoundingClientRect(),
                        id: img.id,
                        className: img.className || '',
                        parentId: img.parentElement ? img.parentElement.id : '',
                        parentClass: img.parentElement ? img.parentElement.className : '',
                    }));
                }
            """)
            for img_info in imgs:
                rect = img_info['rect']
                area = rect['width'] * rect['height']
                print(f"  img[{img_info['idx']}]: id='{img_info['id']}' src='{img_info['src'][:80]}...' "
                      f"complete={img_info['complete']} natW={img_info['naturalWidth']} "
                      f"rect=({rect['x']:.0f},{rect['y']:.0f},{rect['width']:.0f}x{rect['height']:.0f}) "
                      f"area={area:.0f} class='{img_info['className']}'"
                      f"  parent: id='{img_info['parentId']}' class='{img_info['parentClass']}'")

            # ---- Dump all canvas elements ----
            print(f"\n[6] All <canvas> elements in main frame:")
            canvases = await page.evaluate("""
                () => {
                    const cs = document.querySelectorAll('canvas');
                    return Array.from(cs).map((c, i) => ({
                        idx: i,
                        id: c.id,
                        className: c.className || '',
                        width: c.width,
                        height: c.height,
                        rect: c.getBoundingClientRect(),
                        parentId: c.parentElement ? c.parentElement.id : '',
                        parentClass: c.parentElement ? c.parentElement.className : '',
                    }));
                }
            """)
            for cv in canvases:
                print(f"  canvas[{cv['idx']}]: id='{cv['id']}' size={cv['width']}x{cv['height']} "
                      f"rect=({cv['rect']['x']:.0f},{cv['rect']['y']:.0f},{cv['rect']['width']:.0f}x{cv['rect']['height']:.0f})"
                      f"  parent: id='{cv['parentId']}' class='{cv['parentClass']}'")

            # ---- Search elements containing "qrcode" or "二维码" ----
            print(f"\n[7] Elements containing 'qrcode' or '二维码' in id/class/src/alt:")
            qr_elements = await page.evaluate("""
                () => {
                    const keywordElements = [];
                    const keywords = ['qrcode', 'qrcode', '二维码', 'login'];
                    const all = document.querySelectorAll('*');
                    for (const el of all) {
                        const tag = el.tagName.toLowerCase();
                        let match = false;
                        let attr = '';
                        for (const kw of keywords) {
                            if ((el.id && el.id.toLowerCase().includes(kw)) ||
                                (el.className && el.className.toLowerCase().includes(kw)) ||
                                (el.src && el.src.toLowerCase().includes(kw)) ||
                                (el.alt && el.alt.toLowerCase().includes(kw))) {
                                match = true;
                                attr = `id='${el.id}' class='${el.className}' src='${(el.src||'').substring(0,100)}'`;
                                break;
                            }
                        }
                        if (match && !['script','link','meta'].includes(tag)) {
                            const rect = el.getBoundingClientRect();
                            keywordElements.push({
                                tag: tag,
                                attrs: attr,
                                rect: `(${rect.x.toFixed(0)},${rect.y.toFixed(0)},${rect.width.toFixed(0)}x${rect.height.toFixed(0)})`,
                                visible: rect.width > 0 && rect.height > 0,
                                innerText: (el.innerText || '').substring(0, 80).replace(/\\s+/g, ' ').trim(),
                            });
                        }
                    }
                    return keywordElements;
                }
            """)
            for el in qr_elements:
                print(f"  <{el['tag']}> {el['attrs']}  rect={el['rect']}  visible={el['visible']}  text='{el['innerText']}'")

            # ---- Dump the main login area HTML ----
            print(f"\n[8] loginDiv inner HTML (if exists):")
            login_html = await page.evaluate("""
                () => {
                    const div = document.getElementById('loginDiv') || document.querySelector('.login');
                    if (!div) return 'NOT FOUND';
                    return div.innerHTML.substring(0, 3000);
                }
            """)
            print(login_html[:1000])

            # ---- Dump what's in each iframe ----
            print(f"\n[9] Searching for QR codes in ALL frames:")
            for i, f in enumerate(page.frames):
                try:
                    frame_qr = await f.evaluate("""
                        () => {
                            const imgs = document.querySelectorAll('img');
                            const results = [];
                            for (const img of imgs) {
                                results.push({
                                    src: (img.src || '').substring(0, 200),
                                    complete: img.complete,
                                    natW: img.naturalWidth,
                                    natH: img.naturalHeight,
                                    rect: img.getBoundingClientRect(),
                                });
                            }
                            const canvases = document.querySelectorAll('canvas');
                            for (const c of canvases) {
                                results.push({
                                    type: 'canvas',
                                    size: c.width + 'x' + c.height,
                                    rect: c.getBoundingClientRect(),
                                });
                            }
                            return results;
                        }
                    """)
                    if frame_qr and len(frame_qr) > 0:
                        print(f"  Frame[{i}] url={f.url[:100]}:")
                        for item in frame_qr:
                            print(f"    {json.dumps(item)}")
                except Exception as ex:
                    print(f"  Frame[{i}]: error accessing - {ex}")

            # ---- Try to find the QR via attribute selectors ----
            print(f"\n[10] Page content snippet (body substring 2000-4000):")
            body_html = await page.evaluate("() => document.body.innerHTML.substring(0, 5000)")
            print(body_html[:2000])

            await browser.close()

        print("\n=== DONE. Check debug/ for screenshots ===")


if __name__ == "__main__":
    asyncio.run(qr_debug())
