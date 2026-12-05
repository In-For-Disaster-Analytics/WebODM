"""Look-regression pass for the theme tokens (WS3.1): computed-style snapshots, axe contrast and screenshots.

    .cache/venv/bin/python looks.py snap LABEL       # snapshot every screen, as LABEL (e.g. before, after)
    .cache/venv/bin/python looks.py diff BEFORE AFTER  # compare two snapshots against the expected-differences list
    .cache/venv/bin/python looks.py tacc             # screenshots of the TACC reference pages (needs internet)

Outputs (git-ignored): out/looks/LABEL.json and out/looks/LABEL/*.png. Every screen is captured after
`document.fonts.ready`, with animations off and the clock frozen. Map tiles from the internet are
blocked so the map is the same on every run. See docs/design/2026-12-05-theme-tokens.md, Test plan.
"""
import json
import os
import sys

from capture import MAIN_SEL, PHOTOS, open_project, open_task
from lib import HPC_MISSING, OUT, axe_scan, base, browser, task_path

LOOKS = os.path.join(OUT, 'looks')
FIXED_TIME = 1796472000000  # 2026-12-05T12:00:00Z

PROPS = ['fontFamily', 'fontSize', 'fontWeight', 'lineHeight', 'color', 'backgroundColor', 'borderTopColor']

# name -> CSS selector; the first match on the screen is measured. Absent elements are recorded as null.
SELECTORS = {
    'body': 'body',
    'header': '.navbar',
    'link': 'a:not(.btn):not([role=button])',
    'heading': 'h1, h2, h3, h4',
    'btn-primary': '.btn-primary',
    'btn-default': '.btn-default',
    'btn-secondary': '.btn-secondary',
    'btn-success': '.btn-success',
    'btn-danger': '.btn-danger',
    'theme-color-button-danger': '.theme-color-button-danger',
    'status-label': '.status-label',
    'progress-fill': '.progress-bar',
    'alert': '.alert',
    'failure-advice': '.task-failure-advice',
    'text-muted': '.text-muted',
    'tag-badge': '.tag-badge',
    'input': 'input.form-control, select.form-control',
    'panel': '.panel, .well',
    'hpc-row-title': '.hpc-access-row-title',
}

# Buttons and the danger text class on one throwaway block, so every variant is measured once on a fixed page.
SPECIMEN = """
<div id="wo-specimen" style="padding:16px">
  <button class="btn btn-primary">Primary</button> <button class="btn btn-default">Default</button>
  <button class="btn btn-secondary">Secondary</button> <button class="btn btn-success">Success</button>
  <button class="btn btn-danger">Danger</button> <span class="theme-color-button-danger">Deprecated</span>
</div>"""

JS_SNAPSHOT = """([selectors, props]) => {
  const out = {};
  for (const [name, sel] of Object.entries(selectors)) {
    const el = document.querySelector(sel);
    if (!el || !el.getClientRects().length) { out[name] = null; continue; }
    const cs = getComputedStyle(el), r = el.getBoundingClientRect();
    const o = {};
    for (const p of props) o[p] = cs[p];
    o.width = Math.round(r.width); o.height = Math.round(r.height);
    out[name] = o;
  }
  out.__fonts = {status: document.fonts.status, robotoLoaded: [...document.fonts].filter(f => f.family.includes('Roboto') && f.status === 'loaded').map(f => f.weight + ' ' + f.unicodeRange.slice(0, 12)),
                 roboto: document.fonts.check('15px Roboto'), inter: document.fonts.check('15px Inter')};
  return out;
}"""

FREEZE = """
Date.now = () => %d;
const RealDate = Date;
window.Date = class extends RealDate { constructor(...a) { a.length ? super(...a) : super(%d); } };
window.Date.now = () => %d; window.Date.UTC = RealDate.UTC; window.Date.parse = RealDate.parse;
""" % (FIXED_TIME, FIXED_TIME, FIXED_TIME)

NO_MOTION = '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}'


def prepare(page):
    page.add_init_script(FREEZE)
    # External map tiles change between runs; block them (local tiles still load)
    page.route('**/*', lambda r: r.abort() if 'tile' in r.request.url and not r.request.url.startswith(base())
               else r.continue_())


def settle(page):
    page.add_style_tag(content=NO_MOTION)
    page.evaluate('document.fonts.ready.then(() => true)')
    page.wait_for_timeout(500)


def record(page, results, label, screen, role, specimen=False):
    settle(page)
    entry = {}
    if specimen:
        page.evaluate('html => document.body.insertAdjacentHTML("beforeend", html)', SPECIMEN)
        page.evaluate('document.fonts.ready.then(() => true)')
        sel = {k: '#wo-specimen ' + v for k, v in SELECTORS.items() if k.startswith(('btn-', 'theme-color'))}
        entry['specimen'] = page.evaluate(JS_SNAPSHOT, [sel, PROPS])
        page.evaluate('document.getElementById("wo-specimen").remove()')
    entry['styles'] = page.evaluate(JS_SNAPSHOT, [SELECTORS, PROPS])
    entry['axe'] = [{'id': v['id'], 'targets': [s['target'] for s in v['samples']], 'count': v['count']}
                    for v in axe_scan(page) if v['id'] == 'color-contrast']
    d = os.path.join(LOOKS, label)
    os.makedirs(d, exist_ok=True)
    page.screenshot(path=os.path.join(d, '%s-%s.png' % (screen, role or 'anonymous')), full_page=True)
    results['%s|%s' % (screen, role or 'anonymous')] = entry
    print('snap', screen, role or 'anonymous')


def goto(page, path):
    page.goto(base() + path, wait_until='networkidle')
    page.wait_for_timeout(1200)


def wizard_start(page, project='Montreal church'):
    page.route('**/api/projects/*/tasks/**', lambda r: r.abort() if r.request.method == 'POST' else r.continue_())
    goto(page, '/dashboard/')
    item = page.locator('.project-list-item', has_text=project)
    with page.expect_file_chooser() as fc:
        item.locator('button', has_text='Select Images and GCP').click()
    fc.value.set_files(PHOTOS)
    page.wait_for_selector('.task-wizard .output-select-step', timeout=30000)
    page.wait_for_timeout(1500)


def snap(label):
    results = {}
    for role in ('researcher', None):
        with browser(role) as page:
            prepare(page)
            goto(page, '/login/' if role is None else '/dashboard/')
            record(page, results, label, 'login' if role is None else 'dashboard', role, specimen=True)
        with browser(role) as page:
            prepare(page)
            goto(page, '/about/')
            record(page, results, label, 'about', role)
        with browser(role) as page:
            prepare(page)
            goto(page, '/no-such-page/')
            record(page, results, label, 'error-404', role)
    with browser('researcher') as page:
        prepare(page)
        open_project(page)
        record(page, results, label, 'project-tasks', 'researcher')
    for screen, task in (('task-completed', 'Ridge north'), ('task-failed-oom', 'East burn scar'),
                         ('task-failed-credential', 'West plots')):
        with browser('researcher', hpc=HPC_MISSING) as page:
            prepare(page)
            row = open_task(page, task)
            row.locator('.task-actions').first.click()
            page.wait_for_timeout(400)
            record(page, results, label, screen, 'researcher')
    with browser('researcher') as page:
        prepare(page)
        wizard_start(page)
        record(page, results, label, 'wizard-step1', 'researcher')
        for _ in range(6):  # Next until the Review step, where it goes away
            if not page.locator('.wizard-next').count():
                break
            page.locator('.wizard-next').click()
            page.wait_for_timeout(1200)
        record(page, results, label, 'wizard-review', 'researcher')
    with browser('researcher') as page:
        prepare(page)
        row = open_task(page, 'Ridge north')
        row.locator('.action-buttons button', has_text='Edit').first.click()
        page.wait_for_timeout(2500)
        record(page, results, label, 'edit-task', 'researcher')
    with browser('researcher') as page:
        prepare(page)
        goto(page, task_path('ridge_v1', 'map'))
        page.wait_for_timeout(3000)
        page.locator('button.shareButton').first.click()
        page.wait_for_timeout(1000)
        record(page, results, label, 'share-popup', 'researcher')
    for hpc_name, hpc in (('hpc-access', None), ('hpc-access-missing', HPC_MISSING)):
        with browser('researcher', **({'hpc': hpc} if hpc else {})) as page:
            prepare(page)
            goto(page, '/hpc-access/')
            record(page, results, label, hpc_name, 'researcher')
    with browser('staff') as page:
        prepare(page)
        goto(page, '/dashboard/')
        record(page, results, label, 'dashboard-staff', 'staff')
    os.makedirs(LOOKS, exist_ok=True)
    with open(os.path.join(LOOKS, label + '.json'), 'w') as f:
        json.dump(results, f, indent=1, sort_keys=True)
    print('wrote', os.path.join(LOOKS, label + '.json'))


# --- diff against the approved list -------------------------------------------------
# Elements and properties whose change the approved list expects. Anything else is reported as UNEXPECTED.
TEXT_PROPS = {'fontFamily', 'fontSize', 'fontWeight', 'lineHeight', 'width', 'height'}  # R: Roboto metrics
DANGER = {'backgroundColor', 'borderTopColor'}                      # D
SECONDARY = {'backgroundColor', 'borderTopColor', 'color'}          # S
# text colour of .theme-color-button-danger moves to --wo-danger (approved item b)
ALLOWED = {
    'btn-danger': DANGER, 'theme-color-button-danger': {'color', 'borderTopColor'},  # the border follows currentColor
    'btn-secondary': SECONDARY,
}


def classify(element, prop, before, after):
    if prop in TEXT_PROPS:
        return 'R'  # Roboto metrics; the list expects text to shift. Family must have become Roboto.
    if prop in ALLOWED.get(element, ()):
        return {'btn-danger': 'D', 'theme-color-button-danger': 'D(b)', 'btn-secondary': 'S'}[element]
    return None


def diff(a_label, b_label):
    a = json.load(open(os.path.join(LOOKS, a_label + '.json')))
    b = json.load(open(os.path.join(LOOKS, b_label + '.json')))
    unexpected = 0
    for key in sorted(a):
        lines = []
        for section in ('styles', 'specimen'):
            for el in sorted(a[key].get(section) or {}):
                if el == '__fonts':
                    continue
                x, y = a[key][section][el], (b.get(key, {}).get(section) or {}).get(el)
                if x == y:
                    continue
                if x is None or y is None:
                    lines.append('  UNEXPECTED %s/%s: %s -> %s' % (section, el, 'absent' if x is None else 'present',
                                                                    'absent' if y is None else 'present'))
                    unexpected += 1
                    continue
                for p in sorted(set(x) | set(y)):
                    if x.get(p) == y.get(p):
                        continue
                    tag = classify(el, p, x.get(p), y.get(p))
                    if p == 'fontFamily' and 'Roboto' not in str(y.get(p)):
                        tag = None
                    if tag is None:
                        unexpected += 1
                    # width/height noise on text is expected; list only non-text changes and families once
                    if tag == 'R' and p not in ('fontFamily', 'fontWeight'):
                        continue
                    lines.append('  %-10s %s/%s %s: %s -> %s' % (tag or 'UNEXPECTED', section, el, p,
                                                                 str(x.get(p))[:40], str(y.get(p))[:60]))
        ax = {(v['id'], t) for v in a[key]['axe'] for t in v['targets']}
        bx = {(v['id'], t) for v in b[key]['axe'] for t in v['targets']}
        if bx - ax:
            unexpected += 1
            lines.append('  UNEXPECTED new axe color-contrast: %s' % sorted(bx - ax))
        print('%s: axe color-contrast before %d after %d' % (key, sum(v['count'] for v in a[key]['axe']),
                                                              sum(v['count'] for v in b[key]['axe'])))
        for line in lines:
            print(line)
    print('UNEXPECTED changes:', unexpected)
    return 1 if unexpected else 0


TACC = {'tacc-home': 'https://tacc.utexas.edu/', 'tacc-ls6-docs': 'https://docs.tacc.utexas.edu/hpc/lonestar6/',
        'tacc-portal': 'https://portal.tacc.utexas.edu/'}


def tacc():
    d = os.path.join(LOOKS, 'tacc')
    os.makedirs(d, exist_ok=True)
    with browser(None) as page:
        for name, url in TACC.items():
            try:
                page.goto(url, wait_until='networkidle', timeout=60000)
                settle(page)
                page.screenshot(path=os.path.join(d, name + '.png'), full_page=False)
                print('shot', name)
            except Exception as e:
                print('FAILED', name, repr(e)[:200])


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'snap':
        snap(sys.argv[2])
    elif cmd == 'diff':
        sys.exit(diff(sys.argv[2], sys.argv[3]))
    elif cmd == 'tacc':
        tacc()
    else:
        print(__doc__)
