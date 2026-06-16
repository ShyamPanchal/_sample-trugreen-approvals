"""Domain models for the sample.

None of these models know anything about approvals — that's the whole point of
trugreen-approvals: you attach workflows with a ``register()`` call (see
``approvals.py``) instead of subclassing or editing the model.
"""

from __future__ import annotations

from django.db import models


class Site(models.Model):
    """Host-defined site model.

    Referenced by ``TRUGREEN_APPROVALS["SITE_MODEL"] = "purchasing.Site"``, which puts
    the package into site-scoped mode. A request's scope becomes ``(site, module_id)``.
    """

    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=200)

    def __str__(self):
        return f"{self.code} — {self.name}"


class Vendor(models.Model):
    """A purchase-order dependency.

    Demonstrates application-triggered ``services.reset``: when a vendor is blacklisted
    (or otherwise changes materially), the host re-runs approval on every open/closed
    request attached to that vendor's purchase orders. See ``receivers.py``.
    """

    name = models.CharField(max_length=200)
    is_blacklisted = models.BooleanField(default=False)

    def __str__(self):
        return self.name


class PurchaseOrder(models.Model):
    """Approvable model #1 — registered against module 42."""

    reference = models.CharField(max_length=50, unique=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    # `site` is the attribute the registry reads to resolve scope (default_site_field).
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="purchase_orders")
    vendor = models.ForeignKey(
        Vendor, on_delete=models.PROTECT, related_name="purchase_orders", null=True, blank=True
    )

    def __str__(self):
        return f"{self.reference} (${self.amount})"


class ExpenseClaim(models.Model):
    """Approvable model #2 — registered against module 7.

    Shows that one generic ``ApprovalRequest`` table serves multiple models, each in
    its own scope.
    """

    reference = models.CharField(max_length=50, unique=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="expense_claims")

    def __str__(self):
        return f"{self.reference} (${self.amount})"
