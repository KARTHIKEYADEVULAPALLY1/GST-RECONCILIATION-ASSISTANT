# GST Reconciliation Assistant — Test Report (v2.6.0)

**Date:** 2 December 2026 · **Environment:** Linux, Python 3.13 (CI: 3.12), Node.js 22, PostgreSQL 16, Docker Engine 29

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
| `test_api.py` — full end-to-end workflow | 1 | ✅ | ✅ |
| `test_review_summary.py` — category preservation across reviews | 1 | ✅ | ✅ |
| **Total** | **205** | **205 passed** | **205 passed** |

Other checks:

| Check | Result |
|---|---|
| Browser: *Forgot password?* → generic reply → reset link (console email backend) → password mismatch caught → new password signs in → reused link refused; sign-up → confirmation banner → *Resend email* → confirm link → banner gone | ✅ 10/10 checks, no console errors |
| Migration `0005` on PostgreSQL 16: upgrade (existing users marked confirmed), `alembic check` clean, downgrade, re-upgrade | ✅ |
| Backups: `db-backup` writes a dump on start; restore of a damaged database (real schema, seeded data) with the documented `pg_restore` command brings back the deleted rows; retention deletes 14- and 20-day-old files and keeps a 13-day-old one | ✅ |
| `docker compose -f docker-compose.prod.yml -f docker-compose.https.yml config` (nginx no longer published), `caddy validate`, `nginx -t` | ✅ |
| nginx client IP: a faked `X-Forwarded-For` from a direct client is ignored; one from a private-network proxy is used | ✅ |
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

## 3. Production stack (`docker-compose.prod.yml`)

Built and started locally (PostgreSQL 16 + API + nginx), then exercised through nginx:

- All three containers healthy; migrations `0001 → 0002` applied on start; API logs `environment=production, docs=off`.
- `/api/health` and `/api/health/ready` (DB check) OK; `/api/docs` 404 in production; SPA deep links served; CSP, X-Frame-Options, Referrer-Policy and nosniff headers on every response.
- Unauthenticated API access → 401; `POST /api/tenants/` → 403.
- End-to-end: CSV books (Indian number formats, negative credit note) + portal-format GSTR-2B workbook → 4/4 PR rows and 3/4 GSTR-2B rows imported (1 invalid GSTIN reported with sheet/row), amendment sheet listed as not reconciled; credit note matched separately from the invoice with the same number; RCM and "ITC not available" flagged; review → sign-off → 8-tab report downloaded.
- Browser check (Playwright/Chromium): login, review page, locked upload page with rejected-row notice, authenticated report download; no console errors; demo credentials hidden in the production build.

## 4. Known limitations

- Level-1 matching only (exact key). Fuzzy invoice-number matching, amendment (B2BA / CDNRA), ISD and import (IMPG) sheets are not reconciled automatically.
- Retention periods are not enforced automatically; old data is deleted by hand (see `docs/PRIVACY.md`).
- Login and reset throttling is per backend process; add proxy-level rate limiting when running several replicas.
- Re-running matching replaces earlier review decisions (the UI warns first).
