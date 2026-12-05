"""Release checks on the local stack, one group per workstream.

Each check prints PASS or FAIL; the script exits 1 if any fails. Screenshots
go to out/checks/. Checks that change data (a task's name or visibility) put it
back afterwards.

    .cache/venv/bin/python checks.py            # all groups
    .cache/venv/bin/python checks.py ws01       # one group

Roles are the seeded ones (stack/seed.py): researcher owns Bastrop, editor
can change it, viewer can only view it, other has no access, None is signed
out.
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, unquote, urlencode, urlparse

from capture import PHOTOS, open_project, open_task
from lib import HPC_MISSING, OUT, axe, base, browser, seed, shot, task_path

OUT_CHECKS = os.path.join(OUT, 'checks')
CSRF = 'a' * 32 + 'B' * 32  # matches the csrftoken cookie lib.browser sets
results = []


def check(name, ok, detail=''):
    results.append((name, bool(ok)))
    print(('PASS ' if ok else 'FAIL ') + name + (' -- ' + str(detail) if detail and not ok else ''))


def api(page, method, path, data=None):
    """Call the API with the page's session; returns (status, parsed body or None)."""
    r = page.request.fetch(base() + path, method=method, fail_on_status_code=False, max_redirects=0,
                           headers={'X-CSRFToken': CSRF, 'Referer': base() + '/',
                                    'Content-Type': 'application/json'},
                           data=json.dumps(data) if data is not None else None)
    try:
        body = r.json()
    except Exception:
        body = None
    return r.status, body


def task_api(key):
    t = seed()['tasks'][key]
    return '/api/projects/{}/tasks/{}/'.format(t['project'], t['task']), t['task']


# --- WS0.1: security, sharing and publishing -------------------------------

def ws01_login():
    payload = '<img src=x onerror="window.__xss=1">'
    with browser(None) as page:
        page.goto(base() + '/login/?' + urlencode({'oauth_error': payload,
                                                   'oauth_error_description': payload}))
        alert = page.locator('.alert-danger', has_text='OAuth2 Error')
        alert.first.wait_for(timeout=10000)
        text = alert.first.inner_text()
        check('SEC-1 login error is shown as text', payload in text and page.evaluate('window.__xss') is None, text)

        r = page.request.get(base() + '/auth/tapis/?next=' + quote('https://evil.example/x'), max_redirects=0)
        location = unquote(r.headers.get('location', ''))
        check('SEC-4 sign-in drops an off-site next', 'evil.example' not in location, location)


def ws01_popup_name():
    path, _ = task_api('ridge_v1')
    payload = 'Ridge <img src=x onerror="window.__xss5=1">'
    with browser('researcher') as page:
        _, task = api(page, 'GET', path)
        old_name = task['name']
        api(page, 'PATCH', path, {'name': payload})
        try:
            page.goto(base() + task_path('ridge_v1'))
            page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
            page.wait_for_timeout(1000)
            box = page.locator('.leaflet-container').first.bounding_box()
            page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
            page.wait_for_selector('.leaflet-popup .title', timeout=10000)
            title = page.locator('.leaflet-popup .title').first.inner_text()
            check('SEC-5 layer popup shows the task name as text',
                  payload in title and page.evaluate('window.__xss5') is None, title)
        finally:
            api(page, 'PATCH', path, {'name': old_name})


def _open_share(page):
    patches = []
    page.on('request', lambda r: patches.append(r.url) if r.method == 'PATCH' else None)
    page.goto(base() + task_path('ridge_v1'))
    page.locator('button.shareButton').first.click()
    page.locator('.sharePopup').first.wait_for(timeout=10000)
    page.wait_for_timeout(1000)
    return patches


def ws01_share():
    path, _ = task_api('ridge_v1')
    for role in ('researcher', 'editor', 'viewer'):
        with browser(role) as page:
            patches = _open_share(page)
            popup = page.locator('.sharePopup').first
            _, task = api(page, 'GET', path)
            check('share-1 opening Share changes nothing ({})'.format(role),
                  not patches and task['public'] is False, patches)
            check('share-1 private task offers "Create public link" ({})'.format(role),
                  popup.locator('.share-private button', has_text='Create public link').is_visible())
            if role == 'researcher':
                shot(page, 'ws01-share-private', selector='.sharePopupContainer', out=OUT_CHECKS)

            if role == 'viewer':
                popup.locator('.share-private button').click()
                page.wait_for_timeout(1500)
                _, task = api(page, 'GET', path)
                check('share-1 a viewer cannot make the task public, and sees why',
                      task['public'] is False and popup.locator('.alert-warning').first.is_visible())
                shot(page, 'ws01-share-viewer-error', selector='.sharePopupContainer', out=OUT_CHECKS)

            if role == 'researcher':
                popup.locator('.share-private button').click()
                page.wait_for_timeout(1500)
                _, task = api(page, 'GET', path)
                embed_visible = popup.locator('label', has_text='HTML iframe').is_visible()
                check('share-1 "Create public link" makes the task public', task['public'] is True)
                check('share-1 embed code is hidden', not embed_visible)
                shot(page, 'ws01-share-public', selector='.sharePopupContainer', out=OUT_CHECKS)
                popup.locator('.checkbox label', has_text='Public link').click()
                page.wait_for_timeout(1500)
                _, task = api(page, 'GET', path)
                check('share-1 unticking "Public link" makes it private again', task['public'] is False)
            if task['public']:  # never leave the seed changed
                with browser('researcher') as owner:
                    api(owner, 'PATCH', path, {'public': False})


def ws01_write_access():
    """Per role: who gets past the access check (anything but 404) on write routes."""
    private_path, private_id = task_api('ridge_v1')
    public_path, public_id = task_api('public')
    # EDIT route: chat/confirm answers 403 (no conversation) once past the access check.
    confirm = '/api/plugins/ckan/task/{}/chat/confirm'
    # PUBLIC_EDIT route: the saved 3D view; 400 for the empty body once past the check.
    scene = '{}3d/scene'
    # VIEW route: volume measurement; 400 for the empty body once past the check.
    volume = '/api/plugins/measure/task/{}/volume'
    expected = {
        # role: (private EDIT, private VIEW, public EDIT, public PUBLIC_EDIT, public VIEW)
        'researcher': (True, True, True, True, True),
        'editor': (True, True, False, False, True),
        'viewer': (False, True, False, False, True),
        'other': (False, False, False, False, True),
        None: (False, False, False, False, True),
    }
    for role, want in expected.items():
        with browser(role) as page:
            if role is None:
                # Plugin routes go through Django's CSRF check; anyone can get a token,
                # so a signed-out caller is tested with one.
                host = base().split('//', 1)[1].split(':')[0]
                page.context.add_cookies([{'name': 'csrftoken', 'value': CSRF, 'domain': host, 'path': '/'}])
            got = (
                api(page, 'POST', confirm.format(private_id), {'thread_id': 'x'})[0],
                api(page, 'POST', volume.format(private_id), {})[0],
                api(page, 'POST', confirm.format(public_id), {'thread_id': 'x'})[0],
                api(page, 'POST', scene.format(public_path), {})[0],
                api(page, 'POST', volume.format(public_id), {})[0],
            )
            passed = tuple(code != 404 for code in got)
            check('SEC-2 write access as {}'.format(role or 'signed out'), passed == want,
                  'status codes {} expected past-check {}'.format(got, want))


def ws01_signed_out_tools():
    """Contours and object detection need sign-in (Will, 2026-12-04). On a public
    task's map a signed-out visitor gets neither tool, and the API refuses; a signed-in
    user without access to the project gets both. The API call uses an invalid layer,
    so no job runs."""
    _, public_id = task_api('public')
    tools = '.leaflet-control-contours, .leaflet-control-objdetect'
    generate = '/api/plugins/contours/task/{}/contours/generate'.format(public_id)
    for role in (None, 'other'):
        with browser(role) as page:
            if role is None:
                host = base().split('//', 1)[1].split(':')[0]
                page.context.add_cookies([{'name': 'csrftoken', 'value': CSRF, 'domain': host, 'path': '/'}])
            page.goto(base() + '/public/task/{}/map/'.format(public_id))
            page.wait_for_selector('.leaflet-container', timeout=15000)
            page.wait_for_timeout(4000)
            shown = page.locator(tools).count()
            code, body = api(page, 'POST', generate, {'layer': 'none'})
            shot(page, 'ws01-tools-' + (role or 'signed-out'), out=OUT_CHECKS)
        if role is None:
            check('signed out: no contours or detection tool on a public map', shown == 0, shown)
            check('signed out: the contours API asks to sign in', code in (401, 403) and
                  (body or {}).get('detail') == 'Sign in to use this tool.', (code, body))
        else:
            check('signed in: both tools on a public map', shown == 2, shown)
            check('signed in: the contours API gets past the check', code == 200, (code, body))


def ws01_ckan_panel():
    """The publish panel asks before making a private task public. The agent is
    stubbed in the browser; the stack's agent address never resolves."""
    path, task_id = task_api('ridge_v1')
    confirm_bodies = []

    def fulfill(route, body, code=200):
        route.fulfill(status=code, content_type='application/json', body=json.dumps(body))

    with browser('researcher') as page:
        page.route('**/api/plugins/ckan/task/*/chat/start', lambda r: fulfill(
            r, {'thread_id': 'thread-local', 'status': 'completed',
                'message': 'The record is ready. Review it, then use Confirm & Publish.'}, 201))
        page.route('**/api/plugins/ckan/task/*/chat/confirm', lambda r: (
            confirm_bodies.append(r.request.post_data), fulfill(r, {'status': 'publishing'}, 202)))
        # Idle until Confirm is sent: a publish already running on load shows another button (share-3).
        page.route('**/api/plugins/ckan/task/*/publish-status', lambda r: fulfill(
            r, {'status': 'publishing', 'message': 'Creating CKAN dataset record…'}
            if confirm_bodies else {'status': 'idle'}))
        row = open_task(page, api(page, 'GET', path)[1]['name'])
        row.locator('button', has_text='Publish to CKAN').first.click()
        page.locator('button', has_text='Confirm & Publish').wait_for(timeout=10000)
        consent = page.locator('label', has_text='Publishing makes this task public')
        confirm = page.locator('button', has_text='Confirm & Publish')
        check('share-2 private task shows the make-public checkbox', consent.is_visible())
        check('share-2 Confirm waits for the checkbox', confirm.is_disabled())
        shot(page, 'ws01-ckan-consent', out=OUT_CHECKS)
        consent.locator('input').check()
        check('share-2 Confirm is enabled once ticked', confirm.is_enabled())
        confirm.click()
        page.wait_for_timeout(1000)
        sent = json.loads(confirm_bodies[0]) if confirm_bodies else {}
        check('share-2 confirm sends make_public', sent.get('make_public') is True, sent)


# --- WS0.2: no accidental starts or cancels --------------------------------

TASK_CREATE = re.compile(r'/api/projects/\d+/tasks/?$')


def _wizard(page, project='Montreal church'):
    """Opens the new-task wizard with the test images. Task-creating POSTs are
    aborted and recorded in the returned list, so no task is made."""
    posts = []

    def block(route):
        if route.request.method == 'POST':
            posts.append(route.request.url)
            route.abort()
        else:
            route.continue_()

    page.route(TASK_CREATE, block)
    page.goto(base() + '/dashboard/', wait_until='networkidle')
    item = page.locator('.project-list-item', has_text=project)
    with page.expect_file_chooser() as fc:
        item.locator('button', has_text='Select Images and GCP').click()
    fc.value.set_files(PHOTOS)
    page.wait_for_selector('.task-wizard .output-select-step', timeout=30000)
    page.wait_for_timeout(1500)
    return posts


def _to_last_step(page):
    steps = page.locator('.wizard-steps li').all_inner_texts()
    for _ in range(len(steps) - 2):
        page.locator('.wizard-next').click()
        page.wait_for_timeout(1200)
    return steps


def _current_step(page):
    return page.locator('.wizard-steps li[aria-current="step"]').inner_text().strip()


def ws02_double_click():
    with browser('researcher') as page:
        posts = _wizard(page)
        steps = _to_last_step(page)
        page.locator('.wizard-next').dblclick()
        page.wait_for_timeout(2500)
        check('setup-1 a double-click on Next reaches Review without starting',
              not posts and 'Review' in _current_step(page), (posts, _current_step(page)))
        shot(page, 'ws02-wizard-review', full=True, out=OUT_CHECKS)
        check('setup-1 the wizard has a Compute step (Lonestar6 node)', any('Compute' in s for s in steps), steps)

        page.wait_for_timeout(600)
        page.locator('.task-wizard button', has_text='Start').first.dblclick()
        page.wait_for_timeout(2500)
        check('setup-1 a double-click on Start submits once', len(posts) == 1, posts)


def ws02_hpc_missing():
    with browser('researcher', hpc=HPC_MISSING) as page:
        posts = _wizard(page)
        _to_last_step(page)
        page.locator('.wizard-next').click()
        page.wait_for_timeout(1500)
        start = page.locator('.task-wizard button', has_text='Start').first
        check('setup-4 Start is disabled while HPC access is missing', start.is_disabled())
        check('setup-4 the wizard says why', page.locator('.wizard-hpc-missing').is_visible())
        shot(page, 'ws02-wizard-hpc-missing', full=True, out=OUT_CHECKS)
        start.click(force=True)
        page.wait_for_timeout(1500)
        check('setup-4 clicking the disabled Start sends nothing', not posts, posts)


def ws02_cancel():
    cancels = []

    def block(route):
        cancels.append(route.request.url)
        route.abort()

    # Both seeded tasks run on Lonestar6, so both get the Lonestar6 wording (lifecycle text, Release 2):
    # "This asks Lonestar6 to stop the job. Its place in the queue is lost once it stops."
    for task, words in (('Creek bed elevation', 'stop the job'), ('South slope', 'place in the queue')):
        with browser('researcher') as page:
            page.route('**/cancel/', block)
            dialogs = []
            page.on('dialog', lambda d: (dialogs.append(d.message), d.dismiss()))
            open_project(page)
            row = page.locator('.task-list-item', has=page.locator('.name-link', has_text=task)).first
            row.locator('button.task-actions').click()
            menu = row.locator('.dropdown-menu-right')
            items = [t.strip() for t in menu.locator('li').all_inner_texts()]
            divider = menu.locator('li.divider').count()
            labels = [t for t in items if t]
            check('recover-10 Cancel is in the bottom group of the menu ({})'.format(task),
                  divider == 1 and 'Cancel' in labels and labels.index('Cancel') >= len(labels) - 2, labels)
            if task == 'Creek bed elevation':
                shot(page, 'ws02-task-menu', selector='.task-list-item:has-text("Creek bed elevation") .dropdown-menu-right', out=OUT_CHECKS)
            menu.locator('a', has_text='Cancel').click()
            page.wait_for_timeout(1000)
            check('recover-10 Cancel asks first and names what is lost ({})'.format(task),
                  len(dialogs) == 1 and 'Lonestar6' in dialogs[0] and words in dialogs[0], dialogs)
            check('recover-10 dismissing the question cancels nothing ({})'.format(task), not cancels, cancels)


def ws02_splat_stop():
    submitted = (datetime.now(timezone.utc) - timedelta(minutes=95)).isoformat()
    run = {'id': 'r1', 'state': 'running', 'active': True, 'is_owner': True, 'error': '', 'phase': 'training',
           'progress': None, 'created_at': submitted, 'owner_signed_in': True, 'settings': {}, 'pinned': False}
    stops = []

    def fulfill(route, body):
        route.fulfill(status=200, content_type='application/json', body=json.dumps(body))

    def runs(route):
        if route.request.method == 'GET':
            fulfill(route, {'enabled': True, 'run': run, 'runs': [run], 'active_run_id': None})
        else:
            route.continue_()

    def stop(route):
        stops.append(route.request.url)
        fulfill(route, {'run': dict(run, state='canceled', active=False)})

    with browser('researcher') as page:
        page.route(re.compile(r'/splats/runs(\?.*)?$'), runs)
        page.route('**/splats/runs/r1/cancel', stop)
        row = open_task(page, 'Ridge north')
        row.locator('.action-buttons button', has_text='Splats').first.click()
        page.wait_for_timeout(3000)
        page.locator('.splat-tabs a', has_text='Train').first.click()
        button = page.locator('button.splat-stop')
        check('view-4 the button reads "Stop training…"', button.is_visible() and button.inner_text().strip() == 'Stop training…',
              button.all_inner_texts())
        button.click()
        text = page.locator('.splat-stop-confirm').inner_text()
        check('view-4 Stop asks first and names the elapsed time', 'submitted about 1 h 35 min ago' in text and not stops, text)
        shot(page, 'ws02-splat-stop', selector='.splats-dialog .modal-dialog', out=OUT_CHECKS)
        page.locator('button.splat-stop-no').click()
        check('view-4 "Keep training" changes nothing', not stops and page.locator('button.splat-stop').is_visible())
        page.locator('button.splat-stop').click()
        page.locator('button.splat-stop-yes').click()
        page.wait_for_timeout(1500)
        check('view-4 "Stop training" sends one cancel', len(stops) == 1, stops)


# --- WS2.5: splat cost before Train -----------------------------------------
def ws25_splat_cost():
    sizes = [
        {'id': 'gpu-small', 'label': 'Small A100', 'queue': 'gpu-a100-small', 'cores_per_node': 32, 'memory_mb': 262144,
         'max_minutes': 2880, 'default': True},
        {'id': 'gpu-dev', 'label': 'Dev A100', 'queue': 'gpu-a100-dev', 'cores_per_node': 32, 'memory_mb': 262144,
         'max_minutes': 120, 'default': False},
        {'id': 'odd', 'label': 'Odd node', 'queue': 'mystery-queue', 'cores_per_node': 8, 'memory_mb': 16384,
         'max_minutes': 600, 'default': False}]

    def runs(route):
        if route.request.method == 'GET':
            route.fulfill(status=200, content_type='application/json', body=json.dumps(
                {'enabled': True, 'run': None, 'runs': [], 'active_run_id': None, 'node_sizes': sizes}))
        else:
            route.continue_()

    with browser('researcher') as page:
        page.route(re.compile(r'/splats/runs(\?.*)?$'), runs)
        row = open_task(page, 'Ridge north')
        row.locator('.action-buttons button', has_text='Splats').first.click()
        page.wait_for_timeout(3000)
        page.locator('.splat-tabs a', has_text='Train').first.click()
        line = page.locator('.splat-cost-line')
        check('view-4 the line shows node, limit and SU',
              line.inner_text().strip() == 'Small A100 \u00b7 \u2264 48 h \u00b7 up to ~72.0 SU', line.all_inner_texts())
        check('view-4 no warning for the default balanced run', not page.locator('.splat-cost-warning').is_visible())
        shot(page, 'ws25-splat-cost', selector='.splats-dialog .modal-dialog', out=OUT_CHECKS)
        page.locator('.splat-node-size select').select_option('odd')
        check('view-4 an unknown rate is said, not guessed', 'rate unknown' in line.inner_text(), line.all_inner_texts())
        page.locator('.splat-node-size select').select_option('gpu-dev')
        page.locator('.splat-presets button', has_text='Best').click()
        warning = page.locator('.splat-cost-warning')
        check('view-4 the Best preset on a 2 h node warns about the limit',
              warning.is_visible() and 'longer than the 2 h limit' in warning.inner_text(), warning.all_inner_texts())
        shot(page, 'ws25-splat-cost-warning', selector='.splats-dialog .modal-dialog', out=OUT_CHECKS)


# --- WS0.3: frame header ---------------------------------------------------

def _report_frame(frame_options):
    """Opens a task's in-app PDF report with the given X-Frame-Options on every
    page and download, as the host nginx adds it in production (the local stack
    has no host nginx). Returns (frame URL, refusal messages)."""
    def add_header(route):
        response = route.fetch()
        route.fulfill(response=response, headers=dict(response.headers, **{'x-frame-options': frame_options}))

    with browser('researcher') as page:
        refused = []
        page.on('console', lambda m: refused.append(m.text[:200]) if 'X-Frame-Options' in m.text else None)
        page.route(re.compile(r'^' + re.escape(base()) + r'/(?!static/)'), add_header)
        row = open_task(page, 'Ridge north')
        row.locator('.action-buttons button', has_text='Report').first.click()
        page.wait_for_selector('.pdf-popup iframe', timeout=10000)
        page.wait_for_timeout(3000)
        frame = page.locator('.pdf-popup iframe').element_handle().content_frame()
        shot(page, 'ws03-report-' + frame_options.lower(), out=OUT_CHECKS)
        return frame.url, refused


def ws03_report_frame():
    """Needs a browser with a PDF viewer (full Chromium; see the README)."""
    url, refused = _report_frame('DENY')
    check('nav-1 reproduced: with DENY (production today) the report frame is refused',
          refused and 'report.pdf' not in url, (url, refused))
    url, refused = _report_frame('SAMEORIGIN')
    check('nav-1 with SAMEORIGIN the report loads in its frame',
          not refused and 'report.pdf' in url, (url, refused))


CKAN_ORIGIN = 'https://ckan.tacc.utexas.edu'


def _framed_public_map(parent_origin):
    """Shows the public task's map in an iframe on a page at parent_origin, with the
    frame headers the host nginx sends (setup.sh: the public map and 3D pages name the
    CKAN portal and send no X-Frame-Options; everything else is SAMEORIGIN). Returns
    (whether the map loaded in the frame, refusal messages)."""
    _, public_id = task_api('public')
    url = base() + '/public/task/{}/map/'.format(public_id)
    public_page = re.compile(r'^/public/task/[0-9a-f-]+/(map|3d)/$')

    def nginx_headers(route):
        response = route.fetch()
        headers = {k: v for k, v in response.headers.items()
                   if k.lower() not in ('x-frame-options', 'content-security-policy')}
        if public_page.match(urlparse(route.request.url).path):
            headers['content-security-policy'] = "frame-ancestors 'self' " + CKAN_ORIGIN
        else:
            headers['x-frame-options'] = 'SAMEORIGIN'
            headers['content-security-policy'] = "frame-ancestors 'self'"
        route.fulfill(response=response, headers=headers)

    # The local stack is plain http inside this https page, so the browser logs mixed-content
    # warnings for the map's images; production is https throughout. Only refusals count.
    preview = '<html><body><iframe id="preview" src="{}" width="1200" height="760"></iframe></body></html>'
    with browser(None) as page:
        refused = []
        page.on('console', lambda m: refused.append(m.text[:200])
                if 'frame-ancestors' in m.text or 'X-Frame-Options' in m.text else None)
        page.route(re.compile(r'^' + re.escape(base()) + r'/(?!static/)'), nginx_headers)
        page.route(parent_origin + '/preview', lambda route: route.fulfill(
            status=200, content_type='text/html', body=preview.format(url)))
        page.goto(parent_origin + '/preview')
        page.wait_for_timeout(8000)
        loaded = page.frame_locator('#preview').locator('.leaflet-container').count() > 0
        shot(page, 'ws03-preview-' + urlparse(parent_origin).hostname.split('.')[0], out=OUT_CHECKS)
        return loaded, refused


def ws03_ckan_preview():
    """CKAN resource previews may show the public map and 3D pages (Will, 2026-12-04)."""
    loaded, refused = _framed_public_map(CKAN_ORIGIN)
    check('CKAN preview shows the public map in its frame', loaded and not refused, refused)
    loaded, refused = _framed_public_map('https://other.example.org')
    check('another site cannot frame the public map', not loaded and refused, refused)


# --- WS0.4: default processing node ----------------------------------------

def _wizard_steps_with_plain_node(plain_is_default=False):
    """The wizard's steps when the node list starts with a plain node (no tapis-*
    options) on a shorter queue, as node-odx-1 can in production. Upstream started a
    new task on the first listed node. The node is added in the browser only;
    nothing is submitted."""
    def add_node(route):
        nodes = route.fetch().json()
        plain = dict(nodes[0], id=999, hostname='node-odx-1', label='node-odx-1', queue_count=0,
                     available_options=[o for o in nodes[0]['available_options'] if not o['name'].startswith('tapis-')],
                     default=plain_is_default)
        for n in nodes:
            n['queue_count'] = max(n['queue_count'], 2)
        route.fulfill(status=200, content_type='application/json', body=json.dumps([plain] + nodes))

    with browser('researcher') as page:
        page.route(re.compile(r'/api/processingnodes/\?'), add_node)
        _wizard(page)
        return page.locator('.wizard-steps li').all_inner_texts()


def ws04_default_node():
    runs = [_wizard_steps_with_plain_node() for _ in range(5)]
    check('setup-3 with a plain node on a shorter queue, the wizard starts on the Tapis node (5 of 5)',
          all(any('Compute' in s for s in steps) for steps in runs), runs)
    steps = _wizard_steps_with_plain_node(plain_is_default=True)
    check('setup-3 the registered ClusterODX (default) wins over the Tapis order', not any('Compute' in s for s in steps), steps)


# --- WS1.1: colour, focus and zoom ------------------------------------------

def _rgb(css):
    """(r, g, b) from a computed `rgb(...)`/`rgba(...)` colour."""
    return tuple(int(float(x)) for x in re.findall(r'[\d.]+', css)[:3])


def _contrast(fg, bg):
    def lum(c):
        v = [x / 255 for x in c]
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    hi, lo = sorted((lum(fg), lum(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# The five STYLE-1 pairs, as markup the app produces. text_on_page: the text sits on
# the page's white background; otherwise on the element's own background.
STYLE1_SAMPLES = [
    ('secondary button', '<button class="btn btn-default">Edit</button>', False),
    ('tag', '<div class="tag-badge small-badge">tag</div>', False),
    ('version badge', '<span class="task-version-badge label label-default">v2</span>', False),
    ('link', '<a href="/dashboard/">link</a>', True),
    ('muted text', '<span class="text-muted">muted</span>', True),
    ('success button', '<button class="btn btn-success">Go</button>', False),
    ('Recommended badge', '<span class="label label-success recommended">Recommended</span>', False),
    ('plan warning', '<div class="plan-warning text-warning">warning</div>', True),
]

NAME_JS = """e => (e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') ||
                    e.getAttribute('title') || e.innerText || '').trim()"""


def ws11_zoom():
    with browser(None) as page:
        page.goto(base() + '/login/')
        content = page.locator('meta[name=viewport]').get_attribute('content')
        check('A11Y-1 the login page allows zoom', 'maximum-scale' not in content and 'user-scalable=no' not in content, content)
    with browser('researcher') as page:
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        content = page.locator('meta[name=viewport]').get_attribute('content')
        check('A11Y-1 the dashboard allows zoom', 'maximum-scale' not in content and 'user-scalable=no' not in content, content)


def ws11_colours():
    with browser('researcher') as page:
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        page.evaluate("""samples => {
            const box = document.createElement('div');
            box.id = 'style1-samples';
            box.style.cssText = 'background:#fff;padding:8px';
            box.innerHTML = samples.map((h, i) => '<div id="s' + i + '">' + h + '</div>').join('');
            document.body.appendChild(box);
        }""", [h for _, h, _ in STYLE1_SAMPLES])
        for i, (name, _, on_page) in enumerate(STYLE1_SAMPLES):
            fg, bg = page.evaluate("""n => {
                const el = document.querySelector('#s' + n).firstElementChild;
                const cs = getComputedStyle(el);
                return [cs.color, cs.backgroundColor];
            }""", i)
            ratio = _contrast(_rgb(fg), (255, 255, 255) if on_page else _rgb(bg))
            check('STYLE-1 {} meets 4.5:1 ({:.2f})'.format(name, ratio), ratio >= 4.5, (fg, bg))
        fill = page.evaluate("""() => {
            const box = document.createElement('div');
            box.innerHTML = '<div class="progress"><div class="progress-bar progress-bar-success" style="width:50%">50%</div></div>';
            document.body.appendChild(box);
            const cs = getComputedStyle(box.querySelector('.progress-bar'));
            return [cs.color, cs.backgroundColor];
        }""")
        ratio = _contrast(_rgb(fill[0]), _rgb(fill[1]))
        check('STYLE-1 progress fill is #0E7C66 with 4.5:1 text ({:.2f})'.format(ratio),
              _rgb(fill[1]) == (14, 124, 102) and ratio >= 4.5, fill)
        # A real element, not a sample: the first project link on the dashboard.
        link = page.locator('.project-list-item a').first
        fg = _rgb(link.evaluate('e => getComputedStyle(e).color'))
        check('STYLE-1 a real dashboard link is the TACC link blue', fg == (61, 106, 204) or _contrast(fg, (255, 255, 255)) >= 4.5, fg)


def ws11_focus_ring():
    with browser('researcher') as page:
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        page.wait_for_selector('.project-list-item')
        seen = {}
        for _ in range(40):
            page.keyboard.press('Tab')
            info = page.evaluate("""() => {
                const e = document.activeElement, cs = getComputedStyle(e);
                return {tag: e.tagName, style: cs.outlineStyle, width: parseFloat(cs.outlineWidth),
                        visible: e.matches(':focus-visible')};
            }""")
            if info['visible']:
                seen.setdefault(info['tag'], []).append(info['style'] != 'none' and info['width'] >= 2)
        check('A11Y-2 keyboard focus shows a ring on links', seen.get('A') and all(seen['A']), seen)
        check('A11Y-2 keyboard focus shows a ring on buttons', seen.get('BUTTON') and all(seen['BUTTON']), seen)
        shot(page, 'ws11-focus-ring', out=OUT_CHECKS)


def ws11_icon_names():
    with browser('researcher') as page:
        open_project(page)
        buttons = page.locator('button.task-actions')
        names = [buttons.nth(i).evaluate(NAME_JS) for i in range(buttons.count())]
        check('A11Y-3 every task menu button is named', names and all(names), names)

        page.goto(base() + task_path('ridge_v1'))
        page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
        page.wait_for_timeout(1000)
        controls = page.locator('.leaflet-control a:visible, .leaflet-control button:visible')
        unnamed = [controls.nth(i).evaluate('e => e.outerHTML.slice(0, 120)') for i in range(controls.count())
                   if not controls.nth(i).evaluate(NAME_JS)]
        check('A11Y-3 every map control is named', controls.count() > 0 and not unnamed, unnamed)

        page.locator('.leaflet-control-layers-control-button').click()
        page.wait_for_timeout(800)
        links = page.locator('.layers-control-layer .layer-control-title a:visible, .layers-control-layer .layer-control-title button:visible')
        unnamed = [links.nth(i).evaluate('e => e.outerHTML.slice(0, 120)') for i in range(links.count())
                   if not links.nth(i).evaluate("e => (e.getAttribute('aria-label') || e.getAttribute('title') || e.innerText || '').trim()")]
        check('A11Y-3 every layer toggle and action is named', links.count() > 0 and not unnamed, unnamed)
        toggles = page.locator('.layers-control-layer .toggle:visible')
        check('A11Y-3 layer toggles say whether they are on',
              toggles.count() > 0 and all(any(toggles.nth(i).get_attribute(a) in ('true', 'false')
                                              for a in ('aria-pressed', 'aria-checked', 'aria-expanded'))
                                          for i in range(toggles.count())))


def ws12_failure_advice():
    with browser('researcher') as page:
        row = open_task(page, 'East burn scar')
        advice = row.locator('.task-failure-advice')
        advice.wait_for(timeout=8000)
        page.wait_for_timeout(800)
        check('recover-1 the console is off', row.locator('.console').count() == 0)
        check('recover-1 a failed OOM task shows the memory advice without the console',
              'ran out of memory' in advice.locator('.failure-summary').inner_text())
        check('recover-2 the advice is not about Docker', 'docker' not in advice.inner_text().lower())
        details = advice.locator('.task-error-details')
        check('recover-9 the error details block shows the error',
              details.is_visible() and 'Killed' in details.inner_text(), details.inner_text())
        check('recover-9 the error details have a Copy button', details.locator('button.failure-copy').is_visible())
        href = details.locator('a.failure-email').get_attribute('href')
        check('recover-9 the email link goes to TACC support', href.startswith('mailto:dso@tacc.utexas.edu?'), href)
        box = details.locator('pre').bounding_box()
        check('recover-9 the error text is not in a narrow cell', box and box['width'] > 300, box)
        shot(page, 'ws12-failure-advice', selector='.task-failure-advice', out=OUT_CHECKS)
        row2 = open_task(page, 'West plots')
        row2.locator('.task-failure-advice').wait_for(timeout=8000)
        check('recover-2 a credential failure points to HPC access',
              'HPC access' in row2.locator('.task-failure-advice').inner_text())


# --- WS1.3: wizard and edit keep settings -----------------------------------

def _edit_wizard(page, task='Ridge north'):
    """Opens the Edit wizard of a seeded task. Writes to the task API are aborted and
    recorded in the returned list, so nothing is saved or restarted."""
    writes = []

    def block(route):
        if route.request.method != 'GET':
            writes.append(route.request.method + ' ' + route.request.url)
            route.abort()
        else:
            route.continue_()

    page.route(re.compile(r'/api/projects/\d+/tasks/'), block)
    row = open_task(page, task)
    row.locator('.action-buttons button', has_text='Edit').first.click()
    page.wait_for_selector('.task-wizard .output-select-step', timeout=30000)
    page.wait_for_timeout(1500)
    return writes


def _next(page, times=1):
    for _ in range(times):
        page.locator('.wizard-next').click()
        page.wait_for_timeout(1200)


def ws13_new_wizard():
    with browser('researcher') as page:
        _wizard(page)
        cancel = page.locator('.wizard-cancel')
        check('setup-11 Cancel is a default button, not red',
              cancel.count() == 1 and 'btn-default' in cancel.get_attribute('class') and 'btn-danger' not in cancel.get_attribute('class'))
        box, nxt = cancel.bounding_box(), page.locator('.wizard-next').bounding_box()
        check('setup-11 Cancel sits apart from Next', box and nxt and nxt['x'] - (box['x'] + box['width']) > 200, (box, nxt))
        shot(page, 'ws13-wizard-buttons', selector='.wizard-buttons', out=OUT_CHECKS)

        page.locator('.output-item[data-output-id="point-cloud"] input').set_checked(True)
        _next(page)
        page.locator('[data-choice-id="pc-quality"] input[type=radio]').nth(3).check()  # High
        page.wait_for_timeout(500)
        check('setup-2 the 1.0 x line is gone', page.locator('.runtime-factor').count() == 0)
        warn = page.locator('.quality-warning')
        check('setup-2 a higher quality warns, without a bare multiplier', warn.count() == 1 and '4 times' in warn.inner_text() and '16' not in warn.inner_text(), warn.all_inner_texts())
        shot(page, 'ws13-quality-warning', selector='.output-options-step', out=OUT_CHECKS)
        page.locator('[data-choice-id="pc-quality"] input[type=radio]').nth(1).check()  # Low
        page.wait_for_timeout(500)
        check('setup-2 Low gets no warning', page.locator('.quality-warning').count() == 0)

        _next(page)
        check('setup-7 the Compute step is next', _current_step(page) == '3Compute' or 'Compute' in _current_step(page), _current_step(page))
        page.locator('.toggle-adjust').click()
        labels = page.locator('.plan-queue option').all_inner_texts()
        check('setup-7 queue options show their limits and rate',
              any(re.match(r'normal: up to 48 h and 64 node\(s\), 1 SU per node-hour', t) for t in labels), labels)
        check('setup-7 run time is entered in hours and also shown in minutes',
              page.locator('.plan-hours').count() == 1 and page.locator('.plan-minutes').count() == 0
              and 'minutes' in page.locator('.plan-adjust').inner_text())
        shot(page, 'ws13-compute-adjust', selector='.compute-plan-step', out=OUT_CHECKS)

        _next(page)
        review = page.locator('.wizard-review').inner_text()
        check('setup-5 Review shows no cluster internals', not re.search(r'sm-cluster|max-concurrency|clusterodm|split:|merge:', review, re.I), review)
        check('setup-5 Review says what split does', 'chunks' in review, review)
        check('setup-5 Review drops the cluster queue count', '(queue:' not in review, review)
        shot(page, 'ws13-review', selector='.wizard-review', out=OUT_CHECKS)


def ws13_no_nodes():
    with browser('researcher') as page:
        page.route(re.compile(r'/api/processingnodes/\?'), lambda r: r.fulfill(status=200, content_type='application/json', body='[]'))
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        item = page.locator('.project-list-item', has_text='Montreal church')
        with page.expect_file_chooser() as fc:
            item.locator('button', has_text='Select Images and GCP').click()
        fc.value.set_files(PHOTOS)
        alert = page.locator('.task-wizard .alert, .new-task-panel .alert').filter(has_text='processing node')
        alert.first.wait_for(timeout=15000)
        text = alert.first.inner_text()
        visible_head = text.split('For administrators')[0]
        check('setup-9 a researcher is told to contact support', 'Your account cannot reach a processing node' in text and 'dso@tacc.utexas.edu' in text, text)
        check('setup-9 the admin steps are folded away', 'Object Permissions' not in visible_head
              and page.locator('details.no-nodes-admin').count() == 1
              and not page.locator('details.no-nodes-admin p').first.is_visible())
        shot(page, 'ws13-no-nodes', selector='.alert:has-text("processing node")', out=OUT_CHECKS)


def ws13_edit():
    with browser('researcher') as page:
        writes = _edit_wizard(page)
        shortcut = page.locator('.wizard-review-save')
        check('iterate-3 Edit has Review & save on the first step', shortcut.count() == 1 and shortcut.is_enabled(), shortcut.count())
        shot(page, 'ws13-edit-first-step', selector='.wizard-buttons', out=OUT_CHECKS)
        shortcut.click()
        page.wait_for_timeout(1200)
        check('iterate-3 it goes straight to Review, where Save is', 'Review' in _current_step(page) and page.locator('.wizard-save').count() == 1, _current_step(page))
        check('iterate-3 nothing was saved by getting there', not writes, writes)
        review = page.locator('.wizard-review').inner_text()
        check('iterate-2 an untouched edit reports no compute change', 'restart to apply' not in review, review)

        page.locator('.wizard-back').click()
        page.wait_for_timeout(1200)
        check('iterate-1 the Compute step opens on the saved plan', _current_step(page).endswith('Compute'), _current_step(page))
        headline = page.locator('.plan-headline').inner_text()
        check('iterate-1 the headline shows the saved values (normal, 1 node, 4 h)',
              'Saved with this task' in headline and 'normal queue, 1 node(s), 4 h' in headline, headline)
        shot(page, 'ws13-edit-compute-saved', selector='.compute-plan-step', out=OUT_CHECKS)

        page.locator('.toggle-adjust').click()
        page.locator('.plan-hours').fill('10')
        page.locator('.plan-hours').blur()
        page.wait_for_timeout(500)
        check('iterate-1 changing the run time shows "Your plan"', 'Your plan' in page.locator('.plan-headline').inner_text())
        _next(page)
        advice = page.locator('.restart-advice').inner_text()
        check('iterate-2 the restart advice says the run time changed', 'Run time changed: restart to apply.' in advice, advice)
        check('iterate-2 a restart is offered for a compute-only change', page.locator('.wizard-restart-action').count() == 1)
        check('iterate-2 nothing says no options were changed', 'no options were changed' not in advice)
        shot(page, 'ws13-edit-advice', selector='.wizard-restart', out=OUT_CHECKS)
        check('iterate-1 nothing was written while checking', not writes, writes)


def ws13_edit_full_restart():
    with browser('researcher') as page:
        writes = _edit_wizard(page, 'East burn scar')
        page.locator('.output-item[data-output-id="dsm"] input').set_checked(False)
        page.locator('.wizard-review-save').click()
        page.wait_for_timeout(1500)
        advice = page.locator('.restart-advice').inner_text()
        full = page.locator('.wizard-restart-full')
        check('iterate-4 the advice recommends restarting from the beginning', 'restart from the beginning' in advice, advice)
        check('iterate-4 and a "Restart from the beginning" button is offered, as a secondary button',
              full.count() == 1 and 'btn-default' in full.get_attribute('class') and 'from the beginning' in full.inner_text(), full.count())
        shot(page, 'ws13-edit-full-restart', selector='.wizard-buttons', out=OUT_CHECKS)
        check('iterate-4 nothing was sent', not writes, writes)


# --- WS1.4: outputs and viewers ----------------------------------------------

def _layer_export_label(page, layer_name):
    """Expand a layer in the layer panel; return (label of the main Export button, labels in its menu)."""
    layer = page.locator('.layers-control-layer:has([aria-label="Show options for {}"])'.format(layer_name))
    panel = layer.locator('.export-asset-panel')
    if not panel.count():  # some layers start expanded
        layer.locator('[aria-label="Show options for {}"]'.format(layer_name)).click()
    panel.wait_for(timeout=8000)
    return (panel.locator('.btn-export').inner_text().strip(),
            [panel.locator('.dropdown-menu a').nth(i).inner_text().strip()
             for i in range(panel.locator('.dropdown-menu a').count())])


def ws14_export_default():
    with browser('researcher') as page:
        page.goto(base() + task_path('ridge_v1'))
        page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
        page.locator('.leaflet-control-layers-control-button').click()
        page.wait_for_timeout(800)
        for name in ('Surface Model', 'Terrain Model'):
            main, menu = _layer_export_label(page, name)
            check('view-1 {} exports data values first'.format(name), main == 'GeoTIFF (data values)', main)
            check('view-1 {} also offers the styled image'.format(name), 'GeoTIFF (styled image)' in menu, menu)
        main, _ = _layer_export_label(page, 'Orthophoto')
        check('view-1 the orthophoto keeps its upstream default', main == 'GeoTIFF (RGB)', main)
        shot(page, 'ws14-export', selector='.layers-control-panel', out=OUT_CHECKS)


def ws14_measure():
    with browser('researcher') as page:
        page.goto(base() + task_path('ridge_v1'))
        page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
        page.wait_for_timeout(1500)
        check('view-2 the map has one measure control', page.locator('.leaflet-control-measure').count() == 1,
              page.locator('.leaflet-control-measure').count())
        check('view-2 the fork ruler button is gone',
              page.locator('.map-measure-summary, .leaflet-control-measure-clear, i.fa-ruler-combined').count() == 0)
        page.locator('.leaflet-control-measure a.js-toggle, .leaflet-control-measure a').first.click()
        page.wait_for_timeout(500)
        check('view-2 the plugin measure tool opens', page.get_by_text('Create a new measurement').first.is_visible())


def ws14_fullscreen():
    with browser('researcher') as page:
        page.goto(base() + task_path('ridge_v1'))
        page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
        page.wait_for_timeout(1500)
        page.locator('.leaflet-control-fullscreen-button').click()
        page.wait_for_timeout(1000)
        inside = page.evaluate("""() => { const fs = document.fullscreenElement; const q = s => { const e = document.querySelector(s); return !!(fs && e && fs.contains(e)); };
            return {fs: fs ? fs.className : null, share: Array.from(document.querySelectorAll('.actionButtons button, .actionButtons a')).some(e => fs && fs.contains(e)),
                    slider: q('.opacity-slider'), container: q('.leaflet-container')}; }""")
        check('view-10 fullscreen is the map wrapper', inside['fs'] == 'map', inside)
        check('view-10 the action buttons and opacity slider stay visible', inside['share'] and inside['slider'], inside)
        check('view-10 the Leaflet container is inside the fullscreen wrapper', inside['container'], inside)
        shot(page, 'ws14-fullscreen', out=OUT_CHECKS)
        page.locator('.leaflet-control-fullscreen-button').click()
        page.wait_for_timeout(800)
        check('view-10 the button exits fullscreen', page.evaluate('document.fullscreenElement') is None)


def ws14_map_types():
    with browser('researcher', viewport=(800, 800)) as page:
        page.goto(base() + task_path('ridge_v1'))
        page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
        buttons = page.locator('.map-type-selector button')
        info = {buttons.nth(i).locator('i').get_attribute('class'): buttons.nth(i).inner_text().strip()
                for i in range(buttons.count())}
        check('view-12 every map type has its own icon', len(info) == buttons.count() and buttons.count() >= 4, info)
        check('view-12 labels are visible on a narrow screen',
              all(buttons.nth(i).locator('span').is_visible() for i in range(buttons.count())))
        check('view-12 Surface and Terrain are named', 'Surface' in info.values() and 'Terrain' in info.values(), info)
        shot(page, 'ws14-map-types', selector='.map-view-header', out=OUT_CHECKS)


def _model_buttons(page):
    page.wait_for_selector('.model-type-selector button', timeout=30000)
    return page.evaluate("Array.from(document.querySelectorAll('.model-type-selector button')).map(b => [b.innerText.trim(), b.disabled])")


def ws14_missing_mesh():
    with browser('researcher') as page:
        page.goto(base() + task_path('church_no_mesh', '3d'))
        buttons = _model_buttons(page)
        check('view-8 a task without a mesh shows a disabled "Textured model: not produced"',
              ['Textured model: not produced', True] in buttons, buttons)
        shot(page, 'ws14-missing-mesh', selector='.model-view-header', out=OUT_CHECKS)
        page.goto(base() + task_path('church_no_mesh', '3d') + '?t=mesh')
        notice = page.locator('.view-notice')
        notice.wait_for(timeout=30000)
        check('view-8 a ?t=mesh link to a task without a mesh says so', 'no textured model' in notice.inner_text(),
              notice.inner_text())
        page.goto(base() + task_path('ridge_v1', '3d') + '?t=mesh')
        buttons = _model_buttons(page)
        page.wait_for_timeout(4000)
        check('view-8 a task with a mesh has no such option or notice',
              not any('not produced' in b[0] for b in buttons) and page.locator('.view-notice').count() == 0, buttons)


def ws14_load_failures():
    with browser('researcher') as page:
        page.route('**/assets/entwine_pointcloud/ept.json',
                   lambda r: r.fulfill(status=200, body='') if r.request.method == 'HEAD'
                   else r.fulfill(status=500, body='nope'))
        page.goto(base() + task_path('ridge_v1', '3d'))
        alert = page.locator('.model-view .alert-warning')
        alert.first.wait_for(timeout=30000)
        check('view-14 a broken point cloud shows a message', 'point cloud could not be loaded' in alert.first.inner_text(),
              alert.first.inner_text())
    with browser('researcher') as page:
        page.route('**/textured_model/**', lambda r: r.abort())
        page.goto(base() + task_path('ridge_v1', '3d') + '?t=mesh')
        alert = page.locator('.model-view .alert-warning')
        alert.first.wait_for(timeout=60000)
        check('view-14 a failed textured model shows a message', 'textured model could not be loaded' in alert.first.inner_text(),
              alert.first.inner_text())
        page.wait_for_timeout(1000)
        check('view-14 the view does not crash on the error',
              page.locator('#potree_render_area canvas').count() > 0 and not [e for e in page.errors if 'Objects are not valid' in e],
              page.errors[:3])
        shot(page, 'ws14-mesh-failure', out=OUT_CHECKS)


# --- WS1.5: navigation and system pages --------------------------------------

def _sidebar(page):
    page.goto(base() + '/about/', wait_until='networkidle')
    return page.locator('#side-menu').inner_text()


def _node_id(page):
    status, body = api(page, 'GET', '/api/processingnodes/')
    return body[0]['id'] if status == 200 and body else 1


def _page_node_id(page):
    """The node whose page the checks open. Opening a node page refreshes that node from its host,
    so the checks use the seeded spare node and leave the Lonestar6 node's options alone."""
    return seed().get('spare_node') or _node_id(page)


def ws15_menu():
    for role in ('researcher', 'editor', 'viewer', 'other'):
        with browser(role) as page:
            menu = _sidebar(page)
            check('nav-2 {} sees no Processing Nodes'.format(role), 'Processing Nodes' not in menu, menu)
            check('nav-2 {} sees no Embeddings'.format(role), 'Embeddings' not in menu, menu)
            check('nav-2 {} sees Help and HPC access'.format(role), 'Help' in menu and 'HPC access' in menu, menu)
            if role == 'researcher':
                hpc = page.locator('#side-menu a', has_text='HPC access').get_attribute('href')
                check('nav-2 HPC access goes to its own page', hpc == '/hpc-access/', hpc)
                shot(page, 'ws15-sidebar-researcher', selector='#side-menu', out=OUT_CHECKS)
                # Help opens the published user guide (WS1.9); the About page's support section is the
                # fallback when no guide URL is set. Check the target without leaving the stack.
                help_href = page.locator('#side-menu a', has_text='Help').get_attribute('href')
                check('nav-2 Help opens the user guide',
                      help_href == 'https://in-for-disaster-analytics.github.io/WEBODM_USERGUIDE/', help_href)
    with browser('staff') as page:
        menu = _sidebar(page)
        check('nav-2 staff sees Processing Nodes and Embeddings',
              'Processing Nodes' in menu and 'Embeddings' in menu, menu)


def ws15_node_pages():
    with browser('researcher') as page:
        status, body = api(page, 'GET', '/api/processingnodes/')
        check('nav-2 the node API still answers a researcher with the node the wizard needs',
              status == 200 and isinstance(body, list) and len(body) >= 1, (status, body))
        node = _page_node_id(page)
        r = page.request.get(base() + '/processingnode/{}/'.format(node), fail_on_status_code=False)
        check('nav-2 a researcher gets a 403 on the node page', r.status == 403, r.status)
        _wizard(page)
        body = page.locator('.task-wizard').inner_text()
        check('nav-2 the task wizard still finds a processing node', 'no usable processing nodes' not in body.lower(), body[:200])
    with browser('staff') as page:
        r = page.request.get(base() + '/processingnode/{}/'.format(node), fail_on_status_code=False)
        check('nav-2 staff open the node page', r.status == 200, r.status)


def ws15_error_pages():
    project = seed()['tasks']['ridge_v1']['project']
    task = seed()['tasks']['ridge_v1']['task']
    with browser('other') as page:
        res = page.goto(base() + '/map/project/{}/'.format(project), wait_until='networkidle')
        check('nav-4 a project without access is a 404', res.status == 404, res.status)
        if 'DEBUG = True' in page.content():
            # Django shows its own technical page while DEBUG is on, whatever handler404 says
            print('SKIP nav-4 error page checks: the stack runs with DEBUG on; start it with UX_AUDIT_DEBUG=NO')
            return
        text = page.locator('.fork-error-page').inner_text()
        check('nav-4 the page says to ask the owner to share', 'ask the owner to share' in text, text)
        check('nav-4 it links to the Dashboard and DSO support',
              page.locator('.fork-error-page a[href="/dashboard/"]').count() == 1
              and page.locator('.fork-error-page a[href="mailto:dso@tacc.utexas.edu"]').count() == 1)
        check('nav-4 it keeps the sidebar', page.locator('#side-menu').is_visible())
        shot(page, 'ws15-404-signed-in', out=OUT_CHECKS)
        res = page.goto(base() + '/processingnode/{}/'.format(_page_node_id(page)), wait_until='networkidle')
        check('nav-4 a 403 says the same, with the sidebar',
              res.status == 403 and 'ask the owner to share' in page.locator('.fork-error-page').inner_text()
              and page.locator('#side-menu').is_visible(), res.status)
        res = page.goto(base() + '/plugins/guidedgcp/task/{}/'.format(task), wait_until='networkidle')
        check('nav-4 Guided GCPs is a 404 without access, not a 500', res.status == 404, res.status)
    with browser('viewer') as page:
        res = page.goto(base() + '/map/project/{}/'.format(project), wait_until='networkidle')
        check('nav-4 a viewer still opens the map', res.status == 200, res.status)
    with browser(None) as page:
        res = page.goto(base() + '/no/such/page/', wait_until='networkidle')
        check('nav-4 a signed-out visitor gets the plain 404 page',
              res.status == 404 and page.locator('#side-menu').count() == 0, res.status)


def ws15_hide_label():
    with browser('researcher') as page:
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        shared = page.locator('.project-list-item', has=page.locator('.fa-eye-slash')).first
        shared.wait_for(timeout=8000)
        text = shared.locator('.project-links').inner_text()
        check('nav-5 a shared project offers Hide, not Delete', 'Hide' in text and 'Delete' not in text, text)
        shot(page, 'ws15-hide', selector='.project-list-item:has(.fa-eye-slash) .project-links', out=OUT_CHECKS)


def ws15_about():
    with browser('researcher') as page:
        page.goto(base() + '/about/', wait_until='networkidle')
        hrefs = page.locator('.fork-about a').evaluate_all('els => els.map(e => e.href)')
        for expected in ('https://github.com/In-For-Disaster-Analytics/WebODM', 'mailto:dso@tacc.utexas.edu',
                         'https://docs.tacc.utexas.edu/basics/help/', 'https://docs.tacc.utexas.edu/hpc/lonestar6/',
                         'https://tacc.utexas.edu/use-tacc/allocations/', 'https://docs.opendronemap.org/arguments/'):
            check('nav-7 About links to ' + expected, expected in hrefs, hrefs)
        check('nav-7 About says who runs it', 'Texas Advanced Computing Center' in page.locator('.fork-about').inner_text())
        shot(page, 'ws15-about', out=OUT_CHECKS)


# --- WS1.6: Guided GCPs -------------------------------------------------------
# The seeded "Boner Road survey" (stack/seed.py) is a completed task where the model
# positioned 3 of 6 photos. Its saved point GCP-1 has one mark on a positioned photo and
# three on photos the model did not use (gcp-2). The draft was applied to a failed copy.

def _gcp_url(key='gcp'):
    return '/plugins/guidedgcp/task/{}/'.format(seed()['tasks'][key]['task'])


def _gcp_workspace(page, key='gcp'):
    page.goto(base() + _gcp_url(key), wait_until='networkidle')
    page.wait_for_selector('#gcp-subtitle:not(:has-text("Loading"))', timeout=20000)
    page.wait_for_timeout(1500)


def ws16_text_size():
    with browser('researcher') as page:
        _gcp_workspace(page)
        size = lambda sel: page.locator(sel).first.evaluate('e => parseFloat(getComputedStyle(e).fontSize)')
        check('gcp-1 labels are at least 12 px', size('label[for=gcp-crs]') >= 12, size('label[for=gcp-crs]'))
        check('gcp-1 help text is at least 12 px', size('.gcp-help') >= 12, size('.gcp-help'))
        check('gcp-1 panel titles are larger than the input text', size('.gcp-panel h2') > size('#gcp-crs'),
              (size('.gcp-panel h2'), size('#gcp-crs')))
        height = page.locator('#gcp-point-list').evaluate('e => parseFloat(getComputedStyle(e).maxHeight)')
        check('gcp-1 the point list can show more than 220 px', height > 220, height)
        shot(page, 'ws16-workspace', full=True, out=OUT_CHECKS)


def ws16_marks_used():
    with browser('researcher') as page:
        _gcp_workspace(page)
        reason = page.locator('#gcp-candidate-reason').inner_text()
        check('gcp-2 the estimate says how many marks it used', 'Used 1 of your 4 marks' in reason, reason)
        check('gcp-2 it says why the others were not used', '3 in photos the reconstruction did not position' in reason, reason)


def ws16_heights_step():
    with browser('researcher') as page:
        _gcp_workspace(page)
        step = page.locator('#gcp-heights-step')
        check('gcp-3 a point without a height shows the step before Apply', step.is_visible())
        text = step.inner_text()
        check('gcp-3 the step names the missing heights', '1 point has no height yet' in text, text)
        before = page.evaluate("""() => !!(document.getElementById('gcp-heights-step').compareDocumentPosition(
            document.getElementById('gcp-apply')) & Node.DOCUMENT_POSITION_FOLLOWING)""")
        check('gcp-3 the step comes before the Apply button', before)
        body = page.locator('#guided-gcp').inner_text()
        check('gcp-3 nothing calls the draft a horizontal-only correction', 'horizontal position only' not in body)
        shot(page, 'ws16-heights-step', selector='.gcp-actions', out=OUT_CHECKS)


def ws16_copy_and_source():
    with browser('researcher') as page:
        _gcp_workspace(page, 'gcp_copy')
        link = page.locator('#gcp-link-panel a[href="{}"]'.format(_gcp_url()))
        check('gcp-4 a copy links back to the source draft', link.count() == 1 and page.locator('#gcp-link-panel').is_visible(),
              page.locator('#gcp-link-panel').inner_text() if page.locator('#gcp-link-panel').count() else '')
        _gcp_workspace(page)
        panel = page.locator('#gcp-link-panel')
        text = panel.inner_text()
        check('gcp-4 the source shows the status of the copy', panel.is_visible() and 'Boner Road survey - GCP' in text and 'Failed' in text, text)
        check('gcp-4 a failed copy that ran offers Apply again and Restart',
              panel.locator('button', has_text='Apply again').count() == 1 and panel.locator('button', has_text='Restart').count() == 1, text)
        sent = {}

        def fake_apply(route):
            sent['apply'] = route.request.post_data
            route.fulfill(status=200, content_type='application/json',
                          body=json.dumps({'task_id': seed()['tasks']['gcp_copy']['task'], 'submittable': False, 'already_applied': False}))

        def fake_restart(route):
            sent['restart'] = route.request.url
            route.fulfill(status=200, content_type='application/json', body='{"success": true}')
        page.route('**/api/plugins/guidedgcp/task/*/apply', fake_apply)
        page.route('**/tasks/*/restart/', fake_restart)
        page.on('dialog', lambda d: d.accept())
        panel.locator('button', has_text='Apply again').click()
        page.wait_for_timeout(800)
        check('gcp-4 Apply again asks the server for a new copy', '"reapply": true' in (sent.get('apply') or '').replace('":true', '": true'), sent)
        panel.locator('button', has_text='Restart').click()
        page.wait_for_timeout(800)
        check('gcp-4 Restart calls the task restart route', sent.get('restart', '').endswith('/restart/'), sent)
        shot(page, 'ws16-source-panel', selector='#gcp-link-panel', out=OUT_CHECKS)
        # A copy that failed before the node accepted it has no node uuid: only Apply again.
        def never_ran(route):
            response = route.fetch()
            body = response.json()
            body['applied_task']['ran_on_node'] = False
            route.fulfill(response=response, json=body)
        page.route('**/api/plugins/guidedgcp/task/*/state', never_ran)
        _gcp_workspace(page)
        panel = page.locator('#gcp-link-panel')
        check('gcp-4 a copy that never reached the node offers only Apply again',
              panel.locator('button', has_text='Apply again').count() == 1 and panel.locator('button', has_text='Restart').count() == 0,
              panel.inner_text())


def _gcp_entry_buttons(role):
    """Task name -> whether its expanded row offers Guided GCPs."""
    found = {}
    with browser(role) as page:
        open_project(page, 'Bastrop County wildfire survey')
        rows = page.locator('.task-list-item')
        for i in range(rows.count()):
            row = rows.nth(i)
            name = row.locator('.name-link').first.inner_text()
            row.locator('.name-link').first.click()
            page.wait_for_timeout(1800)
            found[name] = found.get(name, False) or row.locator('a[href*="/plugins/guidedgcp/task/"]').count() > 0
    return found


def ws16_entry_button():
    owner = _gcp_entry_buttons('researcher')
    check('gcp-5 completed tasks offer Guided GCPs', owner.get('Ridge north: orthophoto + 3D') is True, owner)
    check('gcp-5 a new task offers it', owner.get('Upload in progress') is True, owner)
    hidden = ['Creek bed elevation', 'South slope', 'East burn scar', 'West plots', 'Test run (canceled)']
    check('gcp-5 running, queued, failed and canceled tasks do not', all(owner.get(n) is False for n in hidden), owner)
    check('gcp-5 an editor still sees it', _gcp_entry_buttons('editor').get('Ridge north: orthophoto + 3D') is True)
    viewer = _gcp_entry_buttons('viewer')
    check('gcp-5 a view-only user does not', viewer and not any(viewer.values()), viewer)


def ws16_viewer_focus():
    with browser('researcher') as page:
        _gcp_workspace(page)
        button = page.locator('.gcp-candidate button', has_text='Zoom to mark').first
        button.focus()
        page.keyboard.press('Enter')
        page.wait_for_selector('#gcp-viewer:not([hidden])')
        inside = lambda: page.evaluate("() => document.getElementById('gcp-viewer').contains(document.activeElement)")
        check('gcp-8 opening the viewer moves focus into it', inside())
        stayed = []
        for _ in range(45):
            page.keyboard.press('Tab')
            stayed.append(inside())
        for _ in range(45):
            page.keyboard.press('Shift+Tab')
            stayed.append(inside())
        check('gcp-8 Tab and Shift+Tab stay inside the viewer', all(stayed), stayed.count(False))
        size = page.locator('.gcp-viewer-hint').evaluate('e => parseFloat(getComputedStyle(e).fontSize)')
        check('gcp-8 the keyboard legend is at least 12 px', size >= 12, size)
        shot(page, 'ws16-viewer', out=OUT_CHECKS)
        page.keyboard.press('Escape')
        page.wait_for_selector('#gcp-viewer', state='hidden')
        back = page.evaluate("() => document.activeElement && document.activeElement.textContent.trim()")
        check('gcp-8 closing returns focus to the button that opened it', back == 'Zoom to mark', back)


def ws16_map_markers():
    with browser('researcher') as page:
        _gcp_workspace(page)
        check('gcp-9 no camera dots without the map-view filter', page.locator('.gcp-map-marker.image').count() == 0)
        marker = page.locator('.gcp-map-marker.point').first
        box = marker.bounding_box()
        check('gcp-9 point markers are at least 20 px', box and box['width'] >= 20, box)
        check('gcp-9 point markers are labelled', 'GCP-1' in page.locator('.gcp-map-marker-label').first.inner_text())
        page.locator('#gcp-view-filter').check()
        page.wait_for_timeout(1200)
        check('gcp-9 the filter shows the cameras', page.locator('.gcp-map-marker.image').count() > 0)
        shot(page, 'ws16-map', selector='#gcp-map', out=OUT_CHECKS)
        page.locator('#gcp-view-filter').uncheck()
        page.wait_for_timeout(600)
        check('gcp-9 the dots go away again', page.locator('.gcp-map-marker.image').count() == 0)


def ws16_names_and_polish():
    with browser('researcher') as page:
        _gcp_workspace(page)
        names = page.locator('.gcp-point-select')
        check('gcp-10 names stay on one line',
              names.count() == 2 and all(names.nth(i).evaluate('e => e.getClientRects().length === 1 && e.scrollHeight <= e.clientHeight + 2')
                                         and names.nth(i).evaluate('e => getComputedStyle(e).whiteSpace') == 'nowrap'
                                         for i in range(names.count())))
        options = page.locator('#gcp-vertical-datum option, #gcp-z-units option').all_inner_texts()
        check('gcp-10 elevation options are short', options and max(len(o) for o in options) <= 12, options)
        # Polish: a class that sets display must not defeat the hidden attribute.
        hidden = page.evaluate("""() => ['gcp-ortho-row', 'gcp-height-choice', 'gcp-approx-confirm-row', 'gcp-submit-panel']
            .map(id => { const e = document.getElementById(id); return [id, e.hidden, getComputedStyle(e).display]; })
            .filter(x => x[1] && x[2] !== 'none')""")
        check('polish hidden elements are not displayed', not hidden, hidden)
        check('polish the point list is a plain list, not a listbox',
              page.locator('#gcp-point-list').evaluate('e => e.tagName') == 'UL' and page.locator('[role=listbox]').count() == 0)
        check('polish the CSV file input has a label', page.locator('label[for=gcp-csv]').count() == 1)
        basemaps = page.locator('#gcp-basemap option').all_inner_texts()
        check('polish the basemap list comes from the page config', basemaps == ['Esri Satellite', 'OpenStreetMap'], basemaps)
        card = page.locator('.gcp-candidate-head strong').first
        check('gcp-10 card filenames stay on one line with the full name on hover',
              card.evaluate('e => getComputedStyle(e).whiteSpace') == 'nowrap' and card.get_attribute('title') == card.inner_text())
        check('polish the heading and notices are templated text', 'How this works' in page.locator('#gcp-howto').inner_text())


def ws16_contrast():
    with browser('researcher') as page:
        _gcp_workspace(page)
        bad = page.evaluate("""() => {
            const lum = c => { const v = c.map(x => x / 255).map(x => x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4));
                               return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
            const rgb = s => s.match(/[\\d.]+/g).slice(0, 3).map(Number);
            const out = [];
            document.querySelectorAll('#guided-gcp .btn').forEach(b => {
                if (!b.getClientRects().length) return;
                const cs = getComputedStyle(b), a = lum(rgb(cs.color)), c = lum(rgb(cs.backgroundColor));
                const r = (Math.max(a, c) + 0.05) / (Math.min(a, c) + 0.05);
                if (r < 4.5) out.push([b.textContent.trim().slice(0, 24), r.toFixed(2)]);
            });
            return out;
        }""")
        check('gcp-7 every button in the workspace has 4.5:1 text', not bad, bad)
        result = axe(page, 'ws16-workspace', '#guided-gcp', out=OUT_CHECKS)
        ids = {v['id'] for v in result}
        check('gcp-7 axe finds no contrast failures in the workspace', 'color-contrast' not in ids, [v for v in result if v['id'] == 'color-contrast'])
        check('gcp-7 axe finds no unlabelled field or empty listbox', not ids & {'label', 'aria-required-children'}, sorted(ids))


# --- WS1.8: status you can see ------------------------------------------------

def ws18_progress():
    with browser('researcher') as page:
        row = open_task(page, 'Creek bed elevation')
        bar = row.locator('[role="progressbar"]').first
        bar.wait_for(timeout=8000)
        check('wait-2 a running task has a progressbar with aria-valuenow',
              bar.get_attribute('aria-valuenow') == '42' and bar.get_attribute('aria-valuemin') == '0'
              and bar.get_attribute('aria-valuemax') == '100', bar.evaluate('e => e.outerHTML'))
        check('wait-2 the progressbar has a name', bool(bar.get_attribute('aria-label')))
        check('wait-2 the % is shown as text', '42%' in row.locator('.fork-status-percent').inner_text())
        live = row.locator('.fork-task-status [aria-live="polite"]')
        check('wait-2 a polite live region carries the status', live.count() == 1 and 'Processing' in live.inner_text())
        violations = [v for v in axe(page, 'ws18-status', '.task-list-item', out=OUT_CHECKS)
                      if v['id'].startswith('aria-') or v['id'] in ('color-contrast', 'role-img-alt')
                      if any('fork-task-status' in smp['target'] or 'status-label' in smp['target'] for smp in v['samples'])]
        check('wait-2 axe finds no ARIA or contrast problem in the status', not violations, violations)
        fill = bar.locator('span').bounding_box()
        track = bar.bounding_box()
        check('wait-2 the bar fill is about 42% of the track',
              fill and track and abs(fill['width'] / track['width'] - 0.42) < 0.03, (fill, track))
        shot(page, 'ws18-progress', selector='.task-list-item:has(.fork-status-bar)', out=OUT_CHECKS)


def ws18_stale():
    with browser('researcher') as page:
        ref = seed()['tasks']['running']
        page.route('**/api/projects/{}/tasks/{}/'.format(ref['project'], ref['task']), lambda r: r.abort())
        row = open_task(page, 'Creek bed elevation')
        updated = row.locator('.fork-status-updated')
        check('wait-4 a refreshing row says when it was updated', 'Updated' in updated.inner_text(), updated.inner_text())
        page.wait_for_timeout(9000)
        check('wait-4 a row whose refreshes keep failing says it is not updating',
              'Not updating' in updated.inner_text() and 'stale' in (updated.get_attribute('class') or ''),
              updated.inner_text())
        check('wait-4 the stale state is announced', 'Not updating' in row.locator('[aria-live="polite"]').inner_text())
        shot(page, 'ws18-stale', selector='.task-list-item:has(.fork-status-updated.stale)', out=OUT_CHECKS)
    with browser('researcher') as page:
        row = open_task(page, 'Ridge north')
        check('wait-4 a completed row shows no refresh time', row.locator('.fork-status-updated').count() == 0)


def ws18_phone():
    with browser('researcher', viewport=(400, 900), mobile=True) as page:
        open_project(page)
        for task, word in (('Creek bed elevation', 'Processing'), ('South slope', 'Queued'),
                           ('East burn scar', 'Failed'), ('Ridge north', 'Completed')):
            row = page.locator('.task-list-item', has=page.locator('.name-link', has_text=task)).first
            label = row.locator('.status-label').first
            text = label.inner_text().strip()
            check('wait-5 on a phone ' + task + ' keeps a status word', word in text, text)
        row = page.locator('.task-list-item', has=page.locator('.name-link', has_text='Creek bed elevation')).first
        check('wait-5 on a phone the % is still shown', '42%' in row.locator('.status-label').inner_text())
        box = row.locator('.fork-task-status').bounding_box()
        check('wait-5 on a phone the status fits its column', box and box['x'] >= 0 and box['x'] + box['width'] <= 400, box)
        shot(page, 'ws18-phone', selector='.task-list-item:has(.fork-status-bar)', out=OUT_CHECKS)
        buttons = page.locator('.project-buttons').first
        upload = buttons.locator('button.btn-primary').first.inner_text().strip()
        check('wait-5 on a phone the upload button says "Images"', upload == 'Images', upload)
        imported = buttons.locator('.btn-import').first.inner_text().strip()
        check('wait-5 on a phone the import button says "Import"', imported == 'Import', imported)
        shot(page, 'ws18-phone-buttons', selector='.project-buttons', out=OUT_CHECKS)


def ws18_hpc_box():
    for width in (1440, 1000, 400):
        with browser('researcher', viewport=(width, 900), hpc=HPC_MISSING) as page:
            row = open_task(page, 'West plots')
            box = row.locator('.hpc-access-banner')
            box.wait_for(timeout=8000)
            table = row.locator('.info-table').bounding_box()
            b = box.bounding_box()
            check('recover-8 at {}px the HPC box is below the task details, not beside or over them'.format(width),
                  b['y'] >= table['y'] + table['height'] - 1, (b, table))
            labels = row.locator('.info-table td strong').all_inner_texts()
            check('recover-8 at {}px Task ID is listed once'.format(width), labels.count('Task ID:') == 1, labels)
            if width == 1000:
                shot(page, 'ws18-hpc-box', selector='.task-list-item:has(.hpc-access-banner)', out=OUT_CHECKS)


def ws15_hpc_page():
    with browser(None) as page:
        page.goto(base() + '/hpc-access/', wait_until='networkidle')
        check('nav-2 a signed-out visitor is sent to login from the HPC access page',
              '/login' in page.url and '/hpc-access' not in page.url.split('?')[0], page.url)
    with browser('researcher') as page:
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        page.locator('#side-menu a', has_text='HPC access').click()
        page.wait_for_load_state('networkidle')
        check('nav-2 the sidebar entry opens /hpc-access/', page.url.endswith('/hpc-access/'), page.url)
        page.locator('.hpc-access-row').first.wait_for(timeout=8000)
        page.locator('.hpc-access-row-ready').nth(2).wait_for(timeout=8000)
        text = page.locator('.fork-hpc-access').inner_text()
        check('nav-2 the page has the heading and intro',
              'HPC access' in text and 'Lonestar6' in text, text[:200])
        titles = page.locator('.hpc-access-row-title').all_inner_texts()
        check('nav-2 the page shows the three rows',
              len(titles) == 3 and 'TACC sign-in' in titles[0] and 'Job access' in titles[1] and 'Allocation' in titles[2], titles)
        check('nav-2 every row states its state in words, not colour alone',
              all('Ready' in t or 'Needs action' in t or "Couldn't check" in t for t in titles), titles)
        check('nav-2 the allocation row lists the charge code', 'BCS26030' in text, text)
        check('nav-2 the page names the support address', page.locator('a[href="mailto:dso@tacc.utexas.edu"]').count() >= 1)
        shot(page, 'ws15-hpc-access-ready', out=OUT_CHECKS)
        # Scoped to the page's own content: the site layout (landmarks, navbar) is upstream's
        v = axe(page, 'ws15-hpc-access-ready', context='.fork-hpc-access', out=OUT_CHECKS)
        check('nav-2 no axe violations in the HPC access page content', not v, v)
        page.locator('.hpc-access-check-again').click()
        page.wait_for_load_state('networkidle')
        check('nav-2 Check again keeps the result on screen', page.locator('.hpc-access-row-ready').count() == 3)
    with browser('researcher', hpc=HPC_MISSING) as page:
        page.goto(base() + '/hpc-access/', wait_until='networkidle')
        page.locator('.hpc-access-setup').wait_for(timeout=8000)
        text = page.locator('.hpc-access-checklist').inner_text()
        check('nav-2 a missing system shows Needs action with the setup button and the systems',
              'Needs action' in text and 'ls6' in text and 'cloud.data' in text, text)
        shot(page, 'ws15-hpc-access-missing', out=OUT_CHECKS)
    with browser('researcher', hpc={"status": "unknown", "code": "no_tapis_token", "missing_systems": []}) as page:
        page.goto(base() + '/hpc-access/', wait_until='networkidle')
        page.locator('.hpc-access-row-unavailable').wait_for(timeout=8000)
        check('nav-2 a non-Tapis account sees only the sign-in row, with support',
              page.locator('.hpc-access-row').count() == 1 and 'does not use TACC sign-in' in page.locator('.fork-hpc-access').inner_text())
        shot(page, 'ws15-hpc-access-not-tapis', out=OUT_CHECKS)


# --- Release 2: task lifecycle (spec docs/design/2026-12-04-task-lifecycle.md, WP18) ---------
# Needs UX_AUDIT_TASK_LIFECYCLE=YES UX_AUDIT_DEBUG=NO ./up.sh, then ./seed.sh. The staff clear
# check changes the seeded "Cancel not confirmed" task: run ./seed.sh again to repeat it.
LIFECYCLE = 'Lifecycle: Lonestar6 states'


def life_row(page, name):
    return page.locator('.task-list-item', has=page.locator('.name-link', has_text=name)).first


def lifecycle_rows():
    with browser('researcher') as page:
        open_project(page, LIFECYCLE)
        rows = {name: life_row(page, name).inner_text() for name in
                ('Queued on Lonestar6', 'Cancel requested', 'Cancel declined', 'Cancel not confirmed',
                 'Status not fresh', 'Submission not confirmed')}
        shot(page, 'r2-lifecycle-owner', full=True, out=OUT_CHECKS)
        axe(page, 'r2-lifecycle-owner')
        check('WP15 a queued job says so', 'Lonestar6: waiting in the queue' in rows['Queued on Lonestar6'],
              rows['Queued on Lonestar6'])
        check('WP15 a requested cancel reads "Cancel requested", not canceled',
              'Cancel requested' in rows['Cancel requested'] and 'Canceled' not in rows['Cancel requested'],
              rows['Cancel requested'])
        check('WP8 a declined cancel asks to sign in', 'Sign in to finish cancel' in rows['Cancel declined'],
              rows['Cancel declined'])
        check('WP8 past the bound: could not confirm', 'Could not confirm that the job stopped.' in rows['Cancel not confirmed'],
              rows['Cancel not confirmed'])
        check('WP15 a failed read shows the last known status', 'Last known: RUNNING' in rows['Status not fresh'],
              rows['Status not fresh'])
        check('WP10 an unconfirmed submission is explained', 'did not confirm' in rows['Submission not confirmed'],
              rows['Submission not confirmed'])
        row = life_row(page, 'Queued on Lonestar6')
        row.locator('.name-link').click()
        page.wait_for_timeout(1500)
        text = row.inner_text()
        check('WP15 the owner sees the queue and the job ID', 'job-queued-1' in text and 'normal' in text, text)
        shot(page, 'r2-lifecycle-owner-expanded', selector='.task-list-item:has-text("Queued on Lonestar6")', out=OUT_CHECKS)
        row = life_row(page, 'Cancel not confirmed')
        row.locator('button.task-actions').click()
        labels = [t.strip() for t in row.locator('.dropdown-menu-right li').all_inner_texts() if t.strip()]
        check('WP14 the owner is not offered the staff clear', 'Mark canceled (staff)' not in labels, labels)


def lifecycle_viewer():
    with browser('viewer') as page:
        open_project(page, LIFECYCLE)
        page.wait_for_timeout(500)
        text = page.locator('.task-list').first.inner_text() if page.locator('.task-list').count() else page.content()
        check('WP12 a viewer sees the cancel state', 'Cancel requested' in text, text[:400])
        check('WP12 a viewer never sees a job ID', 'job-' not in text and 'life-' not in text, text[:400])
        status, body = api(page, 'GET', '/api/projects/{}/tasks/'.format(seed()['tasks']['life_bound']['project']))
        keys = set().union(*[set(t) for t in body]) if status == 200 and body else set()
        check('WP12 a viewer gets no tapis_* or staff_clear keys',
              status == 200 and not [k for k in keys if k.startswith('tapis_') or k == 'staff_clear'], (status, sorted(keys)))


def lifecycle_staff_clear():
    ref = seed()['tasks']['life_bound']
    path = '/api/projects/{}/tasks/{}/'.format(ref['project'], ref['task'])
    with browser('researcher') as page:
        status, body = api(page, 'POST', path + 'staff_clear/', {'confirm': True})
        check('WP14 a user who is not staff cannot clear', status == 403, (status, body))
    with browser('staff') as page:
        status, body = api(page, 'POST', path + 'staff_clear/', {})
        check('WP14 the clear needs the confirmation', status == 400, (status, body))
        dialogs = []
        page.on('dialog', lambda d: (dialogs.append(d.message), d.accept()))
        open_project(page, LIFECYCLE)
        row = life_row(page, 'Cancel not confirmed')
        row.locator('button.task-actions').click()
        menu = row.locator('.dropdown-menu-right')
        shot(page, 'r2-lifecycle-staff-menu', selector='.task-list-item:has-text("Cancel not confirmed") .dropdown-menu-right', out=OUT_CHECKS)
        check('WP14 staff are offered the clear on a held task',
              menu.locator('a', has_text='Mark canceled (staff)').count() == 1, menu.inner_text())
        check('WP14 a task that is not held offers no clear', not _staff_item(page, 'Queued on Lonestar6'))
        row = life_row(page, 'Cancel not confirmed')
        row.locator('button.task-actions').click()
        row.locator('.dropdown-menu-right a', has_text='Mark canceled (staff)').click()
        page.wait_for_timeout(2500)
        check('WP14 staff are asked to check the job in Tapis first',
              len(dialogs) == 1 and 'Check job job-bound-1 in Tapis' in dialogs[0], dialogs)
        text = life_row(page, 'Cancel not confirmed').inner_text()
        check('WP14 the cleared task says who canceled it', 'Canceled by staff. Check job job-bound-1 in Tapis.' in text, text)
        check('WP14 the cleared task no longer shows its last polled state', 'Lonestar6: running' not in text, text)
        shot(page, 'r2-lifecycle-staff-cleared', full=True, out=OUT_CHECKS)
        status, body = api(page, 'GET', path)
        check('WP14 the cleared task is canceled and no longer held',
              status == 200 and body.get('status') == 50 and body.get('staff_clear') is None, (status, body and body.get('status')))
        page.goto(base() + '/admin/', wait_until='networkidle')
        recent = page.locator('#recent-actions-module').inner_text() if page.locator('#recent-actions-module').count() else ''
        check('WP14 the clear is in the admin log ("Recent actions")', 'Cancel not confirmed' in recent, recent[:300])
        shot(page, 'r2-lifecycle-admin-recent-actions', selector='#recent-actions-module', out=OUT_CHECKS)


def _staff_item(page, name):
    row = life_row(page, name)
    row.locator('button.task-actions').click()
    found = row.locator('.dropdown-menu-right a', has_text='Mark canceled (staff)').count() > 0
    page.keyboard.press('Escape')
    page.mouse.click(5, 5)
    return found


# --- WS2.4: Guided GCPs layout ------------------------------------------------

def _in_view(page, selector):
    return page.evaluate("""sel => { const r = document.querySelector(sel).getBoundingClientRect();
        return r.height > 0 && r.top >= 0 && r.bottom <= window.innerHeight; }""", selector)


def ws24_howto_and_csv():
    with browser('researcher') as page:
        _gcp_workspace(page)
        check('gcp-6 How this works is open on the first visit', page.locator('#gcp-howto').evaluate('e => e.open'))
        page.reload(wait_until='networkidle')
        page.wait_for_timeout(1000)
        check('gcp-6 and closed from then on', not page.locator('#gcp-howto').evaluate('e => e.open'))
        page.locator('#gcp-howto summary').click()
        page.wait_for_timeout(500)
        page.reload(wait_until='networkidle')
        page.wait_for_timeout(1000)
        check('gcp-6 a user who opens it again keeps it open', page.locator('#gcp-howto').evaluate('e => e.open'))
        page.locator('#gcp-howto summary').click()
        check('gcp-6 CSV import is hidden until asked for', not page.locator('#gcp-csv-panel').is_visible()
              and page.locator('#gcp-csv-toggle').get_attribute('aria-expanded') == 'false')
        page.locator('#gcp-csv-toggle').click()
        check('gcp-6 the Import CSV button shows it', page.locator('#gcp-csv-panel').is_visible()
              and page.locator('#gcp-csv').is_visible()
              and page.locator('#gcp-csv-toggle').get_attribute('aria-expanded') == 'true')
        page.locator('#gcp-csv-toggle').click()
        check('gcp-6 and hides it again', not page.locator('#gcp-csv-panel').is_visible())


def ws24_bar_and_points():
    with browser('researcher') as page:
        _gcp_workspace(page)
        page.evaluate('window.scrollTo(0, 0)')
        check('gcp-6 the Save and Apply bar is in view at the top of the page', _in_view(page, '#gcp-bar'))
        for sel in ('#gcp-save', '#gcp-export', '#gcp-apply'):
            check('gcp-6 ' + sel + ' is inside the bar', page.locator('#gcp-bar ' + sel).count() == 1)
        page.evaluate('window.scrollTo(0, document.body.scrollHeight / 2)')
        page.wait_for_timeout(300)
        check('gcp-6 the bar stays in view half way down', _in_view(page, '#gcp-bar'))
        check('gcp-6 the point list stays in view half way down', _in_view(page, '#gcp-point-list'))
        names = page.locator('.gcp-point-select').first
        check('gcp-6 the points come before the coordinates form',
              page.evaluate("""() => !!(document.getElementById('gcp-point-list').compareDocumentPosition(
                  document.getElementById('gcp-crs')) & Node.DOCUMENT_POSITION_FOLLOWING)"""))
        shot(page, 'ws24-scrolled', out=OUT_CHECKS)


def ws24_unsaved_and_status():
    with browser('researcher') as page:
        _gcp_workspace(page)
        sent = {}

        def fake_save(route):
            sent['save'] = route.request.post_data
            route.fulfill(status=200, content_type='application/json', body='{"revision": 77}')
        page.route('**/api/plugins/guidedgcp/task/*/draft', fake_save)
        check('gcp-6 no unsaved flag on a fresh draft', not page.locator('#gcp-unsaved').is_visible())
        page.fill('#gcp-point-id', 'GCP-9')
        page.fill('#gcp-x', '-97.7401')
        page.fill('#gcp-y', '30.2801')
        page.locator('#gcp-add-point').click()
        page.wait_for_timeout(400)
        check('gcp-6 adding a point shows the unsaved flag', page.locator('#gcp-unsaved').is_visible())
        page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
        page.locator('#gcp-save').click()
        page.wait_for_timeout(600)
        notice = page.locator('#gcp-notice')
        check('gcp-11 saving clears the flag', not page.locator('#gcp-unsaved').is_visible())
        check('gcp-11 the status is in the bar, next to the buttons',
              notice.is_visible() and 'Draft saved' in notice.inner_text()
              and page.evaluate("() => document.getElementById('gcp-bar').contains(document.getElementById('gcp-notice'))"))
        check('gcp-11 and in view where the buttons are', _in_view(page, '#gcp-notice'))
        # a new point makes the draft unsaved again, and leaving asks first
        page.fill('#gcp-point-id', 'GCP-10')
        page.fill('#gcp-x', '-97.7402')
        page.fill('#gcp-y', '30.2802')
        page.locator('#gcp-add-point').click()
        page.wait_for_timeout(300)
        # Headless Chrome does not show the leave prompt, so check that the page asks for it.
        asks = page.evaluate("""() => { const e = new Event('beforeunload', {cancelable: true});
            window.dispatchEvent(e); return e.defaultPrevented; }""")
        check('gcp-6 leaving with unsaved changes asks first', asks is True, asks)
        page.locator('#gcp-save').click()
        page.wait_for_timeout(500)
        quiet = page.evaluate("""() => { const e = new Event('beforeunload', {cancelable: true});
            window.dispatchEvent(e); return e.defaultPrevented; }""")
        check('gcp-6 and does not ask once saved', quiet is False, quiet)


def ws24_apply_status():
    with browser('researcher') as page:
        _gcp_workspace(page)
        copy_id = seed()['tasks']['gcp_copy']['task']
        mode = {'fail': True}

        def fake_apply(route):
            if mode['fail']:
                route.fulfill(status=500, content_type='text/html', body='<html><body><h1>Server Error (500)</h1></body></html>')
            else:
                route.fulfill(status=200, content_type='application/json',
                              body=json.dumps({'task_id': copy_id, 'submittable': True, 'already_applied': False}))
        page.route('**/api/plugins/guidedgcp/task/*/apply', fake_apply)
        page.on('dialog', lambda d: d.accept())
        page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
        if page.locator('#gcp-approx-confirm-row').is_visible():
            page.locator('#gcp-approx-confirm').check()
        page.locator('#gcp-apply').click()
        page.wait_for_timeout(800)
        text = page.locator('#gcp-notice').inner_text()
        check('gcp-11 a server error page is not shown as markup', '<' not in text and 'HTTP 500' in text, text)
        check('gcp-11 the error is styled as an error', 'error' in (page.locator('#gcp-notice').get_attribute('class') or ''))
        mode['fail'] = False
        page.locator('#gcp-apply').click()
        page.wait_for_timeout(800)
        link = page.locator('#gcp-notice a')
        href = link.get_attribute('href') if link.count() else ''
        check('gcp-11 Apply links to the new task', link.count() == 1 and 'project_task_expanded=' + copy_id in (href or ''), href)
        check('gcp-11 the link is in view', _in_view(page, '#gcp-notice a'))
        shot(page, 'ws24-apply-status', selector='#gcp-bar', out=OUT_CHECKS)


# --- WS2.1: wizard and versions -----------------------------------------------

TWO_ALLOCATIONS = {"allocations": [{"chargeCode": "BCS26030", "title": "UAS processing (demo)"},
                                   {"chargeCode": "PT2050-DataX", "title": "PT2050 DataX"}],
                   "default": "", "preferred": ""}


def ws21_versions():
    with browser('researcher') as page:
        open_project(page, 'Version comparison')
        group = page.locator('.task-version-group').first
        items = group.locator('.task-list-item')
        check('iterate-5 one group, with one full row', page.locator('.task-version-group').count() == 1 and items.count() == 1,
              (page.locator('.task-version-group').count(), items.count()))
        check('iterate-5 the head is the newest finished version (v2), not the queued v3',
              items.first.locator('.task-version-badge').inner_text().strip() == 'v2',
              items.first.locator('.task-version-badge').all_inner_texts())
        badge = items.first.locator('.task-version-badge').inner_text().strip()
        check('iterate-5 the badge reads "v2", not "v2 of <name>"', badge == 'v2', badge)
        check('iterate-5 a hidden version is flagged as queued while collapsed', group.locator('.version-status-dot.active').count() == 1)
        label = group.locator('.task-version-toggle-link').inner_text().strip()
        check('iterate-5 the toggle counts the two other versions', '2 other versions' in label, label)

        group.locator('.task-version-toggle-link').click()
        page.wait_for_timeout(500)
        rows = group.locator('.task-version-row')
        texts = rows.all_inner_texts()
        check('iterate-5 the others are v3 (queued) and v1', len(texts) == 2 and 'v3' in texts[0] and 'v1' in texts[1], texts)

        group.locator('.task-version-toggle .task-version-diff-link').click()
        page.wait_for_timeout(500)
        diff = group.locator('.task-version-diff').first.inner_text()
        check('iterate-5 "What changed" lists the option that changed', 'Pc quality: low \u2192 high' in diff, diff)
        check('iterate-5 and the compute setting that changed', 'Queue: vm-small \u2192 normal' in diff, diff)
        check('iterate-5 and nothing that stayed the same', 'Allocation' not in diff and 'Nodes' not in diff, diff)
        shot(page, 'ws21-version-diff', selector='.task-version-group', out=OUT_CHECKS)

        items.first.locator('.dropdown-toggle.task-actions').click()
        menu = items.first.locator('.dropdown-menu').inner_text()
        check('iterate-6 the unlinked copy is "Copy as new task"', 'Copy as new task' in menu and 'Duplicate' not in menu, menu)


def ws21_wizard_layout():
    with browser('researcher') as page:
        _wizard(page)
        check('setup-6 step 1 shows the name and the node', page.locator('.edit-task-form input[type=text]').first.is_visible()
              and page.locator('.edit-task-form select').first.is_visible())
        has_map = page.locator('.map-preview').count() > 0
        check('setup-6 step 1 shows the map when the photos have a position', not has_map or page.locator('.map-preview').first.is_visible())
        step1_top = page.locator('.output-select-step').bounding_box()['y']
        shot(page, 'ws21-wizard-step1', full=True, out=OUT_CHECKS)

        _next(page)
        check('setup-6 step 2 hides the name and the node fields', not page.locator('.edit-task-form input[type=text]').first.is_visible()
              and not page.locator('.edit-task-form select').first.is_visible())
        check('setup-6 step 2 hides the map', not has_map or not page.locator('.map-preview').first.is_visible())
        summary = page.locator('.wizard-summary').inner_text()
        check('setup-6 step 2 shows one summary line with the images and the node', 'images' in summary and 'lonestar6' in summary, summary)
        step2_top = page.locator('.output-options-step').bounding_box()['y']
        check('setup-6 the step content starts higher up', step2_top < step1_top, (step1_top, step2_top))
        shot(page, 'ws21-wizard-step2', full=True, out=OUT_CHECKS)

        page.locator('.wizard-summary-change').click()
        page.wait_for_timeout(1200)
        check('setup-6 Change goes back to step 1 with the fields back',
              _current_step(page).endswith('Outputs') and page.locator('.edit-task-form input[type=text]').first.is_visible())
        if has_map:
            box = page.locator('.map-preview').first.bounding_box()
            check('setup-6 the map is back at its size', box and box['height'] > 200, box)


def ws21_allocation():
    with browser('researcher') as page:
        page.route('**/api/tas/allocations/**', lambda r: r.fulfill(status=200, content_type='application/json', body=json.dumps(TWO_ALLOCATIONS)))
        _wizard(page)
        _next(page, 2)
        check('setup-10 on Compute with two allocations and none chosen, Next is off', page.locator('.wizard-next').is_disabled())
        reason = page.locator('.wizard-blocked').inner_text()
        check('setup-10 and the page says why, with one term', reason == 'Choose a TACC allocation to continue.', reason)
        shot(page, 'ws21-compute-blocked', selector='.task-wizard', out=OUT_CHECKS)
        page.locator('.compute-plan-step select.form-control').first.select_option('PT2050-DataX')
        page.wait_for_timeout(600)
        check('setup-10 choosing one turns Next on and removes the reason',
              page.locator('.wizard-next').is_enabled() and page.locator('.wizard-blocked').count() == 0)
        _next(page)
        review = page.locator('.wizard-review').inner_text()
        check('setup-10 Review names the allocation as the Compute step does', 'PT2050 DataX (PT2050-DataX)' in review, review)
        check('setup-10 nowhere says "TAS allocation"', 'TAS ' not in page.locator('.task-wizard').inner_text())
        check('setup-8 Review says to keep the tab open until the upload finishes',
              'Keep this tab open until the upload finishes' in review, review)
        shot(page, 'ws21-review', selector='.wizard-review', out=OUT_CHECKS)


def ws21_failed_create():
    """A refused create leaves the files and the choices, so the user can try again."""
    attempts = []

    def refuse(route):
        if route.request.method == 'POST':
            attempts.append(route.request.url)
            route.fulfill(status=500, content_type='application/json', body='{"detail": "boom"}')
        else:
            route.continue_()

    with browser('researcher') as page:
        page.route(TASK_CREATE, refuse)
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        item = page.locator('.project-list-item', has_text='Montreal church')
        with page.expect_file_chooser() as fc:
            item.locator('button', has_text='Select Images and GCP').click()
        fc.value.set_files(PHOTOS)
        page.wait_for_selector('.task-wizard .output-select-step', timeout=30000)
        page.wait_for_timeout(1500)
        page.locator('.output-item[data-output-id="point-cloud"] input').set_checked(True)
        _to_last_step(page)
        page.locator('.wizard-next').click()
        page.wait_for_timeout(1200)
        page.locator('.wizard-start').click()
        page.wait_for_timeout(2500)
        check('setup-8 the create was tried', len(attempts) == 1, attempts)
        check('setup-8 the wizard is still open on Review', page.locator('.task-wizard').count() == 1 and 'Review' in _current_step(page))
        alert = page.locator('.alert-warning', has_text='Cannot create new task')
        check('setup-8 the user is told, and that nothing was lost', alert.count() == 1 and 'kept' in alert.first.inner_text(), alert.all_inner_texts())
        check('setup-8 Start is back, so the user can try again', page.locator('.wizard-start').is_enabled())
        shot(page, 'ws21-failed-create', full=True, out=OUT_CHECKS)

        page.locator('.wizard-start').click()
        page.wait_for_timeout(2500)
        check('setup-8 trying again sends the create again', len(attempts) == 2, attempts)
        page.locator('.wizard-back').click()
        page.wait_for_timeout(800)
        page.locator('.wizard-back').click()
        page.wait_for_timeout(800)
        page.locator('.wizard-back').click()
        page.wait_for_timeout(1200)
        check('setup-8 the selected files and choices are still there',
              page.locator('.output-item[data-output-id="point-cloud"] input').is_checked()
              and 'files selected' in page.locator('.task-wizard').inner_text())


def ws21_run_time_line():
    with browser('researcher') as page:
        _wizard(page)
        page.locator('.output-item[data-output-id="point-cloud"] input').set_checked(True)
        _next(page)
        page.locator('[data-choice-id="pc-quality"] input[type=radio]').nth(2).check()  # Medium
        _next(page)
        advice = page.locator('.plan-quality-advice')
        check('deferred the safer-first-try line shows while the run time is short', advice.count() == 1, advice.count())
        page.locator('.toggle-adjust').click()
        page.locator('.plan-hours').fill('48')
        page.locator('.plan-hours').blur()
        page.wait_for_timeout(600)
        check('deferred the line is gone once the run time is already long', page.locator('.plan-quality-advice').count() == 0,
              page.locator('.plan-expectation').inner_text())


# --- WS2.3: publishing and plugin dialogs ----------------------------------

def _json(route, body, code=200):
    route.fulfill(status=code, content_type='application/json', body=json.dumps(body))


CKAN_DIALOG = '.modal.form-dialog[role="dialog"][aria-label="Publish to CKAN"]'
READY_TEXT = 'The record is ready. Review it, then use Confirm & Publish.'


def _open_ckan_dialog(page, start, message=None, status=None):
    """Opens the Publish to CKAN dialog with the agent stubbed in the browser."""
    path, _ = task_api('ridge_v1')
    page.route('**/api/plugins/ckan/task/*/chat/start', start)
    if message:
        page.route('**/api/plugins/ckan/task/*/chat/message', message)
    page.route('**/api/plugins/ckan/task/*/publish-status',
               lambda r: _json(r, status or {'status': 'idle'}))
    row = open_task(page, api(page, 'GET', path)[1]['name'])
    row.locator('button', has_text='Publish to CKAN').first.click()
    page.locator(CKAN_DIALOG).wait_for(timeout=10000)
    return row


def ws23_ckan_gate():
    """share-3, nav-3: Confirm waits for a ready record; the dialog is the core modal."""
    sent = []
    with browser('researcher') as page:
        _open_ckan_dialog(
            page,
            lambda r: _json(r, {'thread_id': 'th', 'status': 'requires_action',
                                'message': 'Which organisation should own this dataset?'}, 201),
            lambda r: (sent.append(r.request.post_data),
                       _json(r, {'thread_id': 'th', 'status': 'requires_action', 'message': READY_TEXT})))
        dialog = page.locator(CKAN_DIALOG)
        confirm = dialog.locator('button', has_text='Confirm & Publish')
        consent = dialog.locator('input[type="checkbox"]')
        check('share-3 the agent is still asking: Confirm is disabled', confirm.is_disabled())
        consent.check()
        check('share-3 ticking the box does not enable Confirm before the record is ready', confirm.is_disabled())
        shot(page, 'ws23-ckan-not-ready', out=OUT_CHECKS)
        dialog.locator('textarea').fill('Use TACC')
        dialog.locator('button', has_text='Send').click()
        page.wait_for_timeout(1200)
        check('share-3 the reply reached the agent', len(sent) == 1, sent)
        check('share-3 Confirm is enabled once the record is ready', confirm.is_enabled())
        shot(page, 'ws23-ckan-ready', out=OUT_CHECKS)
        check('nav-3 the dialog has a name for screen readers',
              dialog.get_attribute('aria-label') == 'Publish to CKAN', dialog.get_attribute('aria-label'))
        classes = page.evaluate("""() => Array.from(document.querySelectorAll('.modal.form-dialog[aria-label="Publish to CKAN"] .btn'))
            .map(b => b.className).join(' ')""")
        check('nav-3 the dialog uses themed buttons, not success or warning',
              'btn-success' not in classes and 'btn-warning' not in classes and 'btn-primary' in classes, classes)
        page.keyboard.press('Escape')
        page.wait_for_timeout(800)
        check('nav-3 Esc closes the dialog', not dialog.is_visible())


def ws23_ckan_plain_errors():
    """share-3: a failed request reads as a sentence, not as a status text."""
    with browser('researcher') as page:
        path, _ = task_api('ridge_v1')
        page.route('**/api/plugins/ckan/task/*/chat/start', lambda r: r.fulfill(
            status=500, content_type='text/plain', body='Traceback (most recent call last): boom'))
        page.route('**/api/plugins/ckan/task/*/publish-status', lambda r: _json(r, {'status': 'idle'}))
        row = open_task(page, api(page, 'GET', path)[1]['name'])
        row.locator('button', has_text='Publish to CKAN').first.click()
        alert = page.locator('.ckan-publish-dialog [role="alert"]')
        alert.wait_for(timeout=10000)
        text = alert.inner_text()
        check('share-3 a server error reads as a plain sentence',
              text == 'Something went wrong. Try again in a minute.', text)
        check('share-3 no raw error text', 'Traceback' not in text and 'Internal Server Error' not in text, text)
        shot(page, 'ws23-ckan-error', out=OUT_CHECKS)


def ws23_ckan_reload():
    """share-3: after a reload mid-publish, the button says it is still running."""
    with browser('researcher') as page:
        path, _ = task_api('ridge_v1')
        page.route('**/api/plugins/ckan/task/*/publish-status', lambda r: _json(
            r, {'status': 'publishing', 'message': 'Creating CKAN dataset record…'}))
        row = open_task(page, api(page, 'GET', path)[1]['name'])
        busy = row.locator('button', has_text='Publishing to CKAN…')
        busy.first.wait_for(timeout=10000)
        check('share-3 a running publish shows after a reload', busy.count() == 1)
        check('share-3 the "Publish to CKAN" button is not offered meanwhile',
              row.locator('button', has_text='Publish to CKAN').count() == 0)
        busy.first.click()
        dialog = page.locator(CKAN_DIALOG)
        dialog.wait_for(timeout=10000)
        check('share-3 the dialog opens on the running publish, with Confirm off',
              'Creating CKAN dataset record' in dialog.inner_text()
              and dialog.locator('button', has_text='Publishing…').is_disabled())
        shot(page, 'ws23-ckan-recovered', out=OUT_CHECKS)


def ws23_upstream():
    """share-4: the Upstream control is a labelled icon, and changing the instance asks first."""
    calls = []
    config = {'upstream_base_url': 'https://upstream.invalid', 'campaign_id': 'c1'}

    def config_route(route):
        calls.append(route.request.method)
        _json(route, config if route.request.method == 'GET' else {})

    with browser('researcher') as page:
        page.route('**/api/plugins/upstream/project/*/config', config_route)
        page.route('**/api/plugins/upstream/project/*/stations', lambda r: _json(r, {'stations': []}))
        page.route('**/api/plugins/upstream/project/*/discover', lambda r: _json(r, {'stacks': []}))
        page.goto(base() + task_path('ridge_v1'))
        btn = page.locator('a.upstream-settings-btn')
        btn.wait_for(timeout=60000)
        check('share-4 the control shows a gear icon', btn.locator('i.fa-cog').count() == 1)
        check('share-4 the control has a visible label', btn.locator('.upstream-settings-label').inner_text() == 'Sensors')
        width = btn.evaluate('b => b.getBoundingClientRect().width')
        label_w = btn.locator('.upstream-settings-label').evaluate('l => l.getBoundingClientRect().width')
        check('share-4 the label is on screen, not clipped by a 30 px box', width > 40 and label_w > 20, (width, label_w))
        check('share-4 the control has an accessible name',
              btn.get_attribute('aria-label') == 'Upstream sensor overlay settings')
        shot(page, 'ws23-upstream-control', out=OUT_CHECKS)
        btn.click()
        panel = page.locator('.upstream-panel')
        panel.wait_for(timeout=5000)
        check('share-4 the panel has a close button', panel.locator('button.upstream-close').count() == 1)
        shot(page, 'ws23-upstream-panel', out=OUT_CHECKS)
        change = panel.locator('button', has_text='Change instance')
        prompts = []
        page.once('dialog', lambda d: (prompts.append(d.message), d.dismiss()))
        change.click()
        page.wait_for_timeout(800)
        check('share-4 Change instance asks first, naming everyone it affects',
              len(prompts) == 1 and 'everyone who uses this project' in prompts[0], prompts)
        check('share-4 saying no removes nothing', 'DELETE' not in calls, calls)
        page.once('dialog', lambda d: d.accept())
        change.click()
        page.wait_for_timeout(1000)
        check('share-4 saying yes removes the setup', 'DELETE' in calls, calls)
        btn.click()  # the panel closed itself after the change; open it again
        panel.wait_for(timeout=5000)
        page.locator('.upstream-panel button.upstream-close').click()
        page.wait_for_timeout(400)
        check('share-4 the close button closes the panel', page.locator('.upstream-panel').count() == 0)


def ws23_share_links():
    """share-5: a link keeps the map view, and a published task links to its CKAN record."""
    with browser('researcher') as page:
        pub_path, _ = task_api('public')
        page.goto(base() + task_path('public'))
        page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
        page.wait_for_timeout(1500)

        def link():
            page.locator('button.shareButton').first.click()
            page.locator('.sharePopup input[type="text"]').first.wait_for(timeout=10000)
            value = page.locator('.sharePopup input[type="text"]').first.input_value()
            page.locator('button.shareButton').first.click()
            return value

        first = link()
        check('share-5 the link carries the map view', '#map=' in first, first)
        check('share-5 the link keeps the map type', '?t=orthophoto' in first, first)
        page.locator('.leaflet-control-zoom-in').click()
        page.wait_for_timeout(1000)
        zoomed = link()
        check('share-5 the link follows the view', zoomed != first and '#map=' in zoomed, (first, zoomed))
        view = zoomed[zoomed.index('#'):]
        shot(page, 'ws23-share-view', out=OUT_CHECKS)

        page.goto(base() + task_path('public') + view)
        page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
        page.wait_for_timeout(1500)
        check('share-5 a link opens at the view it carries', link().endswith(view), (view, link()))

    with browser(None) as anon:
        t = seed()['tasks']['public']
        anon.goto(base() + '/public/task/{}/map/?t=orthophoto{}'.format(t['task'], view))
        anon.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
        scripts = [e for e in anon.errors if not e.startswith('console.error: Failed to load resource')]
        check('share-5 the public page opens a link with a view', len(scripts) == 0, scripts[:3])

    # The CKAN link: the task record is stubbed to carry a CKAN address.
    with browser('researcher') as page:
        pub_path, _ = task_api('public')

        def with_ckan(route):
            # The Share popup asks the task API for the CKAN address; this stubs the answer.
            response = route.fetch()
            body = response.json()
            body['ckan_url'] = 'https://ckan.example.invalid/dataset/ridge'
            _json(route, body)

        page.route(re.compile(r'/api/projects/\d+/tasks/[0-9a-f-]+/$'),
                   lambda r: with_ckan(r) if r.request.method == 'GET' else r.continue_())
        page.goto(base() + task_path('public'))
        page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
        page.locator('button.shareButton').first.click()
        a = page.locator('.sharePopup .share-ckan-link a')
        a.wait_for(timeout=10000)
        check('share-5 a published task links to its CKAN record',
              a.get_attribute('href') == 'https://ckan.example.invalid/dataset/ridge'
              and 'Published dataset' in a.inner_text())
        shot(page, 'ws23-share-ckan', selector='.sharePopupContainer', out=OUT_CHECKS)
    with browser('researcher') as page:
        page.goto(base() + task_path('public'))
        page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
        page.locator('button.shareButton').first.click()
        page.locator('.sharePopup').first.wait_for(timeout=10000)
        check('share-5 no CKAN link without a record', page.locator('.sharePopup .share-ckan-link').count() == 0)


def ws23_embeddings():
    """nav-3: the Embeddings dialog is the core modal with themed buttons. The plugin needs
    a database and Label Studio the stack lacks, so its button is registered by a stub."""
    register = ("PluginsAPI.Dashboard.addTaskActionButton(['embeddings/build/EmbeddingsPanel.js'], "
                "function(args, P){ if (args.task.status === 40) return React.createElement(P, {task: args.task}); });")
    with browser('staff') as page:
        path, _ = task_api('ridge_v1')
        page.route('**/plugins/embeddings/load_buttons.js', lambda r: r.fulfill(
            status=200, content_type='text/javascript', body=register))
        page.route('**/api/plugins/embeddings/**', lambda r: _json(r, {'sites': [], 'labels': [], 'classes': []}))
        row = open_task(page, api(page, 'GET', path)[1]['name'])
        row.locator('button', has_text='Embeddings').first.click()
        dialog = page.locator('.modal.form-dialog[role="dialog"][aria-label="Embeddings"]')
        dialog.wait_for(timeout=10000)
        check('nav-3 the Embeddings dialog is the core modal', dialog.get_attribute('aria-label') == 'Embeddings')
        check('nav-3 it has tabs with roles', dialog.locator('[role="tab"]').count() == 2)
        classes = page.evaluate("""() => Array.from(document.querySelectorAll('.modal.form-dialog[aria-label="Embeddings"] .btn'))
            .map(b => b.className).join(' ')""")
        check('nav-3 it uses themed buttons, not success or warning',
              'btn-success' not in classes and 'btn-warning' not in classes and 'btn-primary' in classes, classes)
        shot(page, 'ws23-embeddings', out=OUT_CHECKS)
        page.keyboard.press('Escape')
        page.wait_for_timeout(800)
        check('nav-3 Esc closes the Embeddings dialog', not dialog.is_visible())


# --- WS2.2: map and 3D usability ---------------------------------------------

def _summary(result):
    return sorted((v['id'], v['impact'], v['count']) for v in result)


def _open_map(page, key='ridge_v1'):
    page.goto(base() + task_path(key))
    page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
    page.wait_for_timeout(1500)


def ws22_layer_panel():
    with browser('researcher') as page:
        _open_map(page)
        button = page.locator('button.leaflet-control-layers-control-button')
        check('view-3 the layers control is a button that is closed at first',
              button.count() == 1 and button.get_attribute('aria-expanded') == 'false')
        button.focus()
        page.keyboard.press('Enter')
        page.wait_for_timeout(500)
        check('view-3 Enter opens the panel and says so', button.get_attribute('aria-expanded') == 'true')
        inside = page.evaluate("!!document.activeElement.closest('.layers-control-panel')")
        check('view-3 focus moves into the panel', inside, page.evaluate('document.activeElement.outerHTML.slice(0, 100)'))
        check('view-3 the panel is a named region',
              page.locator('.layers-control-panel[role=region][aria-label]').count() == 1)
        # no panel-wide scroll: focusing the panel must not shift the map
        check('view-3 opening the panel does not scroll the map',
              page.evaluate("document.querySelector('.leaflet-container').scrollTop") == 0)

        toggles = page.locator('.layers-control-layer button.toggle:visible')
        first = toggles.filter(has=page.locator('.fa-square, .fa-check-square')).first
        before = first.get_attribute('aria-checked')
        first.focus()
        page.keyboard.press('Space')
        page.wait_for_timeout(500)
        check('A11Y-3 Space toggles a layer checkbox', before in ('true', 'false') and first.get_attribute('aria-checked') != before,
              (before, first.get_attribute('aria-checked')))
        expand = page.locator('.layers-control-layer button.expand-layer').first
        was = expand.get_attribute('aria-expanded')
        expand.focus()
        page.keyboard.press('Space')
        page.wait_for_timeout(500)
        check('A11Y-3 the expand toggle carries aria-expanded and Space flips it',
              was in ('true', 'false') and expand.get_attribute('aria-expanded') != was, (was, expand.get_attribute('aria-expanded')))
        page.keyboard.press('Space')

        result = axe(page, 'ws22-layer-panel', '.layers-control-panel', out=OUT_CHECKS)
        from_controls = [n['target'] for v in result for n in v['samples']
                         if any(k in n['target'] for k in ('toggle', 'close-button', 'layer-label', 'layer-action', 'expand-layer'))]
        check('view-3 axe finds nothing on the layer panel toggles, links or close button', not from_controls, from_controls)
        print('     axe layer panel (expanded, after):', _summary(result))
        shot(page, 'ws22-layer-panel', selector='.layers-control-panel', out=OUT_CHECKS)

        page.locator('.layers-control-panel button.close-button').focus()
        page.keyboard.press('Escape')
        page.wait_for_timeout(400)
        check('view-3 Esc closes the panel', button.get_attribute('aria-expanded') == 'false')
        check('view-3 focus returns to the layers button', page.evaluate("document.activeElement.className").find('leaflet-control-layers-control-button') != -1)


def _sidebar_page(page, key='ridge_v1'):
    page.goto(base() + task_path(key, '3d'))
    page.wait_for_selector('#potree_sidebar_container *', timeout=60000)
    page.wait_for_timeout(5000)


def ws22_sidebar():
    with browser('researcher') as page:
        _sidebar_page(page)
        result = axe(page, 'ws22-sidebar', '#potree_sidebar_container', out=OUT_CHECKS)
        bad = [v['id'] for v in result if v['id'] in ('image-alt', 'aria-allowed-role', 'listitem', 'tabindex', 'button-name', 'color-contrast')]
        check('view-6 axe: no missing alt text, bad roles, loose list items or low contrast in the sidebar', not bad, _summary(result))
        print('     axe 3D sidebar (after):', _summary(result))
        check('view-6 the render canvas is not above zero in the tab order',
              page.evaluate("Array.from(document.querySelectorAll('#potree_render_area canvas')).every(c => c.tabIndex <= 0)"))
        heading = page.locator('#menu_appearance > button')
        check('view-6 section headings hold a button that says whether the section is open',
              heading.count() == 1 and heading.get_attribute('aria-expanded') in ('true', 'false'))
        was = heading.get_attribute('aria-expanded')
        heading.focus()
        page.keyboard.press('Space')
        page.wait_for_timeout(900)
        now = heading.get_attribute('aria-expanded')
        check('view-6 Space opens or closes a section from the keyboard', now != was, (was, now))
        page.keyboard.press('Enter')
        page.wait_for_timeout(900)
        check('view-6 Enter does it too', heading.get_attribute('aria-expanded') == was)
        tools = page.locator('#tools img[role=button]')
        names = [tools.nth(i).get_attribute('aria-label') for i in range(tools.count())]
        check('view-6 the measurement tools are buttons with names', len(names) >= 5 and all(names), names)
        shot(page, 'ws22-sidebar', out=OUT_CHECKS)


def ws22_downloads():
    with browser('researcher') as page:
        _open_map(page, 'church_no_mesh')
        button = page.locator('button.downloads-button')
        check('view-9 the map has a Downloads button', button.count() == 1)
        size_reads = []
        page.on('request', lambda r: size_reads.append((r.method, r.url.rsplit('/', 1)[-1], r.headers.get('range')))
                if '/download/' in r.url else None)
        button.click()
        page.wait_for_selector('.downloads-popover', timeout=5000)
        page.wait_for_timeout(1500)
        check('view-9 sizes are one-byte range reads, never a HEAD and never a ZIP',
              size_reads and all(m == 'GET' and rng == 'bytes=0-0' and not name.endswith('.zip')
                                 for m, name, rng in size_reads), size_reads)
        check('view-9 the list opens with focus inside it',
              page.evaluate("!!document.activeElement.closest('.downloads-popover')"))
        links = page.locator('.downloads-popover a.downloads-item-row')
        check('view-9 produced outputs are links', links.count() >= 3, links.count())
        sizes = [page.locator('.downloads-popover a.downloads-item-row .downloads-item-state').nth(i).inner_text()
                 for i in range(page.locator('.downloads-popover a.downloads-item-row').count())]
        check('view-9 produced outputs show a size', sizes and sum(1 for z in sizes if re.search(r'\d', z)) >= 2, sizes)
        missing = page.locator('.downloads-popover li.downloads-item-missing')
        text = page.locator('.downloads-popover').inner_text()
        check('view-9 outputs the task did not make say "Not produced"', missing.count() >= 1 and 'Not produced' in text, missing.count())
        check('view-9 the textured model is listed as not produced for a task that dropped it',
              page.locator('.downloads-popover li.downloads-item-missing:has-text("Textured Model")').count() >= 1)
        shot(page, 'ws22-downloads', out=OUT_CHECKS)
        page.keyboard.press('Escape')
        page.wait_for_timeout(300)
        check('view-9 Esc closes the list', page.locator('.downloads-popover').count() == 0)
    with browser('viewer') as page:
        page.goto(base() + task_path('ridge_v1'))
        page.wait_for_selector('.leaflet-tile-loaded', timeout=60000)
        page.locator('button.downloads-button').click()
        page.wait_for_selector('.downloads-popover')
        check('view-9 a viewer is not offered the backup', page.locator('.downloads-more').count() == 0)
    with browser('researcher') as page:
        page.goto(base() + task_path('ridge_v1', '3d'))
        page.wait_for_selector('button.downloads-button', timeout=60000)
        page.locator('button.downloads-button').click()
        page.wait_for_selector('.downloads-popover')
        check('view-9 the 3D view has the same list', page.locator('.downloads-popover a.downloads-item-row').count() >= 3)
        shot(page, 'ws22-downloads-3d', out=OUT_CHECKS)


def ws22_terrain():
    def terrain_page(page, epsg=None):
        def rewrite(route):
            resp = route.fetch()
            body = resp.text().replace('&quot;terrain_enabled&quot;: false', '&quot;terrain_enabled&quot;: true')
            if epsg:
                body = re.sub(r'&quot;epsg&quot;: \d+', '&quot;epsg&quot;: %d' % epsg, body)
            route.fulfill(response=resp, body=body)
        page.route('**/3d/project/**', rewrite)
        page.goto(base() + task_path('ridge_v1', '3d'))
        page.wait_for_selector('.terrain-panel', state='attached', timeout=60000)
        page.wait_for_timeout(1500)
        page.locator('#terrain_menu > button').click()   # the Terrain section starts closed
        page.locator('.terrain-panel').wait_for(state='visible', timeout=5000)

    with browser('researcher') as page:
        terrain_page(page)
        check('view-13 the panel says what terrain is', 'elevation models' in page.locator('.terrain-explain').inner_text(),
              page.locator('.terrain-explain').inner_text())
        check('view-13 the toggle is on offer inside the covered area', not page.locator('input.terrain-toggle').is_disabled())
        page.route('**/terrain', lambda r: r.fulfill(status=200, content_type='application/json',
                   body=json.dumps({'status': 'error', 'detail': 'No terrain is registered for this area'})))
        page.locator('input.terrain-toggle').check()
        page.locator('.terrain-status.text-danger').wait_for(timeout=10000)
        msg = page.locator('.terrain-status.text-danger').inner_text()
        check('view-13 a server reason is shown in plain language', 'Texas only' in msg and 'registered' not in msg, msg)
        rgb = page.evaluate("getComputedStyle(document.querySelector('.terrain-explain')).color")
        check('view-13 the explanation is readable on the dark sidebar', _contrast_on_dark(rgb) >= 4.5, rgb)
        shot(page, 'ws22-terrain', out=OUT_CHECKS)
    with browser('researcher') as page:
        terrain_page(page, epsg=32618)
        check('view-13 outside the covered area the toggle stays on offer, with a hint naming the zone',
              not page.locator('input.terrain-toggle').is_disabled() and 'zone 18N' in page.locator('.terrain-hint').inner_text(),
              page.locator('.terrain-status').all_inner_texts())


def _contrast_on_dark(css, bg=(25, 40, 44)):
    nums = [int(float(x)) for x in re.findall(r'[\d.]+', css)[:3]]
    def lum(c):
        c = [v / 255 for v in c]
        c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    a, b = lum(nums), lum(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def ws22_map_tools():
    with browser('researcher') as page:
        _open_map(page)
        top_right = page.evaluate("document.querySelectorAll('.leaflet-top.leaflet-right > .leaflet-control').length")
        visible_right = page.evaluate("Array.from(document.querySelectorAll('.leaflet-top.leaflet-right > .leaflet-control')).filter(e => e.offsetParent !== null).length")
        check('view-7 the top-right corner holds at most 4 controls', visible_right <= 4, visible_right)
        print('     top-right controls (all, visible):', top_right, visible_right)
        tools = page.evaluate("Array.from(document.querySelectorAll('.leaflet-top.leaflet-left .leaflet-control-analysis-tools > *')).map(e => e.className)")
        check('view-7 measure and the other analysis tools are in the top-left toolbar',
              any('measure' in c for c in tools) and any('crop' in c for c in tools), tools)
        check('view-7 the toolbar is named', page.locator('.leaflet-control-analysis-tools[role=toolbar][aria-label]').count() == 1)
        check('view-7 the old add buttons are hidden',
              page.evaluate("Array.from(document.querySelectorAll('.leaflet-control-add-overlay, .leaflet-control-add-map-layer')).every(e => e.offsetParent === null)"))
        add = page.locator('.leaflet-control-add-data .add-data-button')
        check('view-7 one Add data button', add.count() == 1 and add.get_attribute('aria-expanded') == 'false')
        add.click()
        items = page.locator('.add-data-menu button.add-data-item')
        check('view-7 the menu offers the overlay file and the web layer', items.count() == 2, items.count())
        shot(page, 'ws22-add-data', out=OUT_CHECKS)
        items.nth(1).click()
        page.wait_for_timeout(600)
        check('view-7 "Map layer from a web address" opens the temporary layer dialog',
              page.locator('.modal-dialog:visible').count() >= 1 or page.get_by_text('temporary', exact=False).first.is_visible())
        page.keyboard.press('Escape')
        shot(page, 'ws22-map-tools', out=OUT_CHECKS)
        # the measure tool still works from the new place
        page.locator('.leaflet-control-analysis-tools .leaflet-control-measure a').first.click()
        page.wait_for_timeout(500)
        check('view-7 the measure tool opens from the toolbar', page.get_by_text('Create a new measurement').first.is_visible())


def ws22_legend_snapshot():
    with browser('researcher') as page:
        _open_map(page)
        check('view-11 the map has a scale bar', page.locator('.leaflet-control-scale-line').count() >= 1)
        check('view-11 the legend is hidden while no ramp layer is shown',
              page.evaluate("getComputedStyle(document.querySelector('.map-legend')).display") == 'none')
        page.locator('.leaflet-control-layers-control-button').click()
        page.locator('button[aria-label="Show Surface Model on the map"]').click()
        page.wait_for_timeout(2500)
        legend = page.locator('.map-legend')
        text = legend.inner_text()
        check('view-11 the legend shows the surface layer with its range in metres',
              legend.is_visible() and 'Surface Model' in text and re.search(r'\d.* m', text), text)
        check('view-11 the legend shows a colour ramp', 'linear-gradient' in page.evaluate("document.querySelector('.map-legend-ramp').style.background"))
        check('view-11 the legend does not sit under the Share button',
              page.evaluate("""() => { const l = document.querySelector('.map-legend').getBoundingClientRect(); const b = document.querySelector('.shareButton').getBoundingClientRect(); return l.bottom <= b.top + 1 || l.right <= b.left || l.left >= b.right; }"""))
        page.locator('.layers-control-panel button.close-button').click()
        page.locator('.leaflet-control-measure').first.scroll_into_view_if_needed()
        shot(page, 'ws22-legend', out=OUT_CHECKS)
        # the snapshot keeps the scale bar, legend and attribution, and drops the buttons
        page.evaluate("""() => { window.__snap = null;
            const orig = HTMLAnchorElement.prototype.click;
            HTMLAnchorElement.prototype.click = function(){ if (this.download) { window.__snap = {name: this.download, href: this.href}; return; } return orig.call(this); }; }""")
        page.locator('button[title="Take snapshot"]').click()
        page.wait_for_function('window.__snap !== null', timeout=60000)
        snap = page.evaluate('window.__snap')
        check('view-11 the snapshot is made and the button stops spinning',
              snap and snap['href'].startswith('data:image/png') and page.locator('button[title="Take snapshot"] i.fa-camera').count() == 1)
        import base64
        os.makedirs(OUT_CHECKS, exist_ok=True)
        with open(os.path.join(OUT_CHECKS, 'ws22-snapshot.png'), 'wb') as f:
            f.write(base64.b64decode(snap['href'].split(',', 1)[1]))
        print('     snapshot saved to out/checks/ws22-snapshot.png')


def ws22_notice_reset():
    with browser('researcher') as page:
        page.goto(base() + task_path('church_no_mesh', '3d') + '?t=mesh')
        notice = page.locator('.view-notice')
        notice.wait_for(timeout=30000)
        notice.locator('button.close').click()
        check('QA-R2 a closed notice stays closed', page.locator('.view-notice').count() == 0)
        # ViewNotice itself is covered by Jest; here we only check the close works in the real page


GROUPS = {
    'ws01': [ws01_login, ws01_popup_name, ws01_share, ws01_write_access, ws01_signed_out_tools, ws01_ckan_panel],
    'ws02': [ws02_double_click, ws02_hpc_missing, ws02_cancel, ws02_splat_stop],
    'ws03': [ws03_report_frame, ws03_ckan_preview],
    'ws04': [ws04_default_node],
    'ws25': [ws25_splat_cost],
    'ws12': [ws12_failure_advice],
    'ws11': [ws11_zoom, ws11_colours, ws11_focus_ring, ws11_icon_names],
    'ws13': [ws13_new_wizard, ws13_no_nodes, ws13_edit, ws13_edit_full_restart],
    'ws14': [ws14_export_default, ws14_measure, ws14_fullscreen, ws14_map_types, ws14_missing_mesh, ws14_load_failures],
    'ws18': [ws18_progress, ws18_stale, ws18_phone, ws18_hpc_box],
    'ws15': [ws15_menu, ws15_node_pages, ws15_error_pages, ws15_hide_label, ws15_about, ws15_hpc_page],
    'lifecycle': [lifecycle_rows, lifecycle_viewer, lifecycle_staff_clear],
    'ws21': [ws21_versions, ws21_wizard_layout, ws21_allocation, ws21_failed_create, ws21_run_time_line],
    'ws22': [ws22_layer_panel, ws22_sidebar, ws22_downloads, ws22_terrain, ws22_map_tools, ws22_legend_snapshot, ws22_notice_reset],
    'ws23': [ws23_ckan_gate, ws23_ckan_plain_errors, ws23_ckan_reload, ws23_upstream, ws23_share_links,
             ws23_embeddings],
    'ws16': [ws16_text_size, ws16_marks_used, ws16_heights_step, ws16_copy_and_source, ws16_entry_button,
             ws16_viewer_focus, ws16_map_markers, ws16_names_and_polish, ws16_contrast],
    'ws24': [ws24_howto_and_csv, ws24_bar_and_points, ws24_unsaved_and_status, ws24_apply_status],
}


def main(names):
    for name in names or list(GROUPS):
        for fn in GROUPS[name]:
            try:
                fn()
            except Exception as e:  # a broken check is a failed check
                check(fn.__name__ + ' ran', False, repr(e)[:300])
    failed = [n for n, ok in results if not ok]
    print('{} passed, {} failed'.format(len(results) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
