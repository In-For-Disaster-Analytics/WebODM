"""The default processing node is the registered ClusterODX (fork, UX-11; UI/UX plan
WS0.4, setup-3): the node WO_CLUSTERODM_URL names, as is_primary_clusterodm_node()
decides. The task form starts new tasks on it."""
from unittest.mock import patch

from django.contrib.auth.models import User
from rest_framework.test import APIClient

from webodm import settings

from app.tests.classes import BootTestCase
from nodeodm.models import ProcessingNode


class TestDefaultProcessingNode(BootTestCase):
    def setUp(self):
        self.cluster = ProcessingNode.objects.create(hostname='clusterodm.example', port=443)
        self.other = ProcessingNode.objects.create(hostname='node-odx-1', port=3000)
        self.client = APIClient()
        self.client.force_authenticate(user=User.objects.get(username='testsuperuser'))

    def _flags(self, clusterodm_url):
        # nodeodm.models reads webodm.settings directly, as the other ClusterODM tests patch it.
        with patch.object(settings, 'CLUSTERODM_URL', clusterodm_url):
            res = self.client.get('/api/processingnodes/')
        return {n['id']: n['default'] for n in res.json()}

    def test_the_registered_clusterodx_is_the_default(self):
        flags = self._flags('https://clusterodm.example')
        self.assertTrue(flags[self.cluster.id])
        self.assertFalse(flags[self.other.id])

    def test_the_port_must_match(self):
        self.assertFalse(self._flags('https://clusterodm.example:8443')[self.cluster.id])

    def test_no_clusterodx_url_means_no_default(self):
        self.assertFalse(any(self._flags('').values()))
