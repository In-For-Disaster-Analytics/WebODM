"""The Theme-derived --wo-* token block reaches every page that extends base.html (fork, UX-49)."""
import re

from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.cache.utils import make_template_fragment_key
from django.template.loader import render_to_string
from django.test import Client, RequestFactory

from app.contexts.settings import load as load_settings
from app.models import Project, Task
from app.tests.classes import BootTestCase

TOKENS = ['text', 'bg', 'btn-primary', 'header-bg', 'header-text', 'border', 'panel',
          'notice-success', 'notice-failed', 'dialog-warning']


def declared(body):
    return dict(re.findall(r'--wo-([a-z-]+):\s*(#[0-9a-f]{6});', body))


class TestThemeTokenRender(BootTestCase):
    def setUp(self):
        self.client = Client()

    def assertTokenBlock(self, body):
        found = declared(body)
        self.assertEqual(sorted(found), sorted(TOKENS))
        return found

    def test_the_head_preloads_roboto_and_versions_the_fork_assets(self):
        body = render_to_string('500.html')
        self.assertRegex(body, r'<link rel="preload" href="[^"]*Roboto-normal-400-latin\.woff2\?v=r3" as="font"')
        self.assertRegex(body, r'href="[^"]*fonts/Roboto\.css\?v=r3"')
        self.assertRegex(body, r'href="[^"]*css/fork\.css\?v=r5"')

    def test_the_login_page_has_the_block(self):
        request = RequestFactory().get('/login/')
        request.user = User.objects.get(username='testuser')
        body = render_to_string('registration/login.html', {'form': AuthenticationForm()}, request=request)
        self.assertTokenBlock(body)

    def test_a_public_iframe_map_has_the_block(self):
        owner = User.objects.get(username='testuser')
        task = Task.objects.create(project=Project.objects.get(owner=owner), name='Public task', public=True)
        res = self.client.get('/public/task/{}/iframe/map/'.format(task.id))
        self.assertEqual(res.status_code, 200)
        self.assertTokenBlock(res.content.decode())

    def test_a_staff_page_has_the_block_with_the_theme_values(self):
        self.client.force_login(User.objects.get(username='testsuperuser'))
        res = self.client.get('/dashboard/', follow=True)
        found = self.assertTokenBlock(res.content.decode())
        theme = load_settings()['SETTINGS'].theme
        self.assertEqual(found['header-bg'], theme.header_background.lower())
        self.assertEqual(found['text'], theme.primary.lower())

    def test_the_500_page_has_the_block_without_settings(self):
        # render_to_string without a request has no SETTINGS: the tokens are the model defaults.
        found = self.assertTokenBlock(render_to_string('500.html'))
        self.assertEqual(found['header-bg'], '#3498db')
        self.assertEqual(found['text'], '#2c3e50')

    def test_the_block_is_not_in_the_theme_css_cache(self):
        key = make_template_fragment_key('theme_css')
        cache.delete(key)
        render_to_string('500.html')  # no SETTINGS: the context-failure fallback path
        cached = cache.get(key)
        self.assertIsNotNone(cached)
        self.assertNotIn('--wo-', cached)
        cache.delete(key)
