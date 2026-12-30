'''Create the daily periodic task that flushes expired tokens.'''

from django.db import migrations

PERIODIC_TASK_NAME = "Flush expired tokens"
PERIODIC_TASK = "apps.accounts.tasks.flush_expired_tokens"


def create_beat_schedule(apps, schema_editor):
    IntervalSchedule = apps.get_model("django_celery_beat", "IntervalSchedule")
    PeriodicTask = apps.get_model("django_celery_beat", "PeriodicTask")

    interval, _ = IntervalSchedule.objects.get_or_create(
        every=1, period="days"
    )
    task, created = PeriodicTask.objects.get_or_create(
        name=PERIODIC_TASK_NAME,
        defaults={
            "task": PERIODIC_TASK,
            "interval": interval,
            "enabled": True,
        },
    )
    if not created:
        task.task = PERIODIC_TASK
        task.interval = interval
        task.enabled = True
        task.save(update_fields=["task", "interval", "enabled"])


def remove_beat_schedule(apps, schema_editor):
    IntervalSchedule = apps.get_model("django_celery_beat", "IntervalSchedule")
    PeriodicTask = apps.get_model("django_celery_beat", "PeriodicTask")

    PeriodicTask.objects.filter(name=PERIODIC_TASK_NAME).delete()
    interval = IntervalSchedule.objects.filter(every=1, period="days").first()
    if interval is not None and not PeriodicTask.objects.filter(
        interval=interval
    ).exists():
        interval.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0001_initial"),
        ("token_blacklist", "0013_alter_blacklistedtoken_options_and_more"),
        ("django_celery_beat", "0019_alter_periodictasks_options"),
    ]

    operations = [
        migrations.RunPython(create_beat_schedule, remove_beat_schedule),
    ]
