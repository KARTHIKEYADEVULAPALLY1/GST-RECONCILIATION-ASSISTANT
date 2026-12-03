# GST Reconciliation Assistant — Test Report (v2.8.1)

**Date:** 3 December 2026 · **Environment:** Linux, Python 3.13 (CI: 3.12), Node.js 22, PostgreSQL 16, Docker Engine 29

## 1. Backend

| Suite | Tests | SQLite | PostgreSQL 16 |
|---|---|---|---|
| `test_normalizer.py` — GSTIN, invoice numbers, dates, Decimal conversion | 41 | ✅ | ✅ |
| `test_matching_engine.py` — exact, mismatch, PR/2B-only, duplicates, tolerance, rounding | 11 | ✅ | ✅ |
| `test_ingestion.py` — Excel/CSV parsing, errors, required columns | 6 | ✅ | ✅ |
| `test_gst_domain.py` — portal GSTR-2B layout (B2B + B2B-CDNR, two-row headers), CESS, Indian number formats, no silent row drops, credit/debit-note keying and sign handling, tax-head and cess mismatches, tolerance boundaries, document classifier, GSTIN check digit (warning only), export date formats | 51 | ✅ | ✅ |
| `test_security.py` — production config guards, security headers, tenant self-registration off, generic + throttled login, tampered/inactive tokens, Viewer/Reviewer RBAC, cross-tenant isolation | 18 | ✅ | ✅ |
| `test_workflow.py` — upload import report, size/type limits, tax-exposure summary, ordering & filters, review persistence & undo, re-upload invalidation, sign-off lock / re-open, manual-link safety, fresh reports with section selection, period uniqueness & audited delete | 11 | ✅ | ✅ |
| `test_registration.py` — sign-up creates firm + Admin, duplicate email, validation, disabled switch, per-IP throttle, isolation, environment default | 7 | ✅ | ✅ |
| `test_clients.py` — client CRUD, one session per client per month, archive/edit/delete rules and roles, tenant isolation, taxpayer-GSTIN detection, wrong-client GSTR-2B refused, client named in report | 8 | ✅ | ✅ |
| `test_suggestions.py` — invoice-number normalisation (prefixes, FY tags, leading zeros, series letters), scoring (format difference, typo, amount difference, no-number evidence), never across suppliers / series / document types, credit notes, one-to-one assignment, endpoint, linking, reviewed rows excluded, viewer read-only, tenant scope | 22 | ✅ | ✅ |
| `test_supplier_followup.py` — grouping into the three kinds, accepted items excluded, rejected kept, tax at stake and ordering, email text, workbook (index + per-supplier sheets, single supplier, unknown supplier 404), audit, viewer access, tenant isolation, empty session | 3 | ✅ | ✅ |
| `test_ims.py` — recommendation rules (engine, review decisions, manual links, reverse charge, carry-forward, overrides, warnings), Section 16(4) deadlines, carry-forward status, April→May→June flow (found / still missing / settled), overrides (roles, audit, clear), Excel export, tenant scope, locked session | 17 | ✅ | ✅ |
| `test_account_security.py` — generic forgot-password reply, reset flow (single use, signs out older tokens, new password works), link replacement and expiry, hash-only storage, throttle, inactive users, one link per firm, change-password token rotation, sign-up confirmation and resend, Admin-added users confirmed, real SMTP delivery (aiosmtpd), Sentry off without DSN and private settings when on | 8 | ✅ | ✅ |
| `test_retention.py` — Section 36 expiry: all twelve months of a financial year expire together, April vs March boundary, leap years (29 Feb due dates and disposal dates), expiry basis text; due-date override only later (earlier refused, equal not audited, later audited once, then not before the override), tenant-scoped, changes expiry and blocks deletion; hold release needs a disposal date (missing 422, future 400), keeps the session until disposal + 12 months (manual delete refused, job skips it, dry run and job delete it the day after), never shortened by a later release; automatic deletion uses overrides; past retention only after the expiry day; overview (past / expiring in 90 days, row counts, hold status); held, not-yet-expired and reason-less deletions refused; deletion removes all rows and keeps earlier audit entries; draft delete respects holds; per-client retention; Reviewer/Viewer 403 on every endpoint; other firm 404 (including mixed requests); automatic deletion off by default, dry run changes nothing, holds and inactive firms skipped; exactly one audit entry per change, hold, release and deletion; custom validation errors give 422 | 21 | ✅ | ✅ |
| `test_user_retention.py` — removal date from the Indian date of deactivation (month ends, leap years); deactivation starts the clock, reactivation clears it, a role change doesn't restart it; user retention setting (range, audited once, unchanged not audited); manual removal (active account refused, reason required, name/email replaced, old password and email can't sign in, link records deleted, one audit entry without the old name/email, earlier audit entries keep the email, no reactivation/edit/second removal); Reviewer/Viewer 403, other firm 404; daily job off by default, dry run changes nothing, only due users of enabled active firms; spent links deleted after 30 days, live and recent ones kept, dry run counts only | 7 | ✅ | ✅ |
| `test_api.py` — full end-to-end workflow | 1 | ✅ | ✅ |
| `test_review_summary.py` — category preservation across reviews | 1 | ✅ | ✅ |
| **Total** | **233** | **233 passed** | **233 passed** |

Other checks:

| Check | Result |
|---|---|
| Browser: *Forgot password?* → generic reply → reset link (console email backend) → password mismatch caught → new password signs in → reused link refused; sign-up → confirmation banner → *Resend email* → confirm link → banner gone | ✅ 10/10 checks, no console errors |
| Migration `0005` on PostgreSQL 16: upgrade (existing users marked confirmed), `alembic check` clean, downgrade, re-upgrade | ✅ |
| Backups: `db-backup` writes a dump on start; restore of a damaged database (real schema, seeded data) with the documented `pg_restore` command brings back the deleted rows; retention deletes 14- and 20-day-old files and keeps a 13-day-old one | ✅ |
| `docker compose -f docker-compose.prod.yml -f docker-compose.https.yml config` (nginx no longer published), `caddy validate`, `nginx -t` | ✅ |
| nginx client IP: a faked `X-Forwarded-For` from a direct client is ignored; one from a private-network proxy is used | ✅ |
| PostgreSQL runs now install the production append-only audit rules (before, the tests created tables without them and missed the session-delete failure) | ✅ |
| Migration `0006` on PostgreSQL 16 with data: at `0005` deleting a session with an audit entry fails (bug reproduced); after `0006` it succeeds and the audit row keeps the session id; defaults 72 / no hold / auto-delete off; downgrade (foreign key re-added `NOT VALID`) and re-upgrade; `alembic check` clean | ✅ |
| `scripts/retention_job.py`: no firm enabled → nothing; enabled → dry run lists, real run deletes and audits as *system: automatic retention*, second run finds nothing; `--every-hours` loop runs repeatedly and survives a failed run | ✅ |
| Browser: *Data retention* page with 3 expired and 1 expiring session: place hold (held row can't be selected) → select all (2) → confirmation names 2 sessions and 14 records → delete → only the held session left; client retention 72 → 60 with warning moves a session into past retention; auto-delete turned on after confirm | ✅ 12/12 checks, no console errors |
| Migration `0007` on PostgreSQL 16 with data (seeded firm and users; an override row present before downgrade): upgrade, `alembic check` clean, downgrade, re-upgrade | ✅ |
| Browser: *Data retention* with April and May 2018, June 2019 and February 2021: expiry basis shown per row; FY 2019-20 due date: earlier date refused in the form, 31 Mar 2021 saved (marked *Extended*) and June 2019 leaves the 90-day list; hold on April 2018, release asks for the disposal date (not in the future), 15 Jun 2026 → kept until 15 Jun 2027 and listed under *Legal holds and released holds* with the explanation | ✅ 17/17 checks, no console errors |
| Migration `0008` on PostgreSQL 16 with an active and a deactivated user: deactivated one gets a deactivation date, active one doesn't, firms default to 24 months, `user_anonymised` audit value added; `alembic check` clean; downgrade and re-upgrade | ✅ |
| `scripts/retention_job.py` with automatic deletion on: dry run lists the spent link and the former user by name; real run deletes the link and anonymises the user (logged by id only); a second run finds nothing | ✅ |
| Browser: deactivate a team member → listed under *Former users* straight away (kept until +24 months) → period changed to 12 months → *Remove details* (reason required) → gone from the list; Team page shows "Former user", *Details removed*, role locked; old email can't sign in | ✅ 15/15 checks, no console errors |
| Repeated runs (stability) | ✅ passed ×3, no flaky tests |
| Dev compose with custom `POSTGRES_HOST_PORT` / `POSTGRES_VOLUME_NAME`: Postgres healthy on the custom port, project-scoped container name | ✅ |
| Browser: IMS Actions page for May with an April session: carry-forward (found / missing for 1 month, s.16(4) deadline), recommended actions and bases, credit-note warning, override to Reject with note, Excel download | ✅ no console errors |
| Migration `0004` on PostgreSQL 16: upgrade, `alembic check` clean, downgrade, re-upgrade | ✅ |
| Browser: Reports page *Supplier follow-up*: 2 suppliers ordered by tax at stake, expandable detail and email text, *Copy email* to clipboard (accepted item excluded), *Download all* and single-supplier downloads with client-named files | ✅ no console errors |
| Browser: near-miss data (format differences, typo, credit note) → 4 suggestions (3 high) → *Link all high-confidence* → match rate 20% → 80%, typo left for review → Dismiss persists across reload | ✅ no console errors |
| Migration `0003` on existing data (PostgreSQL 16): one client per firm with sessions, all sessions attached, reversible, `alembic check` clean | ✅ |
| Browser: sign-up → Clients (add, GSTIN validation) → New Session from a client → wrong client's GSTR-2B refused, correct one verified → Dashboard client filter → duplicate month blocked | ✅ no console errors |
| Browser: sign-up → Team (add member) → member sign-in → change password → re-login; eye toggle; no demo credentials | ✅ no console errors |
| `ruff check . --select F,E9,B` | ✅ clean |
| `alembic upgrade head` → `alembic check` → `downgrade base` → `upgrade head` (PostgreSQL 16) | ✅ no drift, reversible |
| Migration `0002` back-fill of `original_status` for already-reviewed rows | ✅ verified on seeded data |

## 2. Frontend

| Check | Result |
|---|---|
| `npm run type-check` (strict TypeScript) | ✅ 0 errors |
| `npm run build` | ✅ success; initial JS 331 kB (103 kB gzip), pages lazy-loaded |

## 3. Production stack (`docker-compose.prod.yml` + `docker-compose.https.yml`)

Built from source and run with production settings (`ENVIRONMENT=production`, random `SECRET_KEY` and database password, `DOMAIN=localhost` so Caddy issues a local certificate), then tested over HTTPS through Caddy:

| Check | Result |
|---|---|
| Containers: postgres, backend, frontend (healthy), retention, db-backup, caddy | ✅ all running |
| Start-up: migrations `0001 → 0008` applied; API logs `environment=production, docs=off`; retention job's first run ("No firm has automatic deletion turned on"); `db-backup` writes a dump on start | ✅ |
| HTTP → HTTPS redirect (308); HSTS, CSP, X-Frame-Options, nosniff, Referrer-Policy on responses | ✅ |
| `/api/health`, `/api/health/ready`; `/api/docs` and `/openapi.json` not exposed; unauthenticated API 401; SPA deep links served | ✅ |
| Sign-in (wrong password 401, Admin OK); books + GSTR-2B upload; 51 MB upload refused (413); matching; IMS list and Excel; retention overview (24 months for former users) | ✅ |
| Team: add staff → sign in → deactivate → remove details; removed user can't sign in; forgot-password returns the generic 200 | ✅ |
| Sign-off refused (409) with unreviewed exceptions; Admin force sign-off; 8-sheet report and supplier follow-up workbook downloaded | ✅ |
| Client IP: the audit log records the real client address, not Caddy's; a spoofed `X-Forwarded-For` is ignored | ✅ |
| Backup with data restored into a scratch database with the documented `pg_restore` command: same row counts (purchase register, GSTR-2B, audit log, anonymised user) and `alembic` at `0008` | ✅ |
| Retention dry run inside the `retention` container | ✅ |
| Browser (Playwright/Chromium over HTTPS): no demo credentials on the sign-in page; sign-in → dashboard; Clients, Team, Data retention pages | ✅ 7/7 checks, no console errors |
| Restart of the whole stack: all services back and healthy, data kept, no migrations re-run | ✅ |

Not covered here: a real Let's Encrypt certificate on a public domain, and real Gmail delivery. `deploy/smoke_test.sh` checks both on the live server (`docs/PRE_LAUNCH_CHECKLIST.md`). The script itself was run against this stack:

| Smoke-test run | Result |
|---|---|
| Local CA not trusted (like a server whose DNS or ports are wrong) | ✅ reports the chain failure, *Caddy's local test certificate is in use*, and the HTTPS checks fail |
| Local CA trusted temporarily (standing in for Let's Encrypt) | ✅ containers, redirect, 5 security headers, version 2.8.1, readiness, docs hidden, 401 all pass; only the two expected certificate checks fail (local issuer; 12-hour local certificate under the 14-day check) |
| SMTP to a local test mail server | ✅ test email and a real password-reset email (link `https://localhost/reset-password?token=…`) received |
| Mail server stopped | ✅ reports *test email not sent* |

The Dockerfiles and compose files in the repository contain no sandbox proxy or certificate settings; those were added only to a scratch copy used for the build here. CI's `production-stack` job builds the committed files unchanged on a standard GitHub runner.

### Dependency audit

| Check | Result |
|---|---|
| `pip-audit -r requirements.txt` (before: 48 advisories in starlette, python-multipart, pyjwt) | ✅ no known vulnerabilities |
| `pip-audit -r requirements-dev.txt` (before: 1 advisory in pytest) | ✅ no known vulnerabilities |
| `pip check` | ✅ no broken requirements |
| Test suite with `-W error::DeprecationWarning` on SQLite and PostgreSQL 16 | ✅ 233 / 233 |

## 4. Known limitations

- Level-1 matching only (exact key). Fuzzy invoice-number matching, amendment (B2BA / CDNRA), ISD and import (IMPG) sheets are not reconciled automatically.
- Retention follows Section 36 CGST Act (72 months from the annual return due date, or 12 months after a proceeding is disposed of if later). The 31 December default is too early for FY 2017-18 to 2020-21, whose due dates were extended: Administrators must enter those dates (see `docs/DEPLOYMENT.md`). Audit entries are never deleted.
- Login and reset throttling is per backend process; add proxy-level rate limiting when running several replicas.
- Re-running matching replaces earlier review decisions (the UI warns first).
