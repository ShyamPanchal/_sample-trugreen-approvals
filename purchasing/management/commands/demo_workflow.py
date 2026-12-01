"""End-to-end showcase of the trugreen-approvals service API + selectors + signals.

Run AFTER `seed_approvals`. Re-runnable: it creates fresh PurchaseOrder / ExpenseClaim
rows each time. Every scenario prints the request state (status, current level, per-level
snapshot, action trail) after each transition, and the signal receivers in
``purchasing/receivers.py`` print "🔔 NOTIFY" lines as the package emits signals.

Scenarios:
  1. Happy path        — NORTH PO, approve through 3 levels → APPROVED
  2. Terminal reject    — NORTH PO, reject at L1 → REJECTED
  3. Bounce + resubmit  — SOUTH PO (BOUNCE), reject → BOUNCED, resubmit → restart L1
  4. Send-back PREV_STEP — NORTH PO, send back L2→L1, re-approve
  5. Send-back REQUESTOR — SOUTH PO, send back to requestor, resubmit → resume
  6. Dependency reset   — blacklist a Vendor → resets its PO's open request (cycle+1)
  7. Cancel             — submit then cancel
  8. Auto-approve       — SOUTH ExpenseClaim, 0-level matrix → APPROVED on submit
  9. Selectors          — pending_for_user / returned_to / history_for / requests_for_target
 10. Conditional skip   — NORTH/43 PO of 50,000: Senior level skipped
 11. DOA→Checker→Maker  — chained send-back targets, resubmit with metadata
 12. Timeout auto-approve — overdue DOA level approved by the system user
 13. Over-cap hold      — overdue DOA level above the cap is only flagged
 14. Reject acknowledgements — everyone who acted acknowledges a terminal reject
 15. Amount update      — resubmit with a higher amount reopens the Senior level

Scenarios 10-15 use the optional 0.5 features (all enabled in config/settings.py).
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from trugreen_approvals import selectors, services
from trugreen_approvals.enums import RequestStatus

from purchasing.models import ExpenseClaim, PurchaseOrder, Site, Vendor

User = get_user_model()

PO_MODULE = 42
EXPENSE_MODULE = 7
V05_MODULE = 43


class Command(BaseCommand):
    help = "Walk every approval lifecycle path end-to-end (run after seed_approvals)."

    def handle(self, *args, **options):
        try:
            self.users = {u.username: u for u in User.objects.all()}
            self.north = Site.objects.get(code="NORTH")
            self.south = Site.objects.get(code="SOUTH")
            self.vendor = Vendor.objects.first()
        except (Site.DoesNotExist, KeyError):
            raise CommandError("Run `python manage.py seed_approvals` first.")
        if "alice" not in self.users:
            raise CommandError("Run `python manage.py seed_approvals` first.")

        self._n = PurchaseOrder.objects.count() + ExpenseClaim.objects.count()

        self.scenario_happy_path()
        self.scenario_terminal_reject()
        self.scenario_bounce_resubmit()
        self.scenario_send_back_previous_step()
        self.scenario_send_back_requestor()
        self.scenario_dependency_reset()
        self.scenario_cancel()
        self.scenario_auto_approve()
        self.scenario_selectors()
        self.scenario_conditional_skip()
        self.scenario_doa_checker_maker()
        self.scenario_timeout_auto_approve()
        self.scenario_over_cap_hold()
        self.scenario_reject_acknowledgements()
        self.scenario_amount_update()

        self.stdout.write(self.style.SUCCESS("\nAll scenarios complete."))

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    def _next(self):
        self._n += 1
        return self._n

    def mk_po(self, site, vendor=None):
        n = self._next()
        return PurchaseOrder.objects.create(
            reference=f"PO-{n:04d}", amount=Decimal("1000.00"), site=site, vendor=vendor
        )

    def mk_claim(self, site):
        n = self._next()
        return ExpenseClaim.objects.create(
            reference=f"EXP-{n:04d}", amount=Decimal("250.00"), site=site
        )

    def header(self, title):
        self.stdout.write(self.style.MIGRATE_HEADING(f"\n=== {title} ==="))

    def show(self, req, note=""):
        req.refresh_from_db()
        levels = " | ".join(
            f"L{lvl.level_no}:{lvl.display_name}={lvl.status}"
            for lvl in req.levels.order_by("level_no")
        )
        trail = " → ".join(
            f"{a.action}@L{a.level_no or '-'}(c{a.cycle})" for a in req.actions.order_by("id")
        )
        prefix = f"  {note} " if note else "  "
        self.stdout.write(
            f"{prefix}[#{req.pk}] status={req.status} current_level={req.current_level} "
            f"cycle={req.cycle}"
        )
        if levels:
            self.stdout.write(f"      levels:  {levels}")
        if trail:
            self.stdout.write(f"      actions: {trail}")

    # ------------------------------------------------------------------ #
    # Scenarios
    # ------------------------------------------------------------------ #
    def scenario_happy_path(self):
        self.header("1. Happy path — NORTH PO, 3 levels, approve to APPROVED")
        po = self.mk_po(self.north)
        req = services.submit(target=po, requested_by=self.users["alice"])
        self.show(req, "submit:")
        req = services.approve(req, user=self.users["bob"], comment="Store OK")
        self.show(req, "approve L1:")
        req = services.approve(req, user=self.users["carol"], comment="Regional OK")
        self.show(req, "approve L2:")
        req = services.approve(req, user=self.users["dave"], comment="Finance OK")
        self.show(req, "approve L3:")
        assert req.status == RequestStatus.APPROVED

    def scenario_terminal_reject(self):
        self.header("2. Terminal reject — NORTH PO, reject at L1 → REJECTED")
        po = self.mk_po(self.north)
        req = services.submit(target=po, requested_by=self.users["alice"])
        req = services.reject(req, user=self.users["bob"], comment="Budget exceeded")
        self.show(req, "reject L1:")
        assert req.status == RequestStatus.REJECTED

    def scenario_bounce_resubmit(self):
        self.header("3. Bounce + resubmit — SOUTH PO (BOUNCE), reject → BOUNCED → resubmit")
        po = self.mk_po(self.south)
        req = services.submit(target=po, requested_by=self.users["alice"])
        self.show(req, "submit:")
        req = services.reject(req, user=self.users["bob"], comment="Fix the quote")
        self.show(req, "reject (BOUNCE):")
        assert req.status == RequestStatus.BOUNCED
        req = services.resubmit(req, user=self.users["alice"])
        self.show(req, "resubmit (restart L1, cycle+1):")
        req = services.approve(req, user=self.users["bob"])
        req = services.approve(req, user=self.users["dave"])
        self.show(req, "approve through:")
        assert req.status == RequestStatus.APPROVED

    def scenario_send_back_previous_step(self):
        self.header("4. Send-back PREVIOUS_STEP — NORTH PO, L2 → L1, re-approve")
        po = self.mk_po(self.north)
        req = services.submit(target=po, requested_by=self.users["alice"])
        req = services.approve(req, user=self.users["bob"])
        self.show(req, "approve L1 (now at L2):")
        req = services.send_back(req, user=self.users["carol"], comment="Need store detail")
        self.show(req, "send_back L2→L1:")
        req = services.approve(req, user=self.users["bob"], comment="Re-approved")
        req = services.approve(req, user=self.users["carol"])
        req = services.approve(req, user=self.users["dave"])
        self.show(req, "approve to finish:")
        assert req.status == RequestStatus.APPROVED

    def scenario_send_back_requestor(self):
        self.header("5. Send-back REQUESTOR — SOUTH PO, return to requestor, resubmit resumes")
        po = self.mk_po(self.south)
        req = services.submit(target=po, requested_by=self.users["alice"])
        req = services.approve(req, user=self.users["bob"])
        self.show(req, "approve L1 (now at L2):")
        req = services.send_back(req, user=self.users["dave"], comment="Confirm delivery date")
        self.show(req, "send_back → RETURNED:")
        assert req.status == RequestStatus.RETURNED
        req = services.resubmit(req, user=self.users["alice"])
        self.show(req, "resubmit (resume at returned_from_level):")
        req = services.approve(req, user=self.users["dave"])
        self.show(req, "approve:")
        assert req.status == RequestStatus.APPROVED

    def scenario_dependency_reset(self):
        self.header("6. Dependency reset — blacklist Vendor → resets its PO's open request")
        po = self.mk_po(self.north, vendor=self.vendor)
        req = services.submit(target=po, requested_by=self.users["alice"])
        req = services.approve(req, user=self.users["bob"])
        self.show(req, "before (approved L1, at L2):")
        # Blacklisting the vendor fires the post_save receiver → services.reset(...)
        self.vendor.is_blacklisted = True
        self.vendor.save()
        self.show(req, "after vendor blacklist (reset, cycle+1, back at L1):")
        assert req.status == RequestStatus.PENDING and req.current_level == 1

    def scenario_cancel(self):
        self.header("7. Cancel — submit then cancel")
        po = self.mk_po(self.north)
        req = services.submit(target=po, requested_by=self.users["alice"])
        req = services.cancel(req, user=self.users["alice"])
        self.show(req, "cancel:")
        assert req.status == RequestStatus.CANCELLED

    def scenario_auto_approve(self):
        self.header("8. Auto-approve — SOUTH ExpenseClaim, 0-level matrix → APPROVED on submit")
        claim = self.mk_claim(self.south)
        req = services.submit(target=claim, requested_by=self.users["alice"])
        self.show(req, "submit (no levels):")
        assert req.status == RequestStatus.APPROVED

    def scenario_selectors(self):
        self.header("9. Selectors — read-side queries")
        # Leave one request pending for bob and one returned to alice.
        po_pending = self.mk_po(self.north)
        services.submit(target=po_pending, requested_by=self.users["alice"])

        po_returned = self.mk_po(self.south)
        r = services.submit(target=po_returned, requested_by=self.users["alice"])
        services.send_back(r, user=self.users["bob"])  # SOUTH L1 send-back → returns to requestor

        pending = selectors.pending_for_user(self.users["bob"])
        returned = selectors.returned_to(self.users["alice"])
        active = selectors.active_matrix(PO_MODULE, site=self.north)
        history = selectors.history_for(po_returned)
        all_reqs = selectors.requests_for_target(po_returned)

        self.stdout.write(f"  pending_for_user(bob):        {pending.count()} request(s)")
        self.stdout.write(f"  returned_to(alice):           {returned.count()} request(s)")
        self.stdout.write(
            f"  active_matrix(42, NORTH):     v{active.version} "
            f"({active.levels.count()} levels, {active.reject_behavior})"
        )
        self.stdout.write(f"  history_for(po_returned):     {history.count()} action(s)")
        self.stdout.write(f"  requests_for_target(po):      {all_reqs.count()} request(s)")

    # ------------------------------------------------------------------ #
    # v0.5 scenarios (NORTH / module 43: Checker -> Senior (>=100k) -> DOA)
    # ------------------------------------------------------------------ #
    def mk_v05(self, amount):
        po = self.mk_po(self.north)
        req = services.submit(
            target=po, requested_by=self.users["alice"], module_id=V05_MODULE, amount=amount
        )
        return req

    def statuses(self, req):
        return {lvl.level_no: lvl.status for lvl in req.levels.all()}

    def age_level(self, req, level_no, days):
        """Pretend the level was entered ``days`` ago, so the scheduler sees it overdue."""
        req.levels.filter(level_no=level_no).update(entered_at=timezone.now() - timedelta(days=days))

    def run_timeouts(self, req):
        # Pick this request's outcome by request_id (the scheduler may report others too).
        outcomes = services.process_timeouts(timezone.now(), self.users["system"])
        mine = [o for o in outcomes if o.request_id == req.pk]
        assert len(mine) == 1, mine
        return mine[0]

    def scenario_conditional_skip(self):
        self.header("10. Conditional skip — 50,000 is below the Senior level's 100,000 minimum")
        req = self.mk_v05(Decimal("50000.00"))
        self.show(req, "submit:")
        assert self.statuses(req)[2] == "SKIPPED"
        req = services.approve(req, user=self.users["bob"])
        self.show(req, "approve L1 (L2 skipped):")
        assert req.current_level == 3

    def scenario_doa_checker_maker(self):
        self.header("11. DOA -> Checker -> Maker — chained send-back targets")
        req = self.mk_v05(Decimal("200000.00"))
        req = services.approve(req, user=self.users["bob"])
        req = services.approve(req, user=self.users["carol"])
        req = services.send_back(
            req, user=self.users["dave"], target_level=1, metadata={"reason_code": "R01"}
        )
        self.show(req, "DOA sends back to Checker:")
        assert req.current_level == 1
        req = services.send_back(req, user=self.users["bob"], target_level=0)
        self.show(req, "Checker sends back to Maker:")
        assert req.status == RequestStatus.RETURNED
        req = services.resubmit(
            req,
            user=self.users["alice"],
            comment="Rate fixed",
            metadata={"changed_fields": ["rate"]},
        )
        self.show(req, "Maker resubmits:")
        assert req.current_level == 1

    def scenario_timeout_auto_approve(self):
        self.header("12. Timeout auto-approve — DOA level overdue, within the 500,000 cap")
        req = self.mk_v05(Decimal("200000.00"))
        req = services.approve(req, user=self.users["bob"])
        req = services.approve(req, user=self.users["carol"])
        assert req.current_level == 3
        self.age_level(req, 3, 3)
        outcome = self.run_timeouts(req)
        self.show(req, f"process_timeouts -> {outcome.result}:")
        assert outcome.result == "AUTO_APPROVED"
        assert req.status == RequestStatus.APPROVED

    def scenario_over_cap_hold(self):
        self.header("13. Over-cap hold — overdue DOA level above the cap is only flagged")
        req = self.mk_v05(Decimal("600000.00"))
        req = services.approve(req, user=self.users["bob"])
        req = services.approve(req, user=self.users["carol"])
        self.age_level(req, 3, 3)
        outcome = self.run_timeouts(req)
        self.show(req, f"process_timeouts -> {outcome.result}:")
        assert outcome.result == "HELD"
        assert req.status == RequestStatus.PENDING

    def scenario_reject_acknowledgements(self):
        self.header("14. Reject acknowledgements — approvers who acted acknowledge the reject")
        req = self.mk_v05(Decimal("50000.00"))
        req = services.approve(req, user=self.users["bob"])
        req = services.reject(req, user=self.users["dave"], comment="No budget")
        self.show(req, "reject:")
        assert req.status == RequestStatus.REJECTED
        for name in ("alice", "bob"):  # positive pre-check: both owe an acknowledgement
            assert selectors.pending_acknowledgements_for(self.users[name]).filter(
                pk=req.pk
            ).exists()
        services.acknowledge(req, self.users["alice"])
        services.acknowledge(req, self.users["bob"])
        # Scoped to this request: alice may still owe acknowledgements on other rejects
        # (e.g. scenario 2's terminal reject, which also asks for one).
        for name in ("alice", "bob"):
            assert not selectors.pending_acknowledgements_for(self.users[name]).filter(
                pk=req.pk
            ).exists()
        self.stdout.write("  alice and bob acknowledged; nothing pending on this request")

    def scenario_amount_update(self):
        self.header("15. Amount update — resubmit at 150,000 reopens the Senior level")
        req = self.mk_v05(Decimal("50000.00"))
        assert self.statuses(req)[2] == "SKIPPED"
        req = services.send_back(req, user=self.users["bob"], target_level=0)
        req = services.resubmit(req, user=self.users["alice"], amount=Decimal("150000.00"))
        self.show(req, "resubmit with higher amount:")
        assert self.statuses(req)[2] == "PENDING"
        assert req.current_level == 1
