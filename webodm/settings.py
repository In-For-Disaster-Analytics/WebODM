import os, sys, json, re

import datetime

from django.contrib.messages import constants as messages

# psycopg2>=2.9 (bumped for embeddingsdb, requirements.txt) passes a
# timedelta to tzinfo_factory instead of an int, so Django 2.2's own
# utc_tzinfo_factory (offset != 0 -- always true for timedelta(0)) raises
# "AssertionError: database connection isn't set to UTC" on every query
# once USE_TZ=True, breaking the whole app, not just one connection.
# Django never fixed this on the 2.2 branch (wontfix, extended-support
# only -- https://code.djangoproject.com/ticket/32856); this is the same
# monkeypatch other 2.2-era projects (e.g. readthedocs.org) apply.
import datetime as _datetime
from django.utils.timezone import utc as _utc
from django.db.backends.postgresql import base as _pg_base


def _utc_tzinfo_factory(offset):
    if offset != _datetime.timedelta(0):
        raise AssertionError("database connection isn't set to UTC")
    return _utc


_pg_base.utc_tzinfo_factory = _utc_tzinfo_factory

# Build paths inside the project like this: os.path.join(BASE_DIR, ...)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# For best practices
# See https://docs.djangoproject.com/en/1.10/howto/deployment/checklist/

try:
    from .secret_key import SECRET_KEY
except ImportError:
    if os.environ.get("WO_SECRET_KEY", "") != "":
        SECRET_KEY = os.environ.get("WO_SECRET_KEY")
    else:
        # This will be executed the first time Django runs
        # It generates a secret_key.py file that contains the SECRET_KEY
        from django.utils.crypto import get_random_string

        current_dir = os.path.abspath(os.path.dirname(__file__))
        chars = 'abcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*(-_=+)'
        secret = get_random_string(50, chars)
        with open(os.path.join(current_dir, 'secret_key.py'), 'w') as f:
            f.write("SECRET_KEY='{}'".format(secret))
        SECRET_KEY=secret

        print("Generated secret key")

with open(os.path.join(BASE_DIR, 'package.json')) as package_file:
    data = json.load(package_file)
    VERSION = data['version']

TESTING = sys.argv[1:2] == ['test']
FLUSHING = sys.argv[1:2] == ['flush']
MIGRATING = sys.argv[1:2] == ['migrate']
WORKER_RUNNING = sys.argv[2:3] == ["worker"]

# SECURITY WARNING: don't run with debug turned on a public facing server!
DEBUG = os.environ.get('WO_DEBUG', 'YES') == 'YES' or TESTING
DEV = os.environ.get('WO_DEV', 'NO') == 'YES' and not TESTING
DEV_WATCH_PLUGINS = DEV and os.environ.get('WO_DEV_WATCH_PLUGINS', 'NO') == 'YES'
LOCAL_DEV_SKIP_AUTH = DEBUG and os.environ.get('WO_LOCAL_DEV_SKIP_AUTH', 'NO') == 'YES'
LOCAL_DEV_USER = os.environ.get('WO_LOCAL_DEV_USER', 'localdev')
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = os.environ.get('WO_SSL', 'NO') == 'YES'
INTERNAL_IPS = ['127.0.0.1']

# Fork (UX-14, SEC-10): the host names WebODM answers to, comma-separated in
# WO_ALLOWED_HOSTS (production: webodm.tacc.utexas.edu,localhost,127.0.0.1). Unset means
# any host, as upstream, so local stacks keep working.
ALLOWED_HOSTS = [h.strip() for h in os.environ.get('WO_ALLOWED_HOSTS', '').split(',') if h.strip()] or ['*']

# Branding
APP_NAME = "WebODM"
APP_DEFAULT_LOGO = os.path.join('app', 'static', 'app', 'img', 'logo512.png')

# In single user mode, a default admin account is created and automatically
# used so that no login windows are displayed
SINGLE_USER_MODE = False

# Enable a mechanism to override DNS resolution
# in cases where the machine might have a misconfigured DNS
DNS_RESOLUTION_FALLBACK = None # ['8.8.8.8', '1.1.1.1'] # Google, Cloudflare

# URL to redirect to if there are no processing nodes when visiting the dashboard
PROCESSING_NODES_ONBOARDING = None

# Enable the /api/users endpoint which is used for autocompleting
# usernames when handling project permissions. This can be disabled
# for security reasons if you don't want to let authenticated users
# retrieve the user list. 
ENABLE_USERS_API = True

# Enable desktop mode. In desktop mode some styling changes
# are applied to make the application look nicer on desktop
# as well as disabling certain features (e.g. sharing)
DESKTOP_MODE = False

# Default CSS to add to theme
DEFAULT_THEME_CSS = ''

# Plugins never to load
PLUGINS_BLACKLIST = [
    #'measure',
]

# Serve media static files URLs even in production
FORCE_MEDIA_STATICFILES = False

# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.gis',
    'django_filters',
    'guardian',
    'rest_framework',
    'rest_framework_nested',
    'drf_yasg',
    'webpack_loader',
    'corsheaders',
    'colorfield',
    'imagekit',
    'codemirror2',
    'app',
    'nodeodm',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.locale.LocaleMiddleware',
]

if LOCAL_DEV_SKIP_AUTH:
    MIDDLEWARE.insert(
        MIDDLEWARE.index('django.contrib.auth.middleware.AuthenticationMiddleware') + 1,
        'app.localdev.LocalDevLoginMiddleware',
    )

ROOT_URLCONF = 'webodm.urls'

WSGI_APPLICATION = 'webodm.wsgi.application'


# Database
# https://docs.djangoproject.com/en/1.10/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': os.environ.get('WO_DATABASE_ENGINE', 'django.contrib.gis.db.backends.postgis'),
        'NAME': os.environ.get('WO_DATABASE_NAME', 'webodm_dev'),
        'USER': os.environ.get('WO_DATABASE_USER', 'postgres'),
        'PASSWORD': os.environ.get('WO_DATABASE_PASSWORD', 'postgres'),
        'HOST': os.environ.get('WO_DATABASE_HOST', 'db'),
        'PORT': os.environ.get('WO_DATABASE_PORT', '5432'),
    }
}


# Password validation
# https://docs.djangoproject.com/en/1.10/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
   {
       'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
   },
   {
       'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
   },
   {
       'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
   },
   {
       'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
   },
]

# Hook guardian - Tapis OAuth2 only
AUTHENTICATION_BACKENDS = (
    'guardian.backends.ObjectPermissionBackend',
    'app.auth.tapis_oauth2.TapisOAuth2Backend',
)

# Internationalization
# https://docs.djangoproject.com/en/1.10/topics/i18n/

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Etc/UTC'
USE_I18N = True
USE_L10N = True
USE_TZ = True

LOCALE_PATHS = [
    os.path.join(BASE_DIR, 'locale')
]

# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/1.10/howto/static-files/

STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'build', 'static')
STATICFILES_DIRS = [
    os.path.join(BASE_DIR, 'app', 'static'),
]
STATICFILES_FINDERS = [
    'django.contrib.staticfiles.finders.FileSystemFinder',
    'django.contrib.staticfiles.finders.AppDirectoriesFinder',
]

# File Uploads
FILE_UPLOAD_MAX_MEMORY_SIZE = 104857600  # 100 MB (increased for drone images)
DATA_UPLOAD_MAX_MEMORY_SIZE = 104857600   # 100 MB (increased for drone images)  
DATA_UPLOAD_MAX_NUMBER_FIELDS = None

FILE_UPLOAD_HANDLERS = [
    'django.core.files.uploadhandler.MemoryFileUploadHandler',
    'app.uploadhandler.TemporaryFileUploadHandler', # Ours doesn't keep file descriptors open by default
]

# Webpack
WEBPACK_LOADER = {
    'DEFAULT': {
        'BUNDLE_DIR_NAME': 'app/bundles/',
        'STATS_FILE': os.path.join(BASE_DIR, 'webpack-stats.json'),
    }
}


# Logging
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '%(levelname)s %(asctime)s %(module)s %(process)d %(thread)d %(message)s'
        },
        'simple': {
            'format': '%(levelname)s %(message)s'
        },
    },
    'filters': {
        'require_debug_true': {
            '()': 'django.utils.log.RequireDebugTrue',
        },
    },
    'handlers': {
        'console': {
            'level': 'INFO',
            # 'filters': ['require_debug_true'],
            'class': 'logging.StreamHandler',
            'formatter': 'simple'
        }
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'propagate': True,
            'level': 'WARNING',
        },
        'app.logger': {
            'handlers': ['console'],
            'level': 'INFO',
        },
        'apscheduler.executors.default': {
            'handlers': ['console'],
            'level': 'WARNING',
        }
    }
}


# Auth
LOGIN_REDIRECT_URL = '/dashboard/'
LOGIN_URL = '/login/'

# CORS (very relaxed settings, users might want to change this in production)
CORS_ORIGIN_ALLOW_ALL = True
CORS_ALLOW_CREDENTIALS = True
SESSION_COOKIE_SAMESITE = None

# Fork (UX-09, SEC-6): no other site may read responses with a signed-in user's cookie.
# Cross-origin callers are listed in WO_CORS_ALLOWED_ORIGINS (comma-separated
# scheme://host[:port], empty by default) and authenticate with a token, never the
# session cookie. local_settings.py and settings_override.py can still change these.
CORS_ORIGIN_ALLOW_ALL = False
CORS_ORIGIN_WHITELIST = [o.strip().rstrip('/') for o in os.environ.get('WO_CORS_ALLOWED_ORIGINS', '').split(',') if o.strip()]
CORS_ALLOW_CREDENTIALS = False
SESSION_COOKIE_SAMESITE = 'Lax'

# File uploads
MEDIA_ROOT = os.path.join(BASE_DIR, 'app', 'media')
if TESTING:
    MEDIA_ROOT = os.path.join(BASE_DIR, 'app', 'media_test')
MEDIA_TMP = os.path.join(MEDIA_ROOT, 'tmp')
MEDIA_CACHE = os.path.join(MEDIA_ROOT, 'CACHE')
MEDIA_GRIDS = os.path.join(MEDIA_ROOT, 'grids')

# Optional shared volume path (exposed to processing nodes)
SHARED_VOLUME_ROOT = os.environ.get('WO_SHARED_VOLUME_ROOT', '').strip()
if SHARED_VOLUME_ROOT:
    SHARED_VOLUME_ROOT = os.path.normpath(os.path.abspath(SHARED_VOLUME_ROOT))

FILE_UPLOAD_TEMP_DIR = MEDIA_TMP

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            os.path.join(BASE_DIR, 'app', 'templates'),
            os.path.join(BASE_DIR, 'app', 'templates', 'app'),
            BASE_DIR,
            MEDIA_ROOT,
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'app.contexts.settings.load',
                'app.contexts.tapis.tapis_oauth2_context',
            ],
        },
    },
]

# Store flash messages in cookies
MESSAGE_STORAGE = 'django.contrib.messages.storage.cookie.CookieStorage'
MESSAGE_TAGS = {
    messages.ERROR: 'danger' # Bootstrap 3 compatibility
}

# REST setup
# Use Django's standard django.contrib.auth permissions (no anonymous usage)
DEFAULT_AUTHENTICATION_CLASSES = (
  'rest_framework.authentication.SessionAuthentication',
  'rest_framework.authentication.BasicAuthentication',
  'rest_framework_jwt.authentication.JSONWebTokenAuthentication',
  'app.api.authentication.JSONWebTokenAuthenticationQS',
)

if LOCAL_DEV_SKIP_AUTH:
  DEFAULT_AUTHENTICATION_CLASSES = (
    'app.api.authentication.LocalDevAuthentication',
  ) + DEFAULT_AUTHENTICATION_CLASSES

REST_FRAMEWORK = {
  'DEFAULT_PERMISSION_CLASSES': [
    'rest_framework.permissions.DjangoObjectPermissions',
  ],
  'DEFAULT_FILTER_BACKENDS': [
    'rest_framework_guardian.filters.ObjectPermissionsFilter',
    'django_filters.rest_framework.DjangoFilterBackend',
    'rest_framework.filters.OrderingFilter',
  ],
  'DEFAULT_AUTHENTICATION_CLASSES': DEFAULT_AUTHENTICATION_CLASSES,
  'DEFAULT_THROTTLE_RATES': {
    # Per-user limits for the Tapis HPC access check / credential creation endpoint
    'hpc_access_get': '10/min',
    'hpc_access_post': '3/min',
  },
  'PAGE_SIZE': 10,
  'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
}

# Fork (UX-09): rate limits identify signed-out callers by address. Unless DRF knows
# how many proxies append to X-Forwarded-For, it uses the whole header, which the
# caller can change on every request. WO_NUM_PROXIES is that number: 1 for WebODM's
# own nginx (the default), 2 behind a host nginx as on webodm.tacc.utexas.edu. Too
# low is safe (signed-out callers then share one limit); too high trusts the caller.
REST_FRAMEWORK['NUM_PROXIES'] = int(os.environ.get('WO_NUM_PROXIES') or 1)

# Project list: "failed" task counts and the "active work" filter only include
# failed tasks created within this many days (Task has no failure timestamp)
PROJECT_LIST_FAILED_WINDOW_DAYS = 7

JWT_AUTH = {
    'JWT_EXPIRATION_DELTA': datetime.timedelta(hours=6),
    'JWT_ALLOW_REFRESH': True,
}

# Celery
CELERY_BROKER_URL = os.environ.get('WO_BROKER', 'redis://localhost')
CELERY_RESULT_BACKEND = os.environ.get('WO_BROKER', 'redis://localhost')

CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_ACCEPT_CONTENT = ['json']
CELERY_INCLUDE=['worker.tasks', 'app.plugins.worker']
CELERY_WORKER_REDIRECT_STDOUTS = False
CELERY_WORKER_HIJACK_ROOT_LOGGER = False

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": os.environ.get('WO_BROKER', 'redis://localhost'),
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
        }
    }
}
if DEBUG and not TESTING:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.dummy.DummyCache',
        }
    }

# Number of minutes a processing node hasn't been seen 
# before it should be considered offline
NODE_OFFLINE_MINUTES = 5

# When turned on, updates nodes information only when necessary
# and assumes that all nodes are always online, avoiding polling
NODE_OPTIMISTIC_MODE = False

# URL to external auth endpoint - DISABLED for Tapis-only auth
EXTERNAL_AUTH_ENDPOINT = ''

# Tapis OAuth2 Configuration
TAPIS_BASE_URL = os.environ.get('WO_TAPIS_BASE_URL', '')
TAPIS_TENANT_ID = os.environ.get('WO_TAPIS_TENANT_ID', '')
_force_expiration = os.environ.get('WO_TAPIS_FORCE_TOKEN_EXPIRATION_SECONDS')
if _force_expiration:
    try:
        TAPIS_FORCE_TOKEN_EXPIRATION_SECONDS = int(_force_expiration)
    except (TypeError, ValueError):
        TAPIS_FORCE_TOKEN_EXPIRATION_SECONDS = None
else:
    TAPIS_FORCE_TOKEN_EXPIRATION_SECONDS = None

# Tapis execution system that ClusterODX submits jobs to (must equal ClusterODX's
# system.executionSystemId). WebODM checks, and on request creates, the per-user
# TMS credential on this system so first job submissions do not fail with
# SYSTEMS_MISSING_CREDENTIALS.
TAPIS_EXEC_SYSTEM_ID = (os.environ.get('WO_TAPIS_EXEC_SYSTEM_ID', 'ls6') or 'ls6').strip()
if not re.match(r'^[A-Za-z0-9._-]+$', TAPIS_EXEC_SYSTEM_ID):
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured("WO_TAPIS_EXEC_SYSTEM_ID must match ^[A-Za-z0-9._-]+$ (got %r)" % TAPIS_EXEC_SYSTEM_ID)
# Every Tapis system the user needs a TMS credential on for a job to run. Tapis acts as the
# user on each: ls6 runs the job, cloud.data holds the NodeODX app zip it stages from. A
# user with a credential on ls6 only passes a single-system check and then fails at
# STAGING_JOB with JOBS_TRANSFER_INCOMPLETE. The execution system is always included.
TAPIS_REQUIRED_SYSTEMS = []
for _system_id in [TAPIS_EXEC_SYSTEM_ID] + [s.strip() for s in os.environ.get('WO_TAPIS_REQUIRED_SYSTEMS', 'cloud.data').split(',')]:
    if not _system_id or _system_id in TAPIS_REQUIRED_SYSTEMS:
        continue
    if not re.match(r'^[A-Za-z0-9._-]+$', _system_id):
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured("WO_TAPIS_REQUIRED_SYSTEMS entries must match ^[A-Za-z0-9._-]+$ (got %r)" % _system_id)
    TAPIS_REQUIRED_SYSTEMS.append(_system_id)
# Seconds to cache a positive ("ready") credential check per user and system.
try:
    TAPIS_CREDENTIAL_CACHE_SECONDS = int(os.environ.get('WO_TAPIS_CREDENTIAL_CACHE_SECONDS', '600') or 600)
except (TypeError, ValueError):
    TAPIS_CREDENTIAL_CACHE_SECONDS = 600
# Guided new-task wizard (goal -> compute plan -> review) for Tapis-backed processing
# nodes. Off by default; the legacy one-page form is used when off.
UI_TASK_WIZARD = str(os.environ.get('WO_UI_TASK_WIZARD', 'NO')).strip().upper() in ('YES', 'TRUE', '1', 'ON')
# Number of parallel connections for uploading/downloading to/from processing nodes
NODE_CONNECTIONS = 6

# OpenID Connect (OIDC) authentication
OIDC_AUTH_PROVIDERS = []

# OpenID Connect (IODC) list of authorized e-mails
# when set, rejects any user who's email does not match an entry (domain-wide matches supported)
# e.g. ["@myorg.com", "exactuser@otherorg.com"]
OIDC_AUTH_EMAILS = None

# When turned on, updates the user's profile information in WebODM from OIDC profile data
# Will additionally request the "profile" OIDC scope
OIDC_UPDATE_PROFILE = False

# List any custom OIDC scopes needed for custom claims
OIDC_CUSTOM_SCOPES = []

# OIDC Claims to check for automatic group assignments
# List the names of the OIDC claims to check, the values returned in those claims should
# be the names of the groups to be assigned
OIDC_GROUPS_CLAIMS = []

# Create any groups returned in the claims listed in OIDC_GROUPS_CLAIMS that don't exist
OIDC_CREATE_GROUPS = False

# List any manually managed groups other than 'Default' that you don't want OIDC users removed from
OIDC_IGNORE_GROUPS = []

# Enable cluster mode for this instance by setting an integer ID >= 1
CLUSTER_ID = None

# Set the Cluster URL pattern common to all servers in the cluster
# e.g. https://mycluster%s.mydomain
CLUSTER_URL = ''

# Optional link to a ClusterODM instance (used by UI for superusers)
CLUSTERODM_URL = os.environ.get('WO_CLUSTERODM_URL', '')

# Fork (UX-33): value sent in the X-ODX-Service header on server-side calls to the
# Tapis-backed processing node (ClusterODX). Empty means the header is not sent.
CLUSTERODX_SERVICE_SECRET = os.environ.get('WO_CLUSTERODX_SERVICE_SECRET', '').strip()

# TAS service account used to resolve TACC allocations for Tapis-backed processing.
TAS_URL = os.environ.get('WO_TAS_URL', os.environ.get('TAS_URL', ''))
TAS_SERVICE_USERNAME = os.environ.get('WO_TAS_SERVICE_USERNAME', os.environ.get('TAS_SERVICE_USERNAME', ''))
TAS_SERVICE_PASSWORD = os.environ.get('WO_TAS_SERVICE_PASSWORD', os.environ.get('TAS_SERVICE_PASSWORD', ''))
TAS_RESOURCE_FILTER = [
    item.strip() for item in os.environ.get(
        'WO_TAS_RESOURCE_FILTER',
        os.environ.get('TAS_RESOURCE_FILTER', 'LS6,Lonestar6,lonestar6,Stampede3')
    ).split(',') if item.strip()
]
TAS_DEFAULT_ALLOCATION = os.environ.get(
    'WO_TAS_DEFAULT_ALLOCATION',
    os.environ.get('TAS_DEFAULT_ALLOCATION', 'BCS26030')
)

# Allocation-based access control.
# Comma-separated list of TAS charge codes that are allowed to create projects,
# upload imagery, and run processing jobs. Leave empty to disable the gate
# (any authenticated user is allowed). Superusers always bypass the gate.
TAS_REQUIRED_ALLOCATIONS = [
    item.strip() for item in os.environ.get(
        'WO_TAS_REQUIRED_ALLOCATIONS',
        os.environ.get('TAS_REQUIRED_ALLOCATIONS', '')
    ).split(',') if item.strip()
]
# How long (seconds) to cache a user's active allocation charge codes before
# re-querying TAS. Keeps chunked uploads from hammering the TAS service.
# Defaults to the sign-in (JWT) token lifetime so a user's allocation access
# is re-checked no later than when they have to re-authenticate. An empty or
# invalid value also falls back to the token lifetime.
_tas_alloc_cache = (os.environ.get('WO_TAS_ALLOCATION_CACHE_SECONDS')
                    or os.environ.get('TAS_ALLOCATION_CACHE_SECONDS') or '').strip()
try:
    TAS_ALLOCATION_CACHE_SECONDS = int(_tas_alloc_cache)
except ValueError:
    TAS_ALLOCATION_CACHE_SECONDS = int(JWT_AUTH['JWT_EXPIRATION_DELTA'].total_seconds())

# DSO Agent API — CKAN publishing via dso-agent-api + Tapis OAuth2
# Feature is inactive unless WO_DSO_AGENT_URL is set.
# Auth uses the logged-in user's stored Tapis OAuth2 token (TapisOAuth2Token).
WO_DSO_AGENT_URL = os.environ.get('WO_DSO_AGENT_URL', '')
# Externally reachable base URL for WebODM (used to build CKAN resource links).
WO_URL           = os.environ.get('WO_URL', 'http://localhost:8000')

# Fork (UX-35): task lifecycle on Tapis-backed processing nodes. The flag is off by default; the
# numbers are read with a fallback to their default when the value is not an integer.
WO_TASK_LIFECYCLE_V2 = str(os.environ.get('WO_TASK_LIFECYCLE_V2', 'NO')).strip().upper() in ('YES', 'TRUE', '1', 'ON')


def _task_lifecycle_int(name, default):
    try:
        value = int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


# Minutes after a cancel request before the task shows "could not confirm" (resends continue)
WO_TASK_CANCEL_BOUND_MINUTES = _task_lifecycle_int('WO_TASK_CANCEL_BOUND_MINUTES', 15)
# Attempts to create a task on the node, and the minimum seconds between two attempts
WO_TASK_CREATE_MAX_ATTEMPTS = _task_lifecycle_int('WO_TASK_CREATE_MAX_ATTEMPTS', 5)
WO_TASK_CREATE_RETRY_SECONDS = _task_lifecycle_int('WO_TASK_CREATE_RETRY_SECONDS', 60)
# Seconds a cached job status is kept for display
WO_TASK_STATUS_TTL_SECONDS = _task_lifecycle_int('WO_TASK_STATUS_TTL_SECONDS', 600)

# Guided GCPs plugin: camera-projected GCP suggestions. Validated against LS6 output on
# 2026-12-03 (coreplugins/guidedgcp/validation/README.md); set NO to fall back to EXIF ranking.
WO_GUIDED_GCP_PROJECTION_VALIDATED = os.environ.get('WO_GUIDED_GCP_PROJECTION_VALIDATED', 'YES') == 'YES'

# Label Studio integration (coreplugins/embeddings) — self-hosted Label Studio
# Pod, e.g. https://labelstudio.pods.portals.tapis.io (see label-studio-tapis-auth).
# Feature is inactive unless WO_LABEL_STUDIO_URL is set.
WO_LABEL_STUDIO_URL = os.environ.get('WO_LABEL_STUDIO_URL', '')
# Label Studio's OWN Personal Access Token (sent as `Authorization: Bearer`),
# generated once by an admin inside the Label Studio instance itself — NOT a
# Tapis JWT (see docs/design/2026-07-22-geospatial-embeddings-classification.md,
# Decision 32). Used only for label_studio_client.py's server-to-server API
# calls (project create/import/webhook-register); never sent to the browser.
WO_LABEL_STUDIO_API_TOKEN = os.environ.get('WO_LABEL_STUDIO_API_TOKEN', '')

# Server-wide key `.../labelstudio-webhook` derives a PER-PROJECT secret from
# (Decision 49, security-review finding: a single static instance-wide secret
# sent identically to every Label Studio project would let anyone who
# obtains it forge a call for a DIFFERENT project than their own). Never
# sent anywhere directly — LabelStudioWebhookView.post() and
# TaskLabelView.post() both derive the actual per-project header value from
# this via HMAC-SHA256(project_id), so this key itself never needs to be
# configured per-project. LabelStudioWebhookView must fail CLOSED (503) if
# this is unset — never let an empty/missing secret become a comparison
# target (see that view's own docstring).
WO_LABEL_STUDIO_WEBHOOK_SECRET = os.environ.get('WO_LABEL_STUDIO_WEBHOOK_SECRET', '')

# embeddingsdb — Postgres+PostGIS+pgvector Tapis Pod (coreplugins/embeddings),
# live as of 2026-07-23 (see docs/design/2026-07-22-geospatial-embeddings-classification.md,
# Decision 33). A SEPARATE Postgres instance from WebODM's own database
# (Decision 26 — zero WebODM-database schema changes); connected to only via
# coreplugins/embeddings/embeddings_client.py, using psycopg2 (already a
# WebODM dependency). Feature is inactive unless WO_EMBEDDINGS_DB_URL is set.
WO_EMBEDDINGS_DB_URL = os.environ.get('WO_EMBEDDINGS_DB_URL', '')

# model-train's Tapis Actor (coreplugins/embeddings) — genuinely registered
# (design spec Decision 37); not yet invoked from anywhere (queue_model_train()
# is still a stub -- no workspace/train endpoint exists yet).
WO_MODEL_ACTOR_ID = os.environ.get('WO_MODEL_ACTOR_ID', 'PrGMpgkVzENbp')  # model-train Actor

# embed-generate's Tapis App (coreplugins/embeddings) — Decision 45: moved off
# the Actor (Abaco) entirely. Live testing found Abaco's worker pool cannot
# provision for this workload's image size on this tenant (confirmed: both an
# ~11.4GB image with the Clay v1.5 checkpoint baked in, and a ~6.21GB image
# without it, failed identically -- zero workers ever provisioned). Runs as a
# real Tapis Job on TACC's ls6 instead (see embeddings-tapis-actors/ls6/,
# mirroring the working nodeodm-ls6 pattern) -- WO_EMBEDDINGS_ACTOR_ID is
# genuinely unused now and has been removed, not kept as a dead setting.
WO_EMBED_GENERATE_APP_ID = os.environ.get('WO_EMBED_GENERATE_APP_ID', 'embed-generate-ls6')
WO_EMBED_GENERATE_APP_VERSION = os.environ.get('WO_EMBED_GENERATE_APP_VERSION', '1.0.0')

# bug-005: fallback-only threshold. TaskEmbedStatusView primarily polls the
# real Tapis Job status (embeddings_client.get_embed_job_status); this idle
# timeout only kicks in when no job uuid is on record for a visit (it
# predates job-uuid tracking) or a Tapis status poll itself fails. Value is
# how long embed-status waits with no new tile_observations/embeddings
# activity before calling a run "timed_out" instead of "running" -- the ls6
# Tapis App itself caps a run at maxMinutes=60 (embeddings-tapis-actors/ls6/
# app.json), so 75 gives it that full wall-clock budget plus a buffer for
# ls6's own Slurm queue wait before the job even starts.
WO_EMBED_GENERATE_TIMEOUT_MINUTES = int(os.environ.get('WO_EMBED_GENERATE_TIMEOUT_MINUTES', '75'))

# Train on LS6 (OpenSplat via Tapis). Disabled unless WO_OPENSPLAT_ENABLED=YES and
# all four path settings are set. The staging root is where WebODM writes immutable
# per-run input snapshots (WO_OPENSPLAT_STAGING_LS6_ROOT is that same directory as
# seen from LS6); the output root is where the Tapis job archives its PLY
# (WO_OPENSPLAT_OUTPUT_ARCHIVE_ROOT is that directory as the archive system sees it).
OPENSPLAT_ENABLED = os.environ.get('WO_OPENSPLAT_ENABLED', 'NO').upper() in ('YES', 'TRUE', '1')
OPENSPLAT_APP_ID = os.environ.get('WO_OPENSPLAT_APP_ID', 'opensplat-ls6')
OPENSPLAT_APP_VERSION = os.environ.get('WO_OPENSPLAT_APP_VERSION', '0.2.0')
OPENSPLAT_ARCHIVE_SYSTEM_ID = os.environ.get('WO_OPENSPLAT_ARCHIVE_SYSTEM_ID', 'cloud.data')
OPENSPLAT_STAGING_ROOT = os.environ.get('WO_OPENSPLAT_STAGING_ROOT', '')
OPENSPLAT_STAGING_LS6_ROOT = os.environ.get('WO_OPENSPLAT_STAGING_LS6_ROOT', '')
OPENSPLAT_OUTPUT_ROOT = os.environ.get('WO_OPENSPLAT_OUTPUT_ROOT', '')
OPENSPLAT_OUTPUT_ARCHIVE_ROOT = os.environ.get('WO_OPENSPLAT_OUTPUT_ARCHIVE_ROOT', '')
OPENSPLAT_MAX_INPUT_BYTES = int(os.environ.get('WO_OPENSPLAT_MAX_INPUT_BYTES', str(10 * 1024 ** 3)))
OPENSPLAT_MAX_IMAGES = int(os.environ.get('WO_OPENSPLAT_MAX_IMAGES', '2000'))
OPENSPLAT_MAX_RESULT_BYTES = int(os.environ.get('WO_OPENSPLAT_MAX_RESULT_BYTES', str(8 * 1024 ** 3)))
OPENSPLAT_HTTP_TIMEOUT = int(os.environ.get('WO_OPENSPLAT_HTTP_TIMEOUT', '30'))

# URL to a page where a user can reset the password
RESET_PASSWORD_LINK = ''

# Additional HTML code to add at the bottom of pages
HTML_AFTER_BODY = ''

# Number of hours before tasks are automatically deleted
# from an account that is exceeding a disk quota
QUOTA_EXCEEDED_GRACE_PERIOD = 8

# URL to call when an account is about to have some of its tasks removed
QUOTA_EXCEEDED_NOTIFY_URL = None

# Maximum number of processing nodes to show in "Processing Nodes" menus/dropdowns
UI_MAX_PROCESSING_NODES = None

# Number of hours before partial tasks
# are removed (or None to disable)
CLEANUP_PARTIAL_TASKS = 72

# Number of hours before empty projects
# are removed for users that have zero quotas
CLEANUP_EMPTY_PROJECTS = None

# Maximum number of threads that a worker should use for processing
WORKERS_MAX_THREADS = 2

# Maximum number of seconds a worker task should take before being terminated
WORKERS_MAX_TIME_LIMIT = None

# Username to log-in automatically if the user is anonymous
# (e.g. for a demo or read-only site)
AUTO_LOGIN_USER = None

# Link to GCP docs
GCP_DOCS_LINK = "https://docs.webodm.org/ground-control-points/#gcp-file-format"

# Link to general docs
DOCS_LINK = "https://docs.webodm.org"

# Link to Splat docs
SPLAT_DOCS_LINK = "https://docs.webodm.org/gaussian-splats/#software"

# Link to task options docs (fork: the ODM options reference, UX-03)
TASK_OPTIONS_DOCS_LINK = "https://docs.opendronemap.org/arguments/"

# Whether to show deprecation messages
DEPRECATION_WARNINGS = True

# Whether to display onboarding instructions and 
# automatically create a first project on first login
DASHBOARD_ONBOARDING = True

if TESTING or FLUSHING:
    CELERY_TASK_ALWAYS_EAGER = True
    EXTERNAL_AUTH_ENDPOINT = 'http://0.0.0.0:5555/auth'

try:
    from .local_settings import *
except ImportError:
    pass

try:
    from .settings_override import *
except ImportError:
    pass

# NodeSplat via ClusterODX is opt-in; no production destination is assumed.
OPENSPLAT_BACKEND = os.environ.get('WO_OPENSPLAT_BACKEND', 'direct_tapis')
# Empty means: use CLUSTERODM_URL (the existing primary ClusterODM URL)
NODESPLAT_CLUSTER_URL = os.environ.get('WO_NODESPLAT_CLUSTER_URL', '')
NODESPLAT_PROFILE = os.environ.get('WO_NODESPLAT_PROFILE', 'nodesplat-v1')
NODESPLAT_AUDIENCE = os.environ.get('WO_NODESPLAT_AUDIENCE', '')
NODESPLAT_GRANT_KEY_ID = os.environ.get('WO_NODESPLAT_GRANT_KEY_ID', '')
NODESPLAT_GRANT_SECRET = os.environ.get('WO_NODESPLAT_GRANT_SECRET', '')

# Terrain under the point cloud (app/terrain.py). Empty WO_STAC_API_URL disables the
# feature: the endpoint answers 404 and the viewer hides its button. The production value
# is https://stacapi.pods.portals.tapis.io/api/v1.
STAC_API_URL = os.environ.get('WO_STAC_API_URL', '').rstrip('/')
TERRAIN_COLLECTIONS = os.environ.get('WO_TERRAIN_COLLECTIONS', 'auto')   # 'auto' = keyword dso:terrain-dem
TERRAIN_MAX_GRID = int(os.environ.get('WO_TERRAIN_MAX_GRID', '512'))      # cells on the longer side
TERRAIN_BUFFER = float(os.environ.get('WO_TERRAIN_BUFFER', '0.25'))       # fraction of the cloud's longer side
TERRAIN_MAX_AREA_KM2 = float(os.environ.get('WO_TERRAIN_MAX_AREA_KM2', '100'))
TERRAIN_MAX_CONCURRENT_BUILDS = int(os.environ.get('WO_TERRAIN_MAX_CONCURRENT_BUILDS', '1'))
TERRAIN_BUILD_TIME_LIMIT = int(os.environ.get('WO_TERRAIN_BUILD_TIME_LIMIT', '600'))   # seconds
TERRAIN_ERROR_TTL = int(os.environ.get('WO_TERRAIN_ERROR_TTL', '300'))                # seconds a failure is cached
# Directory holding the geoid grid (us_noaa_g2018u0.tif). pyproj ignores PROJ_DATA, so
# the directory is appended to its search path at build time.
TERRAIN_GEOID_DIR = os.environ.get('WO_TERRAIN_GEOID_DIR', '/usr/share/proj')
# Constant geoid separation in metres for deployments without the grid; unset = fail closed.
TERRAIN_GEOID_SHIFT = os.environ.get('WO_TERRAIN_GEOID_SHIFT', '') or None
