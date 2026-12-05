"""Settings and translatable text that the workspace page hands to workspace.js."""

from django.conf import settings
from django.utils.translation import gettext, gettext_noop

# Raster tile sources for the external reference map. {z}, {x} and {y} are filled in by
# the browser. Override the whole list with WO_GUIDED_GCP_BASEMAPS (a list of dicts with
# the same keys) to use another provider or an internal tile server.
DEFAULT_BASEMAPS = [
    {
        'id': 'esri',
        'name': 'Esri Satellite',
        'tile_url': 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
        'attribution': 'Imagery © Esri and its data providers.',
    },
    {
        'id': 'osm',
        'name': 'OpenStreetMap',
        'tile_url': 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
        'attribution': 'Map data © OpenStreetMap contributors.',
        'attribution_url': 'https://www.openstreetmap.org/copyright',
    },
]

# Strings that workspace.js builds at run time. gettext_noop marks them for extraction;
# the page translates them into the active language and the script looks them up by their
# English text (an untranslated string simply shows as written).
JS_STRINGS = tuple(gettext_noop(text) for text in (
    'Map positions are approximate.',
    'Loading external tiles…',
    'Zoom the map in to narrow the list.',
    'Source task',
    'This task is a copy that Guided GCPs made. The points and marks you drew live on the source task:',
    'The GCP file was applied to a copy:',
    'Not submitted yet',
    'Queued',
    'Running',
    'Failed',
    'Completed',
    'Canceled',
    'Working',
    'View its map',
    'Open the dashboard',
    'Apply again (new copy)',
    'Restart that task',
    'Apply this GCP file to a new copy of the task? The failed copy stays where it is. This does not start processing.',
    'Restart the applied copy now? It uses compute time.',
    'Applied copy restarted. Check its progress on the dashboard.',
    'The server could not complete that request.',
    'Open the new task',
))


def basemaps():
    configured = getattr(settings, 'WO_GUIDED_GCP_BASEMAPS', None)
    return list(configured) if configured else DEFAULT_BASEMAPS


def workspace_config():
    return {
        'basemaps': basemaps(),
        'text': {text: gettext(text) for text in JS_STRINGS},
    }
