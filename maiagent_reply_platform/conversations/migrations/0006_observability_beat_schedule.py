from __future__ import annotations

from django.db import migrations

# Task dotted paths (must match the @shared_task default names in tasks.py).
QUEUE_DEPTH_TASK = "maiagent_reply_platform.conversations.tasks.emit_queue_depth"
FAILURE_RATE_TASK = "maiagent_reply_platform.conversations.tasks.check_failure_rate"

# Beat intervals (minutes): queue depth is cheap and time-sensitive; the failure
# rate is computed over a rolling window so it needs only periodic sampling.
QUEUE_DEPTH_EVERY_MINUTES = 1
FAILURE_RATE_EVERY_MINUTES = 5


def create_beat_schedule(apps, schema_editor):
    """Register the observability beat tasks so they run without manual setup.

    Idempotent (``get_or_create``) so re-running or re-applying is safe; ops can
    later adjust the interval or disable a task via Django Admin → Periodic Tasks.
    """
    interval_schedule = apps.get_model("django_celery_beat", "IntervalSchedule")
    periodic_task = apps.get_model("django_celery_beat", "PeriodicTask")

    every_minute, _ = interval_schedule.objects.get_or_create(
        every=QUEUE_DEPTH_EVERY_MINUTES,
        period="minutes",
    )
    every_five_minutes, _ = interval_schedule.objects.get_or_create(
        every=FAILURE_RATE_EVERY_MINUTES,
        period="minutes",
    )

    periodic_task.objects.get_or_create(
        task=QUEUE_DEPTH_TASK,
        defaults={
            "name": "Emit Celery queue depth",
            "interval": every_minute,
            "enabled": True,
        },
    )
    periodic_task.objects.get_or_create(
        task=FAILURE_RATE_TASK,
        defaults={
            "name": "Check reply failure rate",
            "interval": every_five_minutes,
            "enabled": True,
        },
    )


def remove_beat_schedule(apps, schema_editor):
    periodic_task = apps.get_model("django_celery_beat", "PeriodicTask")
    periodic_task.objects.filter(
        task__in=[QUEUE_DEPTH_TASK, FAILURE_RATE_TASK],
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("conversations", "0005_message_metadata"),
        ("django_celery_beat", "0019_alter_periodictasks_options"),
    ]

    operations = [
        migrations.RunPython(create_beat_schedule, remove_beat_schedule),
    ]
