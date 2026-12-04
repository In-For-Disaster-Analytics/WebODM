from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.test import Client, RequestFactory
from django.utils import timezone

from app.api.tapis_oauth2 import TapisOAuth2CallbackView
from app.auth.redirects import safe_redirect_target
from app.auth.tapis_oauth2 import TapisOAuth2Backend
from app.models.oauth2 import TapisOAuth2Client, TapisOAuth2State
from .classes import BootTestCase

AUTHORIZE = '/api/oauth2/tapis/authorize/test-client/'


class TestSafeRedirectTarget(BootTestCase):
    def target(self, url):
        return safe_redirect_target(RequestFactory().get('/'), url)

    def test_keeps_paths_on_this_site(self):
        self.assertEqual(self.target('/project/3/task/abc/'), '/project/3/task/abc/')
        self.assertEqual(self.target('/dashboard/?a=1&b=2'), '/dashboard/?a=1&b=2')

    def test_keeps_absolute_urls_on_this_host(self):
        self.assertEqual(self.target('http://testserver/map/project/1/'), 'http://testserver/map/project/1/')

    def test_replaces_other_sites_and_schemes(self):
        for url in ('https://example.org/', '//example.org/x', '/\\example.org', 'javascript:alert(1)',
                    'http://testserver.example.org/', '', None):
            self.assertEqual(self.target(url), '/dashboard/', url)


class TestLoginRedirects(BootTestCase):
    def setUp(self):
        self.client = Client()
        TapisOAuth2Client.objects.update(is_active=False)
        self.oauth_client = TapisOAuth2Client.objects.create(
            client_id='test-client',
            client_secret='test-secret',
            tenant_id='test-tenant',
            base_url='https://tacc.tapis.io',
            callback_url='https://webodm.example.com/api/oauth2/tapis/callback',
            name='Test Client',
            description='Test Client',
            is_active=True,
        )

    def stored_target(self, redirect_after):
        self.client.get(AUTHORIZE, {'redirect_after': redirect_after})
        return TapisOAuth2State.objects.order_by('-created_at', '-id').first().redirect_after_auth

    def test_authorize_stores_only_targets_on_this_site(self):
        self.assertEqual(self.stored_target('https://example.org/phish'), '/dashboard/')
        self.assertEqual(self.stored_target('//example.org/phish'), '/dashboard/')
        self.assertEqual(self.stored_target('/project/1/task/abc/'), '/project/1/task/abc/')

    def test_login_redirect_validates_and_encodes_next(self):
        res = self.client.get('/auth/tapis/', {'next': 'https://example.org/'})
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res['Location'], AUTHORIZE + '?redirect_after=%2Fdashboard%2F')

        res = self.client.get('/auth/tapis/', {'next': '/project/1/?a=1&client_id=other'})
        self.assertEqual(res['Location'], AUTHORIZE + '?redirect_after=%2Fproject%2F1%2F%3Fa%3D1%26client_id%3Dother')

    def test_login_page_encodes_next_in_the_sign_in_link(self):
        res = self.client.get('/login/', {'next': '/x/?a=1&client_id=other'})
        self.assertContains(res, 'redirect_after=%2Fx%2F%3Fa%3D1%26client_id%3Dother')
        self.assertNotContains(res, 'redirect_after=/x/?a=1&client_id=other')

    def test_callback_ignores_a_stored_target_on_another_site(self):
        # States written before this fix may still hold an external target.
        TapisOAuth2State.objects.create(state='s1', client=self.oauth_client,
                                        redirect_after_auth='https://example.org/phish',
                                        expires_at=timezone.now() + timedelta(minutes=5))
        user = User.objects.get(username='testuser')
        with mock.patch.object(TapisOAuth2CallbackView, '_exchange_code_for_tokens',
                               return_value={'access_token': 'jwt'}), \
                mock.patch.object(TapisOAuth2Backend, 'authenticate', return_value=user), \
                mock.patch.object(TapisOAuth2CallbackView, '_store_user_tokens'), \
                mock.patch.object(TapisOAuth2CallbackView, '_trigger_flight_discovery'):
            res = self.client.get('/api/oauth2/tapis/callback/', {'code': 'c', 'state': 's1'})
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res['Location'], '/dashboard/')
