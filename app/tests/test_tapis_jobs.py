import threading
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import override_settings

from app.models import Project, Task
from app.services import tapis_jobs
from app.tests.classes import BootTestCase, BootTransactionTestCase

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'tapis-jobs-tests'}}
JOB = '5a1c6f2e-7d4b-4f0a-9d6e-3b8c1a2f4e5d-007'


def _task(name="Task"):
    user = User.objects.filter(username="testuser").first() or User.objects.create(username="owner-" + name)
    project = Project.objects.create(owner=user, name="tapis jobs")
    return Task.objects.create(project=project, name=name)


class TestParseStatus(BootTestCase):
    def test_terminal_mapping(self):
        for raw, state in (('FINISHED', 'finished'), ('CANCELLED', 'cancelled'), ('FAILED', 'failed')):
            self.assertEqual(tapis_jobs.parse_status(raw), (state, True))

    def test_active_states_are_never_terminal(self):
        for raw in ('PENDING', 'PROCESSING_INPUTS', 'STAGING_INPUTS', 'STAGING_JOB', 'SUBMITTING_JOB',
                    'QUEUED', 'RUNNING', 'ARCHIVING'):
            state, terminal = tapis_jobs.parse_status(raw)
            self.assertFalse(terminal, raw)
            self.assertNotEqual(state, tapis_jobs.STATE_UNKNOWN, raw)

    def test_blocked_is_active(self):
        self.assertEqual(tapis_jobs.parse_status('BLOCKED'), ('blocked', False))

    def test_paused_is_unknown_and_not_terminal(self):
        self.assertEqual(tapis_jobs.parse_status('PAUSED'), ('unknown', False))

    def test_case_and_spaces_are_ignored(self):
        self.assertEqual(tapis_jobs.parse_status(' running '), ('running', False))

    def test_unconfirmed(self):
        parsed = tapis_jobs.parse_node_status({'tapisStatus': 'UNCONFIRMED', 'tapisStatusAt': None})
        self.assertEqual((parsed.raw, parsed.state, parsed.terminal), ('UNCONFIRMED', 'unconfirmed', False))

    def test_unknown_string_keeps_raw_text(self):
        parsed = tapis_jobs.parse_node_status({'tapisStatus': 'SOMETHING_NEW', 'tapisStatusAt': 1700000000000})
        self.assertEqual((parsed.raw, parsed.state, parsed.terminal), ('SOMETHING_NEW', 'unknown', False))
        self.assertEqual(parsed.status_at.year, 2023)

    def test_null_status_is_not_checked(self):
        parsed = tapis_jobs.parse_node_status({'tapisStatus': None, 'tapisStatusAt': None})
        self.assertEqual((parsed.raw, parsed.state, parsed.terminal, parsed.status_at),
                         (None, 'not_checked', False, None))

    def test_node_without_status_fields(self):
        for payload in ({}, {'status': {'code': 40}}, None, 'text', []):
            self.assertIsNone(tapis_jobs.parse_node_status(payload))
            self.assertFalse(tapis_jobs.node_reports_status(payload))

    def test_bad_time_is_ignored(self):
        self.assertIsNone(tapis_jobs.parse_node_status({'tapisStatus': 'RUNNING', 'tapisStatusAt': 'x'}).status_at)


class TestJobIdStore(BootTestCase):
    def setUp(self):
        self.task = _task()

    def test_stores_valid_id_with_update_fields_only(self):
        with mock.patch.object(Task, 'save', side_effect=AssertionError('full save')):
            self.assertEqual(tapis_jobs.store_job_id(self.task, {'tapisJobId': JOB}), JOB)
        self.assertEqual(Task.objects.get(pk=self.task.pk).tapis_job_id, JOB)
        self.assertEqual(self.task.tapis_job_id, JOB)

    def test_second_call_does_not_change_stored_id(self):  # G10
        tapis_jobs.store_job_id(self.task, {'tapisJobId': JOB})
        self.assertEqual(tapis_jobs.store_job_id(self.task, {'tapisJobId': 'other-job-1'}), JOB)
        self.assertEqual(Task.objects.get(pk=self.task.pk).tapis_job_id, JOB)

    def test_stale_instance_does_not_overwrite(self):
        Task.objects.filter(pk=self.task.pk).update(tapis_job_id=JOB)
        self.assertIsNone(self.task.tapis_job_id)
        self.assertEqual(tapis_jobs.store_job_id(self.task, {'tapisJobId': 'other-job-1'}), JOB)
        self.assertEqual(self.task.tapis_job_id, JOB)

    def test_other_fields_are_not_written(self):
        Task.objects.filter(pk=self.task.pk).update(name="changed elsewhere")
        tapis_jobs.store_job_id(self.task, {'tapisJobId': JOB})
        self.assertEqual(Task.objects.get(pk=self.task.pk).name, "changed elsewhere")

    def test_invalid_replies_store_nothing(self):
        for reply in (None, {}, {'tapisJobId': None}, {'tapisJobId': ''}, {'tapisJobId': '   '},
                      {'tapisJobId': 123}, {'tapisJobId': 'x' * 65}, {'tapisJobId': 'a b'},
                      {'error': 'boom', 'tapisJobId': JOB}, 'oops', []):
            self.assertIsNone(tapis_jobs.store_job_id(self.task, reply), reply)
        self.assertIsNone(Task.objects.get(pk=self.task.pk).tapis_job_id)

    def test_empty_string_column_counts_as_empty(self):
        Task.objects.filter(pk=self.task.pk).update(tapis_job_id='')
        self.assertEqual(tapis_jobs.store_job_id(self.task, {'tapisJobId': JOB}), JOB)


@override_settings(CACHES=LOCMEM, WO_TASK_STATUS_TTL_SECONDS=100)
class TestStatusCache(BootTestCase):
    def setUp(self):
        cache.clear()

    def test_miss_is_none(self):
        self.assertIsNone(tapis_jobs.get_status('absent'))

    def test_record_and_hit(self):
        entry = tapis_jobs.record_status('t1', {
            'tapisStatus': 'RUNNING', 'tapisStatusAt': 1700000000000, 'queue': 'vm-small',
            'submittedAt': 1699999000000})
        self.assertEqual(tapis_jobs.get_status('t1'), entry)
        self.assertEqual(entry['tapis_status'], 'RUNNING')
        self.assertEqual(entry['tapis_state'], 'running')
        self.assertEqual(entry['tapis_queue'], 'vm-small')
        self.assertTrue(entry['tapis_submitted_at'].startswith('2023-11-'))
        self.assertFalse(entry['stale'])
        self.assertIsNotNone(entry['tapis_last_checked_at'])

    def test_node_without_fields_caches_nothing(self):
        self.assertIsNone(tapis_jobs.record_status('t2', {'status': {'code': 40}}))
        self.assertIsNone(tapis_jobs.get_status('t2'))

    def test_null_status_is_cached_as_not_checked(self):
        entry = tapis_jobs.record_status('t3', {'tapisStatus': None, 'tapisStatusAt': None})
        self.assertEqual(entry['tapis_state'], 'not_checked')

    def test_entry_expires_after_ttl(self):
        with mock.patch('time.time', return_value=1000.0):
            tapis_jobs.record_status('t4', {'tapisStatus': 'QUEUED'})
            self.assertIsNotNone(tapis_jobs.get_status('t4'))
        with mock.patch('time.time', return_value=1099.0):
            self.assertIsNotNone(tapis_jobs.get_status('t4'))
        with mock.patch('time.time', return_value=1101.0):
            self.assertIsNone(tapis_jobs.get_status('t4'))

    def test_poll_failure_keeps_last_known_and_marks_stale(self):  # G4
        before = tapis_jobs.record_status('t5', {'tapisStatus': 'RUNNING', 'tapisStatusAt': 1700000000000})
        after = tapis_jobs.record_poll_failure('t5')
        self.assertTrue(after['stale'])
        for key in ('tapis_status', 'tapis_state', 'tapis_status_at', 'tapis_last_checked_at'):
            self.assertEqual(after[key], before[key])
        self.assertTrue(tapis_jobs.get_status('t5')['stale'])

    def test_poll_failure_does_not_extend_lifetime(self):
        with mock.patch('time.time', return_value=1000.0):
            tapis_jobs.record_status('t6', {'tapisStatus': 'RUNNING'})
        with mock.patch('time.time', return_value=1060.0):
            tapis_jobs.record_poll_failure('t6')
        with mock.patch('time.time', return_value=1101.0):
            self.assertIsNone(tapis_jobs.get_status('t6'))

    def test_poll_failure_with_nothing_cached(self):
        self.assertIsNone(tapis_jobs.record_poll_failure('nothing'))
        self.assertIsNone(tapis_jobs.get_status('nothing'))

    def test_poll_failure_does_not_change_the_task(self):  # G4
        task = _task()
        tapis_jobs.record_status(task.id, {'tapisStatus': 'RUNNING'})
        row = Task.objects.filter(pk=task.pk).values().get()
        tapis_jobs.record_poll_failure(task.id)
        self.assertEqual(Task.objects.filter(pk=task.pk).values().get(), row)

    def test_new_success_clears_stale(self):
        tapis_jobs.record_status('t7', {'tapisStatus': 'RUNNING'})
        tapis_jobs.record_poll_failure('t7')
        self.assertFalse(tapis_jobs.record_status('t7', {'tapisStatus': 'ARCHIVING'})['stale'])

    def test_clear(self):
        tapis_jobs.record_status('t8', {'tapisStatus': 'RUNNING'})
        tapis_jobs.clear_status('t8')
        self.assertIsNone(tapis_jobs.get_status('t8'))


class TestCreateAttempts(BootTestCase):
    def setUp(self):
        self.task = _task()

    def test_null_counts_as_zero(self):
        self.assertEqual(tapis_jobs.get_create_attempts(self.task), 0)

    def test_increment_and_reset(self):
        self.assertEqual(tapis_jobs.increment_create_attempts(self.task), 1)
        self.assertEqual(tapis_jobs.increment_create_attempts(self.task), 2)
        self.assertEqual(tapis_jobs.get_create_attempts(self.task), 2)
        tapis_jobs.reset_create_attempts(self.task)
        self.assertIsNone(Task.objects.get(pk=self.task.pk).create_attempts)
        self.assertEqual(tapis_jobs.get_create_attempts(self.task), 0)

    def test_increment_uses_the_database_value(self):
        Task.objects.filter(pk=self.task.pk).update(create_attempts=3)
        self.assertEqual(tapis_jobs.increment_create_attempts(self.task), 4)

    @override_settings(CACHES=LOCMEM)
    def test_cache_flush_does_not_reset_counter(self):  # G11
        tapis_jobs.increment_create_attempts(self.task)
        tapis_jobs.increment_create_attempts(self.task)
        cache.clear()
        self.assertEqual(tapis_jobs.get_create_attempts(self.task), 2)

    def test_increment_writes_only_its_column(self):
        Task.objects.filter(pk=self.task.pk).update(name="changed elsewhere")
        tapis_jobs.increment_create_attempts(self.task)
        self.assertEqual(Task.objects.get(pk=self.task.pk).name, "changed elsewhere")


class TestCreateAttemptsConcurrent(BootTransactionTestCase):
    def test_two_concurrent_increments_both_count(self):
        user = User.objects.create(username="concurrent")
        task = Task.objects.create(project=Project.objects.create(owner=user, name="p"), name="t")
        barrier = threading.Barrier(2)
        results, errors = [], []

        def worker():
            try:
                instance = Task.objects.get(pk=task.pk)
                barrier.wait(timeout=10)
                results.append(tapis_jobs.increment_create_attempts(instance))
            except Exception as e:  # pragma: no cover
                errors.append(e)
            finally:
                connection.close()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(errors, [])
        self.assertEqual(sorted(results), [1, 2])
        self.assertEqual(Task.objects.get(pk=task.pk).create_attempts, 2)
