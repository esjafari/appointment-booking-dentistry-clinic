'''Celery tasks for accounts.'''

from celery import shared_task
from django.core.management import call_command


@shared_task
def flush_expired_tokens():
    '''Delete expired outstanding tokens and their blacklist rows.'''
    call_command("flushexpiredtokens")
