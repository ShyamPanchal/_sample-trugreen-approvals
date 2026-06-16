from django.apps import AppConfig


class PurchasingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "purchasing"

    def ready(self):
        # Connect our signal receivers (notifications + dependency-driven reset).
        # trugreen_approvals auto-imports purchasing/approvals.py itself when
        # AUTODISCOVER is on, so the model registrations don't need wiring here.
        from . import receivers  # noqa: F401
