"""Fail on unexpected Django deployment warnings without enrolling a shared host in HSTS preload."""

import os
import secrets

import django
from django.core.checks import WARNING, run_checks

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app.settings")
os.environ["CHURN_DEMO"] = "1"
os.environ["CHURN_HTTPS"] = "1"
os.environ.setdefault("SECRET_KEY", secrets.token_urlsafe(64))
django.setup()

# HSTS is scoped to this service. It does not control subdomains or require browser preloading.
host_policy = {"security.W005", "security.W021"}
warnings = [
    message
    for message in run_checks(include_deployment_checks=True)
    if message.level >= WARNING and message.id not in host_policy
]
if warnings:
    raise SystemExit("\n".join(map(str, warnings)))
print("Django deployment checks passed for a single HTTPS host")
