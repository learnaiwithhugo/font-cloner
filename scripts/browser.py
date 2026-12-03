"""Headless browser helpers (Playwright Chromium)."""
import re, sys

# The one signal every script prints when the website route can't work, so the agent switches to screenshots
# instead of failing quietly. Exit code 6 always means this.
SWITCH = 6

class SiteBlocked(Exception):
    """the page could not be used: unreachable, an error status, or a bot check instead of the real page"""

def switch_to_screenshots(reason):
    print('\nSWITCH TO SCREENSHOTS: %s' % reason, flush=True)
    sys.exit(SWITCH)

BLOCK_WORDS = re.compile(r'just a moment|attention required|access denied|verify you are (a )?human|are you a robot|'
                         r'captcha|checking your browser|enable javascript and cookies|request blocked|forbidden|'
                         r'pardon our interruption|unusual traffic|bot detection|security check', re.I)
from contextlib import contextmanager
from playwright.sync_api import sync_playwright

UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/126.0 Safari/537.36')

def as_url(url):
    """a saved web page on disk works too: a plain path becomes a proper file:// link on any system"""
    import os, pathlib
    if not re.match(r'^[a-z][a-z0-9+.-]*://', url, re.I) and os.path.exists(url):
        return pathlib.Path(url).resolve().as_uri()
    return url

@contextmanager
def open_page(url, width=1440, height=900, scale=1):
    url = as_url(url)
    with sync_playwright() as p:
        # Linux Chrome snaps hinted fonts to whole pixels (Mac and Windows don't): off, so every system draws letters the same
        b = p.chromium.launch(headless=True, args=['--font-render-hinting=none'])
        ctx = b.new_context(viewport={'width': width, 'height': height}, device_scale_factor=scale, user_agent=UA)
        page = ctx.new_page()
        page.font_urls = []          # every font file and font stylesheet the page fetches (for identification only)
        def _seen(resp):
            u, ct = resp.url, (resp.headers.get('content-type') or '')
            if re.search(r'\.(woff2?|ttf|otf)(\?|$)', u, re.I) or 'font' in ct or re.search(
                    r'fonts\.googleapis|use\.typekit|fontshare|fonts\.com|myfonts|cloud\.typography|fonts\.net', u):
                page.font_urls.append(u)
        page.on('response', _seen)
        try:
            resp = page.goto(url, wait_until='domcontentloaded', timeout=60000)
        except Exception as e:
            raise SiteBlocked('the page would not load (%s)' % str(e).splitlines()[0][:160])
        if resp is not None and resp.status >= 400:
            raise SiteBlocked('the site answered with an error (HTTP %d), usually because it blocks automated browsers'
                              % resp.status)
        try:
            page.wait_for_load_state('networkidle', timeout=20000)
        except Exception:
            pass
        # scroll to trigger lazily loaded sections and their fonts, then come back up
        page.evaluate("""async () => { for (let y = 0; y < document.body.scrollHeight; y += 800) {
            window.scrollTo(0, y); await new Promise(r => setTimeout(r, 120)); } window.scrollTo(0, 0); }""")
        page.evaluate("document.fonts.ready.then(() => true)")
        page.wait_for_timeout(800)
        title, body = page.evaluate("[document.title || '', document.body ? document.body.innerText : '']")
        # a bot check has the words in its title, or is a tiny page made of them; a real page can mention "captcha"
        if BLOCK_WORDS.search(title) or (len(body) < 1500 and BLOCK_WORDS.search(body)):
            raise SiteBlocked('the site showed a bot check instead of the page ("%s")' % ' '.join((title + ' ' + body).split())[:80])
        try:
            yield page
        finally:
            b.close()
