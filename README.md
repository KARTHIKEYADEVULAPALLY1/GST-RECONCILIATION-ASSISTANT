# GST Reconciliation Assistant

Reconciles a client's **Purchase Register (books)** with the **GSTR-2B** statement from the GST portal. It is a working tool for Chartered Accountant (CA) firms and tax practitioners in India, and supports multiple firms (tenants), reviewer sign-off and a full audit trail.

> **Disclaimer:** this tool helps with reconciling data. It does **not** decide Input Tax Credit (ITC) eligibility under the CGST Act, 2017. Eligibility depends on conditions beyond data matching and needs professional judgement.

---

## Features

- **Clients per firm.** A firm keeps a list of the businesses it reconciles, each with a name and GSTIN. Every reconciliation is for one client and one month, so a firm can reconcile April for all its clients.
  - A GSTR-2B portal file that states a different taxpayer GSTIN from the client's is refused, so the wrong client's statement can't be uploaded by mistake.
  - Clients can be filtered on the Dashboard. Clients with history are archived rather than deleted, and a client's GSTIN is locked once it has sessions.
- **Ingestion that never drops rows silently.** Reads `.xlsx` and `.csv` files, including the **GST-portal GSTR-2B Excel export** (title rows, two-row merged headers, `B2B` + `B2B-CDNR` sheets).
  - Every rejected row is reported with its sheet, row number and reason, and stays visible after a reload.
  - Handles Indian number formats such as `1,23,456.50`, `₹ 500`, `(250.00)` and `-`.
  - Reads common export date formats: `15/04/2024`, `15.04.2024`, `15/04/24`, `15-Apr-2024`, `2024-04-15 00:00:00` and Excel date serials.
  - Checks each supplier GSTIN's format (an invalid one rejects the row) and its check digit. A failed check digit is only a *warning* (possible typo), because sample and legacy GSTINs in real files often fail it.
- **CESS support** on both sides. Total tax = IGST + CGST + SGST/UTGST + Cess.
- **Deterministic Level-1 matching.**
  - Key: supplier GSTIN + document type + normalised document number. Credit or debit notes never collide with an invoice that has the same number.
  - Comparisons:
    - Taxable value and total tax: exact, or within an optional rupee tolerance (capped at ₹100).
    - Tax head split: catches IGST charged instead of CGST + SGST.
    - Cess.
    - Invoice dates: a difference is noted but doesn't change the status.
  - Books often record credit notes as negatives, so credit notes are compared on absolute amounts.
  - Reverse charge, credit/debit notes and *ITC not available per GSTR-2B* are flagged.
- **Suggested matches.** For records the exact engine left unpaired, the Review page suggests likely pairs from the same supplier and document type, with a 0–100 score and the reasons. It catches:
  - the same number written differently (`INV/001/24-25` vs `1`: prefixes, financial-year tags and leading zeros ignored; series letters kept);
  - one-character typos;
  - identical amounts on the same date.

  Nothing is linked automatically. Reviewers confirm each suggestion (or all high-confidence ones at once) through the audited manual-link, or dismiss it.
- **Review workspace.**
  - Accept, reject, undo, and manually link unmatched records.
  - Records keep their engine category after review, so summaries and report tabs stay correct.
  - A *Pending review* queue lists exceptions that haven't been reviewed yet.
- **Sign-off.** *Complete* locks a session, which is only allowed once every exception has been reviewed (an Admin can force it, and the override is audited). An Admin can re-open a locked session.
- **Excel workbook.** Generated fresh on every download, so it always reflects the latest reviews. It contains:
  - Summary: counts, tax exposure, tolerance and who prepared it.
  - All Records, plus optional tabs: Matched, Mismatches, PR-only, 2B-only, Duplicates, Reviewer Actions.
  - Each row shows IGST/CGST/SGST/Cess for both sources.
- **Supplier follow-up statements** (Reports page). Open items are grouped by supplier:
  - in the books but not in GSTR-2B;
  - reported with different values;
  - reported by the supplier but not in the books.

  For each supplier there's a tax-at-stake figure, an Excel workbook (index plus one sheet per supplier, or a single supplier's sheet) and ready-to-send email text in neutral wording. Items a reviewer accepted are left out.
- **IMS action list** (*IMS Actions* page per session). Decision support only; nothing is sent to the GST portal.
  - Every GSTR-2B record gets a recommended action (Accept, Reject or Keep pending), with the reason and where it came from: the matching result, a review decision, an earlier month, or reverse charge.
  - Reviewers can override any recommendation (audited), and the list exports to Excel to work through on the portal.
  - The page reminds users that records with no action are deemed accepted when GSTR-2B is generated, that acceptance doesn't decide ITC eligibility, and that "pending" is restricted for some credit notes.
- **Carry-forward across months.** Unresolved "in books, not in GSTR-2B" items from a client's earlier months are tracked into later ones: either *found in this month's GSTR-2B* (and recommended for Accept), or *missing for N months*, with the Section 16(4) deadline (30 November after the financial year, or the annual return date if earlier).
- **Data retention and legal hold** (*Data retention* page, Admins only).
  - Retention follows Section 36 of the CGST Act: each client has a retention period in months (default 72), counted from the due date of the annual return for the session's financial year (31 December after the year ends, so all of FY 2024-25 is kept until 31 December 2031). Administrators can enter an extended due date for a year; it can only be moved later. Each expiry date is shown with how it was worked out.
  - The page lists sessions past retention and those expiring in the next 90 days, with row counts and hold status. Selected sessions can be deleted together with all their rows, after a confirmation that names the number of sessions and records.
  - A legal hold (with a reason, e.g. "assessment pending") stops a session from being deleted until it's released. Releasing it asks for the date the proceeding was disposed of, and the session is then kept for at least 12 more months after that date.
  - Optional automatic deletion runs daily for firms that turn it on (off by default), with a dry-run mode.
  - Former users: a deactivated account's name and email are removed after the firm's user retention period (default 24 months), or earlier by an Administrator (e.g. on an erasure request). Their reviews and sign-offs stay traceable through the account id and the audit log.
  - Spent password-reset and email-confirmation link records are deleted 30 days after use or expiry.
  - Every change, hold, release, deletion and removal is audited, and audit entries outlive the data they describe.
- **Append-only audit trail.** Uploads, matching runs, reviews, links, sign-off and re-open, deletions and report downloads are all logged with user, time and IP. A PostgreSQL rule rejects updates and deletes on the audit table.
- **Multi-tenant role-based access control.** Every query is scoped to the tenant.

| Role | Can do |
|---|---|
| **Admin** | Everything a Reviewer can, plus manage users (create, change role, deactivate), force sign-off, re-open completed sessions, delete draft sessions, and manage data retention (retention periods, legal holds, deleting expired sessions, removing former users' details). |
| **Reviewer** | Create sessions, upload files, run matching, accept/reject/undo, manually link, sign off. |
| **Viewer** | Read only: dashboards, results, the session audit trail and report downloads. |

---

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite 6, TypeScript 5.7, Tailwind CSS 4, TanStack Query 5, Zustand 5, React Router 7 |
| Backend | Python 3.12, FastAPI 0.165, Pydantic v2, SQLAlchemy 2 (async), Alembic |
| Data | openpyxl (read-only and write-only streaming), stdlib `csv`, `decimal.Decimal` (no floats in money arithmetic) |
| Auth | JWT (PyJWT, HS256), bcrypt |
| Database | PostgreSQL 16 (Docker or Neon managed PostgreSQL) |
| Serving | Uvicorn behind nginx (Docker) or Render (API) + Vercel (SPA) |
| Tests | pytest + pytest-asyncio + httpx, on SQLite or PostgreSQL. GitHub Actions CI. |

---

## Quick start (Docker, development)

Prerequisite: Docker Desktop, or Docker Engine with Compose v2.24 or later.

```bash
cp .env.example .env               # optional for development; defaults work as they are
docker compose up --build          # PostgreSQL + API (hot reload) + Vite dev server
```

| What | Where |
|---|---|
| App | http://localhost:5173 |
| API docs (Swagger) | http://localhost:8000/api/docs |
| Health | `GET /api/health` (liveness), `GET /api/health/ready` (checks the database) |

Migrations run automatically when the backend container starts.

### Accounts

- **Create account** on the login page registers a **new firm** with you as its Admin and signs you in.
- **Staff of an existing firm** can't sign themselves up to it. The firm's Admin adds them on the **Team** page with a temporary password, and they change it with the key icon (*Change password*) in the sidebar.
- Every password field has a show/hide (eye) toggle. The login page shows no demo credentials.

Sign-up is on by default in development and off in production. Set `ALLOW_TENANT_SELF_REGISTRATION=true` or `false` in `.env` to override it.

Optional demo data for local testing: `docker compose exec backend python scripts/seed.py` creates the firm **Demo CA Firm**, two demo clients (*Acme Traders*, *Beta Stores*) and these users (development only):

| Email | Password | Role |
|---|---|---|
| `admin@demo.com` | `admin123` | Admin |
| `reviewer@demo.com` | `reviewer123` | Reviewer |
| `viewer@demo.com` | `viewer123` | Viewer |

Re-running the seed never changes existing users unless you pass `--reset-passwords`.

### Troubleshooting local Docker

| Symptom | Fix |
|---|---|
| `ports are not available` / `bind: ... forbidden` on **5432**, 8000 or 5173 | Something else uses the port (for example PostgreSQL installed on Windows). Set `POSTGRES_HOST_PORT`, `BACKEND_HOST_PORT` or `FRONTEND_HOST_PORT` in `.env` to a free port, e.g. `POSTGRES_HOST_PORT=55432`, then `docker compose up -d`. If you set `FRONTEND_HOST_PORT`, open the app on that port. |
| `container name "/gst_postgres" is already in use` | Left over from an older copy, which used fixed container names. Remove the old containers once: `docker rm -f gst_postgres gst_backend gst_frontend`. Current versions name containers per project, so this no longer happens. |
| Backend log: `password authentication failed` | The database volume was created with another `POSTGRES_PASSWORD`. Either restore that password in `.env`, or start a fresh database by setting a new `POSTGRES_VOLUME_NAME` in `.env`, or by removing the old volume (`docker compose down`, then `docker volume rm gst_postgres_data`). Removing the volume deletes its data. |
| Backend log: `Name or service not known` | The database container isn't running. Run `docker compose down` then `docker compose up -d`, and check `docker compose ps`. |
| No **Create account** tab on the login page | Your `.env` has `ALLOW_TENANT_SELF_REGISTRATION=false` (older example file). Remove the line or set it to `true`. |
| A login says "Incorrect email or password" for a demo user | The account may not exist in this database. Run `docker compose exec backend python scripts/seed.py` (it only adds missing users). |

Machine-specific tweaks can also go in `docker-compose.override.yml`, which Compose reads automatically and git ignores.

## Production deployment

```bash
cp .env.example .env
# Edit .env:
#   ENVIRONMENT=production
#   SECRET_KEY=<python -c "import secrets; print(secrets.token_hex(32))">
#   POSTGRES_PASSWORD=<python -c "import secrets; print(secrets.token_hex(24))">
#   ALLOWED_ORIGINS=https://gst.your-firm.in
#   DOMAIN=gst.your-firm.in   APP_BASE_URL=https://gst.your-firm.in   SMTP_* for email
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml up -d --build
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml exec \
  -e SEED_TENANT_NAME="Your Firm" -e SEED_ADMIN_EMAIL=you@your-firm.in \
  backend python scripts/seed.py      # prints a generated admin password once
```

**Step-by-step guide: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** (HTTPS, email, backups and restore on Linux and Windows, error monitoring, upgrades, checklist). Privacy note template: [docs/PRIVACY.md](docs/PRIVACY.md) (for review by a lawyer).

- **HTTPS:** `docker-compose.https.yml` adds Caddy, which gets and renews a certificate for `DOMAIN` automatically and sends HSTS. Without it, only nginx is published (`HTTP_PORT`, default 80). PostgreSQL and the API always stay on the internal network.
- **Backups:** the `db-backup` service writes a compressed `pg_dump` to `./backups` daily and keeps 14 days (`BACKUP_KEEP_DAYS`). Copy them off the server; restore steps are in the guide.
- **Email:** set `SMTP_*` for password-reset and email-confirmation emails. Without SMTP, emails go to the backend log.
- **Data retention:** the `retention` service runs the daily deletion job. It deletes nothing unless a firm's Administrator turns on automatic deletion. `python scripts/retention_job.py --dry-run` lists what it would delete.
- **Error monitoring:** set `SENTRY_DSN` to report unhandled errors to Sentry. No request contents or user details are sent.
- When `ENVIRONMENT=production`, the API **refuses to start** if any of these is true:
  - `SECRET_KEY` is the placeholder or shorter than 32 characters.
  - The database password is the default `gst_pass`, or `DATABASE_URL` points to SQLite.
  - `DEBUG=true`.
  - `ALLOWED_ORIGINS` contains `*` or is empty.
  - bcrypt cost is below 12.

  Swagger is turned off in production (set `ENABLE_API_DOCS=true` to override).
- Sign-up (*Create account*) is off in production unless you set `ALLOW_TENANT_SELF_REGISTRATION=true`. It is throttled to `SIGNUP_MAX_PER_HOUR` attempts per IP. With sign-up off, create firms with `scripts/seed.py`.
- Login is throttled after `LOGIN_MAX_FAILED_ATTEMPTS` failures per IP + email. The counter is per process, so if you run several replicas, add rate limiting at the proxy as well.

## Local development (without Docker)

```bash
# Backend: needs a running PostgreSQL. backend/scripts/setup_db.sql creates the dev role and database.
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
alembic upgrade head
python scripts/seed.py
uvicorn app.main:app --reload --port 8000

# Frontend (in another terminal). Vite proxies /api to http://localhost:8000.
cd frontend
npm ci
npm run dev
```

## Tests and checks

```bash
cd backend
pytest -q                                   # SQLite, a fresh DB per test (140 tests)
TEST_DATABASE_URL=postgresql+asyncpg://gst_user:gst_pass@localhost:5432/gst_test pytest -q   # PostgreSQL
ruff check . --select F,E9,B --ignore B008
alembic check                               # models and migrations are in sync

npm --prefix frontend run type-check
npm --prefix frontend run build
```

CI (`.github/workflows/ci.yml`) runs all of the above against PostgreSQL 16.

---

## Input files

**Purchase Register.** One sheet (or a CSV, separated by `,` `;` or tab) with a header row. Header names are matched case-insensitively, and common Tally/ERP variants are accepted:

| Field | Required | Example headers |
|---|---|---|
| Supplier GSTIN | ✔ | `Supplier GSTIN`, `GSTIN`, `Party GSTIN`, `GSTIN of supplier` |
| Invoice / note number | ✔ | `Invoice No`, `Bill No`, `Document Number`, `Note Number` |
| Taxable value | ✔ | `Taxable Value`, `Taxable Amount`, `Assessable Value` |
| IGST / CGST / SGST / Cess | – | `IGST`, `Integrated Tax`, `CGST Amount`, `State/UT Tax`, `UTGST`, `Cess` |
| Supplier name, date, document type | – | `Party Name`, `Bill Date`, `Voucher Type` / `Document Type` |

**GSTR-2B.** Upload the Excel file downloaded from the portal as it is.
- The `B2B` and `B2B-CDNR` sheets are read together.
- Amendment, ISD and import sheets are listed as *not reconciled* in the upload notices.
- A flat `.xlsx` or `.csv` with equivalent headers also works.

Legacy `.xls` files are rejected with a request to save them as `.xlsx`.

## Matching results

| Category (`original_status`) | Meaning |
|---|---|
| `matched` / `matched_with_tolerance` | Same key, and the amounts and tax heads agree (exactly or within the tolerance) |
| `amount_mismatch` | Same key, but the taxable value, total tax, tax head split or cess differs |
| `pr_only` | In the Purchase Register, not in GSTR-2B |
| `gstr2b_only` | In GSTR-2B, not in the Purchase Register |
| `duplicate_in_pr` / `duplicate_in_gstr2b` | The same key appears more than once in one source |

`match_status` also records the reviewer's decision: `accepted_by_reviewer`, `rejected_by_reviewer` or `manually_linked`.

Re-uploading either file, or re-running matching, replaces earlier results and their review decisions. The UI warns before doing this.

## Project structure

```
backend/
  app/
    routers/         auth, tenants, clients, reconciliations (sessions, uploads, matching, sign-off), review, reports, audit
    services/
      ingestion/     parser (header detection, portal sheets), normaliser, validator
      matching/      engine, document classifier, Decimal helpers
      reporting/     Excel workbook generator
      session_service.py   tenant-scoped lookups, locking, SQL summaries
    models/ schemas/ dependencies/ middleware/
  alembic/versions/  0001 initial schema, 0002 CESS / document type / engine verdict / sign-off, 0003 clients, 0004 IMS action overrides
  scripts/seed.py    first tenant and users
  tests/
frontend/
  src/pages, components, hooks (TanStack Query + permissions), api/client.ts
  Dockerfile + nginx.conf (production), Dockerfile.dev (Vite)
docker-compose.yml        development
docker-compose.prod.yml   production (+ daily backups)
docker-compose.https.yml  HTTPS add-on (Caddy)
deploy/                   backup script, Caddyfile
docs/                     deployment guide, privacy note template
```

## Data handling

- Every table carries `tenant_id`, and every query filters by the caller's tenant. Requests for another tenant's records return 404.
- Uploaded files are parsed in memory and never written to disk. The mapped cells of each row are stored as JSON for traceability.
- Money is stored as `NUMERIC(15,2)` and calculated with `decimal.Decimal`, rounding `ROUND_HALF_UP` to 2 decimal places.

## Licence

Proprietary. For CA firm internal use.
