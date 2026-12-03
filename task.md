# GST Reconciliation Assistant — Task Tracker

## Phase 1: Backend Foundation
- [x] Infrastructure & Config
  - [x] `docker-compose.yml` (Postgres 16, FastAPI backend, Vite dev server, volume, healthchecks)
  - [x] `.env.example` & `.env` (configured for local development and Docker)
  - [x] `backend/requirements.txt` (FastAPI, SQLAlchemy 2 async, Polars, openpyxl, etc.)
  - [x] `backend/pyproject.toml` (pytest asyncio mode & loop scope configured)
  - [x] `backend/app/config.py` (Pydantic BaseSettings singleton)
  - [x] `backend/app/database.py` (Async SQLAlchemy 2.0 engine, AsyncSessionLocal, Base)
  - [x] `backend/app/main.py` (FastAPI app, 32 routes, CORS, error handling, health endpoint)
  - [x] `backend/alembic.ini`
  - [x] `backend/alembic/env.py` (Async migration support)
  - [x] `backend/scripts/seed.py` (Initial tenant & user seeding script)
- [x] Database Models
  - [x] `backend/app/models/__init__.py`
  - [x] `backend/app/models/base.py` (UUIDPrimaryKeyMixin, TimestampMixin)
  - [x] `backend/app/models/tenant.py` (Tenant multi-tenant model)
  - [x] `backend/app/models/user.py` (User with UserRole ADMIN, REVIEWER, VIEWER)
  - [x] `backend/app/models/reconciliation.py` (ReconciliationSession, PRRecord, GSTR2BRecord, MatchResult)
  - [x] `backend/app/models/audit.py` (AuditLog, AuditAction)
- [x] Alembic Migration
  - [x] `backend/alembic/versions/0001_initial_schema.py` (Tables, indexes, and PostgreSQL immutability rules)
- [x] Ingestion & Normalization Services
  - [x] `backend/app/services/ingestion/normalizer.py` (GSTIN regex, invoice normalization, date parsing, strict 2dp Decimal conversion)
  - [x] `backend/app/services/ingestion/parser.py` (Polars & openpyxl parser for PR and GSTR-2B government layout)
  - [x] `backend/app/services/ingestion/validator.py` (CGST/SGST balance, intra-file duplicates, tax cross-checks)
- [x] Matching Engine
  - [x] `backend/app/services/matching/decimal_utils.py` (Strict Decimal comparison without float)
  - [x] `backend/app/services/matching/engine.py` (Deterministic Level-1 matching, duplicate checks, configurable tolerance)
  - [x] `backend/app/services/matching/classifier.py` (Document classification, RCM, credit/debit notes)
- [x] Audit Service
  - [x] `backend/app/services/audit_service.py` (Append-only write_audit_log utility)
- [x] Middleware & Dependencies
  - [x] `backend/app/middleware/tenant_context.py` (Tenant isolation contextvars)
  - [x] `backend/app/middleware/error_handler.py` (Global 422 & 500 error handlers)
  - [x] `backend/app/dependencies/auth.py` (JWT auth, password hashing, role guards)
- [x] Pydantic Schemas
  - [x] `backend/app/schemas/auth.py`
  - [x] `backend/app/schemas/reconciliation.py`
  - [x] `backend/app/schemas/report.py`
  - [x] `backend/app/schemas/audit.py`
- [x] API Routers (32 endpoints total)
  - [x] `backend/app/routers/auth.py` (/api/auth/token, /api/auth/login, /api/auth/me)
  - [x] `backend/app/routers/tenants.py` (/api/tenants)
  - [x] `backend/app/routers/reconciliations.py` (/api/reconciliations: sessions, upload PR/GSTR2B, validation-preview, run-matching, results, summary)
  - [x] `backend/app/routers/review.py` (/api/review: accept, reject, manual-link, summary)
  - [x] `backend/app/routers/reports.py` (/api/reports: generate, download)
  - [x] `backend/app/routers/audit.py` (/api/audit: logs)
- [x] Excel Report Generator
  - [x] `backend/app/services/reporting/excel_generator.py` (5 color-coded sheets, frozen panes, currency formatting, legal disclaimer)
- [x] Backend Test Suite (60/60 passing)
  - [x] `backend/tests/conftest.py` (Async SQLite test fixtures)
  - [x] `backend/tests/test_normalizer.py` (41 tests)
  - [x] `backend/tests/test_matching_engine.py` (11 tests)
  - [x] `backend/tests/test_ingestion.py` (6 tests)
  - [x] `backend/tests/test_api.py` (1 full E2E workflow test)
  - [x] `backend/tests/test_review_summary.py` (1 9-item review counter & category preservation test)

## Phase 2: Frontend
- [x] Project Setup
  - [x] `frontend/package.json` (React 19, Vite 6, Tailwind CSS v4, TanStack Query v5, Zustand 5, Lucide)
  - [x] `frontend/vite.config.ts` (API proxy to backend with dynamic environment variable support)
  - [x] `frontend/tsconfig.json` (Strict TypeScript)
  - [x] `frontend/index.html`
- [x] Core App Shell
  - [x] `frontend/src/main.tsx`
  - [x] `frontend/src/App.tsx` (React Router v7, ProtectedRoute, ToastProvider)
  - [x] `frontend/src/types/index.ts` (Full TypeScript interfaces)
  - [x] `frontend/src/api/client.ts` (Typed API client with JWT attachment & FormData boundary handling)
  - [x] `frontend/src/store/authStore.ts` (Zustand with localStorage persistence)
- [x] Layout Components
  - [x] `frontend/src/components/layout/Layout.tsx`
  - [x] `frontend/src/components/layout/Sidebar.tsx` (Navy navigation, brand identity, session list, compliance badge)
  - [x] `frontend/src/components/layout/TopBar.tsx` (Dynamic breadcrumbs, user role, legal notice tag)
- [x] UI Primitives
  - [x] `frontend/src/components/ui/Badge.tsx` (MatchStatusBadge with all 11 statuses)
  - [x] `frontend/src/components/ui/DataTable.tsx`
  - [x] `frontend/src/components/ui/Toast.tsx`
- [x] Pages
  - [x] `frontend/src/pages/LoginPage.tsx` (Safe error parsing, OAuth2 form data & JSON support)
  - [x] `frontend/src/pages/DashboardPage.tsx` (Safe session array fallback, metric cards, period breakdown)
  - [x] `frontend/src/pages/UploadPage.tsx`
  - [x] `frontend/src/pages/ReviewPage.tsx`
  - [x] `frontend/src/pages/ReportsPage.tsx`
  - [x] `frontend/src/pages/AuditLogPage.tsx`
- [x] Review & Upload Components
  - [x] `frontend/src/components/review/ReconciliationTable.tsx`
  - [x] `frontend/src/components/review/MatchResultRow.tsx` (Side-by-side PR vs 2B diffs, tax breakdown, inline notes)
  - [x] `frontend/src/components/review/ManualLinkModal.tsx`
  - [x] `frontend/src/components/upload/FileDropzone.tsx`
  - [x] `frontend/src/components/upload/ValidationPreview.tsx`
- [x] Hooks
  - [x] `frontend/src/hooks/useReconciliation.ts` (All TanStack Query v5 hooks with cache invalidation)
- [x] Frontend Verification
  - [x] `npm run type-check` (0 errors)
  - [x] `npm run build` (Clean production bundle)

## Phase 3: Documentation & Verification
- [x] `README.md` (Setup, Docker, architecture, workflow, rules)
- [x] `FINAL_TEST_REPORT.md` (Detailed verification results, test matrix, security checks)
- [x] Sample GST test datasets (`backend/tests/sample_purchase_register.xlsx` & `sample_gstr2b.xlsx`)
- [x] Verification of generated Excel report (`backend/tests/sample_reconciliation_report.xlsx`)
- [x] Live end-to-end container integration (PostgreSQL + FastAPI + React Vite running simultaneously)

## Phase 4: Audit & Production Hardening (v2.0.0)
- [x] Repository hygiene — removed AI-workflow kit (`.agent/`, `.agents/`, `.gemini/`, `.gsd/`, `adapters/`, root `scripts/`, `GSD-STYLE.md`, `PROJECT_RULES.md`, `model_capabilities.yaml`, `VERSION`), dead frontend/back-end aliases; `.gitignore` covers patches/bundles
- [x] Security — production startup guards, PyJWT + bcrypt (dropped python-jose / passlib), login throttling + timing-safe errors, tenant self-registration off, security headers, admin user management with self-lockout protection, seed no longer resets passwords
- [x] GST domain — portal GSTR-2B layout, CESS, credit/debit-note keying and sign handling, tax-head / cess / date checks, Indian number formats, ITC-availability flag, row-level import errors persisted
- [x] Workflow — engine verdict preserved through review (`original_status`), pending-review queue, undo, sign-off lock / Admin re-open, safe manual links, re-upload invalidates stale results
- [x] Performance — bulk inserts, SQL `GROUP BY` summaries, deterministic pagination, streaming (write-only) Excel export off the event loop, bounded upload reads, lazy-loaded frontend routes
- [x] Reports — always fresh (removed unbounded in-memory cache), authenticated download, section selection, per-head amounts, reviewer-actions tab
- [x] Ops — `docker-compose.prod.yml`, multi-stage frontend image with nginx, health/readiness probes, `.dockerignore`s, GitHub Actions CI (SQLite + PostgreSQL + migrations + frontend build)
- [x] Migration `0002` with back-fill; 126 tests passing on SQLite and PostgreSQL 16

> Note: the sample `.xlsx` files mentioned in Phase 3 were never committed (`*.xlsx` is git-ignored); tests build their workbooks in memory.

## Phase 5: Final polish (v2.0.1)
- [x] Re-checked hygiene: clean tree, no tracked secrets/artifacts/tooling leftovers; `.gitignore` covers `*.patch` / `*.bundle`
- [x] GSTIN check digit verified (GSTN mod-36) as a non-blocking validation warning
- [x] Date parsing for CSV-exported datetimes (`2024-04-15 00:00:00`), `dd.mm.yyyy` and two-digit years
- [x] Verified (no change needed): portal headers, merged cells, workbooks with wrong declared dimensions
- [x] 140 tests passing on SQLite and PostgreSQL 16; frontend type-check/build clean

## Phase 6: Accounts & access (v2.1.0)
- [x] Create account (new firm + first Admin), throttled, duplicate-email safe, environment-aware default
- [x] Team page (add member, change role, deactivate) and Change password dialog
- [x] Eye toggle on password fields; demo credentials removed from the login page
- [x] 147 backend tests; browser test of sign-up → team → member login → password change

## Phase 7: Local Docker robustness (v2.1.1)
- [x] Configurable host ports and volume name; project-scoped container names; override file git-ignored
- [x] README troubleshooting table (port in use, old container names, password mismatch, DB not running, sign-up hidden, missing demo user)

## Phase 8: Clients per firm (v2.2.0)
- [x] Client model + migration 0003 (back-fill, per-client unique period), `/api/clients`, archive/delete rules, tenant isolation
- [x] GSTR-2B taxpayer GSTIN check against the client's GSTIN
- [x] Clients page, New Session client picker, Dashboard client filter/column, client shown on session pages and in reports
- [x] 155 tests on SQLite and PostgreSQL 16; migration verified on existing data; browser test of the full client flow

## Phase 9: Suggested matches (v2.3.0)
- [x] Suggestion engine (normalised numbers, typos, amount/date evidence, one-to-one), endpoint, Review page panel with Link / Link all high-confidence / Dismiss
- [x] Credit-note-aware differences for manual links
- [x] 177 tests on SQLite and PostgreSQL 16; browser test on near-miss data

## Phase 10: Supplier follow-up statements (v2.4.0)
- [x] Per-supplier grouping (missing in 2B / different values / not in books), tax at stake, email text, workbook (index + sheet per supplier), endpoints, audit
- [x] Reports page section: expand, copy email, download all / one
- [x] 180 tests on SQLite and PostgreSQL 16; browser test

## Phase 11: IMS action list & carry-forward (v2.5.0)
- [x] Recommendation rules (override, reverse charge, review decisions, matching result, earlier-month match) with warnings; reviewer overrides (audited); Excel export
- [x] Carry-forward of earlier months' open items with s.16(4) deadline
- [x] Migration 0004; 197 tests on SQLite and PostgreSQL 16; browser test

## Phase 12: Production readiness (v2.6.0)
- [x] Password reset by email (single-use 60-minute links, generic reply, throttle), sign-out of other devices on password change/reset
- [x] Email confirmation for sign-ups (non-blocking banner, resend); SMTP / console email backends
- [x] Daily `pg_dump` backups with 14-day retention and tested restore; Caddy HTTPS add-on; optional Sentry
- [x] nginx client-IP fix (no spoofed `X-Forwarded-For`)
- [x] `docs/DEPLOYMENT.md`, `docs/PRIVACY.md` template; migration 0005; 205 tests on SQLite and PostgreSQL 16; browser test

## Phase 13: Data retention and legal hold (v2.7.0)
- [x] Per-client retention months (default 72), expiry from the end of the tax period, firm-level auto-delete setting (off by default)
- [x] Legal hold with reason (never deleted), Data retention page with 90-day warning, all-or-nothing deletion with confirmation and reason
- [x] Daily job (`scripts/retention_job.py`, `retention` service) with dry run; one audit entry per change / hold / release / deletion
- [x] Fix: session delete on PostgreSQL blocked by the audit foreign key; 422 for custom validation errors
- [x] Migration 0006; 221 tests on SQLite and PostgreSQL 16 (with production audit rules); browser test

## Phase 14: Retention follows Section 36 (v2.7.1)
- [x] Expiry = annual return due date for the financial year (31 December after the FY) + client retention months
- [x] Admin due-date override per FY (later only, audited); disposal date asked on hold release, kept until max(normal expiry, disposal + 12 months)
- [x] Expiry basis shown on the Data retention page; held / released-hold list; job output and audit entries include the basis
- [x] Migration 0007 (tested on PostgreSQL 16 up/down); 226 tests on SQLite and PostgreSQL 16; browser test

## Phase 15: Former users and spent email links (v2.8.0)
- [x] Deactivation date recorded; firm-level user retention (default 24 months); anonymisation keeps the account row and the audit log
- [x] Manual removal by Admins (reason, audited, same firm only); automatic removal in the daily job for firms with automatic deletion on
- [x] Spent reset / confirmation link records deleted after 30 days (`AUTH_TOKEN_KEEP_DAYS`)
- [x] Data retention page *Former users* section; Team page shows removed accounts
- [x] Migration 0008 (tested on PostgreSQL 16 with data, up/down); 233 tests on SQLite and PostgreSQL 16; browser test

## Phase 16: Security upgrades and production-stack run (v2.8.1)
- [x] FastAPI 0.165.1 / Starlette 1.10.0, python-multipart 0.0.34, PyJWT 2.15.1, Pydantic 2.14.4, pytest 9.2.0; `pip-audit` clean
- [x] 233 tests on SQLite and PostgreSQL 16 with deprecation warnings as errors
- [x] Full production stack (Caddy HTTPS) run end to end: uploads, matching, sign-off, reports, team removal, backup and restore, restart
- [x] Live-server smoke test script and pre-launch checklist; CI builds and runs the production stack, `pip-audit` in CI
