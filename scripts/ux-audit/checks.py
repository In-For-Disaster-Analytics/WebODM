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
import sys
from urllib.parse import quote, unquote, urlencode

from capture import open_task
from lib import OUT, base, browser, seed, shot, task_path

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
                'message': '## Proposed metadata\n- **Title:** Bastrop ridge'}, 201))
        page.route('**/api/plugins/ckan/task/*/chat/confirm', lambda r: (
            confirm_bodies.append(r.request.post_data), fulfill(r, {'status': 'publishing'}, 202)))
        page.route('**/api/plugins/ckan/task/*/publish-status', lambda r: fulfill(
            r, {'status': 'publishing', 'message': 'Creating CKAN dataset record…'}))
        row = open_task(page, api(page, 'GET', path)[1]['name'])
        row.locator('button', has_text='Publish to CKAN').first.click()
        page.locator('text=Confirm & Publish').wait_for(timeout=10000)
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


GROUPS = {
    'ws01': [ws01_login, ws01_popup_name, ws01_share, ws01_write_access, ws01_ckan_panel],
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
