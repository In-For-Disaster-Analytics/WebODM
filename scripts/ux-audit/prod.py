"""Look-only checks on production WebODM.

1. `python prod.py window` opens a visible Chromium window on the production
   login page. A person signs in there; the script never sees the password.
   Cookies live in memory only. The window closes when it is closed by hand or
   when `out/prod/stop` is created.
2. Check scripts attach to that window with `with prod() as page:`. Every
   request that is not GET/HEAD/OPTIONS is aborted before it leaves the browser
   and listed, so nothing on production can be created, changed or deleted.

Production screenshots and axe results go to out/prod/ (gitignored). They can
show other people's data: keep them private.
"""
import json
import os
import re
import sys
import time
from contextlib import contextmanager

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out', 'prod')
STOP = os.path.join(OUT, 'stop')
PROD = os.environ.get('UX_AUDIT_PROD_URL', 'https://webodm.tacc.utexas.edu')
CDP_PORT = int(os.environ.get('UX_AUDIT_CDP_PORT', '9333'))
# Optional: a specific headed Chromium build, when the installed Playwright expects another.
CHROME = os.environ.get('UX_AUDIT_HEADED_CHROME') or None
SAFE = ('GET', 'HEAD', 'OPTIONS')


def window():
    os.makedirs(OUT, exist_ok=True)
    if os.path.exists(STOP):
        os.remove(STOP)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=False,
                                    args=[f'--remote-debugging-port={CDP_PORT}', '--remote-debugging-address=127.0.0.1',
                                          '--window-size=1460,1000'])
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        ctx.new_page().goto(PROD + '/login/')
        print('WINDOW-OPEN: sign in, then run the check scripts', flush=True)
        while browser.is_connected() and not os.path.exists(STOP):
            time.sleep(1)
        if browser.is_connected():
            browser.close()
        print('WINDOW-CLOSED', flush=True)


@contextmanager
def prod(viewport=None, allow=()):
    """The signed-in production page, with every write blocked.

    allow: URL regexes for POSTs that only compute and change nothing.
    """
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(f'http://127.0.0.1:{CDP_PORT}')
        ctx = b.contexts[0]
        blocked = []

        def guard(route):
            r = route.request
            if r.method in SAFE or (r.method == 'POST' and any(re.search(a, r.url) for a in allow)):
                route.continue_()
            else:
                blocked.append(f'{r.method} {r.url[:160]}')
                route.abort()

        ctx.route('**/*', guard)
        page = ctx.pages[0]   # new_page() over CDP closes unexpectedly; reuse the window
        if viewport:
            page.set_viewport_size({'width': viewport[0], 'height': viewport[1]})
        page.errors = []
        # Confirm dialogs only gate requests that the guard aborts anyway.
        page.on('dialog', lambda d: d.accept())
        page.on('pageerror', lambda e: page.errors.append(str(e)[:200]))
        try:
            yield page
        finally:
            if blocked:
                print('BLOCKED (not sent):', *blocked, sep='\n  ')
            ctx.unroute('**/*')


def api(page, path):
    """GET an API path with the signed-in session."""
    return page.evaluate("async (u) => { const r = await fetch(u, {credentials: 'same-origin'});"
                         " return {status: r.status, body: r.ok ? await r.json() : await r.text()}; }", path)


if __name__ == '__main__':
    if sys.argv[1:] == ['window']:
        window()
    elif sys.argv[1:] == ['stop']:
        os.makedirs(OUT, exist_ok=True)
        open(STOP, 'w').close()
    else:
        sys.exit('usage: python prod.py window|stop')
