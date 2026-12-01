# sample-trugreen-approvals

A runnable Django host project that showcases **every feature** of the
[`trugreen-approvals`](https://dev.azure.com/Truboard-Tech/TruGreen%20Product/_artifacts/feed/truboard-python/PyPI/trugreen-approvals/overview/0.5.0)
package (v0.5.0) — multi-level approval workflows attached to ordinary Django models
with a single `register()` call.

This project runs in **site-scoped mode**: a request's scope is the pair
`(site, module_id)`, and `SITE_MODEL` points at our own `purchasing.Site` model (which
also demonstrates the swappable site target).

## What it demonstrates

| Feature | Where to look |
|---|---|
| Model registration (no subclassing) | [purchasing/approvals.py](purchasing/approvals.py) |
| Site-scoped mode + swappable `SITE_MODEL` | [config/settings.py](config/settings.py), [purchasing/models.py](purchasing/models.py) |
| Versioned, multi-level, named matrices + publish/validate | [seed_approvals.py](purchasing/management/commands/seed_approvals.py) + admin |
| 0-level matrix → auto-approve | `SOUTH / module 7` scope in the seed |
| Per-site send-back policy (`PREVIOUS_STEP` / `REQUESTOR`) | the seed's `ApprovalScopeConfig` rows |
| Reject `TERMINAL` vs `BOUNCE` | NORTH (terminal) vs SOUTH (bounce) PO matrices |
| Full service lifecycle (submit/approve/reject/send_back/resubmit/cancel) | [demo_workflow.py](purchasing/management/commands/demo_workflow.py) |
| Application-triggered `reset` (dependency-driven) | [purchasing/receivers.py](purchasing/receivers.py) (Vendor blacklist) |
| All selectors | `scenario_selectors` in [demo_workflow.py](purchasing/management/commands/demo_workflow.py) |
| All signals → notifications | [purchasing/receivers.py](purchasing/receivers.py) |
| 0.5, optional: conditional levels (`min_amount`) — flag `ENABLE_CONDITIONAL_LEVELS` | NORTH / module 43 "Senior" level; demo scenarios 10, 15 |
| 0.5, optional: send-back to a chosen level or the Maker — `ENABLE_SEND_BACK_TARGET` | demo scenario 11 |
| 0.5, optional: action metadata — `ENABLE_ACTION_METADATA` | demo scenario 11 |
| 0.5, optional: level timeouts, auto-approve with cap — `ENABLE_LEVEL_TIMEOUTS` | demo scenarios 12, 13 |
| 0.5, optional: reject acknowledgements — `ENABLE_REJECT_ACK` | demo scenario 14 |
| 0.5, optional: amount update on resubmit — `ENABLE_AMOUNT_UPDATE` | demo scenario 15 |
| 0.5, optional: resubmit by peer, distinct approvers — `ENABLE_RESUBMIT_BY_PEER`, `ENABLE_DISTINCT_APPROVERS` | flags enabled in [config/settings.py](config/settings.py); peer resubmit is not demonstrated (needs a host `RESUBMIT_PERMISSION`) |
| DRF REST API | [config/urls.py](config/urls.py) → `/approvals/...` |
| Django admin authoring | `/admin/` → "TRUGREEN APPROVALS" section |

## Seeded scopes

| Site | Module | Model | Levels | Reject | Send-back (per site) |
|---|---|---|---|---|---|
| NORTH | 42 | PurchaseOrder | Store → Regional → Finance | TERMINAL | enabled, PREVIOUS_STEP |
| SOUTH | 42 | PurchaseOrder | Store → Finance | BOUNCE | enabled, REQUESTOR |
| NORTH | 7  | ExpenseClaim | Manager | TERMINAL | (NORTH policy) |
| SOUTH | 7  | ExpenseClaim | _none_ → auto-approve | — | (SOUTH policy) |
| NORTH | 43 | PurchaseOrder (v0.5 demo) | Checker → Senior (≥ 100,000) → DOA (2-day timeout, auto-approve up to 500,000) | TERMINAL | (NORTH policy) |

Upgrading a host from 0.4.0 to 0.5.0 is `pip install` + `python manage.py migrate`; every 0.5
feature above is optional and off until its flag is set in `TRUGREEN_APPROVALS`.

Seeded users (password `password123`): `alice` (requestor), `bob` (store),
`carol` (regional), `dave` (finance), `erin` (expense manager).

## Setup

### 1. Install (Azure Artifacts feed)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -U pip keyring artifacts-keyring
pip install -r requirements.txt \
  --index-url https://pkgs.dev.azure.com/Truboard-Tech/_packaging/truboard-python/pypi/simple/
```

`artifacts-keyring` handles authentication to the private feed (interactively on first
use, or via a PAT in CI). Never commit a PAT.

### 2. PostgreSQL (v1 supports Postgres only)

```bash
cp .env.example .env          # adjust if your Postgres differs, then `source .env`
createdb sample_trugreen_approvals
```

### 3. Migrate, seed, and create an admin user

```bash
python manage.py migrate
python manage.py seed_approvals
python manage.py createsuperuser
```

## Explore it — three ways

### A) The scripted console showcase

```bash
python manage.py demo_workflow
```

Walks all nine lifecycle scenarios, printing the request state after each transition.
The `🔔 NOTIFY` lines come from the signal receivers in `purchasing/receivers.py`.

### B) Django admin (matrix authoring)

```bash
python manage.py runserver
```

Open <http://localhost:8000/admin/>. Under **TRUGREEN APPROVALS** you can create an
`ApprovalMatrix`, add `ApprovalLevel`s + approvers inline, then select the matrix and run
the **"Publish selected version"** action. `ApprovalRequest` shows the read-only snapshot
+ audit trail.

### C) REST API (browsable / curl)

Mounted under `/approvals/` (configurable via `API_PREFIX`). Log in at
<http://localhost:8000/api-auth/login/> to use the browsable API, or use basic auth with
curl. Submitting a request needs the target's `ContentType` id and `object_id`:

```bash
# Find the PurchaseOrder content-type id (via shell):
python manage.py shell -c "from django.contrib.contenttypes.models import ContentType; \
print(ContentType.objects.get(app_label='purchasing', model='purchaseorder').id)"

# Submit (site is derived from the PO's `site` field; module from the registration)
curl -u alice:password123 -X POST http://localhost:8000/approvals/requests/ \
  -H 'Content-Type: application/json' \
  -d '{"content_type": <CT_ID>, "object_id": <PO_ID>}'

# Act on a request
curl -u bob:password123 -X POST http://localhost:8000/approvals/requests/<ID>/approve/ \
  -H 'Content-Type: application/json' -d '{"comment": "LGTM"}'
curl -u bob:password123 -X POST http://localhost:8000/approvals/requests/<ID>/reject/ -d '{}'
curl -u bob:password123 -X POST http://localhost:8000/approvals/requests/<ID>/send-back/ -d '{}'
curl -u alice:password123 -X POST http://localhost:8000/approvals/requests/<ID>/resubmit/ -d '{}'
curl -u alice:password123 -X POST http://localhost:8000/approvals/requests/<ID>/cancel/ -d '{}'

# Read-side
curl -u bob:password123   http://localhost:8000/approvals/requests/mine/pending/
curl -u alice:password123 http://localhost:8000/approvals/requests/mine/returned/
curl -u admin:...         "http://localhost:8000/approvals/matrices/?module_id=42"
curl -u admin:...         "http://localhost:8000/approvals/scope-policy/?module_id=42"
```

> **Note:** there is **no reset endpoint** — `reset` is application-triggered only (see
> the Vendor-blacklist receiver). Matrices and scope-policy endpoints require a staff user.

## Switching to module-only mode

This sample uses site-scoped mode. To run the package in the default module-only mode
instead, set `TRUGREEN_APPROVALS["SITE_MODEL"] = None` in `config/settings.py` (scope
becomes just `module_id`; `site` is always NULL). Note v1 does **not** support switching
mode once data exists — choose at install time.
