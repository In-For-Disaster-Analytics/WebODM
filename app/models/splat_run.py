import uuid

from django.contrib.auth.models import User
from django.contrib.postgres.fields import JSONField
from django.db import models
from django.db.models import Q

from .task import Task


class SplatRun(models.Model):
    """
    One attempt to train a Gaussian splats model for a task on LS6 (OpenSplat via Tapis)
    """
    PREPARING = 'preparing'
    AWAITING_SIGNIN = 'awaiting_signin'
    SUBMITTING = 'submitting'
    SUBMISSION_UNKNOWN = 'submission_unknown'
    QUEUED = 'queued'
    RUNNING = 'running'
    RESULT_READY = 'result_ready'
    CANCEL_PENDING = 'cancel_pending'
    IMPORTING = 'importing'
    READY = 'ready'
    FAILED = 'failed'
    CANCELED = 'canceled'
    REMOVED = 'removed'          # a version the user deleted; the row stays for provenance

    ACTIVE_STATES = (PREPARING, AWAITING_SIGNIN, SUBMITTING, SUBMISSION_UNKNOWN, QUEUED, RUNNING, RESULT_READY, CANCEL_PENDING, IMPORTING)
    STATE_CHOICES = tuple((s, s) for s in ACTIVE_STATES + (READY, FAILED, CANCELED, REMOVED))

    # A model the user uploaded rather than trained; it has no run output on the splat roots
    UPLOAD_BACKEND = 'upload'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='splat_runs')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='splat_runs',
                             help_text="The user who submitted the run; only they can sync or cancel it")
    state = models.CharField(max_length=24, choices=STATE_CHOICES, default=PREPARING, db_index=True)
    backend = models.CharField(max_length=24, default='direct_tapis')
    cluster_task_uuid = models.UUIDField(null=True, blank=True)
    backend_profile = models.CharField(max_length=100, blank=True, default='')
    phase = models.CharField(max_length=64, blank=True, default='')
    progress = JSONField(null=True, blank=True)
    tapis_job_uuid = models.CharField(max_length=64, blank=True, default='')
    settings = JSONField(default=dict, blank=True)
    snapshot_path = models.CharField(max_length=1024, blank=True, default='')
    output_path = models.CharField(max_length=1024, blank=True, default='')
    model_path = models.CharField(max_length=1024, blank=True, default='',
                                  help_text="The converted model for this version, relative to the task assets directory")
    model_bytes = models.BigIntegerField(default=0, help_text="Size of the converted model in bytes")
    make_active = models.BooleanField(default=True, help_text="Whether this version becomes the task's active version when it is ready")
    pinned = models.BooleanField(default=False, help_text="A pinned version is never evicted by retention")
    preset = models.CharField(max_length=16, blank=True, default='',
                              help_text="fast, balanced, best or custom; the resolved settings are what trained")
    conversion_celery_id = models.CharField(max_length=64, blank=True, default='')
    error = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at', )
        constraints = [
            # At most one active run per task, enforced by the database
            models.UniqueConstraint(fields=['task'], condition=Q(state__in=('preparing', 'awaiting_signin', 'submitting', 'submission_unknown', 'queued', 'running', 'result_ready', 'cancel_pending', 'importing')),
                                    name='one_active_splat_run_per_task'),
        ]

    @property
    def is_active(self):
        return self.state in self.ACTIVE_STATES

    @property
    def has_model(self):
        return self.state == self.READY and bool(self.model_path)

    def __str__(self):
        return "SplatRun {} ({})".format(self.id, self.state)
