import logging

from django import template

from app.models.theme import Theme
from app.theme_contrast import normalize_hex

register = template.Library()
logger = logging.getLogger('app.logger')


def _model_default(field):
    return normalize_hex(Theme._meta.get_field(field).default)


@register.simple_tag(takes_context=True)
def wo_theme_color(context, field):
    """Return a Theme colour as '#rrggbb' for the --wo-* token block (UX-49).

    An invalid stored value gives that field's model default. A missing SETTINGS or theme
    gives the model default and a logged warning. It never raises for these cases.
    """
    try:
        value = getattr(context['SETTINGS'].theme, field)
    except Exception as e:
        logger.warning("Cannot load the theme for wo_theme_color('%s'): %s", field, e)
        return _model_default(field)

    return normalize_hex(value) or _model_default(field)
