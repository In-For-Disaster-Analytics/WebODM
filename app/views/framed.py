"""Fork (UX-13): a page shown in a frame renders as for a signed-out visitor.

The DSO CKAN portal may frame the public map and 3D pages (setup.sh). It is on the same
site as WebODM (both under utexas.edu), so a signed-in editor's session cookie reaches
the framed page, and the map would offer that editor's edit controls inside another
site's page. Browsers mark frame loads with `Sec-Fetch-Dest`; those requests get the
permissions of a signed-out visitor instead. Browsers that do not send the header
(older Safari) render as before.
"""
from django.contrib.auth.models import AnonymousUser


def is_framed(request):
    return request.META.get('HTTP_SEC_FETCH_DEST') in ('iframe', 'frame')


def page_user(request):
    """The user whose permissions the page offers."""
    return AnonymousUser() if is_framed(request) else request.user
