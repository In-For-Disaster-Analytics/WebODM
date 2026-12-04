"""Fork (UX-22, nav-2): the HPC access status page at /hpc-access/.

Tells a signed-in user whether their TACC account is ready to run WebODM jobs on Lonestar6.
The checks themselves run in the browser against /api/tapis/hpc-access/ and
/api/tas/allocations/ (HpcAccessStatus.jsx); this view only serves the page.
"""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils.translation import gettext as _

from app import fork_nav


@login_required
def hpc_access(request):
    return render(request, 'app/fork_hpc_access.html', {
        'title': _("HPC access"),
        'support_email': fork_nav.SUPPORT_EMAIL,
    })
