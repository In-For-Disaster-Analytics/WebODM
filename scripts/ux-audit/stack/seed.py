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

# A version group (WS2.1): v1 and v2 finished with different settings, and a newer v3 still queued,
# so the group's head must be v2 and the settings diff has something to show.
p6 = Project.objects.create(owner=researcher, name='Version comparison', description='One lineage: v1, v2, v3 queued', tags='')
V1_OPTIONS = [{'name': 'pc-quality', 'value': 'low'}, {'name': 'tapis-queue', 'value': 'vm-small'},
              {'name': 'tapis-allocation', 'value': 'BCS26030'}, {'name': 'tapis-max-run-time', 'value': 240},
              {'name': 'tapis-node', 'value': 1}]
V2_OPTIONS = [{'name': 'pc-quality', 'value': 'high'}, {'name': 'tapis-queue', 'value': 'normal'},
              {'name': 'tapis-allocation', 'value': 'BCS26030'}, {'name': 'tapis-max-run-time', 'value': 240},
              {'name': 'tapis-node', 'value': 1}]
tv1 = complete(task(p6, 'Meadow survey', options=V1_OPTIONS, images=120))
tv2 = complete(task(p6, 'Meadow survey', options=V2_OPTIONS, images=120, version=2, parent_task=tv1,
                    parent_task_ref=tv1.id, parent_task_name=tv1.name, parent_options=V1_OPTIONS))
tv3 = task(p6, 'Meadow survey', options=V2_OPTIONS, images=120, version=3, parent_task=tv2, parent_task_ref=tv2.id,
           parent_task_name=tv1.name, parent_options=V2_OPTIONS, status=status_codes.QUEUED, uuid='7a1e-v3-queued')

# A Guided GCP demo (WS1.6): a completed task whose reconstruction positioned only three of
# its six photos, a saved draft with one point marked on both kinds of photo, and a failed
# copy that the draft was applied to. Real shot and camera data comes from the plugin's tests.
from PIL import Image
from rasterio.warp import transform as warp

from app.plugins.functions import get_plugins_persistent_path
from coreplugins.guidedgcp import tests_service as gcp_data

p6 = Project.objects.create(owner=researcher, name='Guided GCP demo', description='Two-sided GCP workflow', tags='')
for perm in ('view_project', 'change_project'):
    assign_perm(perm, editor, p6)
assign_perm('view_project', viewer, p6)
gcp_task = task(p6, 'Boner Road survey', status=status_codes.COMPLETED, uuid='9a1c-gcp-source', images=6, epsg=32604)
posed = sorted(gcp_data.REAL_SHOTS)
unposed = ['DJI_20260409040301_0020_D.JPG', 'DJI_20260409040306_0021_D.JPG', 'DJI_20260409040311_0022_D.JPG']
os.makedirs(gcp_task.task_path(), exist_ok=True)
for i, name in enumerate(posed + unposed):
    Image.new('RGB', (2048, 1534), (40 + 30 * i, 90 + 15 * i, 140 - 10 * i)).save(gcp_task.task_path(name), quality=40)
os.makedirs(gcp_task.assets_path('odm_report'), exist_ok=True)
os.makedirs(gcp_task.assets_path('entwine_pointcloud'), exist_ok=True)
with open(gcp_task.assets_path('odm_report', 'shots.geojson'), 'w') as f:
    json.dump({'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'properties': gcp_data._real_shot(name)} for name in posed]}, f)
with open(gcp_task.assets_path('cameras.json'), 'w') as f:
    json.dump({'dji m3m 2048 1534 brown 0.6666': gcp_data.REAL_CAMERA}, f)
with open(gcp_task.assets_path('entwine_pointcloud', 'ept.json'), 'w') as f:
    json.dump({'boundsConforming': [348684.0, 6742926.0, 12.0, 348722.0, 6742962.0, 34.0]}, f)
lon, lat = warp('EPSG:32604', 'EPSG:4326', [gcp_data.REAL_WORLD[0]], [gcp_data.REAL_WORLD[1]])
mark = lambda name, x, y, source='manual': {'filename': name, 'x': x, 'y': y, 'source': source}
gcp_copy = task(p6, 'Boner Road survey - GCP', status=status_codes.FAILED, uuid='9a1c-gcp-copy', images=6,
                last_error='Cannot process dataset', partial=False)
draft = {'crs': 'EPSG:4326', 'vertical_datum': 'ellipsoidal', 'z_units': 'm', 'points': [
    {'id': 'GCP-1', 'x': lon[0], 'y': lat[0], 'z': None, 'source': 'survey', 'source_detail': 'Survey sheet',
     'role': 'gcp', 'rejected': [],
     'observations': [mark(posed[0], *gcp_data.REAL_EXPECTED[posed[0]])] + [mark(n, 300 + 40 * i, 500) for i, n in enumerate(unposed)]},
    {'id': 'GCP-2-with-a-long-name', 'x': lon[0] + 0.0004, 'y': lat[0] + 0.0003, 'z': 12.5, 'source': 'survey',
     'source_detail': 'Survey sheet', 'role': 'gcp', 'rejected': [], 'observations': []}]}
draft_file = get_plugins_persistent_path('guidedgcp', 'drafts', '{}.json'.format(gcp_task.id))
os.makedirs(os.path.dirname(draft_file), exist_ok=True)
with open(draft_file, 'w') as f:
    json.dump({'revision': 'seeded-revision', 'draft': draft, 'applied_task_id': str(gcp_copy.id)}, f)

# --- task lifecycle (Release 2): held states and the cached Lonestar6 status ------------
# Shown only with WO_TASK_LIFECYCLE_V2=YES (UX_AUDIT_TASK_LIFECYCLE=YES ./up.sh) and a real
# cache (UX_AUDIT_DEBUG=NO). No worker runs, so the states stay as seeded.
from app.services import node_requests, tapis_jobs
from nodeodm.node_requests import CreateFailure, CREATE_UNKNOWN

life = Project.objects.create(owner=researcher, name='Lifecycle: Lonestar6 states',
                              description='Release 2 task lifecycle states')
assign_perm('view_project', editor, life)
assign_perm('change_project', editor, life)
assign_perm('view_project', viewer, life)
iso = (now - datetime.timedelta(minutes=20)).isoformat()


def life_task(name, status, raw=None, **kw):
    t = task(life, name, status=status, **kw)
    if raw:
        tapis_jobs.record_status(t.id, {'tapisStatus': raw, 'tapisStatusAt': iso})
        tapis_jobs.record_job_details(t.id, {'queue': 'normal', 'submittedAt': iso})
    return t


life_queued = life_task('Queued on Lonestar6', status_codes.QUEUED, 'QUEUED', uuid='life-queued',
                        tapis_job_id='job-queued-1')
life_cancel = life_task('Cancel requested', status_codes.RUNNING, 'RUNNING', uuid='life-cancel',
                        tapis_job_id='job-cancel-1', cancel_requested_at=now)
life_declined = life_task('Cancel declined', status_codes.RUNNING, 'RUNNING', uuid='life-declined',
                          tapis_job_id='job-declined-1', cancel_requested_at=now)
node_requests._set_outcome(life_declined, node_requests.CANCEL_DECLINED)
life_bound = life_task('Cancel not confirmed', status_codes.RUNNING, 'RUNNING', uuid='life-bound',
                       tapis_job_id='job-bound-1', cancel_requested_at=now - datetime.timedelta(hours=1))
life_stale = life_task('Status not fresh', status_codes.RUNNING, 'RUNNING', uuid='life-stale',
                       tapis_job_id='job-stale-1')
tapis_jobs.record_poll_failure(life_stale.id)
life_unconfirmed = life_task('Submission not confirmed', None, uuid='')
node_requests.handle_create_failure(life_unconfirmed, CreateFailure(CREATE_UNKNOWN, 'No UUID in response', 200))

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


# A spare node for the staff node-page checks. Opening /processingnode/<id>/ refreshes the node
# from its host, which would replace the Lonestar6 node's seeded tapis-* options with the plain
# NodeODM ones and drop the wizard's Compute step for every later check. This node points at a
# port nothing listens on, so its page shows "seems to be offline" and changes nothing else.
spare_node, _ = ProcessingNode.objects.get_or_create(hostname=NODE_HOST, port=3999,
                                                     defaults={'label': 'spare (page checks)'})

seed = {
    'base': os.environ.get('UX_AUDIT_BASE', ''),
    'spare_node': spare_node.id,
    'sessions': {u.username: session(u) for u in (researcher, colleague, editor, viewer, other, staff)},
    'tasks': {'ridge_v1': ref(t1), 'ridge_v2': ref(t2), 'running': ref(t3), 'oom': ref(t5),
              'church_no_mesh': ref(t6), 'meadow_v1': ref(tv1), 'meadow_v2': ref(tv2), 'meadow_v3': ref(tv3), 'shared': ref(t7), 'public': ref(t8),
              'gcp': ref(gcp_task), 'gcp_copy': ref(gcp_copy),
              'life_bound': ref(life_bound), 'life_unconfirmed': ref(life_unconfirmed)},
}
with open(os.path.join(CACHE, 'seed.json'), 'w') as f:
    json.dump(seed, f, indent=1)
print('seeded:', Task.objects.count(), 'tasks;', 'roles:', ', '.join(seed['sessions']))
