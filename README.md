# GST Reconciliation Assistant

Multi-tenant GST reconciliation platform for Indian Chartered Accountant (CA) firms and tax practitioners to reconcile a client's **Purchase Register (books)** against the GST portal **GSTR-2B** statement, complete with exception review workflows, IMS action tracking, Excel reporting, CGST Act Section 36 data retention, and an append-only audit trail.

> **Statutory Disclaimer:** This software is a reconciliation and documentation aid. It does **not** determine Input Tax Credit (ITC) eligibility under the CGST Act, 2017. Final ITC eligibility depends on statutory conditions beyond invoice data matching and requires professional judgement.

---

## Table of Contents

- [Project Overview](#project-overview)
- [Problem Statement](#problem-statement)
- [Key Features](#key-features)
- [Screenshots](#screenshots)
- [Technology Stack](#technology-stack)
- [System Architecture](#system-architecture)
- [Project Folder Structure](#project-folder-structure)
- [How the GST Reconciliation Workflow Works](#how-the-gst-reconciliation-workflow-works)
- [Prerequisites](#prerequisites)
- [Local Development Setup](#local-development-setup)
- [Environment Variables](#environment-variables)
- [Database Configuration and Migrations](#database-configuration-and-migrations)
- [Running with Docker](#running-with-docker)
- [API Documentation](#api-documentation)
- [Testing and Code Quality](#testing-and-code-quality)
- [Production Deployment](#production-deployment)
- [Security and Reliability Considerations](#security-and-reliability-considerations)
- [Troubleshooting](#troubleshooting)
- [Future Improvements](#future-improvements)
- [Contributing](#contributing)
- [License](#license)

---

## Project Overview

**GST Reconciliation Assistant** (v2.8.1) is a full-stack web application built with **FastAPI**, **PostgreSQL**, and **React + TypeScript**. It enables CA firms (tenants) to manage multiple business clients, ingest monthly Purchase Registers (`.xlsx`/`.csv`) and official GST portal GSTR-2B workbooks (`B2B` and `B2B-CDNR`), execute deterministic financial matching using exact `decimal.Decimal` arithmetic, review exceptions with heuristic pairing suggestions, export formula-safe multi-sheet Excel workbooks and supplier follow-up statements, and enforce tenant-scoped role-based access control (RBAC).

---

## Problem Statement

Reconciling monthly books against GSTR-2B manually in spreadsheets is error-prone and difficult to audit at scale across multiple CA firm clients:

- Invoice numbers often differ in formatting (`INV/001/24-25` vs `1`), leading to false mismatches.
- Floating-point rounding in ad-hoc scripts introduces paise discrepancies.
- Tax-head swaps (IGST recorded instead of CGST + SGST), CESS values, credit/debit notes, reverse-charge items, and portal GSTIN mismatches are easy to miss.
- Spreadsheet workbooks lack row-level audit logs, cross-month carry-forward tracking (Section 16(4) deadlines), and statutory retention / legal-hold controls (Section 36).

This application replaces ad-hoc spreadsheet reconciliation with a structured, auditable, multi-tenant workflow.

---

## Key Features

- **Multi-Tenant Client Management**: Each CA firm manages its own isolated clients (name + GSTIN). Sessions are scoped per client and return period (`period_month`, `period_year`). Portal GSTR-2B files declaring a different taxpayer GSTIN than the selected client are rejected to prevent cross-client uploads.
- **Resilient Memory-Bounded Ingestion**:
  - Parses Purchase Register (`.xlsx`, `.csv` with `,`, `;`, or tab delimiters) and official GST-portal GSTR-2B Excel exports (`B2B` + `B2B-CDNR` sheets, multi-row headers). Legacy `.xls` files are rejected with clear guidance.
  - Handles Indian currency formats (`1,23,456.50`, `₹ 500`, `(250.00)`, `-`), multiple date formats, and Excel serial dates.
  - Rejects invalid supplier GSTIN formats while issuing non-blocking check-digit warnings for legacy/test GSTINs. Invalid rows are persisted with sheet, row number, and reason rather than dropped silently.
  - Protects against oversized uploads and ZIP/XML bombs (`MAX_UPLOAD_ROWS`, `MAX_XLSX_UNCOMPRESSED_MB`, `MAX_XLSX_COMPRESSION_RATIO`, column caps, DTD blocking) and offloads CPU-bound parsing/matching from FastAPI's async event loop via `asyncio.to_thread`.
- **Deterministic Matching Engine (`Decimal` Precision)**:
  - Matches on `(supplier_gstin, document_type, normalized_document_number)` so invoices and credit/debit notes never collide.
  - Compares taxable value, IGST, CGST, SGST/UTGST, CESS, and tax-head splits with configurable rupee tolerance (capped at `MAX_MATCH_TOLERANCE`, default `100.00`), comparing credit notes on absolute amounts.
  - Flags reverse charge, document types, *ITC not available per GSTR-2B*, and invoice-date discrepancies.
- **Scored Exception Suggestions**: Proposes candidate manual matches (0–100 score + reason) for unmatched records sharing supplier GSTIN and document type (catching stripped FY tags/prefixes/leading zeros, 1-character typos, or identical amounts/dates). Reviewers confirm or dismiss every link explicitly.
- **Reviewer Workspace & Session Sign-Off**: Accept, reject, undo, and manually link exceptions while preserving underlying engine categories for accurate reporting. Sessions lock on completion once exceptions are resolved (Admins can force-complete or re-open, with audit logging).
- **Excel Reports & Supplier Follow-Ups**:
  - Dynamically generates multi-sheet `.xlsx` reports in streaming write-only mode (`Summary`, `All Records`, and selectable category tabs; deselecting all optional tabs exports strictly `Summary` and `All Records`).
  - Produces open-item **Supplier Follow-Up** workbooks (index + per-supplier tabs) and neutral follow-up email drafts, excluding reviewer-accepted items.
  - Sanitizes all user-controlled text fields against CSV/Excel formula injection (`=`, `+`, `-`, `@`, `\t`, `\r`) while preserving numeric cells, dates, and trusted application formulas.
- **IMS Action List & Multi-Month Carry-Forward**: Generates decision-support IMS action recommendations (*Accept*, *Reject*, *Keep pending*) with reviewer overrides, Excel export, and Section 16(4) carry-forward tracking for unresolved `PR_ONLY` items across months.
- **Data Retention & Legal Hold (Section 36 CGST Act)**: Tracks per-client retention periods (default 72 months from annual-return due dates), Admin legal holds/disposal extensions, user anonymization (`user_retention`), spent auth-token cleanup (`AUTH_TOKEN_KEEP_DAYS`), and optional scheduled retention jobs (`retention_job.py --dry-run`).
- **Append-Only Audit Trail & RBAC**: Logs uploads, matching runs, reviews, sign-offs, report downloads, and retention events with user, timestamp, and proxy-aware client IP. PostgreSQL rules block `UPDATE` and `DELETE` on `audit_logs`.

### Role Permissions

| Role | Capabilities |
|---|---|
| **Admin** | All Reviewer permissions plus user/role/status management, force sign-off, re-open completed sessions, delete draft sessions, manage retention periods, apply/release legal holds, delete expired sessions, and anonymize former users. |
| **Reviewer** | Create sessions, upload PR & GSTR-2B files, run matching, accept/reject/undo exceptions, manually link records, override IMS recommendations, and sign off sessions. |
| **Viewer** | Read-only access to dashboards, matching results, audit logs, IMS views, and report downloads. |

---

## Screenshots

> Screenshot placeholders are intentionally left blank rather than fabricated. Add captures after starting the UI locally or in staging.

- `docs/screenshots/dashboard.png` *(Placeholder: Multi-client dashboard with backend-aggregated KPIs and paginated sessions)*
- `docs/screenshots/review-workspace.png` *(Placeholder: Exception review queue, side-by-side tax breakdown, and match suggestions)*
- `docs/screenshots/reports-export.png` *(Placeholder: Configurable multi-tab Excel workbook export and supplier follow-ups)*

---

## Technology Stack

### Backend

| Layer | Implementation | Version / Package |
|---|---|---|
| Language & Web API | Python, FastAPI, Starlette, Uvicorn | Python 3.12, `fastapi==0.165.1`, `starlette==1.10.0`, `uvicorn[standard]==0.32.1` |
| Validation & Config | Pydantic v2, Pydantic Settings | `pydantic==2.14.4`, `pydantic-settings==2.7.1`, `email-validator>=2.0.0` |
| Database & ORM | Async SQLAlchemy, asyncpg, Alembic, PostgreSQL | `sqlalchemy[asyncio]==2.0.36`, `asyncpg==0.30.0`, `alembic==1.14.0`, `postgres:16-alpine` / Neon |
| Spreadsheets & Finance | Streaming Excel + CSV, exact `Decimal` math | `openpyxl==3.1.5`, stdlib `csv`, `decimal.Decimal` (`ROUND_HALF_UP`) |
| Auth & Uploads | JWT (HS256/384/512), bcrypt, multipart | `PyJWT==2.15.1`, `bcrypt==4.2.1`, `python-multipart==0.0.34` |
| Email & Monitoring | HTTPX (Brevo / Resend) / SMTP, Sentry | `httpx==0.28.0`, `sentry-sdk==3.0.2` |
| Backend Dev & Testing | Pytest, aiosqlite, Ruff | `pytest==9.2.0`, `pytest-asyncio==1.5.0`, `aiosqlite==0.20.0`, `aiosmtpd==1.4.6`, `ruff` (CI) |

### Frontend & Infrastructure

| Layer | Implementation | Version / Package |
|---|---|---|
| UI Framework | React, TypeScript, Vite | `react ^19.0.0`, `typescript ^5.7.2`, `vite ^6.0.3` |
| Styling & Icons | Tailwind CSS, Lucide, Dropzone | `tailwindcss ^4.0.0`, `lucide-react ^0.468.0`, `react-dropzone ^14.3.5` |
| State, Routing & Data | React Router, TanStack Query, Zustand | `react-router-dom ^7.0.2`, `@tanstack/react-query ^5.62.3`, `zustand ^5.0.2` |
| Frontend Testing | Node built-in test runner | `node --test tests/*.test.ts` (Node 22 in CI) |
| Deployment & Proxy | Docker, nginx, Caddy, Render, Vercel | [`render.yaml`](render.yaml), [`frontend/vercel.json`](frontend/vercel.json), `nginx:1.27-alpine`, `caddy:2-alpine` |

---

## System Architecture

```mermaid
flowchart LR
    Browser["Browser SPA<br/>(React 19 + Vite + Zustand)"]

    subgraph FrontendHosting["Frontend Hosting / Reverse Proxy"]
        Vercel["Vercel Edge<br/>(vercel.json CSP + /api rewrite)"]
        Nginx["Docker nginx:1.27-alpine<br/>(SPA static + /api proxy + security headers)"]
    end

    subgraph BackendAPI["FastAPI Backend (backend/app/main.py)"]
        Routers["REST Routers (/api/*)<br/>Auth, Tenants, Clients, Reconciliations,<br/>Review, Reports, Audit, IMS, Retention"]
        WorkerPool["Thread Offload (asyncio.to_thread)<br/>openpyxl Parser + Normalization + Matching Engine"]
        Security["Auth, RBAC, LoginThrottle,<br/>Trusted Proxy IP, Safe Excel Export"]
    end

    subgraph DataLayer["Data & Operations"]
        PG[("PostgreSQL 16 / Neon<br/>(SQLAlchemy Async + Alembic 0001..0008<br/>Immutable audit_logs rules)")]
        Email["Email Provider<br/>(Brevo / Resend / SMTP / Console)"]
        Cron["Production Compose Sidecars<br/>(db-backup + retention_job.py)"]
    end

    Browser -->|HTTPS| Vercel
    Browser -->|HTTP/HTTPS via Caddy| Nginx
    Browser -.->|"Direct CORS API calls<br/>(when VITE_API_URL is set)" .-> Routers
    Vercel -->|/api/*| Routers
    Nginx -->|/api/*| Routers
    Routers --> Security
    Routers --> WorkerPool
    Security --> PG
    WorkerPool --> PG
    Routers --> Email
    Cron --> PG
```

---

## Project Folder Structure

```text
GST RECONCILIATION ASSISTANT/
├── .github/workflows/ci.yml        # GitHub Actions: Ruff, pip-audit, SQLite & PG16 tests, Alembic check, frontend & Docker stack
├── .env.example                    # Root environment variable template
├── render.yaml                     # Render Docker web-service Blueprint for backend
├── docker-compose.yml              # Local dev stack (postgres + FastAPI reload + Vite dev server)
├── docker-compose.prod.yml         # Self-hosted production stack (postgres + backend + retention + db-backup + nginx)
├── docker-compose.https.yml        # Caddy automatic TLS overlay for docker-compose.prod.yml
├── deploy/
│   ├── Caddyfile                   # Caddy reverse proxy config
│   ├── backup.sh                   # Scheduled compressed pg_dump backup script
│   └── smoke_test.sh               # HTTP smoke test script
├── docs/
│   ├── DEPLOYMENT.md               # Self-hosted VPS Docker + Caddy + backup/restore guide
│   ├── PRE_LAUNCH_CHECKLIST.md     # Operational pre-launch checklist
│   └── PRIVACY.md                  # Privacy notice template (for legal review)
├── backend/
│   ├── Dockerfile                  # Python 3.12 non-root image, dynamic PORT + HEALTHCHECK, runs alembic upgrade head
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py                  # Async Alembic runner with Neon URL normalization & wakeup retries
│   │   └── versions/               # 0001_initial_schema through 0008_user_retention
│   ├── app/
│   │   ├── config.py               # Pydantic Settings + production safety validation
│   │   ├── database.py             # Async engine/session factory + check_database_health()
│   │   ├── db_url.py               # postgres:// normalization, TLS SSLContext, Neon -pooler detection, redaction
│   │   ├── main.py                 # FastAPI app factory, CORS, SecurityHeadersMiddleware, /api/health*
│   │   ├── dependencies/auth.py    # JWT verification, tenant active checks, password revocation, RBAC guards
│   │   ├── middleware/             # error_handler.py (503 on transient DB errors), security_headers.py
│   │   ├── models/                 # tenant, user, client, reconciliation, retention, audit, auth_token
│   │   ├── routers/                # auth, tenants, clients, reconciliations, review, reports, audit, ims, retention
│   │   ├── schemas/                # Pydantic v2 request/response schemas
│   │   └── services/
│   │       ├── ingestion/          # parser.py (ZIP/XML bounds, multi-sheet GSTR-2B), normalizer.py, validator.py
│   │       ├── matching/           # engine.py, document_classifier.py, suggestions, decimal_utils.py
│   │       ├── reporting/          # safe_excel.py, excel_generator.py, supplier_followup.py, ims_workbook.py
│   │       ├── account_tokens.py   # Hashed verification/reset token issuance & redemption
│   │       ├── audit_service.py    # Append-only audit writer + trusted-proxy X-Forwarded-For extraction
│   │       ├── email.py            # Brevo / Resend / SMTP / console / memory providers
│   │       ├── ims.py              # IMS recommendation & Section 16(4) carry-forward builder
│   │       ├── login_throttle.py   # Bounded in-memory sliding-window rate limiter
│   │       ├── retention.py        # Section 36 expiry calculation, legal hold, session cleanup
│   │       ├── session_service.py  # Tenant-scoped session locking & SQL summaries
│   │       └── user_retention.py   # Inactive user anonymization
│   ├── scripts/
│   │   ├── seed.py                 # Initial firm/user seeder (dev defaults or seeded admin password)
│   │   ├── retention_job.py        # Scheduled/dry-run data-retention runner
│   │   └── setup_db.sql            # Local PostgreSQL dev role & database helper SQL
│   └── tests/                      # 23 pytest test modules (278 tests)
└── frontend/
    ├── .env.example                # Frontend env template
    ├── .env.production             # Default production VITE_API_URL for Render backend
    ├── Dockerfile                  # Multi-stage Node 22 build + nginx 1.27 runtime
    ├── Dockerfile.dev              # Vite development container
    ├── nginx.conf                  # SPA routing, /api proxy to backend:8000, security headers include
    ├── security-headers.conf       # nginx security headers & CSP snippet
    ├── vercel.json                 # Vercel CSP/security headers + /api/* rewrite + SPA rewrite
    ├── vite.config.ts              # Build-time VITE_API_URL validator + /api dev proxy
    ├── src/
    │   ├── api/                    # config.ts (URL/HTML detection), http.ts, client.ts
    │   ├── hooks/                  # TanStack Query v5 hooks & permission helpers
    │   ├── pages/                  # Login, Forgot/Reset Password, Verify Email, Dashboard, Upload, Review, Reports, Audit, IMS, Team, Clients, Retention
    │   ├── store/authStore.ts      # Zustand persisted auth store
    │   └── components/, types/, utils/, views/
    └── tests/                      # 4 Node test modules (16 tests)
```

---

## How the GST Reconciliation Workflow Works

1. **Tenant & Client Setup**: An Administrator signs in (or registers a new firm when self-registration is enabled), creates clients with their GSTINs, and optionally creates a monthly reconciliation session `(client_id, period_month, period_year)`.
2. **Purchase Register & GSTR-2B Upload**:
   - **Purchase Register**: Single-sheet `.xlsx` or CSV (`,` / `;` / `\t`). Case-insensitive column aliases support common ERP/Tally exports (`Supplier GSTIN`, `Invoice No`, `Taxable Value`, `IGST`, `CGST`, `SGST`/`UTGST`, `Cess`, `Bill Date`, `Voucher Type`).
   - **GSTR-2B**: Official GSTN Excel workbook (`B2B` and `B2B-CDNR` sheets parsed together; non-reconciled portal sheets are reported as notices) or flat `.xlsx`/`.csv`. If a GSTR-2B file's declared GSTIN disagrees with the client's GSTIN, the upload is rejected.
   - Parsed rows are inserted in chunks (`DB_INSERT_BATCH_SIZE`) inside PostgreSQL/SQLite transactions; invalid rows are recorded as validation errors for inspection on the Upload page.
3. **Matching Engine Execution (`run-matching`)**:
   - Classifies documents and normalizes invoice numbers.
   - Evaluates exact / tolerance (`<= MAX_MATCH_TOLERANCE`) matches, tax-head swaps, CESS differences, duplicates, `PR_ONLY`, and `GSTR2B_ONLY` outcomes:

| `original_status` | Meaning |
|---|---|
| `matched` | Matching key `(GSTIN, doc_type, normalized_no)` with exact financial & tax-head alignment |
| `matched_with_tolerance` | Matching key with taxable/tax difference within selected rupee tolerance |
| `amount_mismatch` | Matching key with taxable value, tax amount, tax-head split, or CESS difference outside tolerance |
| `pr_only` | Present in Purchase Register only (candidate for vendor follow-up & Section 16(4) tracking) |
| `gstr2b_only` | Present in GSTR-2B only (candidate for booking check / IMS Reject or Pending evaluation) |
| `duplicate_in_pr` / `duplicate_in_gstr2b` | Duplicate matching key within the same uploaded source |

4. **Review, Suggestions & Sign-Off**: Reviewers inspect exceptions, evaluate heuristic match suggestions, manually link or mark `accepted_by_reviewer` / `rejected_by_reviewer`, and mark the session complete (`completed`). Re-uploading files or re-running matching clears prior match/review results (warned in the UI).
5. **Reports, Supplier Follow-Ups & IMS Export**: Download customized Excel reconciliation reports, supplier follow-up statements/workbooks, IMS action lists, and filtered audit trails.

---

## Prerequisites

For **Docker-based development** (simplest):
- Docker Desktop (Windows/macOS) or Docker Engine with Compose plugin `v2.24+`.

For **local non-Docker development**:
- **Python 3.12** (tested locally on Python 3.11.9 and in CI on Python 3.12)
- **Node.js 22** and npm (Node 24 tested locally; CI pins Node 22)
- **PostgreSQL 16** running locally (optional if only running SQLite-backed backend unit tests)

---

## Local Development Setup

### Option A — Docker Compose (Recommended for Local Development)

Creates local PostgreSQL 16, applies Alembic migrations automatically, starts FastAPI with `--reload` on port `8000`, and starts the Vite dev server on port `5173`.

**Windows PowerShell:**
```powershell
Copy-Item .env.example .env
docker compose up --build
```

**Linux / macOS:**
```bash
cp .env.example .env
docker compose up --build
```

Optional: seed a development demo firm (`Demo CA Firm`), two sample clients, and development users:
```powershell
docker compose exec backend python scripts/seed.py
```

Development seed credentials created by `scripts/seed.py` in `ENVIRONMENT=development` (pass `--reset-passwords` only if you want to overwrite existing demo passwords):

| Role | Email | Password |
|---|---|---|
| Admin | `admin@demo.com` | `admin123` |
| Reviewer | `reviewer@demo.com` | `reviewer123` |
| Viewer | `viewer@demo.com` | `viewer123` |

Access URLs:
- Frontend App: `http://localhost:5173`
- Backend Swagger UI: `http://localhost:8000/api/docs`
- Liveness / Readiness: `http://localhost:8000/api/health`, `http://localhost:8000/api/health/ready`

---

### Option B — Running Backend & Frontend Separately (Without Docker)

#### 1. Backend Setup

First, ensure PostgreSQL is running and create the development role/database using [`backend/scripts/setup_db.sql`](backend/scripts/setup_db.sql) (or configure your own `DATABASE_URL` in `.env` / `backend/.env`).

**Windows PowerShell:**
```powershell
Copy-Item .env.example .env
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head
python scripts/seed.py
uvicorn app.main:app --reload --port 8000
```

> **Windows Note:** If PowerShell blocks script activation or App Control blocks `alembic.exe`, invoke module commands directly via the venv interpreter: `.\.venv\Scripts\python.exe -m alembic upgrade head` and `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`.

**Linux / macOS:**
```bash
cp .env.example .env
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
python scripts/seed.py
uvicorn app.main:app --reload --port 8000
```

#### 2. Frontend Setup

In a second terminal:

**Windows PowerShell / Linux / macOS:**
```bash
cd frontend
npm ci
npm run dev
```

Vite runs on `http://localhost:5173` and automatically proxies `/api/*` requests to `VITE_PROXY_TARGET` (default `http://localhost:8000`) per [`frontend/vite.config.ts`](frontend/vite.config.ts). Leave `VITE_API_URL` unset in development so requests stay same-origin through Vite's proxy.

---

## Environment Variables

Templates: [`.env.example`](.env.example) (root/backend/Docker Compose) and [`frontend/.env.example`](frontend/.env.example) (frontend). Never commit `.env` files or real credentials.

### Core Backend & Database Variables

| Variable | Default / Example | Required in Prod | Purpose |
|---|---|---|---|
| `ENVIRONMENT` | `development` | Yes (`production`) | Enables startup safety checks and disables Swagger/self-signup defaults in production |
| `DATABASE_URL` | `postgresql+asyncpg://gst_user:gst_pass@localhost:5432/gst_reconciliation` | Yes (PostgreSQL) | Normalized automatically (`postgres://`, `postgresql://`, `psycopg2` -> `asyncpg`; Neon SSL & `-pooler` auto-configured) |
| `POSTGRES_PASSWORD` | `gst_pass` | Yes (Compose) | PostgreSQL password used by Docker Compose services |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `5` / `5` | No | Per-worker SQLAlchemy async pool size bounds |
| `DB_POOL_TIMEOUT` / `DB_POOL_RECYCLE` / `DB_CONNECT_TIMEOUT` | `30` / `300` / `15` | No | Pool checkout timeout, connection recycle interval (seconds), asyncpg connect timeout |
| `SECRET_KEY` | Placeholder | Yes (`>= 32` chars) | JWT signing secret; API refuses to start in production if placeholder or `< 32` chars |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `480` | No | Access token lifetime (minutes) |
| `BCRYPT_ROUNDS` | `12` | Must be `>= 12` | bcrypt password work factor |
| `DEBUG` | `false` | Must be `false` | Verbose logging; blocked in `ENVIRONMENT=production` |
| `ENABLE_API_DOCS` | Unset (off in prod) | No | Set `true` to expose `/api/docs`, `/api/redoc`, `/api/openapi.json` in production |

### Networking, CORS, Proxy & Auth Limits

| Variable | Default / Example | Purpose |
|---|---|---|
| `PORT` | `8000` (in Docker/local) | Port bound by Uvicorn & backend Docker `HEALTHCHECK` (Render injects `PORT` dynamically) |
| `UVICORN_WORKERS` | `1` (Dockerfile) / `2` (`docker-compose.prod.yml`) | Worker count; keep `1` on Render for shared single-process `LoginThrottle`, or add proxy/Redis limits |
| `ALLOWED_ORIGINS` | `http://localhost:5173,http://localhost:3000` | Required non-empty, non-`*` CORS origins in production (JSON array or comma-separated string) |
| `ALLOWED_ORIGIN_REGEX` | Unset | Optional regex for preview deployments (e.g., `^https://gst-reconciliation-assistant(-[a-z0-9-]+)?\.vercel\.app$`) |
| `APP_BASE_URL` | First `ALLOWED_ORIGINS` entry | Frontend public base URL embedded in password-reset and email-verification links |
| `FORWARDED_ALLOW_IPS` / `TRUSTED_PROXY_IPS` | `127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,fc00::/7` | Trusted proxy CIDRs for Uvicorn `--proxy-headers` and `X-Forwarded-For` IP extraction |
| `ALLOW_TENANT_SELF_REGISTRATION` | On in dev, off in prod | Enables public tenant registration (`POST /api/tenants/`) |
| `LOGIN_MAX_FAILED_ATTEMPTS` / `LOGIN_LOCKOUT_MINUTES` | `10` / `15` | Failed login throttle threshold per IP + email and lockout duration |
| `SIGNUP_MAX_PER_HOUR` / `PASSWORD_RESET_MAX_PER_HOUR` | `5` / `5` | Hourly per-IP rate limits for tenant registration and password resets |

### Upload, Matching, Email, Retention & Frontend Variables

| Variable | Default / Example | Purpose |
|---|---|---|
| `MAX_UPLOAD_SIZE_MB` / `MAX_UPLOAD_ROWS` | `50` / `100000` | File byte limit and parsed row cap |
| `MAX_XLSX_UNCOMPRESSED_MB` / `MAX_XLSX_COMPRESSION_RATIO` | `100` / `100` | Protects openpyxl ingestion from ZIP/XML expansion bombs |
| `DB_INSERT_BATCH_SIZE` | `1000` | Records inserted per batch (`50`–`1500`) |
| `MAX_MATCH_TOLERANCE` | `100.00` | Maximum allowed rupee matching tolerance (`Decimal`) |
| `EMAIL_PROVIDER` / `BREVO_API_KEY` / `RESEND_API_KEY` / `SMTP_*` / `EMAIL_FROM` | Console fallback | HTTP email (`brevo`, `resend`) recommended on PaaS hosts blocking SMTP, or `smtp`; logs to stdout when unconfigured |
| `AUTH_TOKEN_KEEP_DAYS` | `30` | Days before spent password-reset/verification tokens are pruned |
| `BACKUP_DIR` / `BACKUP_KEEP_DAYS` / `BACKUP_INTERVAL_HOURS` | `./backups` / `14` / `24` | Settings for `docker-compose.prod.yml` `db-backup` container |
| `RETENTION_INTERVAL_HOURS` | `24` | Polling interval for `retention` worker (`scripts/retention_job.py`) |
| `SENTRY_DSN` / `SENTRY_TRACES_SAMPLE_RATE` | Unset / `0.0` | Optional PII-redacted error reporting (`send_default_pii=False`, no request bodies) |
| `VITE_API_URL` *(frontend)* | Unset in dev; `https://gst-reconciliation-assistant.onrender.com` in [`frontend/.env.production`](frontend/.env.production) | Required in cross-origin production Vite builds (`npm run build` fails cleanly if missing/invalid) |
| `VITE_ALLOW_SAME_ORIGIN_API` *(frontend)* | `"false"` (`"true"` in `frontend/Dockerfile`) | Allows empty `VITE_API_URL` in production builds when served behind same-origin nginx proxy |
| `VITE_PROXY_TARGET` *(frontend dev)* | `http://localhost:8000` | Dev proxy target for Vite `/api` requests |

---

## Database Configuration and Migrations

- **Async Driver & Neon Compatibility**: [`backend/app/db_url.py`](backend/app/db_url.py) accepts `postgres://`, `postgresql://`, `postgresql+psycopg2://`, or `postgresql+asyncpg://` URLs, strips query parameters unsupported by `asyncpg` (`sslmode`, `channel_binding`, `pgbouncer`, `sslrootcert`, etc.), enables TLS 1.2+ (`ssl.CERT_REQUIRED`) automatically for Neon / SSL URLs, and sets `statement_cache_size=0` when connecting through a `-pooler` endpoint.
- **Schema Migrations (8 revisions)**: Located in `backend/alembic/versions/`:
  1. `0001_initial_schema.py` — Core tenant, user, session, PR, GSTR-2B, match, and immutable `audit_logs` tables/rules
  2. `0002_cess_doc_types_review_category.py` — CESS columns, document types, engine verdict tracking, session sign-off metadata
  3. `0003_clients.py` — Client entity isolation and client-period uniqueness
  4. `0004_ims_actions.py` — IMS action recommendations and user overrides
  5. `0005_account_security.py` — Email verification, `password_changed_at` token revocation, `auth_tokens`
  6. `0006_data_retention.py` — Retention settings, legal hold fields, retention logs
  7. `0007_retention_section_36.py` — Section 36 CGST Act annual-return due dates and hold disposal dates
  8. `0008_user_retention.py` — User retention period and expired token pruning support

Common commands (from `backend/`):
```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m alembic current
```

> **Note:** Migration `0003_clients.py` queries existing session/tenant rows during its schema upgrade to backfill client records, so migrations must be executed online against a database (`alembic upgrade head`) rather than offline script export (`alembic upgrade head --sql`).

---

## Running with Docker

### Development Stack ([`docker-compose.yml`](docker-compose.yml))
```powershell
docker compose up --build
docker compose down
```

### Self-Hosted Production Stack ([`docker-compose.prod.yml`](docker-compose.prod.yml))
Runs PostgreSQL 16 (internal network), multi-worker FastAPI API, nginx SPA + `/api` reverse proxy (port `80` or `HTTP_PORT`), daily automated `pg_dump` backups (`db-backup`), and daily retention cleanup (`retention`).

```powershell
# 1. Configure .env with ENVIRONMENT=production, strong SECRET_KEY (>=32 chars),
#    POSTGRES_PASSWORD, and ALLOWED_ORIGINS=https://gst.your-firm.in
docker compose -f docker-compose.prod.yml up -d --build

# 2. Seed initial firm & Admin user (prints generated password once)
docker compose -f docker-compose.prod.yml exec -e SEED_TENANT_NAME="Your Firm" -e SEED_ADMIN_EMAIL=partner@your-firm.in backend python scripts/seed.py
```

### Production Stack with Automatic HTTPS ([`docker-compose.https.yml`](docker-compose.https.yml))
Adds **Caddy 2** on ports `80`/`443` for automatic TLS certificates (set `DOMAIN` in `.env`):
```powershell
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml up -d --build
```

---

## API Documentation

In `ENVIRONMENT=development` (or with `ENABLE_API_DOCS=true`), interactive documentation is available at:
- **Swagger UI**: `http://localhost:8000/api/docs`
- **ReDoc**: `http://localhost:8000/api/redoc`
- **OpenAPI Schema**: `http://localhost:8000/api/openapi.json`

### Route Groups (Verified against FastAPI Router Registry)

| Prefix | Scope | Key Endpoints |
|---|---|---|
| `/api/health`, `/api/health/ready` | Probes | Liveness check (`GET /api/health`) and PostgreSQL readiness check (`GET /api/health/ready`, returns `503` if DB is unreachable) |
| `/api/auth` | Authentication | `POST /token`, `POST /login`, `GET /options`, `POST /register`, `GET /me`, `POST /change-password`, `POST /forgot-password`, `POST /reset-password`, `POST /verify-email`, `POST /resend-verification` |
| `/api/tenants` | Firm & Team | `POST /` (throttled public signup when enabled), `GET/PATCH /me`, `GET/POST /me/users`, `PATCH /me/users/{user_id}` |
| `/api/clients` | Client Directory | `GET/POST /`, `GET/PATCH/DELETE /{client_id}` |
| `/api/reconciliations` | Sessions & Uploads | `POST/GET /sessions`, `GET /sessions/stats`, `GET/DELETE /sessions/{session_id}`, `POST .../upload/pr`, `POST .../upload/gstr2b`, `GET .../validation-preview`, `POST .../run-matching`, `GET .../results`, `GET .../summary`, `POST .../complete`, `POST .../reopen` |
| `/api/review` | Exceptions & Links | `PATCH /matches/{match_id}/accept`, `/reject`, `/reset`, `POST /matches/manual-link`, `GET /sessions/{session_id}/summary`, `GET /sessions/{session_id}/suggestions` |
| `/api/reports` | Excel & Follow-Ups | `POST /sessions/{session_id}/generate`, `GET /sessions/{session_id}/download`, `GET /sessions/{session_id}/supplier-followups`, `GET /sessions/{session_id}/supplier-followups/download` |
| `/api/audit` | Audit Trail | `GET /logs` (paginated, tenant-wide, backend `action` filter), `GET /sessions/{session_id}/logs` |
| `/api/ims` | IMS Actions | `GET /sessions/{session_id}`, `PATCH /records/{record_id}`, `GET /sessions/{session_id}/download` |
| `/api/retention` | Section 36 Retention | `GET /`, `PUT /due-dates/{fy_start}`, `PATCH /settings`, `PATCH /clients/{client_id}`, `POST /sessions/{session_id}/hold`, `POST /sessions/{session_id}/release`, `POST /delete`, `POST /users/{user_id}/anonymise` |

---

## Testing and Code Quality

All automated checks below match [`.github/workflows/ci.yml`](.github/workflows/ci.yml):

### Backend Tests, Linting & Schema Sync

**Windows PowerShell:**
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check . --select F,E9,B --ignore B008
```

To run the full backend suite against a live PostgreSQL test database (matching CI):
```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://gst_user:gst_pass@localhost:5432/gst_test"
.\.venv\Scripts\python.exe -m pytest -q
Remove-Item Env:TEST_DATABASE_URL
.\.venv\Scripts\python.exe -m alembic check
```

**Verified local results:** `278 passed` across 23 test modules (`test_account_security.py`, `test_api.py`, `test_auth_tenant_hardening.py`, `test_clients.py`, `test_dashboard_sessions.py`, `test_excel_security.py`, `test_gst_domain.py`, `test_ims.py`, `test_ingestion.py`, `test_matching_engine.py`, `test_neon_db.py`, `test_normalizer.py`, `test_pipeline_performance.py`, `test_production_hardening.py`, `test_registration.py`, `test_reports_and_audit.py`, `test_retention.py`, `test_review_summary.py`, `test_security.py`, `test_suggestions.py`, `test_supplier_followup.py`, `test_user_retention.py`, `test_workflow.py`) and `ruff check . --select F,E9,B --ignore B008` passed with 0 errors.

### Frontend Checks, Tests & Production Build

```powershell
cd frontend
npm run type-check
npm test
npm run build
```

**Verified local results:** `tsc --noEmit` exited `0`; `npm test` passed `16/16` unit/config/security-header tests (`tests/*.test.ts`); `vite build` transformed 1,692 modules and built cleanly.

---

## Production Deployment

This repository supports two production topologies:

### Topology A — Managed Cloud Split (Neon + Render + Vercel)

1. **Neon (Managed PostgreSQL)**
   - Create a Neon PostgreSQL database and copy the SSL connection string (`?sslmode=require`).
2. **Render (Backend API via [`render.yaml`](render.yaml) & [`backend/Dockerfile`](backend/Dockerfile))**
   - Create a Docker Web Service pointing to `./backend/Dockerfile` with Docker Context `./backend` and Health Check Path `/api/health`.
   - Do **not** hardcode `PORT`; Render injects it automatically and `backend/Dockerfile` binds `--port "${PORT:-8000}"` cleanly.
   - Set environment variables in the Render Dashboard:
     - Secrets (`sync: false` in `render.yaml`): `DATABASE_URL`, `SECRET_KEY` (32+ random chars), `BREVO_API_KEY` (or `RESEND_API_KEY`), `EMAIL_FROM`
     - Runtime/CORS: `ENVIRONMENT=production`, `DEBUG=false`, `UVICORN_WORKERS=1`, `APP_BASE_URL=https://<your-vercel-domain>`, `ALLOWED_ORIGINS=https://<your-vercel-domain>`, `ALLOWED_ORIGIN_REGEX=^https://gst-reconciliation-assistant(-[a-z0-9-]+)?\.vercel\.app$`
   - On container boot, `alembic upgrade head` runs automatically before Uvicorn starts. Verify `/api/health` and `/api/health/ready` (`{"status":"ok","database":"up"}`).
3. **Vercel (Frontend SPA via [`frontend/vercel.json`](frontend/vercel.json))**
   - Set **Root Directory** to `frontend` so `frontend/vercel.json` CSP/security headers and `/api/*` rewrites are applied.
   - Set `VITE_API_URL=https://<your-render-backend-domain>` in Vercel Environment Variables (Production & Preview) and redeploy.
   - Verify live deployment headers include `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and `Permissions-Policy`, and verify `/api/health` returns JSON rather than HTML.

### Topology B — Self-Hosted VPS (Docker + nginx + Caddy)

Follow the complete server, HTTPS, backup, restore, and upgrade runbook in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) and [`docs/PRE_LAUNCH_CHECKLIST.md`](docs/PRE_LAUNCH_CHECKLIST.md).

---

## Security and Reliability Considerations

- **Strict Production Boot Guard**: In `ENVIRONMENT=production`, `Settings.check_production_safety()` prevents the API from booting with placeholder `SECRET_KEY`, short signing keys, default `gst_pass` database password, SQLite URLs, `DEBUG=true`, wildcard CORS (`*`), empty `ALLOWED_ORIGINS`, or `BCRYPT_ROUNDS < 12`.
- **Tenant Isolation & Account Enforcement**: Every tenant-owned query scopes by `current_user.tenant_id`, returning `404` for cross-tenant resource lookups. Inactive users, inactive tenants, and JWT tokens issued before a user's `password_changed_at` microsecond timestamp are rejected immediately.
- **Excel Formula Injection Defense**: [`safe_excel.py`](backend/app/services/reporting/safe_excel.py) neutralizes strings starting with `=`, `+`, `-`, `@`, `\t`, or `\r` (even after leading whitespace) across all generated reconciliation workbooks, supplier follow-ups, and IMS exports while leaving numeric cells, dates, and trusted server formulas untouched.
- **Upload DoS & Memory Controls**: `MAX_UPLOAD_SIZE_MB`, `MAX_UPLOAD_ROWS`, `MAX_XLSX_UNCOMPRESSED_MB`, `MAX_XLSX_COMPRESSION_RATIO`, XML DTD/entity rejection, and chunked `DB_INSERT_BATCH_SIZE` transactions bound memory and protect the event loop.
- **Rate Limiting & Proxy IPs**: Login, public tenant signup, and password reset endpoints enforce bounded sliding-window rate limits (`LoginThrottle`) using `TRUSTED_PROXY_IPS` right-to-left `X-Forwarded-For` parsing. Keep `UVICORN_WORKERS=1` on single-instance Render deployments unless adding Redis/reverse-proxy rate limiting across multiple workers.
- **CSP & Auth Token Storage Trade-off**: [`frontend/vercel.json`](frontend/vercel.json) and [`frontend/security-headers.conf`](frontend/security-headers.conf) enforce `script-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, `X-Frame-Options: DENY`, and `nosniff`. Because [`authStore.ts`](frontend/src/store/authStore.ts) stores JWTs in browser `localStorage` for cross-origin Vercel-to-Render requests, any injected script could read the token; the strict `script-src 'self'` CSP mitigates XSS, and migrating to `HttpOnly; Secure; SameSite` cookies via a same-origin proxy is recommended as a future hardening step.
- **Audit Immutability & Financial Precision**: `audit_logs` rows are protected by PostgreSQL rules against `UPDATE` and `DELETE`, and all tax/value arithmetic uses `decimal.Decimal` (`NUMERIC(15,2)`).

---

## Troubleshooting

| Issue | Resolution |
|---|---|
| `ports are not available` on `5432`, `8000`, or `5173` | A local service (such as Windows PostgreSQL) already uses the port. Set `POSTGRES_HOST_PORT=55432` (or another free port) in `.env` and restart Compose. |
| Backend exits in production with `InsecureConfigurationError` | Check `SECRET_KEY` (`>= 32` chars, not placeholder), `DATABASE_URL` (PostgreSQL, not `gst_pass`), `DEBUG=false`, and explicit `ALLOWED_ORIGINS`. |
| `alembic.exe` blocked by Windows App Control | Run Alembic through the venv Python module instead: `.\.venv\Scripts\python.exe -m alembic upgrade head`. |
| `alembic upgrade head --sql` fails on `0003_clients.py` | Expected: migration `0003` queries existing rows during backfill; run online `alembic upgrade head` against a live database. |
| Frontend displays HTML error or missing API URL on Vercel | Ensure Vercel **Root Directory** is set to `frontend`, `VITE_API_URL` points to your live Render origin, and trigger a fresh redeploy. |
| First request to Render free/starter instance times out | Render cold-starts sleeping services on initial traffic; wait ~30s and retry `/api/health/ready`. |
| `ALLOWED_ORIGINS` validation error when passed via Docker CLI on Windows | Pass comma-separated origins cleanly (e.g., `ALLOWED_ORIGINS=https://your-app.vercel.app`) rather than unquoted brackets `[https://...]`, which PowerShell strips. |
| `MODULE_TYPELESS_PACKAGE_JSON` warning during `npm test` | Cosmetic Node notice because `frontend/package.json` omits `"type": "module"`; all 16 tests execute cleanly. |

---

## Future Improvements

- **Shared Distributed Rate Limiting**: Back `LoginThrottle` with Redis if scaling beyond `UVICORN_WORKERS=1`.
- **HttpOnly Cookie Authentication**: Route frontend API requests exclusively through a same-origin proxy (`BFF` or Vercel rewrite) with `HttpOnly; Secure; SameSite` cookies to eliminate `localStorage` token exposure.
- **Automated Browser E2E Suite**: Add Playwright/Cypress end-to-end UI tests covering file upload, review workflows, and Excel downloads in a headless browser.
- **Offline DDL Export Guard**: Guard the data backfill in `0003_clients.py` if offline `--sql` migration generation is later required.

---

## Contributing

1. Create a feature branch from `main`.
2. Run backend checks (`pytest -q`, `ruff check . --select F,E9,B --ignore B008`, `alembic check`) and frontend checks (`npm run type-check`, `npm test`, `npm run build`).
3. Ensure no secrets, `.env` files, or real client GST data are committed.
4. Open a pull request describing the change and verification results.

---

## License

Proprietary — for internal CA firm use. *(No standalone open-source `LICENSE` file is currently included in this repository.)*
