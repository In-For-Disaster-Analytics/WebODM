"""Fork (UX-24, UX-25, nav-2, nav-4, nav-7): who sees which navigation entries, and the
links the sidebar, the error pages and the About page share.

Kept out of the upstream templates and views so those only carry small call sites.
"""

# The one place the support address is written for Python and the templates (UX-48); the
# JavaScript side reads app/static/app/js/classes/Support.js.
SUPPORT_EMAIL = 'dso@tacc.utexas.edu'

# The WebODM user guide (WS1.9, repo In-For-Disaster-Analytics/WEBODM_USERGUIDE). The Help
# entry opens it; set it to '' and Help opens the support section of the About page instead.
USER_GUIDE_URL = 'https://in-for-disaster-analytics.github.io/WEBODM_USERGUIDE/'
ABOUT_HELP_URL = '/about/#help'

# The HPC access status page (app/views/fork_hpc_access.py).
HPC_ACCESS_URL = '/hpc-access/'

# Source of the fork running here.
FORK_SOURCE_URL = 'https://github.com/In-For-Disaster-Analytics/WebODM'

# Where people without a TACC account request one (sign-in page, UX-53).
TACC_ACCOUNT_URL = 'https://accounts.tacc.utexas.edu/register'

# Example results on the sign-in page (UX-53, UX-54): public tasks only, since anyone can
# open them. Each entry is
#   {'title': ..., 'image': <static path, e.g. 'app/img/sign-in/site.jpg'>,
#    'url': <the task's public map or 3D page>, 'embed': <the same view's iframe page>,
#    'label': <what the card offers, e.g. 'Explore the map'>}.
# A click opens 'embed' in a dialog on the sign-in page; without JavaScript the card goes to
# 'url'. Empty: the page has no examples section. The images are 640x360 stills, made once
# and committed, so the page never renders one per visit: an orthophoto thumbnail crop for a
# map, a screenshot of the 3D view for a 3D example. Tasks Will chose on 2026-12-07; Fire
# Training Grounds shows its 3D view (Will, 2026-12-07).
SIGN_IN_EXAMPLES = (
    {'title': 'C P Boner Road', 'image': 'app/img/sign-in/cp-boner-road.jpg',
     'url': '/public/task/fe1a55e1-fe4b-417a-98fc-94d11cff2fde/map/',
     'embed': '/public/task/fe1a55e1-fe4b-417a-98fc-94d11cff2fde/iframe/map/',
     'label': 'Explore the map'},
    {'title': 'Fire Training Grounds', 'image': 'app/img/sign-in/fire-training-grounds-3d.jpg',
     'url': '/public/task/ba955119-eafc-4627-bba6-a91bb0bfa5a2/3d/',
     'embed': '/public/task/ba955119-eafc-4627-bba6-a91bb0bfa5a2/iframe/3d/',
     'label': 'Explore in 3D'},
)

# Plugins whose pages only superusers may open. Their menu entry is hidden from everyone
# else instead of leading to a 403.
SUPERUSER_ONLY_MENU_PLUGINS = ('embeddings',)


def help_url():
    return USER_GUIDE_URL or ABOUT_HELP_URL


def guide_page(slug):
    """A page of the user guide, or '' when no guide is set."""
    return USER_GUIDE_URL + slug + '/' if USER_GUIDE_URL else ''


def sign_in_page():
    """What the sign-in page links to (UX-53). Signed-out people cannot open the About page,
    so without a guide the page offers only the support address."""
    return {
        'support_email': SUPPORT_EMAIL,
        'account_url': TACC_ACCOUNT_URL,
        'guide_url': USER_GUIDE_URL,
        'getting_started_url': guide_page('getting-started'),
        'getting_help_url': guide_page('getting-help'),
        'examples': SIGN_IN_EXAMPLES,
    }


def can_see_processing_nodes(user):
    """The Processing Nodes menu and pages are for staff. Researchers still hold the
    `view_processingnode` permission, because the task wizard and the node API need it."""
    return bool(user and user.is_authenticated and user.is_staff)


def visible_main_menus(plugins, user):
    menus = []
    for plugin in plugins:
        if plugin.get_name() in SUPERUSER_ONLY_MENU_PLUGINS and not (user and user.is_superuser):
            continue
        menus.extend(plugin.main_menu())
    return menus
