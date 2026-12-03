# Changelog

## 2.8.1 — 2026-12-03

### Security
- **Backend libraries upgraded to fix known vulnerabilities.** `pip-audit` reported 48 advisories in Starlette 0.41.3, python-multipart 0.0.20 and PyJWT 2.10.1, including denial of service through crafted multipart uploads. Now:
  - FastAPI 0.115.5 → 0.165.1, with Starlette pinned explicitly at 1.10.0 (FastAPI's web layer, where these fixes land);
  - python-multipart 0.0.20 → 0.0.34; PyJWT 2.10.1 → 2.15.1; Pydantic 2.10.3 → 2.14.4;
  - test tools: pytest 8.3.4 → 9.2.0 (one advisory), pytest-asyncio 0.24.0 → 1.5.0.
  - `pip-audit` now reports no known vulnerabilities in `requirements.txt` or `requirements-dev.txt`.

### Changed
- Upload size errors use `HTTP_413_CONTENT_TOO_LARGE`; Starlette deprecated the old constant name. Behaviour is the same (413).

### Added
- **Live-server smoke test** `deploy/smoke_test.sh` and `docs/PRE_LAUNCH_CHECKLIST.md`: run on the server after deployment to check the public certificate (chain, issuer, host name, expiry), the HTTP→HTTPS redirect and security headers, `/api/health` version, readiness, real SMTP delivery through the app's own email code and a real password-reset email, backups and the retention job. Prints no secrets.
- **CI**: `pip-audit` on both requirements files, and a `production-stack` job that builds the Dockerfiles as committed, starts the production HTTPS stack and checks it over HTTPS.

### Verified
- The full production stack (`docker-compose.prod.yml` + `docker-compose.https.yml`, Caddy with a local certificate) was built and run end to end over HTTPS; see section 3 of `FINAL_TEST_REPORT.md`.

## 2.8.0 — 2026-12-03

### Added
- **Former users' details are removed after a retention period.** Deactivating an account records the date (`users.deactivated_at`; reactivating clears it). After the firm's `user_retention_months` (default 24, Admin setting under *Former users* on the Data retention page, `PATCH /api/retention/settings`), the account is anonymised:
  - name and email are replaced ("Former user", `former-user-…@anonymised.invalid`);
  - the password stops working, and the person's email-link records are deleted;
  - the account row stays, because sessions, reviews, holds and sign-offs refer to its id, and it can't be reactivated or edited (409).
- **Admins can remove a former user's details at any time** (`POST /api/retention/users/{id}/anonymise`, reason required), for example on an erasure request. Only deactivated accounts in the same firm; one `user_anonymised` audit entry each, which doesn't copy the name or email again.
- **The daily job** (`scripts/retention_job.py`) also:
  - deletes password-reset and email-confirmation link records 30 days after use or expiry (`AUTH_TOKEN_KEEP_DAYS`), for every firm;
  - removes the details of former users past retention, for firms that turned on automatic deletion. The dry run lists who would be affected.
- The Team page shows anonymised accounts as "Former user" with no role or status controls.
- Migration `0008`: `users.deactivated_at`, `users.anonymised_at`, `tenants.user_retention_months`. Accounts already deactivated get the migration time as their deactivation date, so their period starts at the upgrade.

### Fixed
- The Data retention page said "1 years" for a 12-month period.
- `docs/DEPLOYMENT.md`: the sentence on turning on automatic deletion had been joined onto the due-dates paragraph.

## 2.7.1 — 2026-12-03

### Changed
- **Retention now follows Section 36 of the CGST Act.** A session is kept for the client's retention months (default 72) from the **due date of the annual return for its financial year**, not from the end of its tax month. The financial year runs April to March, and the due date is 31 December after it ends, so every month of FY 2024-25 (April 2024 to March 2025) expires on 31 December 2031. Before, April 2024 would have expired on 30 April 2030, up to about 20 months early.
- The Data retention page shows how each expiry date was worked out, e.g. "FY 2024-25, annual return due 31 Dec 2025, + 72 months".
- **Releasing a legal hold asks for the date the proceeding was disposed of** (`POST /api/retention/sessions/{id}/release` now needs `{"disposal_date": "YYYY-MM-DD"}`, not in the future). The session is then kept until its normal expiry or 12 months after that date, whichever is later. The date is stored (`hold_disposal_date`), shown on the page, and never moved earlier by a later release.
- Deletion and release audit entries record the financial year, due date, disposal date and how the expiry was worked out. The daily job prints the same explanation.

### Added
- **Annual return due-date overrides** per financial year (`PUT /api/retention/due-dates/{fy_start}`, Admins only), for years the government extended the due date. A date can only be moved later than the statutory or current date; each change writes one audit entry. Shown in a new *Annual return due dates* section of the Data retention page with the number of sessions in each year.
- A *Legal holds and released holds* list on the Data retention page for sessions not expiring soon that are on hold or were kept after a proceeding.
- Migration `0007`: `annual_return_due_dates` table and `reconciliation_sessions.hold_disposal_date`.

### Upgrade notes
- After upgrading, sessions from FY 2017-18 to FY 2020-21 use 31 December as the due date. The government extended the due dates for those years (see `docs/DEPLOYMENT.md`); enter the extended dates on the Data retention page before deleting anything from those years.
- Automatic deletion is still off unless an Administrator turned it on. If it is on, run `scripts/retention_job.py --dry-run` after upgrading.

## 2.7.0 — 2026-12-03

### Added
- **Retention period per client** (`retention_months`, default 72), set by Administrators on the new *Data retention* page (`PATCH /api/retention/clients/{id}`). A session is past retention when the last day of its tax period plus the client's retention months is before today (Indian date). Expiry is counted from the tax period, never the upload date.
- **Legal hold per session** with a required reason (`POST /api/retention/sessions/{id}/hold`, `.../release`; Admins only). A session on hold is never deleted: not from the Data retention page, not by the daily job, and not by the existing draft-session delete.
- **Data retention page** (`GET /api/retention`):
  - sessions past retention and sessions expiring within 90 days, with client, period, expiry date, row counts and hold status;
  - select and delete (`POST /api/retention/delete`), all or nothing, after a confirmation that names the number of sessions and records, with a required reason.
- **Deletion** removes the session's books rows, GSTR-2B rows, match results and IMS decisions (uploaded files are never stored; carry-forward is computed, not stored). It writes one audit entry per session with client, period, row counts, who deleted it, the reason, and *manual* or *automatic*. Requests are tenant-scoped: another firm's session gives 404.
- **Optional automatic deletion**: a firm-level setting, off by default (`PATCH /api/retention/settings`). `scripts/retention_job.py` deletes past-retention sessions not on hold for firms that turned it on; `--dry-run` only lists them. A new `retention` service in `docker-compose.prod.yml` runs it daily.
- Every retention change, auto-delete setting change, hold, release and deletion writes exactly one audit entry (new actions `retention_updated`, `legal_hold_set`, `legal_hold_released`, `retention_deleted`).
- Migration `0006`.

### Fixed
- **Deleting a session failed on PostgreSQL once it had audit entries** (in practice, always). `audit_logs.session_id` was a foreign key with `ON DELETE SET NULL`. That action is an UPDATE, which the append-only rule turns into nothing, so PostgreSQL aborted the delete ("referential integrity query ... gave unexpected result"). The tests didn't catch it because they built tables without the rule. Migration `0006` drops that foreign key, so audit entries keep the deleted session's id. The PostgreSQL test run now installs the same append-only rules as production.
- Validation errors raised by custom field checks (e.g. a client name of one character) returned 500 instead of 422, because the error details weren't JSON-serialisable.

## 2.6.0 — 2026-12-02

### Added
- **Password reset by email** (*Forgot password?* on the sign-in page; `POST /api/auth/forgot-password`, `POST /api/auth/reset-password`). The link works once and for 60 minutes; asking again replaces the earlier link, and only a hash is stored. The reply is the same whether or not the account exists, and requests are limited per IP and email. A user who belongs to several firms gets one link per firm.
- **Signing out other devices:** resetting or changing a password invalidates every token issued before it. Change password now returns a new token, so the current browser stays signed in.
- **Email confirmation for sign-ups** (`POST /api/auth/verify-email`, `POST /api/auth/resend-verification`). It doesn't block use: a banner with *Resend email* is shown until the address is confirmed. Users added by an Administrator, seeded users and existing users count as confirmed.
- **Email sending** through any SMTP provider (`SMTP_*`, STARTTLS / SSL / none). Without `SMTP_HOST`, emails are written to the backend log. Emails are sent after the response, so response times don't reveal whether an account exists.
- **Daily database backups:** `db-backup` service in `docker-compose.prod.yml` (`pg_dump` custom format to `./backups`, 14-day retention, on-demand `sh /backup.sh once`).
- **Automatic HTTPS:** `docker-compose.https.yml` adds Caddy with Let's Encrypt certificates and HSTS.
- **Optional error monitoring** with Sentry (`SENTRY_DSN`); request bodies, local variables and user details are never sent.
- `docs/DEPLOYMENT.md` (deployment, email, backup and restore for Linux and Windows, upgrades, checklist) and `docs/PRIVACY.md` (privacy and data-retention note template covering the DPDP Act and the 72-month GST record rule, marked for review by a lawyer).
- Migration `0005`: `users.email_verified_at`, `users.password_changed_at`, `auth_tokens` table.

### Fixed
- **Client IP behind the proxy:** nginx passed the browser's own `X-Forwarded-For` to the API, and the API used its first entry, so a client could fake its IP on each attempt and get round the login lockout. nginx now accepts forwarded addresses only from proxies on a private network (such as Caddy) and sends the API a single address.

## 2.5.0 — 2026-12-02

### Added
- **IMS action list** (`GET /api/ims/sessions/{id}`, `PATCH /api/ims/records/{id}`, `GET /api/ims/sessions/{id}/download`; *IMS Actions* page). Every GSTR-2B record gets a recommended IMS action, with a reason and its basis. The rules, in order:
  - a reviewer override wins;
  - reverse-charge documents are flagged *Not in IMS: check the portal*;
  - then the review decision (Rejected → Reject, Accepted → Accept, a manual link with no difference → Accept, a manual link with a difference → Pending);
  - then the matching result (matched → Accept, value mismatch / not in books / duplicate → Pending);
  - a record not in this month's books that was recorded in an earlier month → Accept.

  Warnings cover credit notes (Pending may be unavailable), *ITC not available* records, and the reminder that acceptance doesn't decide eligibility. Overrides are audited (`ims_action_set`) and blocked on locked sessions. The Excel export has Summary, Reject / Keep pending / Accept / Not in IMS sheets and Carried forward.
- **Carry-forward** of a client's open "in books, not in GSTR-2B" items from earlier months:
  - status *found in this month's GSTR-2B* or *missing for N months*;
  - Section 16(4) deadline with days left or overdue;
  - items reported in an intermediate month, or accepted by a reviewer, drop out.
- Migration `0004`: IMS override columns on `gstr2b_records`; audit action `ims_action_set`.

### Notes
- The rules are based on public GSTN guidance and commentary at the time of writing (deemed acceptance of no-action records, restrictions on Pending for credit notes, the Section 16(4) time limit). How reverse-charge documents are treated in IMS couldn't be confirmed from a second source, so they're flagged for checking rather than excluded.

## 2.4.0 — 2026-12-02

### Added
- **Supplier follow-up statements**:
  - `GET /api/reports/sessions/{id}/supplier-followups`
  - `GET /api/reports/sessions/{id}/supplier-followups/download[?gstin=]`
  - a *Supplier follow-up* section on the Reports page

  Open items are grouped by supplier GSTIN into three kinds: *in our books, not in GSTR-2B*; *reported with different values*; *reported by you, not in our books*. Each supplier gets a tax-at-stake figure, item detail and ready-to-send email text (subject and body; neutral wording, naming the client's GSTIN and period). The Excel workbook has an index sheet plus one sheet per supplier (or one supplier's sheet only). Items a reviewer *accepted* are excluded; rejected and unreviewed items stay. Downloads are audited.

## 2.3.0 — 2026-12-02

### Added
- **Suggested matches** (`GET /api/review/sessions/{id}/suggestions`, Review page panel). Unreviewed PR-only and GSTR-2B-only records of the same supplier GSTIN and document type are paired when:
  - invoice numbers are equal once prefixes, financial-year tags and leading zeros are ignored (series letters are kept);
  - they differ by one character;
  - or, with no number evidence, amounts and date are identical.

  Each pair gets a 0–100 score, *High* / *Medium* confidence and the reasons. Assignment is one-to-one (best score wins). Suggestions are never applied automatically: **Link** (or **Link all high-confidence**) uses the audited manual-link, and **Dismiss** hides a suggestion for the browser tab.

### Fixed
- Manual links compare credit notes on absolute amounts (books often record them as negatives), matching the engine. Previously such links showed a false difference.

## 2.2.0 — 2026-12-02

### Added
- **Clients per firm.** New Clients page and `/api/clients`: add, rename, set the GSTIN, archive and restore, and delete clients that have no sessions. Each reconciliation session now belongs to a client, and the rule is one session per client per month (previously one per firm per month).
- A GSTR-2B portal file whose stated taxpayer GSTIN differs from the client's is refused. Uploads show whether the GSTIN was verified or couldn't be confirmed.
- Dashboard: client picker in New Session (the title is filled in automatically), filter by client, and the client shown on every session. The Upload, Review and Reports pages show the client and GSTIN.
- Excel report: the client is named in the Summary sheet and the file name.
- Audit actions `client_created` and `client_updated`. The demo seed adds two demo clients (development only).

### Changed
- Migration `0003`: existing sessions are attached to one client per firm, created from the firm's name and GSTIN, so no data is lost.
- The New Session year list runs from 2017 (GST start) to next year, instead of a fixed 2024–2027.

### Fixed
- Session row locks on PostgreSQL work with the joined client (inner join; lock only the session row).

## 2.1.1 — 2026-12-02

### Fixed (local Docker setup)
- Host ports are configurable: `POSTGRES_HOST_PORT`, `BACKEND_HOST_PORT`, `FRONTEND_HOST_PORT`. Startup no longer fails when PostgreSQL (or anything else) already uses 5432, 8000 or 5173.
- Dropped the fixed container names (`gst_postgres` etc.). Containers are now named per Compose project, so older copies can't block startup.
- Database volume name is configurable (`POSTGRES_VOLUME_NAME`). The default stays `gst_postgres_data`, so existing local data is kept.
- `docker-compose.override.yml` is git-ignored.
- README: troubleshooting table for local Docker problems.

## 2.1.0 — 2026-12-02

### Added
- **Create account** on the login page: registers a new firm with the caller as its Admin and signs them in (`POST /api/auth/register`). Duplicate emails are refused, attempts are throttled per IP, and it is on by default in development and off in production (`ALLOW_TENANT_SELF_REGISTRATION`).
- **Team** page for Admins: add members with a temporary password and role, change roles, deactivate or reactivate.
- **Change password** dialog for every user (key icon in the sidebar).
- Show/hide (eye) toggle on every password field.
- `GET /api/auth/options`, which tells the login screen whether sign-up is available.

### Changed
- Removed demo emails and passwords from the login page (the optional seed script still creates demo users for local testing).
- Login errors read as plain messages (no `[HTTP 401]` prefix). "+ New Session" is hidden from Viewers in the sidebar.

## 2.0.1 — 2026-12-02

### Added
- GSTIN check-digit verification, reported as a validation *warning* (rows are still imported and matched).
- Date parsing for CSV-exported datetimes (`2024-04-15 00:00:00`, ISO `T` form), `dd.mm.yyyy` and two-digit years (`15/04/24`, `15-Apr-24`).

### Changed
- Matching package docstring no longer mentions "fuzzy" matching (Level-1 only).

## 2.0.0 — 2026-12-02

### Fixed
- Rows rejected at import (invalid GSTIN, amount, missing number) were silently dropped; uploads now return and persist every rejection with sheet/row/reason, and the UI shows them.
- Excel download link sent no bearer token (always 401); downloads now use an authenticated request.
- Reports were cached in process memory without limit and could be stale after reviews; they are now generated on every download.
- Re-uploading a file after matching left orphaned match results; previous results are now cleared and the session status reset.
- Summary counts and filters inferred categories from reason text; the engine verdict is now stored (`original_status`, back-filled by migration 0002).
- Unstable result pagination (all rows shared one `created_at`); results are ordered deterministically, exceptions first.
- Manual link could detach a record from an existing pair; it now only links unmatched records.
- "Run matching" toast showed `undefined`; upload toasts showed `undefined` record counts.
- Duplicate `audit_logs.session_id` index declared in the model (Alembic drift).

### Security
- Production startup guard (secret key, DB password, DEBUG, CORS, bcrypt cost); API docs off in production.
- Replaced `python-jose` (known CVEs) with PyJWT and `passlib` with direct bcrypt.
- Login throttling, constant-time unknown-email handling; unauthenticated tenant creation disabled by default.
- Security headers (API + nginx CSP); 401 responses log the user out in the SPA; Viewer role is read-only in the UI as well as the API.
- Seed script no longer overwrites existing passwords and never echoes operator-supplied ones.

### Added
- GST portal GSTR-2B workbook support (title rows, merged two-row headers, B2B + B2B-CDNR sheets; amendment/ISD/import sheets reported).
- CESS on both sides; tax-head (IGST vs CGST+SGST), cess and invoice-date checks; credit/debit-note aware keys with absolute-amount comparison.
- Indian number formats (`1,23,456.50`, `₹`, `Rs.`, `(250.00)`, `-`), semicolon/tab CSVs, cp1252 fallback.
- Session sign-off (complete/lock) and Admin re-open; review undo; pending-review filter; duplicates tab.
- Tax-exposure figures in summaries (PR / 2B totals, PR-only and 2B-only tax, mismatch tax difference); tolerance stored per run and capped.
- Admin endpoint to change user role / deactivate users.
- `docker-compose.prod.yml`, nginx config, multi-stage frontend image, readiness probe, GitHub Actions CI.

### Removed
- AI-workflow tooling kit files, duplicate `LoginView` modules, unused `services/apiClient.ts` and `app/api/` alias, Polars/fastexcel dependency (unpinned `fastexcel` broke header-less reads); `.xls` (legacy) uploads now get a clear "save as .xlsx" message.
