from django import template

from app import fork_nav

# Fork (UX-24, nav-2, nav-7): template access to app/fork_nav.py.
register = template.Library()


@register.simple_tag
def fork_help_url():
    return fork_nav.help_url()


@register.simple_tag
def fork_hpc_access_url():
    return fork_nav.HPC_ACCESS_URL


@register.simple_tag(takes_context=True)
def fork_can_see_processing_nodes(context):
    return fork_nav.can_see_processing_nodes(context['request'].user)


@register.simple_tag
def fork_about():
    return {
        'support_email': fork_nav.SUPPORT_EMAIL,
        'source_url': fork_nav.FORK_SOURCE_URL,
        'guide_url': fork_nav.USER_GUIDE_URL,
    }


@register.simple_tag
def fork_sign_in():
    # Fork (UX-53): the links and examples on the sign-in page.
    return fork_nav.sign_in_page()
