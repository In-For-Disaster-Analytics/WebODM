"""Read-only count of public and public-edit projects and tasks, by owner.

UI/UX plan WS0.1 ("Data already exposed"), run once in the Release 1 window.
It runs in a read-only transaction and proves that by attempting an update.
The output names users: keep it out of GitHub, the repo and shared scratch.

    docker exec -i <webapp container> sh -c 'cd /webodm && python3 manage.py shell \
      -c "import sys; exec(sys.stdin.read(), {\"__name__\": \"__main__\"})"' < prod_public_count.py
"""
from django.db import connection, transaction
from django.db.models import Count
from app.models import Project, Task

def by_owner(qs, owner):
    return [(r[owner], r['n']) for r in qs.values(owner).annotate(n=Count('id')).order_by(owner)]

with transaction.atomic():
    with connection.cursor() as c:
        c.execute('SET TRANSACTION READ ONLY')
    live = Project.objects.filter(deleting=False)
    print('public projects:     ', by_owner(live.filter(public=True), 'owner__username'))
    print('public-edit projects:', by_owner(live.filter(public_edit=True), 'owner__username'))
    print('public tasks:        ', by_owner(Task.objects.filter(public=True, project__deleting=False), 'project__owner__username'))
    print('public-edit tasks:   ', by_owner(Task.objects.filter(public_edit=True, project__deleting=False), 'project__owner__username'))
    try:
        Project.objects.filter(pk=-1).update(name='x')
        print('WARNING: transaction is not read-only')
    except Exception as e:
        print('read-only confirmed:', type(e).__name__)
