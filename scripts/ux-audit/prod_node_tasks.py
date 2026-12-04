"""Read-only inventory of the tasks on one processing node.

UI/UX plan WS0.4 (retire node-odx-1), run once in the Release 1 window before
the node is taken out of service. It lists who can see the node, counts its
tasks by status, and lists the tasks that are queued, running or not yet sent,
for Will to decide on. It runs in a read-only transaction and proves that by
attempting an update. The output names users and tasks: keep it out of GitHub,
the repo and shared scratch.

    docker exec -i -e NODE=node-odx-1 <webapp container> sh -c 'cd /webodm && python3 manage.py shell \
      -c "import sys; exec(sys.stdin.read(), {\"__name__\": \"__main__\"})"' < prod_node_tasks.py
"""
import os
from collections import Counter

from django.db import connection, transaction
from django.db.models import Q
from guardian.shortcuts import get_groups_with_perms, get_users_with_perms

from app.models import Task
from nodeodm import status_codes
from nodeodm.models import ProcessingNode

HOSTNAME = os.environ.get('NODE', 'node-odx-1')
NAMES = {v: k for k, v in vars(status_codes).items() if k.isupper() and isinstance(v, int)}

with transaction.atomic():
    with connection.cursor() as c:
        c.execute('SET TRANSACTION READ ONLY')
    nodes = list(ProcessingNode.objects.filter(hostname=HOSTNAME))
    for n in nodes:
        print('node {} {}:{} label={!r} last_refreshed={}'.format(n.id, n.hostname, n.port, n.label, n.last_refreshed))
        print('  groups that can view it:', [g.name for g in get_groups_with_perms(n)])
        print('  users who can view it:  ', sorted(u.username for u in get_users_with_perms(n, with_group_users=False)))
    tasks = Task.objects.filter(processing_node__in=nodes)
    print('tasks by status:', dict(Counter(NAMES.get(s, s) for s in tasks.values_list('status', flat=True))))
    print('with automatic node choice:', tasks.filter(auto_processing_node=True).count())
    active = tasks.filter(Q(status__in=[status_codes.QUEUED, status_codes.RUNNING]) | Q(status__isnull=True))
    print('queued, running or not yet sent:', active.count())
    for t in active.select_related('project__owner').order_by('created_at'):
        print('  task {} project {} owner {} status {} partial={} auto={} created {}'.format(
            t.id, t.project_id, t.project.owner.username, NAMES.get(t.status, t.status),
            t.partial, t.auto_processing_node, t.created_at.date()))
    try:
        Task.objects.filter(pk__isnull=True).update(name='x')
        print('WARNING: transaction is not read-only')
    except Exception as e:
        print('read-only confirmed:', type(e).__name__)
