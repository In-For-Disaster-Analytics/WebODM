# Seed the disposable UX audit stack: one user per role, realistic projects and
# tasks, and a public task for permission checks. Local audit stack only.
# Run through ../seed.sh, which executes this file inside the web container.
import datetime
import json
import os
import shutil
import time
import zipfile
from importlib import import_module

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.utils import timezone
from guardian.shortcuts import assign_perm

from app.models import Plugin, Project, Task
from nodeodm import status_codes
from nodeodm.models import ProcessingNode

CACHE = '/stack-cache'
RESULTS = os.path.join(CACHE, 'processing_results')   # copied from the NodeODM image by seed.sh
NODE_HOST = os.environ.get('UX_AUDIT_NODE_HOST', 'ux-audit-nodeodm')
now = timezone.now()

# --- assets zip, built from NodeODM's test results ---------------------------
def one_page_pdf(text):
    """A minimal one-page PDF. NodeODM's test results ship an empty report.pdf,
    which the in-app report viewer cannot show."""
    stream = ('BT /F1 24 Tf 72 700 Td (%s) Tj ET' % text).encode()
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>',
            b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] '
            b'/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
            b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
            b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream']
    out, offsets = b'%PDF-1.4\n', []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b'%d 0 obj\n' % i + body + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)
    out += b''.join(b'%010d 00000 n \n' % o for o in offsets)
    return out + b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, xref)


ZIP = '/tmp/ux-audit-all.zip'
with zipfile.ZipFile(ZIP, 'w', zipfile.ZIP_DEFLATED) as z:
    for root, _, files in os.walk(RESULTS):
        for name in files:
            path = os.path.join(root, name)
            rel = os.path.relpath(path, RESULTS)
            if rel == os.path.join('odm_report', 'report.pdf') and os.path.getsize(path) == 0:
                z.writestr(rel, one_page_pdf('Processing report (seeded for the UX audit)'))
            elif rel != 'all.zip':
                z.write(path, rel)

# --- users: one per role ----------------------------------------------------
default_group = Group.objects.filter(name='Default').first()


def user(name, staff=False):
    u, _ = User.objects.get_or_create(username=name, defaults={'email': name + '@local.invalid'})
    u.is_staff = u.is_superuser = staff
    u.save()
    if default_group:
        u.groups.add(default_group)
    return u


researcher = user('researcher')   # owner of the main projects
colleague = user('colleague')     # owner of a project shared with the researcher
editor = user('editor')           # view + change on the main project
viewer = user('viewer')           # view only on the main project
other = user('other')             # signed in, no permissions
staff = user('staff', staff=True)

# --- processing node: real ODM options + the Tapis options ClusterODX advertises ---
node, _ = ProcessingNode.objects.get_or_create(hostname=NODE_HOST, port=3000, defaults={'label': 'lonestar6'})
for attempt in range(40):
    try:
        node.update_node_info()
        if node.available_options:
            break
    except Exception as e:
        print('node not ready:', e)
    time.sleep(5)
opts = [o for o in (node.available_options or []) if not o['name'].startswith('tapis-')]
opts += [
    {'name': 'tapis-queue', 'label': 'Queue', 'type': 'enum', 'value': 'normal',
     'domain': ['vm-small', 'development', 'normal', 'gpu-a100-small'], 'help': 'Lonestar6 queue'},
    {'name': 'tapis-allocation', 'label': 'Allocation', 'type': 'string', 'value': 'BCS26030', 'domain': '', 'help': ''},
    {'name': 'tapis-max-run-time', 'label': 'Max Run Time', 'type': 'int', 'value': '240',
     'domain': 'integer: 1 <= x <= 2880', 'help': ''},
    {'name': 'tapis-node', 'label': 'Number of Nodes', 'type': 'int', 'value': '1',
     'domain': 'integer: 1 <= x <= 4', 'help': ''},
]
node.available_options = opts
node.last_refreshed = now + datetime.timedelta(days=30)  # keep "online" without a worker
node.save()
if default_group:
    assign_perm('view_processingnode', default_group, node)  # researchers must see the node

# --- plugins: those production loads front-end code for ---------------------
ENABLED = {'ckan', 'contours', 'embeddings', 'fullscreen', 'guidedgcp', 'measure', 'objdetect', 'snapshot', 'upstream'}
for p in Plugin.objects.all():
    p.enabled = p.name in ENABLED
    p.save()

# --- projects and tasks -----------------------------------------------------
Project.objects.filter(owner__in=[researcher, colleague]).delete()

OPTIONS = [{'name': 'dsm', 'value': True}, {'name': 'dtm', 'value': True},
           {'name': 'pc-quality', 'value': 'high'}, {'name': 'orthophoto-resolution', 'value': 2},
           {'name': 'tapis-queue', 'value': 'normal'}, {'name': 'tapis-allocation', 'value': 'BCS26030'},
           {'name': 'tapis-max-run-time', 'value': 240}, {'name': 'tapis-node', 'value': 1}]


def task(project, name, **kw):
    return Task.objects.create(project=project, name=name, processing_node=node, auto_processing_node=True,
                               options=kw.pop('options', OPTIONS), images_count=kw.pop('images', 312),
                               submitted_by=project.owner, **kw)


def complete(t, drop=()):
    os.makedirs(t.assets_path(''), exist_ok=True)
    with open(ZIP, 'rb') as src, open(t.assets_path('all.zip'), 'wb') as dst:
        dst.write(src.read())
    t.extract_assets_and_complete()
    for rel in drop:
        p = t.assets_path(rel)
        if os.path.isdir(p):
            shutil.rmtree(p)
        elif os.path.exists(p):
            os.remove(p)
    t.refresh_from_db()
    t.update_available_assets_field(commit=True)
    t.status = status_codes.COMPLETED
    t.processing_time = int(4.2 * 3600 * 1000)
    t.save()
    return t


def console(t, lines):
    os.makedirs(t.console.parent_dir, exist_ok=True)  # Console.reset writes only into an existing task folder
    t.console.reset("\n".join(lines) + "\n")


p1 = Project.objects.create(owner=researcher, name='Bastrop County wildfire survey',
                            description='Post-fire canopy and erosion survey, November 2026', tags='wildfire bastrop')
t1 = complete(task(p1, 'Ridge north: orthophoto + 3D'))
t2 = complete(task(p1, 'Ridge north: orthophoto + 3D', version=2, parent_task=t1, parent_task_ref=t1.id,
                   parent_task_name=t1.name, parent_options=OPTIONS, images_from_parent=True))
t3 = task(p1, 'Creek bed elevation', status=status_codes.RUNNING, running_progress=0.42, uuid='3f1c9a52-run',
          processing_time=int(1.3 * 3600 * 1000))
console(t3, ['[INFO]    Running ODM Load Dataset Cell', '[INFO]    Loaded 288 images',
             '[INFO]    Running ODM OpenSfM Cell', '[INFO]    Reconstructed 286 of 288 shots',
             '[INFO]    Running ODM OpenMVS Cell', '[INFO]    Estimating depth maps (42%)'])
task(p1, 'South slope', status=status_codes.QUEUED, uuid='8d20e6b1-queued', images=540)
t5 = task(p1, 'East burn scar', status=status_codes.FAILED, last_error='Process exited with code 1',
          uuid='c4e0aa91-oom', processing_time=int(2.6 * 3600 * 1000), images=1210)
console(t5, ['[INFO]    Running ODM OpenMVS Cell', '[INFO]    Estimating depth maps (88%)',
             'Killed', '===== Dumping Info for Geeks (developers need this to fix bugs) =====',
             'Child returned 137', '[ERROR]   The program exited with a strange error code.'])
task(p1, 'West plots', status=status_codes.FAILED, uuid='e17b5c02-cred', images=96,
     last_error='Tapis job failed: SYSTEMS_MISSING_CREDENTIALS - no credentials for system ls6 and user researcher')
task(p1, 'Upload in progress', status=None, partial=True, upload_progress=0.6, images=410)
task(p1, 'Test run (canceled)', status=status_codes.CANCELED, uuid='0b9f-cancel', images=48,
     processing_time=int(0.2 * 3600 * 1000))
for perm in ('view_project', 'change_project'):
    assign_perm(perm, editor, p1)
assign_perm('view_project', viewer, p1)

p2 = Project.objects.create(owner=researcher, name='Montreal church: split-merge test',
                            description='Oblique urban capture, split 75 / overlap 50', tags='')
t6 = complete(task(p2, 'Montreal church (low resolution)', images=1450),
              drop=('odm_texturing', 'textured_model.zip', 'textured_model.glb'))

Project.objects.create(owner=researcher, name='Texas A&M field plots 2025', description='', tags='')

p4 = Project.objects.create(owner=colleague, name='Hill Country lidar comparison',
                            description='Shared by a colleague', tags='')
t7 = complete(task(p4, 'Pedernales transect', images=220))
assign_perm('view_project', researcher, p4)

# A task that is public (viewable by anyone with the link), for permission checks.
p5 = Project.objects.create(owner=researcher, name='Public demo', description='One public task', tags='')
t8 = complete(task(p5, 'Public ridge', images=180))
t8.public = True
t8.save()

# --- browser sessions per role, and IDs for the capture scripts -------------
engine = import_module(settings.SESSION_ENGINE)


def session(u):
    s = engine.SessionStore()
    s['_auth_user_id'] = str(u.pk)
    s['_auth_user_backend'] = 'app.auth.tapis_oauth2.TapisOAuth2Backend'
    s['_auth_user_hash'] = u.get_session_auth_hash()
    s.create()
    return s.session_key


def ref(t):
    return {'project': t.project.id, 'task': str(t.id)}


seed = {
    'base': os.environ.get('UX_AUDIT_BASE', ''),
    'sessions': {u.username: session(u) for u in (researcher, colleague, editor, viewer, other, staff)},
    'tasks': {'ridge_v1': ref(t1), 'ridge_v2': ref(t2), 'running': ref(t3), 'oom': ref(t5),
              'church_no_mesh': ref(t6), 'shared': ref(t7), 'public': ref(t8)},
}
with open(os.path.join(CACHE, 'seed.json'), 'w') as f:
    json.dump(seed, f, indent=1)
print('seeded:', Task.objects.count(), 'tasks;', 'roles:', ', '.join(seed['sessions']))
