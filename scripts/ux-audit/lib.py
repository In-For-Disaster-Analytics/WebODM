"""Playwright helpers for the UX audit harness.

Local stack: `browser(role)` opens a page signed in as a seeded role (see
stack/seed.py), or signed out with role=None. Outputs go to out/ (gitignored).
"""
import json
import os
from contextlib import contextmanager

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, '.cache')
OUT = os.path.join(HERE, 'out')
# Optional: a specific Chromium build, when the installed Playwright expects another.
CHROME = os.environ.get('UX_AUDIT_CHROME') or None
AXE_PATH = os.path.join(CACHE, 'axe.min.js')

ALLOCATIONS = {"allocations": [{"chargeCode": "BCS26030", "title": "UAS processing (demo)", "resource": "Lonestar6",
                                "status": "Active", "computeAllocated": 50000, "computeUsed": 12000}],
               "default": "BCS26030", "preferred": "BCS26030"}
HPC_READY = {"status": "ready", "code": "ok", "missing_systems": []}
HPC_MISSING = {"status": "missing", "code": "missing_credentials", "missing_systems": ["ls6", "cloud.data"]}


def seed():
    with open(os.path.join(CACHE, 'seed.json')) as f:
        return json.load(f)


def base():
    return os.environ.get('UX_AUDIT_BASE') or seed()['base']


def task_path(key, view='map'):
    """URL path of a seeded task, e.g. task_path('ridge_v1', '3d')."""
    t = seed()['tasks'][key]
    return f"/{view}/project/{t['project']}/task/{t['task']}/"


@contextmanager
def browser(role='researcher', viewport=(1440, 900), hpc=HPC_READY, mobile=False):
    """A page on the local stack as a seeded role; role=None is signed out.

    The TACC allocation and HPC-access endpoints are stubbed, because the local
    stack has no Tapis credentials.
    """
    url = base()
    host = url.split('//', 1)[1].split(':')[0].split('/')[0]
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME)
        kw = dict(viewport={'width': viewport[0], 'height': viewport[1]})
        if mobile:
            kw.update(device_scale_factor=2, is_mobile=True, has_touch=True)
        ctx = b.new_context(**kw)
        if role:
            ctx.add_cookies([{'name': 'sessionid', 'value': seed()['sessions'][role], 'domain': host, 'path': '/'},
                             {'name': 'csrftoken', 'value': 'a' * 32 + 'B' * 32, 'domain': host, 'path': '/'}])
        ctx.route('**/api/tas/allocations/**', lambda r: r.fulfill(status=200, content_type='application/json',
                                                                  body=json.dumps(ALLOCATIONS)))
        ctx.route('**/api/tapis/hpc-access/**', lambda r: r.fulfill(status=200, content_type='application/json',
                                                                   body=json.dumps(hpc)))
        page = ctx.new_page()
        page.errors = []
        page.on('pageerror', lambda e: page.errors.append(str(e)[:200]))
        page.on('console', lambda m: page.errors.append('console.' + m.type + ': ' + m.text[:200])
                if m.type == 'error' else None)
        try:
            yield page
        finally:
            b.close()


def shot(page, name, full=False, selector=None, out=OUT):
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, name + '.png')
    if selector:
        page.locator(selector).first.screenshot(path=path)
    else:
        page.screenshot(path=path, full_page=full)
    print('shot', name)
    return path


def axe_scan(page, context=None):
    """Run axe-core on the page (or a CSS context); returns the violations."""
    with open(AXE_PATH) as f:
        page.evaluate(f.read())
    return page.evaluate("""async (ctx) => {
        const r = await axe.run(ctx || document, {resultTypes: ['violations']});
        return r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help, count: v.nodes.length,
            samples: v.nodes.slice(0, 4).map(n => ({target: n.target.join(' '), summary: (n.failureSummary || '').slice(0, 300)}))}));
    }""", context)


def axe(page, name, context=None, out=OUT):
    """Run axe-core on the page (or a CSS context) and save the violations."""
    os.makedirs(out, exist_ok=True)
    result = axe_scan(page, context)
    with open(os.path.join(out, 'axe-' + name + '.json'), 'w') as f:
        json.dump(result, f, indent=1)
    print('axe', name, [(v['id'], v['impact'], v['count']) for v in result])
    return result
