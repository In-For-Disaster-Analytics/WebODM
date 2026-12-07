"""The sign-in page (fork, UX-53): what it says, where it links, and what it keeps from SEC-1."""
import os
import re
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.test import Client

from app import fork_nav
from app.models.oauth2 import TapisOAuth2Client
from .classes import BootTestCase

AUTHORIZE = '/api/oauth2/tapis/authorize/'


class SignInPageCase(BootTestCase):
    def setUp(self):
        self.client = Client()
        TapisOAuth2Client.objects.update(is_active=False)
        TapisOAuth2Client.objects.create(
            client_id='sign-in-client', client_secret='s', tenant_id='t',
            base_url='https://tacc.tapis.io', callback_url='https://webodm.example.com/cb',
            name='Sign-in client', description='', is_active=True,
        )

    def page(self, **params):
        res = self.client.get('/login/', params)
        self.assertEqual(res.status_code, 200)
        return res.content.decode()


class TestSignInPage(SignInPageCase):
    def test_says_what_the_service_is_and_offers_sign_in_with_tacc(self):
        body = self.page()
        self.assertIn('WebODM at TACC', body)
        self.assertIn('Lonestar6', body)
        self.assertIn('Sign in with TACC', body)
        self.assertIn('href="{}sign-in-client/?redirect_after=%2Fdashboard%2F"'.format(AUTHORIZE), body)
        self.assertIn('<title>Sign in - ', body)
        self.assertNotIn('Login with Tapis', body)

    def test_names_the_outputs(self):
        body = self.page()
        for output in ('Orthophoto', 'Elevation models', 'Textured 3D model', 'Point cloud'):
            self.assertIn(output, body)

    def test_says_what_is_needed_and_where_to_ask(self):
        body = self.page()
        self.assertIn('href="{}"'.format(fork_nav.TACC_ACCOUNT_URL), body)
        self.assertIn('href="mailto:{}"'.format(fork_nav.SUPPORT_EMAIL), body)
        self.assertIn('about collaborating', body)
        # Will, 2026-12-07: never send people to an allocation's owner from here
        for phrase in ('allocation owner', 'owner of an allocation', 'owner to add', 'BCS26030'):
            self.assertNotIn(phrase, body)

    def test_links_the_guide_and_help(self):
        body = self.page()
        self.assertIn('href="{}"'.format(fork_nav.USER_GUIDE_URL), body)
        self.assertIn('href="{}getting-started/"'.format(fork_nav.USER_GUIDE_URL), body)
        self.assertIn('href="{}getting-help/"'.format(fork_nav.USER_GUIDE_URL), body)

    def test_without_a_guide_it_offers_only_the_support_address(self):
        with mock.patch.object(fork_nav, 'USER_GUIDE_URL', ''):
            body = self.page()
        self.assertNotIn('getting-started/', body)
        self.assertNotIn('getting-help/', body)
        self.assertNotIn('User guide', body)
        self.assertIn('href="mailto:{}"'.format(fork_nav.SUPPORT_EMAIL), body)

    def test_has_no_examples_section_when_none_are_set(self):
        with mock.patch.object(fork_nav, 'SIGN_IN_EXAMPLES', ()):
            body = self.page()
        self.assertNotIn('fork-signin-examples', body)

    def test_shows_each_example_with_its_public_map(self):
        examples = ({'title': 'Example site', 'image': 'app/img/sign-in/example.jpg',
                     'url': '/public/task/abc/map/'},)
        with mock.patch.object(fork_nav, 'SIGN_IN_EXAMPLES', examples):
            body = self.page()
        self.assertIn('fork-signin-examples', body)
        self.assertIn('href="/public/task/abc/map/"', body)
        self.assertIn('src="/static/app/img/sign-in/example.jpg"', body)
        self.assertIn('Example site', body)

    def test_every_configured_example_has_its_image_and_a_public_map(self):
        for example in fork_nav.SIGN_IN_EXAMPLES:
            self.assertTrue(os.path.isfile(os.path.join(settings.BASE_DIR, 'app', 'static', example['image'])), example)
            self.assertRegex(example['url'], r'^/public/task/[0-9a-f-]{36}/map/$')
            self.assertTrue(example['title'])

    def test_a_signed_in_user_goes_to_the_dashboard(self):
        self.client.force_login(User.objects.get(username='testuser'))
        res = self.client.get('/login/')
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res['Location'], '/dashboard/')


class TestSignInPageErrors(SignInPageCase):
    def test_without_a_sign_in_client_it_says_so_and_offers_no_button(self):
        TapisOAuth2Client.objects.update(is_active=False)
        body = self.page()
        self.assertIn('No Tapis OAuth2 clients configured', body)
        self.assertNotIn(AUTHORIZE, body)
        self.assertNotIn('Sign in with TACC', body)

    def test_an_error_parameter_is_shown_as_text(self):
        body = self.page(error='<script>alert(1)</script>')
        self.assertNotIn('<script>alert(1)</script>', body)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', body)

    def test_oauth_errors_from_the_url_are_added_as_text_only(self):
        # SEC-1: the script that shows oauth_error must never parse the URL as HTML.
        body = self.page()
        script = re.search(r"<script>\s*\$\(function\(\) \{\s*// Show any OAuth2 errors.*?</script>", body, re.S)
        self.assertIsNotNone(script)
        script = script.group(0)
        self.assertIn('createTextNode(error)', script)
        self.assertIn('.text(errorDesc)', script)
        for unsafe in ('.html(', 'innerHTML', "$('<div class=\"alert alert-danger\">' +"):
            self.assertNotIn(unsafe, script)
