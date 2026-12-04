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


class LoginFlowCase(BootTestCase):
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

    def start(self, client, **params):
        """Start a sign-in in `client`; returns the state it stored."""
        client.get(AUTHORIZE, params)
        return TapisOAuth2State.objects.order_by('-created_at', '-id').first()

    def callback(self, client, state):
        """Finish a sign-in in `client`; returns (response, whether tokens were requested)."""
        user = User.objects.get(username='testuser')
        with mock.patch.object(TapisOAuth2CallbackView, '_exchange_code_for_tokens',
                               return_value={'access_token': 'jwt'}) as exchange, \
                mock.patch.object(TapisOAuth2Backend, 'authenticate', return_value=user), \
                mock.patch.object(TapisOAuth2CallbackView, '_store_user_tokens'), \
                mock.patch.object(TapisOAuth2CallbackView, '_trigger_flight_discovery'):
            res = client.get('/api/oauth2/tapis/callback/', {'code': 'c', 'state': state})
        return res, exchange.called


class TestLoginRedirects(LoginFlowCase):
    def stored_target(self, redirect_after):
        return self.start(self.client, redirect_after=redirect_after).redirect_after_auth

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
        state = self.start(self.client)
        state.redirect_after_auth = 'https://example.org/phish'
        state.save()
        res, _ = self.callback(self.client, state.state)
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res['Location'], '/dashboard/')


class TestLoginStateBinding(LoginFlowCase):
    """The browser that finishes a sign-in must be the one that started it (login CSRF)."""

    def signed_in(self, client):
        return '_auth_user_id' in client.session

    def test_callback_signs_in_the_browser_that_started(self):
        state = self.start(self.client)
        res, exchanged = self.callback(self.client, state.state)
        self.assertEqual(res.status_code, 302)
        self.assertTrue(exchanged)
        self.assertTrue(self.signed_in(self.client))

    def test_callback_refuses_a_sign_in_started_by_another_browser(self):
        # Another browser starts a sign-in and gets this one to open its callback link.
        state = self.start(Client())
        res, exchanged = self.callback(self.client, state.state)
        self.assertFalse(exchanged)
        self.assertFalse(self.signed_in(self.client))
        # It is sent back to the login page, which shows why.
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res['Location'].startswith('/login/?oauth_error=Sign-in+not+completed'), res['Location'])

    def test_a_state_works_once(self):
        state = self.start(self.client)
        self.callback(self.client, state.state)
        res, exchanged = self.callback(self.client, state.state)
        self.assertTrue(res['Location'].startswith('/login/'))
        self.assertFalse(exchanged)

    def test_sign_ins_started_in_several_tabs_all_work(self):
        first = self.start(self.client)
        second = self.start(self.client)
        self.assertEqual(self.callback(self.client, first.state)[0].status_code, 302)
        self.assertEqual(self.callback(self.client, second.state)[0].status_code, 302)

    def test_session_keeps_only_the_latest_states(self):
        from app.api.tapis_oauth2 import MAX_SESSION_STATES, SESSION_STATES
        states = [self.start(self.client).state for _ in range(MAX_SESSION_STATES + 2)]
        self.assertEqual(self.client.session[SESSION_STATES], states[-MAX_SESSION_STATES:])
        self.assertTrue(self.callback(self.client, states[0])[0]['Location'].startswith('/login/'))
