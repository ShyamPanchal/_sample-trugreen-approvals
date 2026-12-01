"""Seed sites, users, approval matrices and scope policy for the showcase.

Idempotent: re-running won't duplicate users/sites, and it only publishes a matrix for
a scope that doesn't already have an active one. Everything here uses the package's
public authoring API — ``services.publish_matrix`` (which validates) and the config
models — exactly as a real host project would.

Scopes created (site-scoped mode → scope = (site, module_id)):

  NORTH / module 42 (PurchaseOrder)  3 levels: Store→Regional→Finance   reject TERMINAL
  SOUTH / module 42 (PurchaseOrder)  2 levels: Store→Finance            reject BOUNCE
  NORTH / module 7  (ExpenseClaim)   1 level:  Manager                  reject TERMINAL
  SOUTH / module 7  (ExpenseClaim)   0 levels → AUTO-APPROVE on submit
  NORTH / module 43 (PO v0.5 demo)   Checker → Senior (>= 100,000) → DOA, with the
                                     optional 0.5 level settings (see _publish_v05)

Send-back policy is per-site in site-scoped mode:
  NORTH  send-back enabled, target PREVIOUS_STEP
  SOUTH  send-back enabled, target REQUESTOR
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from trugreen_approvals import selectors, services
from trugreen_approvals.models import (
    ApprovalLevel,
    ApprovalLevelApprover,
    ApprovalLevelGroup,
    ApprovalMatrix,
    ApprovalScopeConfig,
)

from purchasing.models import Site, Vendor

User = get_user_model()

PO_MODULE = 42
EXPENSE_MODULE = 7
V05_MODULE = 43


class Command(BaseCommand):
    help = "Seed sites, users, approval matrices and scope policy for the showcase."

    @transaction.atomic
    def handle(self, *args, **options):
        users = self._seed_users()
        north = self._site("NORTH", "Northern Region")
        south = self._site("SOUTH", "Southern Region")
        self._vendor("Acme Supplies")

        # Per-site send-back policy.
        self._scope_policy(north, enabled=True, target="PREVIOUS_STEP")
        self._scope_policy(south, enabled=True, target="REQUESTOR")

        # Matrices per (site, module).
        self._publish(
            site=north,
            module_id=PO_MODULE,
            reject_behavior="TERMINAL",
            levels=[
                ("Store", [users["bob"]]),
                ("Regional", [users["carol"]]),
                ("Finance", [users["dave"]]),
            ],
        )
        self._publish(
            site=south,
            module_id=PO_MODULE,
            reject_behavior="BOUNCE",
            levels=[
                ("Store", [users["bob"]]),
                ("Finance", [users["dave"]]),
            ],
        )
        self._publish(
            site=north,
            module_id=EXPENSE_MODULE,
            reject_behavior="TERMINAL",
            levels=[("Manager", [users["erin"]])],
        )
        # 0-level matrix → auto-approve on submit.
        self._publish(
            site=south,
            module_id=EXPENSE_MODULE,
            reject_behavior="TERMINAL",
            levels=[],
        )

        # 0.5 demo matrix: per-level optional settings (all nullable in the package).
        self._publish(
            site=north,
            module_id=V05_MODULE,
            reject_behavior="TERMINAL",
            levels=[
                ("Checker", [users["bob"]], {"allowed_send_back_targets": [0]}),
                ("Senior", [users["carol"]], {"min_amount": Decimal("100000.00")}),
                (
                    "DOA",
                    [users["dave"]],
                    {
                        "allowed_send_back_targets": [1],
                        "timeout_days": 2,
                        "timeout_action": "AUTO_APPROVE",
                        "auto_approve_cap": Decimal("500000.00"),
                    },
                ),
            ],
        )

        self.stdout.write(self.style.SUCCESS("Seed complete. Run: python manage.py demo_workflow"))

    # ------------------------------------------------------------------ #
    def _seed_users(self):
        specs = {
            "alice": "Alice (requestor)",
            "bob": "Bob (store approver)",
            "carol": "Carol (regional approver)",
            "dave": "Dave (finance approver)",
            "erin": "Erin (expense manager)",
            "system": "System (scheduler)",
        }
        users = {}
        for username, label in specs.items():
            user, created = User.objects.get_or_create(
                username=username, defaults={"first_name": label}
            )
            if created:
                user.set_password("password123")
                user.save(update_fields=["password"])
            users[username] = user
        self.stdout.write(f"Users: {', '.join(users)}")
        return users

    def _site(self, code, name):
        site, _ = Site.objects.get_or_create(code=code, defaults={"name": name})
        return site

    def _vendor(self, name):
        vendor, _ = Vendor.objects.get_or_create(name=name)
        return vendor

    def _scope_policy(self, site, *, enabled, target):
        ApprovalScopeConfig.objects.update_or_create(
            site=site,
            module_id=None,
            defaults={"send_back_enabled": enabled, "send_back_target": target},
        )

    def _publish(self, *, site, module_id, reject_behavior, levels):
        scope = f"{site.code}/module {module_id}"
        if selectors.active_matrix(module_id, site=site) is not None:
            self.stdout.write(f"  matrix for {scope} already active — skipping")
            return

        next_version = (
            ApprovalMatrix.objects.filter(site=site, module_id=module_id).count() + 1
        )
        matrix = ApprovalMatrix.objects.create(
            site=site,
            module_id=module_id,
            version=next_version,
            reject_behavior=reject_behavior,
        )
        # A level is (name, approvers) or (name, approvers, optional 0.5 level fields).
        for idx, (name, approvers, *extra) in enumerate(levels, start=1):
            level = ApprovalLevel.objects.create(
                matrix=matrix, level_no=idx, name=name, **(extra[0] if extra else {})
            )
            group = ApprovalLevelGroup.objects.create(level=level)  # unbounded group
            for user in approvers:
                ApprovalLevelApprover.objects.create(group=group, user=user)

        services.publish_matrix(matrix)  # validates + activates
        shape = f"{len(levels)} level(s)" if levels else "0 levels (auto-approve)"
        self.stdout.write(
            self.style.SUCCESS(f"  published {scope} v{next_version}: {shape}, {reject_behavior}")
        )
