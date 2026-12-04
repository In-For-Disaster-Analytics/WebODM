from django import template
from app.plugins import get_active_plugins
from app.fork_nav import visible_main_menus
import itertools

register = template.Library()

@register.simple_tag(takes_context=False)
def get_plugins_js_includes():
    # Flatten all urls for all plugins
    js_urls = list(itertools.chain(*[plugin.get_include_js_urls() for plugin in get_active_plugins()]))
    return "\n".join(map(lambda url: "<script src='{}'></script>".format(url), js_urls))

@register.simple_tag(takes_context=False)
def get_plugins_css_includes():
    # Flatten all urls for all plugins
    css_urls = list(itertools.chain(*[plugin.get_include_css_urls() for plugin in get_active_plugins()]))
    return "\n".join(map(lambda url: "<link href='{}' rel='stylesheet' type='text/css'>".format(url), css_urls))

@register.simple_tag(takes_context=True)
def get_plugins_main_menus(context):
    # Fork (UX-24, nav-2): the menu depends on who is asking (was: flatten every plugin's menu)
    return visible_main_menus(get_active_plugins(), context['request'].user)
