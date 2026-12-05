"""Navigation and system pages (fork, UX-22, UX-24 to UX-27; WS1.5, nav-2, nav-4, nav-7)."""
from django.contrib.auth.models import User
from django.test import Client
from guardian.shortcuts import assign_perm

from app import fork_nav
from app.models import Project
from app.plugins import Menu
from app.tests.classes import BootTestCase
from nodeodm.models import ProcessingNode


class FakePlugin:
    def __init__(self, name):
        self.name = name

    def get_name(self):
        return self.name

    def main_menu(self):
        return [Menu(self.name, '/plugins/{}/'.format(self.name), 'fa fa-cog')]


class NavTestCase(BootTestCase):
    def setUp(self):
        super().setUp()
        self.superuser = User.objects.get(username='testsuperuser')
        self.researcher = User.objects.get(username='testuser')
        self.other = User.objects.get(username='testuser2')
        self.staff = User.objects.create_user(username='staffuser', password='x', is_staff=True)
        self.viewer = User.objects.create_user(username='vieweruser', password='x')
        self.editor = User.objects.create_user(username='editoruser', password='x')

        self.project = Project.objects.get(owner=self.researcher)
        assign_perm('view_project', self.viewer, self.project)
        assign_perm('view_project', self.editor, self.project)
        assign_perm('change_project', self.editor, self.project)

        self.node = ProcessingNode.objects.create(hostname='node.example.com', port=3000)

    def get(self, user, path):
        client = Client()
        if user is not None:
            client.force_login(user)
        return client.get(path)


class TestProcessingNodesStaffOnly(NavTestCase):
    def test_researchers_keep_the_permission_the_wizard_and_api_need(self):
        for user in (self.researcher, self.viewer, self.editor, self.other):
            self.assertTrue(user.has_perm('nodeodm.view_processingnode'), user.username)
            res = self.get(user, '/api/processingnodes/')
            self.assertEqual(res.status_code, 200, user.username)

    def test_the_menu_entry_is_hidden_from_everyone_but_staff(self):
        for user in (self.researcher, self.viewer, self.editor, self.other):
            html = self.get(user, '/about/').content.decode()
            self.assertNotIn('Processing Nodes', html, user.username)
        for user in (self.staff, self.superuser):
            self.assertIn('Processing Nodes', self.get(user, '/about/').content.decode(), user.username)

    def test_the_node_page_is_staff_only(self):
        path = '/processingnode/{}/'.format(self.node.id)
        for user in (self.researcher, self.viewer, self.editor, self.other):
            self.assertEqual(self.get(user, path).status_code, 403, user.username)
        # Signed out visitors are sent to sign in
        self.assertEqual(self.get(None, path).status_code, 302)

    def test_helper(self):
        self.assertFalse(fork_nav.can_see_processing_nodes(self.researcher))
        self.assertTrue(fork_nav.can_see_processing_nodes(self.staff))


class TestMenus(NavTestCase):
    def plugins(self):
        return [FakePlugin('embeddings'), FakePlugin('lightning')]

    def labels(self, user):
        return [m.label for m in fork_nav.visible_main_menus(self.plugins(), user)]

    def test_embeddings_is_listed_for_superusers_only(self):
        self.assertEqual(self.labels(self.superuser), ['embeddings', 'lightning'])
        for user in (self.staff, self.researcher, self.viewer, self.editor, self.other):
            self.assertEqual(self.labels(user), ['lightning'], user.username)

    def test_help_and_hpc_access_entries(self):
        for user in (self.researcher, self.viewer, self.editor, self.other, self.staff):
            html = self.get(user, '/about/').content.decode()
            self.assertIn('href="/hpc-access/"><i class="fa fa-server fa-fw"></i> HPC access', html, user.username)
            self.assertIn('Help</a>', html, user.username)

    def test_help_opens_the_about_page_support_section_without_a_guide(self):
        original = fork_nav.USER_GUIDE_URL
        fork_nav.USER_GUIDE_URL = ''
        try:
            self.assertEqual(fork_nav.help_url(), '/about/#help')
            html = self.get(self.researcher, '/about/').content.decode()
            self.assertIn('href="/about/#help"', html)
        finally:
            fork_nav.USER_GUIDE_URL = original

    def test_help_opens_the_published_guide(self):
        self.assertEqual(fork_nav.help_url(), 'https://in-for-disaster-analytics.github.io/WEBODM_USERGUIDE/')

    def test_help_opens_the_guide_when_one_is_set(self):
        original = fork_nav.USER_GUIDE_URL
        fork_nav.USER_GUIDE_URL = 'https://guide.example.com/'
        try:
            html = self.get(self.researcher, '/about/').content.decode()
            self.assertIn('href="https://guide.example.com/"', html)
        finally:
            fork_nav.USER_GUIDE_URL = original


class TestErrorPages(NavTestCase):
    def assert_helpful(self, res, status):
        self.assertEqual(res.status_code, status)
        html = res.content.decode()
        self.assertIn('ask the owner to share', html)
        self.assertIn('href="/dashboard/"', html)
        self.assertIn('mailto:dso@tacc.utexas.edu', html)
        # They keep the sidebar
        self.assertIn('id="side-menu"', html)

    def test_a_project_map_without_access_is_a_404_that_says_what_to_do(self):
        path = '/map/project/{}/'.format(self.project.id)
        for user in (self.other,):
            self.assert_helpful(self.get(user, path), 404)

    def test_the_roles_with_access_still_open_the_map(self):
        path = '/map/project/{}/'.format(self.project.id)
        for user in (self.researcher, self.viewer, self.editor):
            self.assertEqual(self.get(user, path).status_code, 200, user.username)

    def test_an_unknown_address_is_the_same_404(self):
        self.assert_helpful(self.get(self.researcher, '/no/such/page/'), 404)

    def test_a_403_says_what_to_do_too(self):
        self.assert_helpful(self.get(self.researcher, '/processingnode/{}/'.format(self.node.id)), 403)

    def test_signed_out_visitors_get_the_upstream_404(self):
        res = self.get(None, '/no/such/page/')
        self.assertEqual(res.status_code, 404)
        html = res.content.decode()
        self.assertIn('Are you sure the address is correct?', html)
        self.assertNotIn('id="side-menu"', html)

    def test_the_500_page_says_what_to_do_not_where_the_logs_are(self):
        html = Client().get('/about/').content.decode()  # warm up templates
        from django.template.loader import render_to_string
        text = render_to_string('500.html')
        self.assertIn('dso@tacc.utexas.edu', text)
        self.assertNotIn('server logs', text)


class TestAboutPage(NavTestCase):
    def test_identity_help_and_source_links(self):
        html = self.get(self.researcher, '/about/').content.decode()
        for expected in (
            'Texas Advanced Computing Center',
            'https://github.com/In-For-Disaster-Analytics/WebODM',
            'mailto:dso@tacc.utexas.edu',
            'https://docs.tacc.utexas.edu/basics/help/',
            'https://docs.tacc.utexas.edu/hpc/lonestar6/',
            'https://tacc.utexas.edu/use-tacc/allocations/',
            'https://docs.opendronemap.org/arguments/',
            'id="help"',
        ):
            self.assertIn(expected, html)

    def test_no_ticket_queue_link(self):
        html = self.get(self.researcher, '/about/').content.decode()
        self.assertNotIn('portal.tacc', html)


class TestHpcAccessPage(NavTestCase):
    def test_signed_out_visitors_are_sent_to_login(self):
        res = self.get(None, '/hpc-access/')
        self.assertEqual(res.status_code, 302)
        self.assertIn('/login', res['Location'])

    def test_signed_in_users_get_the_page_with_the_mount_point(self):
        for user in (self.researcher, self.viewer, self.other, self.staff):
            res = self.get(user, '/hpc-access/')
            self.assertEqual(res.status_code, 200, user.username)
            html = res.content.decode()
            self.assertIn('data-hpc-access-status', html, user.username)
            self.assertIn('data-username="{}"'.format(user.username), html, user.username)
            self.assertIn('Lonestar6', html)
            self.assertIn('mailto:dso@tacc.utexas.edu', html)
            self.assertIn('href="https://in-for-disaster-analytics.github.io/WEBODM_USERGUIDE/">WebODM user guide</a>', html)
            self.assertIn('id="side-menu"', html)

    def test_the_sidebar_entry_points_at_the_page(self):
        self.assertEqual(fork_nav.HPC_ACCESS_URL, '/hpc-access/')
        html = self.get(self.researcher, '/hpc-access/').content.decode()
        self.assertIn('href="/hpc-access/"><i class="fa fa-server fa-fw"></i> HPC access', html)
