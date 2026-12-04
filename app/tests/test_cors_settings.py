"""CORS and session cookie settings (fork, UX-09; UI/UX plan WS0.1, SEC-6)."""
import os

from django.conf import settings
from django.test import override_settings

from app.tests.classes import BootTestCase


class TestCorsSettings(BootTestCase):
    def test_defaults(self):
        self.assertFalse(settings.CORS_ORIGIN_ALLOW_ALL)
        self.assertFalse(settings.CORS_ALLOW_CREDENTIALS)
        # Empty unless the environment lists origins (docker-compose passes it through).
        listed = [o.strip().rstrip('/') for o in os.environ.get('WO_CORS_ALLOWED_ORIGINS', '').split(',') if o.strip()]
        self.assertEqual(settings.CORS_ORIGIN_WHITELIST, listed)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, 'Lax')

    def test_unlisted_origin_gets_no_cors_headers(self):
        res = self.client.get('/api/', HTTP_ORIGIN='https://elsewhere.example.com')
        self.assertNotIn('Access-Control-Allow-Origin', res)
        self.assertNotIn('Access-Control-Allow-Credentials', res)

    @override_settings(CORS_ORIGIN_WHITELIST=['https://dso.example.com'])
    def test_listed_origin_may_read_but_not_with_cookies(self):
        res = self.client.get('/api/', HTTP_ORIGIN='https://dso.example.com')
        self.assertEqual(res['Access-Control-Allow-Origin'], 'https://dso.example.com')
        self.assertNotIn('Access-Control-Allow-Credentials', res)

        res = self.client.get('/api/', HTTP_ORIGIN='https://elsewhere.example.com')
        self.assertNotIn('Access-Control-Allow-Origin', res)

    def test_session_cookie_is_samesite_lax(self):
        from django.contrib.sessions.middleware import SessionMiddleware
        from django.http import HttpResponse
        from django.test import RequestFactory

        request = RequestFactory().get('/')
        middleware = SessionMiddleware()
        middleware.process_request(request)
        request.session['seen'] = True
        response = middleware.process_response(request, HttpResponse())
        self.assertEqual(response.cookies[settings.SESSION_COOKIE_NAME]['samesite'], 'Lax')
