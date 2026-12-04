"""Screenshots and axe scans of the audited views on the local UX audit stack.

Usage: python capture.py [group ...]
Groups: dashboard tasks wizard dialogs viewers mobile (default: all).
Outputs: out/*.png and out/axe-*.json.
"""
import glob
import os
import sys

from lib import HPC_MISSING, base, browser, shot, axe, task_path, HERE

REPO = os.path.dirname(os.path.dirname(HERE))
# Images for the wizard: UX_AUDIT_PHOTOS (a glob), or the repo's tiny test images.
PHOTOS = sorted(glob.glob(os.environ.get('UX_AUDIT_PHOTOS', ''))) or [
    os.path.join(REPO, 'app', 'fixtures', 'tiny_drone_image.jpg'),
    os.path.join(REPO, 'app', 'fixtures', 'tiny_drone_image_2.jpg')]
MAIN = 'Bastrop County'
MAIN_SEL = '.project-list-item:has-text("Bastrop County")'


def open_project(page, name=MAIN):
    page.goto(base() + '/dashboard/', wait_until='networkidle')
    item = page.locator('.project-list-item', has_text=name)
    item.locator('.project-links a', has_text='Tasks').first.click()
    page.wait_for_selector('.task-list-item')
    page.wait_for_timeout(1200)
    return item


def open_task(page, task, project=MAIN):
    open_project(page, project)
    row = page.locator('.task-list-item', has=page.locator('.name-link', has_text=task)).first
    row.locator('.name-link').click()
    page.wait_for_timeout(2500)
    return row


def dashboard():
    with browser() as page:
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        page.wait_for_selector('.project-list-item')
        page.wait_for_timeout(800)
        shot(page, '01-dashboard')
        axe(page, 'dashboard')
        open_project(page)
        shot(page, '02-dashboard-tasks', full=True)
        axe(page, 'dashboard-tasks')
        print('errors', page.errors[:8])


def tasks():
    with browser() as page:
        row = open_task(page, 'Ridge north')
        row.scroll_into_view_if_needed()
        shot(page, '03-task-completed', selector=MAIN_SEL)
        axe(page, 'task-completed', '.project-list-item')
        row.locator('.task-actions').first.click()
        page.wait_for_timeout(400)
        shot(page, '04-task-menu', selector=MAIN_SEL)
    for name, task in (('05-task-oom', 'East burn scar'), ('06-task-credential', 'West plots'),
                       ('07-task-running', 'Creek bed')):
        with browser() as page:
            open_task(page, task)
            shot(page, name, selector=MAIN_SEL)


def wizard():
    posts = []

    def block_task_create(route):
        # Never create a task: the capture only looks at the wizard.
        if route.request.method == 'POST':
            posts.append(route.request.url)
            route.abort()
        else:
            route.continue_()

    def start(page, project='Montreal church'):
        page.route('**/api/projects/*/tasks/**', block_task_create)
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        item = page.locator('.project-list-item', has_text=project)
        with page.expect_file_chooser() as fc:
            item.locator('button', has_text='Select Images and GCP').click()
        fc.value.set_files(PHOTOS)
        page.wait_for_selector('.task-wizard .output-select-step', timeout=30000)
        page.wait_for_timeout(1500)

    with browser() as page:
        start(page)
        print('steps:', page.locator('.wizard-steps li').all_inner_texts())
        shot(page, '10-wizard-1-outputs', full=True)
        axe(page, 'wizard-outputs', '.task-wizard')
        for i, name in enumerate(['2-options', '3-compute', '4-review'], start=11):
            if not page.locator('.wizard-next').count():
                break
            page.locator('.wizard-next').click()
            page.wait_for_timeout(1500)
            shot(page, f'{i}-wizard-{name}', full=True)
            axe(page, 'wizard-' + name, '.task-wizard')

    # setup-1: a double-click on Next on the step before Review must not submit.
    with browser() as page:
        start(page)
        n = len(page.locator('.wizard-steps li').all_inner_texts())
        for _ in range(n - 2):
            page.locator('.wizard-next').click()
            page.wait_for_timeout(1200)
        page.locator('.wizard-next').dblclick()
        page.wait_for_timeout(2500)
        print('task-create POSTs after one double-click (expect none):', posts)
        shot(page, '14-wizard-dblclick', full=True)


def dialogs():
    with browser() as page:
        row = open_task(page, 'East burn scar')
        row.locator('button', has_text='On').click()
        page.wait_for_timeout(3500)
        shot(page, '15-task-oom-console-on', selector=MAIN_SEL)
    with browser(hpc=HPC_MISSING) as page:
        open_task(page, 'West plots')
        shot(page, '16-task-credential-missing', selector=MAIN_SEL)
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        page.wait_for_timeout(1500)
        shot(page, '17-dashboard-hpc-missing')
    with browser() as page:
        row = open_task(page, 'Ridge north')
        row.locator('.action-buttons button', has_text='Edit').first.click()
        page.wait_for_timeout(3000)
        shot(page, '18-edit-wizard', selector=MAIN_SEL)
    with browser() as page:
        row = open_task(page, 'Ridge north')
        row.locator('.action-buttons button', has_text='Splats').first.click()
        page.wait_for_timeout(3000)
        shot(page, '20-splats-dialog')
        axe(page, 'splats-dialog', '.modal')
    with browser(role='staff') as page:
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        page.wait_for_timeout(1000)
        shot(page, '24-staff-sidebar')


def viewers():
    with browser() as page:
        page.goto(base() + task_path('ridge_v1', 'map'), wait_until='networkidle')
        page.wait_for_timeout(5000)
        shot(page, '25-map')
        axe(page, 'map')
    with browser() as page:
        page.goto(base() + task_path('ridge_v1', '3d'), wait_until='networkidle')
        page.wait_for_timeout(6000)
        shot(page, '27-3d')
        axe(page, '3d')
    with browser() as page:
        page.goto(base() + task_path('church_no_mesh', '3d') + '?t=mesh', wait_until='networkidle')
        page.wait_for_timeout(5000)
        shot(page, '28-3d-no-mesh')


def mobile():
    with browser(viewport=(390, 844), mobile=True) as page:
        page.goto(base() + '/dashboard/', wait_until='networkidle')
        page.wait_for_timeout(1500)
        shot(page, '29-mobile-dashboard')
        open_project(page)
        shot(page, '30-mobile-tasks', full=True)
        page.goto(base() + task_path('ridge_v1', 'map'), wait_until='networkidle')
        page.wait_for_timeout(4000)
        shot(page, '31-mobile-map')


GROUPS = {f.__name__: f for f in (dashboard, tasks, wizard, dialogs, viewers, mobile)}

if __name__ == '__main__':
    for name in sys.argv[1:] or GROUPS:
        print('==', name)
        GROUPS[name]()
