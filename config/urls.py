"""URL configuration for the sample project.

The single integration line is the last entry: including
``trugreen_approvals.api.urls`` mounts the whole REST API under the package's
configured ``API_PREFIX`` (``approvals`` here), e.g. ``/approvals/requests/``.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    # Login/logout for DRF's browsable API (handy for clicking through the endpoints).
    path("api-auth/", include("rest_framework.urls")),
    # The trugreen-approvals REST API: /approvals/requests/, /approvals/matrices/, ...
    path("", include("trugreen_approvals.api.urls")),
]
