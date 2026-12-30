"""Celery application configuration for Sparkwings License Hub 2.0."""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("licensehub_v2")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
