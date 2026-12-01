"""Signal receivers — the host's notification + automation layer.

trugreen-approvals owns no delivery: it emits a signal at every transition and the
host project decides what to do. This module connects a receiver to *every* signal the
package defines (printing a human-readable notification), plus the documented
dependency-driven ``reset`` pattern keyed off a domain model (``Vendor``).
"""

from __future__ import annotations

import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from trugreen_approvals import selectors, services
from trugreen_approvals.signals import (
    acknowledgement_requested,
    level_approved,
    level_auto_approved,
    level_overdue,
    level_skipped,
    level_reached,
    request_approved,
    request_bounced,
    request_acknowledged,
    request_cancelled,
    request_rejected,
    request_reset,
    request_resubmitted,
    request_returned,
    request_sent_back,
    request_submitted,
)

from .models import PurchaseOrder, Vendor

log = logging.getLogger("purchasing.approvals")
User = get_user_model()


def _who(user_ids):
    if not user_ids:
        return "(nobody)"
    names = list(User.objects.filter(pk__in=user_ids).values_list("username", flat=True))
    return ", ".join(names) or str(list(user_ids))


def _notify(message: str) -> None:
    """Stand-in for email/Slack/Celery delivery — just logs to the console."""
    log.info("🔔 NOTIFY: %s", message)


# --------------------------------------------------------------------------- #
# One receiver per package signal.
# --------------------------------------------------------------------------- #
@receiver(request_submitted)
def on_submitted(sender, request, **kwargs):
    _notify(f"Request #{request.pk} submitted for {request.target} by user {request.requested_by}.")


@receiver(level_reached)
def on_level_reached(sender, request, level_no, name, eligible_user_ids, **kwargs):
    # The signal hands us the eligible approver ids so we can notify exactly the right
    # people without re-querying. Defer the "send" until the tx commits.
    label = name or f"Level {level_no}"
    approvers = _who(eligible_user_ids)
    transaction.on_commit(
        lambda: _notify(
            f"Request #{request.pk} awaits approval at {label}. Approvers: {approvers}."
        )
    )


@receiver(level_approved)
def on_level_approved(sender, request, level_no, by_user, **kwargs):
    _notify(f"Request #{request.pk}: level {level_no} approved by {by_user}.")


@receiver(request_approved)
def on_approved(sender, request, **kwargs):
    _notify(f"Request #{request.pk} fully APPROVED. 🎉")


@receiver(request_rejected)
def on_rejected(sender, request, by_user, **kwargs):
    _notify(f"Request #{request.pk} REJECTED (terminal) by {by_user}.")


@receiver(request_bounced)
def on_bounced(sender, request, by_user, **kwargs):
    _notify(f"Request #{request.pk} BOUNCED to requestor by {by_user}; resubmit restarts at L1.")


@receiver(request_sent_back)
def on_sent_back(sender, request, by_user, from_level, to_level, **kwargs):
    _notify(f"Request #{request.pk} sent back from L{from_level} to L{to_level} by {by_user}.")


@receiver(request_returned)
def on_returned(sender, request, by_user, resume_level, **kwargs):
    _notify(
        f"Request #{request.pk} returned to requestor by {by_user}; "
        f"resume at L{resume_level} on resubmit."
    )


@receiver(request_resubmitted)
def on_resubmitted(sender, request, by_user, resume_level, **kwargs):
    _notify(f"Request #{request.pk} resubmitted by {by_user}; resuming at L{resume_level}.")


@receiver(request_reset)
def on_reset(sender, request, reason, new_matrix_version, cycle, **kwargs):
    _notify(
        f"Request #{request.pk} RESET (cycle {cycle}, matrix v{new_matrix_version}). "
        f"Reason: {reason or 'n/a'}."
    )


@receiver(request_cancelled)
def on_cancelled(sender, request, by_user, **kwargs):
    _notify(f"Request #{request.pk} CANCELLED by {by_user}.")


# --------------------------------------------------------------------------- #
# 0.5 signals (only sent when the matching optional feature is enabled).
# --------------------------------------------------------------------------- #
@receiver(level_skipped)
def on_level_skipped(sender, request, level_no, min_amount, **kwargs):
    _notify(f"Request #{request.pk}: level {level_no} skipped (amount below {min_amount}).")


@receiver(level_auto_approved)
def on_level_auto_approved(sender, request, level_no, by_user, overdue_days, **kwargs):
    _notify(
        f"Request #{request.pk}: level {level_no} auto-approved by {by_user} "
        f"after {overdue_days} overdue day(s)."
    )


@receiver(level_overdue)
def on_level_overdue(sender, request, level_no, overdue_days, **kwargs):
    # Sent on every scheduler run while overdue; a real host would deduplicate.
    _notify(f"Request #{request.pk}: level {level_no} is {overdue_days} day(s) overdue.")


@receiver(acknowledgement_requested)
def on_acknowledgement_requested(sender, request, user_ids, **kwargs):
    _notify(f"Request #{request.pk} rejected; acknowledgement due from {_who(user_ids)}.")


@receiver(request_acknowledged)
def on_request_acknowledged(sender, request, by_user, remaining, **kwargs):
    _notify(f"Request #{request.pk} acknowledged by {by_user}; {remaining} still owing.")


# --------------------------------------------------------------------------- #
# Dependency-driven reset (host wiring, NOT part of the package).
#
# When a Vendor is blacklisted, re-run approval on every request attached to that
# vendor's purchase orders. This is the canonical `services.reset` use case.
# --------------------------------------------------------------------------- #
@receiver(post_save, sender=Vendor)
def reset_requests_on_vendor_change(sender, instance: Vendor, created, **kwargs):
    if created or not instance.is_blacklisted:
        return
    for po in PurchaseOrder.objects.filter(vendor=instance):
        for req in selectors.requests_for_target(po):
            services.reset(req, reason=f"Vendor '{instance.name}' blacklisted")
