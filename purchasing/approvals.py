"""Attach approval workflows to domain models.

This module is auto-imported on startup by trugreen-approvals (because
``TRUGREEN_APPROVALS["AUTODISCOVER"]`` is on). Registration is the only thing the
package needs from us to start serving approvals on these models — no subclassing,
no model edits.

``default_site_field="site"`` tells the registry which attribute on each target yields
its Site, so ``services.submit(target=..., requested_by=...)`` can resolve the
``(site, module_id)`` scope without the caller passing the site explicitly.
"""

from trugreen_approvals import register

from .models import ExpenseClaim, PurchaseOrder

register(PurchaseOrder, default_module_id=42, default_site_field="site")
register(ExpenseClaim, default_module_id=7, default_site_field="site")
