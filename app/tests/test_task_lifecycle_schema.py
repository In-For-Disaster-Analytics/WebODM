import os
import runpy
import uuid
from unittest import mock

from django.contrib.auth.models import User
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from app.models import Project, Task, SplatRun
from .classes import BootTestCase

BEFORE = [('app', '0065_task_node_request_states')]
AFTER = [('app', '0066_task_lifecycle')]


class TestTaskLifecycleFields(BootTestCase):
    """Defaults of the task lifecycle columns (migration 0066)."""

    def setUp(self):
        self.user = User.objects.get(username="testuser")
        self.project = Project.objects.create(owner=self.user, name="lifecycle")
        self.task = Task.objects.create(project=self.project, name="Task")

    def test_task_columns_default_to_null(self):
        task = Task.objects.get(pk=self.task.pk)
        self.assertIsNone(task.tapis_job_id)
        self.assertIsNone(task.create_attempts)
        self.assertIsNone(task.create_unconfirmed_at)

    def test_task_columns_round_trip(self):
        Task.objects.filter(pk=self.task.pk).update(tapis_job_id="job-1", create_attempts=3)
        task = Task.objects.get(pk=self.task.pk)
        self.assertEqual(task.tapis_job_id, "job-1")
        self.assertEqual(task.create_attempts, 3)

    def test_splat_run_make_active_defaults_to_true(self):
        run = SplatRun.objects.create(task=self.task, user=self.user, state=SplatRun.READY)
        self.assertTrue(SplatRun.objects.get(pk=run.pk).make_active)

    def test_insert_without_the_new_column_still_works(self):
        """A row written by the previous release (no make_active column) gets the database default."""
        source = SplatRun.objects.create(task=self.task, user=self.user, state=SplatRun.READY)
        columns = [f.column for f in SplatRun._meta.concrete_fields if f.column not in ("id", "make_active")]
        new_id = uuid.uuid4()
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO app_splatrun (id, {cols}) SELECT %s, {cols} FROM app_splatrun WHERE id = %s".format(
                    cols=", ".join(columns)), [new_id, source.pk])
        self.assertTrue(SplatRun.objects.get(pk=new_id).make_active)


class TestTaskLifecycleMigration(TransactionTestCase):
    """Migration 0066 applies on a database at 0065 that already has rows."""

    def tearDown(self):
        # Leave the database at the latest migration for the tests that follow
        MigrationExecutor(connection).migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_applies_with_existing_rows(self):
        executor = MigrationExecutor(connection)
        executor.migrate(BEFORE)
        old_apps = executor.loader.project_state(BEFORE).apps
        user = old_apps.get_model('auth', 'User').objects.create(username="migrating")
        project = old_apps.get_model('app', 'Project').objects.create(owner=user, name="p")
        task = old_apps.get_model('app', 'Task').objects.create(project=project, name="t")
        old_apps.get_model('app', 'SplatRun').objects.create(task=task, user=user, state='ready')

        executor = MigrationExecutor(connection)
        executor.migrate(AFTER)
        new_apps = executor.loader.project_state(AFTER).apps
        migrated_task = new_apps.get_model('app', 'Task').objects.get(pk=task.pk)
        self.assertIsNone(migrated_task.tapis_job_id)
        self.assertIsNone(migrated_task.create_attempts)
        self.assertIsNone(migrated_task.create_unconfirmed_at)
        self.assertTrue(new_apps.get_model('app', 'SplatRun').objects.get(task_id=task.pk).make_active)

        with connection.cursor() as cursor:
            cursor.execute("SELECT column_default FROM information_schema.columns "
                           "WHERE table_name = 'app_splatrun' AND column_name = 'make_active'")
            self.assertEqual(cursor.fetchone()[0], 'true')


class TestTaskLifecycleSettings(BootTestCase):
    """Defaults and parsing of the WO_TASK_* settings."""

    SETTINGS_FILE = os.path.join(os.path.dirname(__file__), '..', '..', 'webodm', 'settings.py')
    NAMES = ('WO_TASK_LIFECYCLE_V2', 'WO_TASK_CANCEL_BOUND_MINUTES', 'WO_TASK_CREATE_MAX_ATTEMPTS',
             'WO_TASK_CREATE_RETRY_SECONDS', 'WO_TASK_STATUS_TTL_SECONDS')

    def load(self, **env):
        """Run settings.py in a scratch namespace with only the given WO_TASK_* variables set."""
        clean = {k: v for k, v in os.environ.items() if k not in self.NAMES}
        clean.update(env)
        with mock.patch.dict(os.environ, clean, clear=True):
            namespace = runpy.run_path(self.SETTINGS_FILE)
        return {name: namespace[name] for name in self.NAMES}

    def test_defaults(self):
        self.assertEqual(self.load(), {
            'WO_TASK_LIFECYCLE_V2': False,
            'WO_TASK_CANCEL_BOUND_MINUTES': 15,
            'WO_TASK_CREATE_MAX_ATTEMPTS': 5,
            'WO_TASK_CREATE_RETRY_SECONDS': 60,
            'WO_TASK_STATUS_TTL_SECONDS': 600,
        })

    def test_flag_parsing(self):
        for value in ('YES', 'yes', 'true', '1', ' on '):
            self.assertTrue(self.load(WO_TASK_LIFECYCLE_V2=value)['WO_TASK_LIFECYCLE_V2'], value)
        for value in ('NO', '', '0', 'off', 'maybe'):
            self.assertFalse(self.load(WO_TASK_LIFECYCLE_V2=value)['WO_TASK_LIFECYCLE_V2'], value)

    def test_numbers_are_read_from_the_environment(self):
        loaded = self.load(WO_TASK_CANCEL_BOUND_MINUTES='30', WO_TASK_CREATE_MAX_ATTEMPTS='3',
                           WO_TASK_CREATE_RETRY_SECONDS='120', WO_TASK_STATUS_TTL_SECONDS='60')
        self.assertEqual(loaded['WO_TASK_CANCEL_BOUND_MINUTES'], 30)
        self.assertEqual(loaded['WO_TASK_CREATE_MAX_ATTEMPTS'], 3)
        self.assertEqual(loaded['WO_TASK_CREATE_RETRY_SECONDS'], 120)
        self.assertEqual(loaded['WO_TASK_STATUS_TTL_SECONDS'], 60)

    def test_invalid_numbers_fall_back_to_the_default(self):
        for value in ('abc', '', '0', '-5', '1.5'):
            loaded = self.load(WO_TASK_CANCEL_BOUND_MINUTES=value, WO_TASK_CREATE_MAX_ATTEMPTS=value)
            self.assertEqual(loaded['WO_TASK_CANCEL_BOUND_MINUTES'], 15, value)
            self.assertEqual(loaded['WO_TASK_CREATE_MAX_ATTEMPTS'], 5, value)
