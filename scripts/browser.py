"""Headless browser helpers (Playwright Chromium)."""
import re
from contextlib import contextmanager
from playwright.sync_api import sync_playwright

UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/126.0 Safari/537.36')

@contextmanager
def open_page(url, width=1440, height=900, scale=1):
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={'width': width, 'height': height}, device_scale_factor=scale, user_agent=UA)
        page = ctx.new_page()
        page.font_urls = []          # every font file and font stylesheet the page fetches (for identification only)
        def _seen(resp):
            u, ct = resp.url, (resp.headers.get('content-type') or '')
            if re.search(r'\.(woff2?|ttf|otf)(\?|$)', u, re.I) or 'font' in ct or re.search(
                    r'fonts\.googleapis|use\.typekit|fontshare|fonts\.com|myfonts|cloud\.typography|fonts\.net', u):
                page.font_urls.append(u)
        page.on('response', _seen)
        page.goto(url, wait_until='domcontentloaded', timeout=60000)
        try:
            page.wait_for_load_state('networkidle', timeout=20000)
        except Exception:
            pass
        # scroll to trigger lazily loaded sections and their fonts, then come back up
        page.evaluate("""async () => { for (let y = 0; y < document.body.scrollHeight; y += 800) {
            window.scrollTo(0, y); await new Promise(r => setTimeout(r, 120)); } window.scrollTo(0, 0); }""")
        page.evaluate("document.fonts.ready.then(() => true)")
        page.wait_for_timeout(800)
        try:
            yield page
        finally:
            b.close()
