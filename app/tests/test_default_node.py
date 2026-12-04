"""The default processing node (fork, UX-11; UI/UX plan WS0.4, setup-3)."""
from django.contrib.auth.models import User
from django.test import override_settings
from rest_framework.test import APIClient

from app.api.default_node import is_default_processing_node
from app.tests.classes import BootTestCase
from nodeodm.models import ProcessingNode


class TestDefaultProcessingNode(BootTestCase):
    def setUp(self):
        self.node = ProcessingNode.objects.create(hostname='clusterodm.example', port=3000)
        self.other = ProcessingNode.objects.create(hostname='clusterodm.example', port=3001)

    def _default(self, value, node):
        with override_settings(DEFAULT_PROCESSING_NODE=value):
            return is_default_processing_node(node)

    def test_no_setting_means_no_default(self):
        self.assertFalse(self._default('', self.node))

    def test_by_id(self):
        self.assertTrue(self._default(str(self.node.id), self.node))
        self.assertFalse(self._default(str(self.node.id), self.other))

    def test_by_hostname_and_port(self):
        self.assertTrue(self._default('clusterodm.example:3000', self.node))
        self.assertFalse(self._default('clusterodm.example:3000', self.other))
        self.assertTrue(self._default(' clusterodm.example ', self.other))
        self.assertFalse(self._default('node-odx-1', self.node))

    def test_the_node_api_reports_it(self):
        client = APIClient()
        client.force_authenticate(user=User.objects.get(username='testsuperuser'))
        with override_settings(DEFAULT_PROCESSING_NODE=str(self.node.id)):
            res = client.get('/api/processingnodes/')
        flags = {n['id']: n['default'] for n in res.json()}
        self.assertTrue(flags[self.node.id])
        self.assertFalse(flags[self.other.id])
