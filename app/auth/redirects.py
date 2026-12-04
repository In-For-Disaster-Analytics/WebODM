"""Where to send a user after Tapis sign-in (fork: TACC Tapis login)."""
try:  # Django >= 3.0
    from django.utils.http import url_has_allowed_host_and_scheme
except ImportError:  # Django 2.2, as pinned in requirements.txt
    from django.utils.http import is_safe_url as url_has_allowed_host_and_scheme

DEFAULT_REDIRECT = '/dashboard/'


def safe_redirect_target(request, url, default=DEFAULT_REDIRECT):
    """Return url if it leads back to this site, otherwise default.

    Relative paths and absolute URLs on the request's own host are kept, so
    links built from window.location still work. Other hosts, scheme-relative
    URLs such as //example.org, and non-http schemes are replaced by default.
    """
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return url
    return default
