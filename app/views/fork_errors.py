"""Fork (UX-25, nav-4): 403 and 404 pages that tell a signed-in user what to do.

A colleague's link to a project you cannot open is a 404 (WebODM hides that the project
exists), so both pages say the same thing: ask the owner to share it. They keep the sidebar.
Signed-out visitors get the upstream pages.
"""
from django.shortcuts import render
from django.utils.translation import gettext as _

from app import fork_nav


def _signed_in_page(request, status, title):
    return render(request, 'app/error_signed_in.html', {
        'title': title,
        'status': status,
        'support_email': fork_nav.SUPPORT_EMAIL,
    }, status=status)


def handler404(request, exception=None):
    if request.user.is_authenticated:
        return _signed_in_page(request, 404, _("Page not found"))
    return render(request, '404.html', status=404)


def handler403(request, exception=None):
    if request.user.is_authenticated:
        return _signed_in_page(request, 403, _("No access"))
    return render(request, '403.html', status=403)
