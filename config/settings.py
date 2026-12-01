"""
Django settings for the trugreen-approvals sample project.

This is a deliberately small host project whose only job is to showcase every
feature of the ``trugreen-approvals`` package, running in **site-scoped** mode.

The two integration points to notice:
  1. ``INSTALLED_APPS`` includes ``django.contrib.contenttypes``, ``rest_framework``
     and ``trugreen_approvals`` (all required by the package).
  2. ``TRUGREEN_APPROVALS`` below turns on site-scoped mode by pointing ``SITE_MODEL``
     at our own ``purchasing.Site`` model — showcasing the swappable site target.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-insecure-secret-key-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",  # required by trugreen_approvals (generic FK)
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third-party
    "rest_framework",  # required by trugreen_approvals (REST API)
    # the package under showcase
    "trugreen_approvals",
    # this sample's domain app
    "purchasing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --------------------------------------------------------------------------- #
# Database — trugreen-approvals v1 supports PostgreSQL only.
# Configured via env vars (mirrors the package's own test settings).
# --------------------------------------------------------------------------- #
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("TGA_DB_NAME", "sample_trugreen_approvals"),
        "USER": os.environ.get("TGA_DB_USER", "shyam"),
        "PASSWORD": os.environ.get("TGA_DB_PASSWORD", ""),
        "HOST": os.environ.get("TGA_DB_HOST", "localhost"),
        "PORT": os.environ.get("TGA_DB_PORT", "5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Signal receivers in purchasing/receivers.py "send" notifications — print them to the
# console so the showcase is visible without an SMTP server.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Surface the "🔔 NOTIFY" lines emitted by the signal receivers on the console.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "purchasing.approvals": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}

# --------------------------------------------------------------------------- #
# trugreen-approvals configuration (SITE-SCOPED mode)
# --------------------------------------------------------------------------- #
# Setting SITE_MODEL switches the package into site-scoped mode: a request's scope is
# the pair (site, module_id). We point it at our own purchasing.Site model to also
# demonstrate the swappable-site-target feature. (Use "trugreen_approvals.ApprovalSite"
# to lean on the built-in site model instead.)
TRUGREEN_APPROVALS = {
    "SITE_MODEL": "purchasing.Site",
    "DEFAULT_REJECT_BEHAVIOR": "TERMINAL",
    "DEFAULT_SEND_BACK_ENABLED": True,
    "DEFAULT_SEND_BACK_TARGET": "PREVIOUS_STEP",
    "MAX_LEVELS": 128,
    "API_PREFIX": "approvals",  # REST API mounts under /approvals/
    "AUTODISCOVER": True,  # auto-import purchasing/approvals.py on startup
    # 0.5 features: every one is OPTIONAL and off by default. The sample turns them all on
    # to showcase them; a host upgrading from 0.4.0 needs none of these lines.
    "ENABLE_SEND_BACK_TARGET": True,  # send back to a chosen level (or the Maker)
    "ENABLE_CONDITIONAL_LEVELS": True,  # level.min_amount skips small requests
    "ENABLE_ACTION_METADATA": True,  # metadata= on approve/reject/send_back/resubmit
    "ENABLE_LEVEL_TIMEOUTS": True,  # services.process_timeouts from a scheduler
    "ENABLE_REJECT_ACK": True,  # terminal rejects need acknowledgement
    "ENABLE_AMOUNT_UPDATE": True,  # amount= on resubmit/reset
    "ENABLE_RESUBMIT_BY_PEER": True,  # no RESUBMIT_PERMISSION set: no peer permitted, only the requestor resubmits
    "ENABLE_DISTINCT_APPROVERS": True,  # one user cannot approve two levels
}

# --------------------------------------------------------------------------- #
# Django REST Framework
# --------------------------------------------------------------------------- #
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
}
