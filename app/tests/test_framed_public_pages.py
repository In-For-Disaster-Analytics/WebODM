"""A public map shown in a frame offers no edit controls (fork, UX-13)."""
import html
import json
import re

from django.contrib.auth.models import User
from django.test import Client

from app.models import Project, Task
from app.tests.classes import BootTestCase


class TestFramedPublicMap(BootTestCase):
    def setUp(self):
        self.owner = User.objects.get(username='testuser')
        project = Project.objects.get(owner=self.owner)
        self.task = Task.objects.create(project=project, name='Public task', public=True)
        self.client = Client()
        self.client.force_login(self.owner)

    def permissions(self, **headers):
        res = self.client.get('/public/task/{}/map/'.format(self.task.id), **headers)
        self.assertEqual(res.status_code, 200)
        value = re.search(r'data-permissions="([^"]*)"', res.content.decode()).group(1)
        return json.loads(html.unescape(value))

    def test_the_owner_gets_edit_controls_on_the_page_itself(self):
        self.assertIn('change', self.permissions())
        self.assertIn('change', self.permissions(HTTP_SEC_FETCH_DEST='document'))

    def test_in_a_frame_the_page_offers_only_what_a_signed_out_visitor_gets(self):
        framed = self.permissions(HTTP_SEC_FETCH_DEST='iframe')
        self.assertNotIn('change', framed)
        self.client.logout()
        self.assertEqual(framed, self.permissions())

    def test_the_embed_route_is_framed_too(self):
        res = self.client.get('/public/task/{}/iframe/map/'.format(self.task.id), HTTP_SEC_FETCH_DEST='iframe')
        self.assertEqual(res.status_code, 200)
        self.assertNotIn('change', re.search(r'data-permissions="([^"]*)"', res.content.decode()).group(1))
