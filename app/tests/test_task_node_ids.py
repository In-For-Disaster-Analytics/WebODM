import os

from django.contrib.auth.models import User
from guardian.shortcuts import assign_perm
from rest_framework import status
from rest_framework.test import APIClient

from app.models import Project, Task
from app.services import node_requests
from app.tests.classes import BootTestCase
from nodeodm import status_codes


class TestTaskNodeIds(BootTestCase):
    """The task's node identifiers are returned only to users who can change the task (UX-31)."""

    def setUp(self):
        super().setUp()
        self.owner = User.objects.get(username="testuser")
        self.editor = User.objects.get(username="testuser2")
        self.viewer = User.objects.create_user(username="viewer", password="x")
        self.other_user = User.objects.create_user(username="otheruser", password="x")

        self.project = Project.objects.create(owner=self.owner, name="shared")
        assign_perm('view_project', self.editor, self.project)
        assign_perm('change_project', self.editor, self.project)
        assign_perm('view_project', self.viewer, self.project)

        self.task = Task.objects.create(
            project=self.project, uuid="node-task-1", parent_task_uuid="parent-node-task-1",
            status=status_codes.COMPLETED,
            resume_info={'checkpoint_uuid': 'checkpoint-node-task', 'requested_stage': 'odm_meshing'})

    def url(self, task=None):
        task = task or self.task
        return "/api/projects/{}/tasks/{}/".format(task.project_id, task.id)

    def get_as(self, user, url=None):
        client = APIClient()
        if user is not None:
            client.force_login(user)
        return client.get(url or self.url())

    def assert_ids_shown(self, data):
        self.assertEqual(data['uuid'], "node-task-1")
        self.assertEqual(data['parent_task_uuid'], "parent-node-task-1")
        self.assertEqual(data['resume_info']['checkpoint_uuid'], "checkpoint-node-task")

    def assert_ids_hidden(self, data):
        self.assertEqual(data['uuid'], "")
        self.assertEqual(data['parent_task_uuid'], "")
        self.assertNotIn('checkpoint_uuid', data['resume_info'])
        # the rest of the task is unchanged
        self.assertEqual(data['resume_info']['requested_stage'], 'odm_meshing')
        self.assertEqual(data['status'], status_codes.COMPLETED)
        self.assertEqual(data['id'], str(self.task.id))

    def test_owner_sees_ids(self):
        res = self.get_as(self.owner)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assert_ids_shown(res.data)

    def test_editor_sees_ids(self):
        self.assert_ids_shown(self.get_as(self.editor).data)

    def test_superuser_sees_ids(self):
        self.assert_ids_shown(self.get_as(User.objects.get(username="testsuperuser")).data)

    def test_viewer_gets_empty_ids(self):
        res = self.get_as(self.viewer)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assert_ids_hidden(res.data)

    def test_user_without_view_rights_gets_not_found(self):
        self.assertEqual(self.get_as(self.other_user).status_code, status.HTTP_404_NOT_FOUND)

    def test_public_task_other_user_gets_empty_ids(self):
        Task.objects.filter(pk=self.task.pk).update(public=True)
        res = self.get_as(self.other_user)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assert_ids_hidden(res.data)

    def test_public_task_anonymous_gets_empty_ids(self):
        Task.objects.filter(pk=self.task.pk).update(public=True)
        res = self.get_as(None)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assert_ids_hidden(res.data)

    def test_public_project_anonymous_gets_empty_ids(self):
        Project.objects.filter(pk=self.project.pk).update(public=True)
        self.assert_ids_hidden(self.get_as(None).data)

    def test_public_task_json_page_gets_empty_ids(self):
        Task.objects.filter(pk=self.task.pk).update(public=True)
        res = self.client.get("/public/task/{}/json/".format(self.task.id))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assert_ids_hidden(res.json())

    def test_list_follows_the_same_rule(self):
        url = "/api/projects/{}/tasks/".format(self.project.id)
        self.assert_ids_shown(self.get_as(self.owner, url).data[0])
        self.assert_ids_hidden(self.get_as(self.viewer, url).data[0])

    def test_editor_update_response_shows_ids_and_viewer_cannot_update(self):
        client = APIClient()
        client.force_login(self.editor)
        res = client.patch(self.url(), {'name': 'renamed'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['uuid'], "node-task-1")

        client.force_login(self.viewer)
        res = client.patch(self.url(), {'name': 'again'}, format='json')
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

    def test_request_states_are_read_only(self):
        client = APIClient()
        client.force_login(self.editor)
        res = client.patch(self.url(), {'needs_tapis_login': True, 'cancel_requested_at': '2026-12-04T10:00:00Z'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.task.refresh_from_db()
        self.assertFalse(self.task.needs_tapis_login)
        self.assertIsNone(self.task.cancel_requested_at)

    def test_node_notice_is_for_editors_only(self):
        node_requests.set_notice(self.task, node_requests.NOTICE_REQUEST_DECLINED)
        self.assertEqual(self.get_as(self.editor).data['node_notice'], 'request_declined')
        self.assertEqual(self.get_as(self.viewer).data['node_notice'], '')
        node_requests.clear_notice(self.task)
        self.assertEqual(self.get_as(self.editor).data['node_notice'], '')


class TestNodeIdInput(BootTestCase):
    """A request can set the node task id only to '' or to the value the task already has."""

    def setUp(self):
        super().setUp()
        self.owner = User.objects.get(username="testuser")
        self.editor = User.objects.get(username="testuser2")
        self.project = Project.objects.create(owner=self.owner, name="mine")
        assign_perm('view_project', self.editor, self.project)
        assign_perm('change_project', self.editor, self.project)
        self.task = Task.objects.create(project=self.project, uuid="node-task-1", status=status_codes.COMPLETED)
        self.client = APIClient()
        self.client.force_login(self.editor)

    def url(self):
        return "/api/projects/{}/tasks/{}/".format(self.project.id, self.task.id)

    def assert_uuid(self, value):
        self.task.refresh_from_db()
        self.assertEqual(self.task.uuid, value)

    def test_patch_with_another_id_is_refused(self):
        res = self.client.patch(self.url(), {'uuid': 'other-node-task'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('uuid', res.data)
        self.assert_uuid("node-task-1")

    def test_put_with_another_id_is_refused(self):
        res = self.client.put(self.url(), {'uuid': 'other-node-task', 'name': 'x'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assert_uuid("node-task-1")

    def test_post_create_with_an_id_is_refused_and_leaves_no_task(self):
        before = Task.objects.count()
        res = self.client.post("/api/projects/{}/tasks/".format(self.project.id),
                               {'uuid': 'other-node-task', 'partial': True}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Task.objects.count(), before)

    def test_post_create_with_an_empty_id_is_accepted(self):
        res = self.client.post("/api/projects/{}/tasks/".format(self.project.id),
                               {'uuid': '', 'partial': True}, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['uuid'], '')

    def test_empty_and_unchanged_values_are_accepted(self):
        res = self.client.patch(self.url(), {'uuid': 'node-task-1', 'name': 'same'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assert_uuid("node-task-1")
        res = self.client.patch(self.url(), {'uuid': ''}, format='json')  # what a full restart sends
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assert_uuid("")

    def test_a_task_with_no_id_cannot_be_given_one(self):
        Task.objects.filter(pk=self.task.pk).update(uuid='')
        res = self.client.patch(self.url(), {'uuid': 'other-node-task'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assert_uuid("")

    def test_form_encoded_request_is_checked_too(self):
        res = self.client.patch(self.url(), {'uuid': 'other-node-task'})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assert_uuid("node-task-1")

    def test_duplicate_of_a_version_starts_without_an_id(self):
        version = self.task.duplicate(as_version=True)
        self.assertEqual(version.uuid, '')
        self.assertEqual(version.parent_task_uuid, "node-task-1")


class TestNodeIdsInTextAndOrdering(BootTestCase):
    def setUp(self):
        super().setUp()
        self.owner = User.objects.get(username="testuser")
        self.viewer = User.objects.create_user(username="viewer2", password="x")
        self.project = Project.objects.create(owner=self.owner, name="shared2")
        assign_perm('view_project', self.viewer, self.project)
        self.task = Task.objects.create(
            project=self.project, uuid="node-task-1", parent_task_uuid="parent-node-task-1", status=status_codes.FAILED,
            last_error="Task node-task-1 failed; checkpoint checkpoint-node-task, parent parent-node-task-1",
            resume_info={'checkpoint_uuid': 'checkpoint-node-task'})
        os.makedirs(self.task.task_path(), exist_ok=True)
        self.task.console += "ran node-task-1 from parent-node-task-1 (checkpoint-node-task)\n"
        self.task.save()

    def get_as(self, user, url):
        client = APIClient()
        client.force_login(user)
        return client.get(url)

    def test_error_text_is_cleaned_for_viewers_only(self):
        url = "/api/projects/{}/tasks/{}/".format(self.project.id, self.task.id)
        shown = self.get_as(self.owner, url).data['last_error']
        self.assertIn('node-task-1', shown)
        hidden = self.get_as(self.viewer, url).data['last_error']
        for node_id in ('node-task-1', 'parent-node-task-1', 'checkpoint-node-task'):
            self.assertNotIn(node_id, hidden)
        self.assertIn('failed', hidden)

    def test_console_output_is_cleaned_for_viewers_only(self):
        url = "/api/projects/{}/tasks/{}/output/".format(self.project.id, self.task.id)
        self.assertIn('node-task-1', str(self.get_as(self.owner, url).data))
        hidden = str(self.get_as(self.viewer, url).data)
        for node_id in ('node-task-1', 'parent-node-task-1', 'checkpoint-node-task'):
            self.assertNotIn(node_id, hidden)

    def test_tasks_cannot_be_sorted_by_the_id_fields(self):
        from app.api.tasks import TaskViewSet
        self.assertNotIn('uuid', TaskViewSet.ordering_fields)
        self.assertNotIn('parent_task_uuid', TaskViewSet.ordering_fields)
        self.assertIn('created_at', TaskViewSet.ordering_fields)

        other = Task.objects.create(project=self.project, uuid="aaa-node-task", name="other")
        url = "/api/projects/{}/tasks/".format(self.project.id)
        plain = [t['id'] for t in self.get_as(self.viewer, url).data]
        for ordering in ('uuid', '-uuid', 'parent_task_uuid'):
            self.assertEqual([t['id'] for t in self.get_as(self.viewer, url + '?ordering=' + ordering).data], plain)
        self.assertEqual(len(plain), 2)
        self.assertTrue(other.pk)

    def test_actions_save_only_their_own_fields(self):
        from unittest import mock
        editor_client = APIClient()
        editor_client.force_login(self.owner)
        with mock.patch('worker.tasks.process_task.delay'), \
                mock.patch.object(Task, 'save', autospec=True, side_effect=Task.save) as save:
            res = editor_client.post("/api/projects/{}/tasks/{}/cancel/".format(self.project.id, self.task.id))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        fields = save.call_args.kwargs['update_fields']
        self.assertEqual(sorted(fields), ['last_error', 'partial', 'pending_action', 'submitted_by'])
