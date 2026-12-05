# GST Reconciliation Assistant

**Audit-oriented multi-tenant GST reconciliation platform for Indian Chartered Accountant firms** — supporting Purchase Register vs. GSTR-2B matching with exact `Decimal` precision, exception review workflows, IMS decision support, formula-safe Excel reporting, and configurable retention controls.

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI 0.165](https://img.shields.io/badge/FastAPI-0.165-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=61DAFB)
![TypeScript 5.7](https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white)
![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Alembic](https://img.shields.io/badge/Alembic-8%20Migrations-6BA539)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

> **Statutory Disclaimer:** This software is a data reconciliation and review workflow aid. It does **not** decide Input Tax Credit (ITC) eligibility under the CGST Act, 2017. Final ITC eligibility depends on statutory conditions beyond invoice matching and requires professional judgement.

---

## Table of Contents

- [Project Overview](#project-overview)
- [Screenshots](#screenshots)
- [Problem Statement](#problem-statement)
- [Key Features](#key-features)
- [Technology Stack](#technology-stack)
- [System Architecture](#system-architecture)
- [GST Reconciliation Workflow](#gst-reconciliation-workflow)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Local Development Setup](#local-development-setup)
- [Environment Variables](#environment-variables)
- [Database Configuration and Migrations](#database-configuration-and-migrations)
- [Docker Instructions](#docker-instructions)
- [API Documentation](#api-documentation)
- [Testing and Code Quality](#testing-and-code-quality)
- [Production Deployment](#production-deployment)
- [Security Considerations](#security-considerations)
- [Troubleshooting](#troubleshooting)
- [Future Improvements](#future-improvements)
- [Contributing and License](#contributing-and-license)

---

## Project Overview

**GST Reconciliation Assistant** (v2.8.1) is a full-stack multi-tenant web application built with **FastAPI**, **Async SQLAlchemy**, **PostgreSQL**, and **React + TypeScript**. It enables CA firms (tenants) to manage isolated business clients, ingest monthly Purchase Registers (`.xlsx`/`.csv`) and official GST-portal GSTR-2B exports (`B2B` and `B2B-CDNR`), run deterministic matching in background threads using `decimal.Decimal`, review exceptions with scored pairing suggestions, export formula-neutralized Excel workbooks, track Invoice Management System (IMS) recommendations, and maintain database-level append-only audit logs.

- **Repository:** <https://github.com/KARTHIKEYADEVULAPALLY1/GST-RECONCILIATION-ASSISTANT>
- **Backend API Origin:** <https://gst-reconciliation-assistant.onrender.com>

---

## Screenshots

> **Manual Capture Pending:** No image files are checked into the repository yet. To keep documentation strictly grounded in real UI screens without fabricated mockups, capture PNG screenshots from the running React frontend (`frontend/src/pages/`) using demo data (never real client GST data) and save them to `docs/screenshots/`:

| Screen | Recommended Source Page | Target Path | What to Capture |
|---|---|---|---|
| Dashboard & KPIs | [`DashboardPage.tsx`](frontend/src/pages/DashboardPage.tsx) | `docs/screenshots/dashboard.png` | Backend-aggregated KPI cards, client filter, and paginated reconciliation sessions |
| Dual File Upload & Validation | [`UploadPage.tsx`](frontend/src/pages/UploadPage.tsx) | `docs/screenshots/upload-validation.png` | PR / GSTR-2B upload dropzones alongside persisted row-level validation notices |
| Exception Review Workspace | [`ReviewPage.tsx`](frontend/src/pages/ReviewPage.tsx) | `docs/screenshots/review-workspace.png` | Side-by-side IGST/CGST/SGST/Cess comparison, exception filters, and scored suggestions |
| Reports & Supplier Follow-Ups | [`ReportsPage.tsx`](frontend/src/pages/ReportsPage.tsx) | `docs/screenshots/reports-export.png` | Workbook sheet toggles (`Summary`, `All Records`, category tabs) and supplier follow-up drafts |
| IMS, Audit Trail & Retention | [`ImsPage.tsx`](frontend/src/pages/ImsPage.tsx) / [`AuditLogPage.tsx`](frontend/src/pages/AuditLogPage.tsx) / [`RetentionPage.tsx`](frontend/src/pages/RetentionPage.tsx) | `docs/screenshots/ims-audit-retention.png` | IMS recommendations/overrides, filtered audit trail pagination, or Section 36 retention schedule |

Once captured, embed them above or below this table using standard Markdown image links pointing to each `docs/screenshots/*.png` file.

---

## Problem Statement

Monthly GSTR-2B reconciliation in manual spreadsheets breaks down quickly across multi-client CA practices:

- **Formatting drift:** ERP invoice strings (`INV/001/24-25` vs `1`) cause false `PR-only` and `2B-only` exceptions.
- **Floating-point rounding & tax splits:** Ad-hoc scripts miss paise drift, IGST vs. CGST+SGST swaps, CESS differences, and negative credit-note conventions.
- **Wrong-client portal uploads:** Uploading a GSTR-2B export for the wrong client corrupts reconciliation runs if taxpayer GSTINs are not cross-checked.
- **Missing governance & audit controls:** Plain Excel files provide no tenant RBAC, append-only audit logs, multi-month carry-forward tracking, or configurable retention and legal-hold record-keeping controls.

---

## Key Features

### Multi-Tenancy, Client Governance & RBAC
- **Firm & Client Isolation:** Every database entity carries `tenant_id` (enforced per request), while sessions track `(client_id, period_month, period_year)` uniquely. Clients with session history are archived rather than deleted, and their GSTINs lock after session creation.
- **Portal GSTIN Guardrail:** GSTR-2B workbooks whose header GSTIN disagrees with the client's GSTIN are rejected before ingestion.
- **Role-Based Access Control:** Supports **Admin**, **Reviewer**, and **Viewer** roles with explicit guards across user management, sign-off overrides, retention, and read-only views.

| Role | Permissions |
|---|---|
| **Admin** | Full Reviewer capabilities plus team onboarding/role updates/deactivation, force sign-off, session re-open, draft deletion, Section 36 retention configuration, legal holds, expired-session deletion, and former-user anonymization. |
| **Reviewer** | Session creation, PR/GSTR-2B upload, matching runs, exception accept/reject/undo, manual linking, IMS overrides, and normal sign-off. |
| **Viewer** | Read-only access to dashboards, match results, IMS views, session audit trails, and Excel report downloads. |

### Resilient Excel / CSV Ingestion
- **Supported Sources:** Reads `.xlsx` and `.csv` Purchase Registers (comma, semicolon, or tab delimited) plus official GST-portal GSTR-2B workbooks (`B2B` and `B2B-CDNR` sheets combined). Legacy `.xls` files fail cleanly with instructions to resave as `.xlsx`.
- **Indian Financial & Date Parsing:** Normalizes Indian number formatting (`1,23,456.50`, `₹ 500`, `(250.00)`, `-`), common date layouts, and bounded Excel serial dates.
- **Transparent Validation:** Persists row-level rejection reasons (`sheet`, `row`, `reason`) and check-digit warnings without dropping records silently.
- **DoS & Event-Loop Protections:** Enforces ZIP expansion ratio / uncompressed XML / row / column / DTD limits (`MAX_UPLOAD_ROWS`, `MAX_XLSX_UNCOMPRESSED_MB`, `MAX_XLSX_COMPRESSION_RATIO`), offloads parsing to worker threads via `asyncio.to_thread`, and writes records in bounded DB chunks (`DB_INSERT_BATCH_SIZE`).

### Deterministic Matching, Review & IMS Workflows
- **Exact & Tolerance Engine:** Matches `(supplier_gstin, document_type, normalized_document_number)` using `decimal.Decimal` (`ROUND_HALF_UP`, zero floats), evaluates tax-head splits and CESS, compares credit notes on absolute amounts, and supports configurable tolerance up to `MAX_MATCH_TOLERANCE`.
- **Scored Exception Suggestions:** Proposes candidate links (`0–100` score + explanation) for unpaired items of the same supplier GSTIN and document type—catching stripped financial-year tags/leading zeros, 1-character typos, or same-date matching values—requiring explicit reviewer confirmation.
- **Formula-Safe Excel Exports:** Generates streaming write-only `.xlsx` reconciliation workbooks (`Summary`, `All Records`, plus optional category tabs—deselecting optional tabs outputs only `Summary` and `All Records`), per-supplier follow-up packs with neutral email drafts, and IMS workbooks while neutralizing leading formula characters (`=`, `+`, `-`, `@`, `\t`, `\r`).
- **IMS Action List & Carry-Forward:** Produces decision-support IMS recommendations (*Accept*, *Reject*, *Keep pending*) with overrides and carry-forward tracking for recurring unresolved `PR_ONLY` invoices. For deadline warnings, `itc_deadline()` calculates an indicative **30 November** date following the financial year end (falling back to session period when invoice date is unknown) and does **not** check actual annual-return filing dates.
- **Configurable Retention & Legal Hold Support:** Provides record-keeping controls modeled around CGST Act Section 36 workflows—default `72`-month retention (`MIN_RETENTION_MONTHS=1`, `MAX_RETENTION_MONTHS=600`) counted from an assumed 31 December annual-return due date (with Admin extensions only), Admin legal holds adding a `12`-month floor from proceeding disposal date, user anonymization, and optional daily deletion (`retention_job.py`, disabled unless opted in per firm). These tools support retention administration and do not guarantee statutory compliance.

---

## Technology Stack

### Backend

| Layer | Technology | Version / Notes |
|---|---|---|
| API Framework | Python, FastAPI, Starlette, Uvicorn | Python 3.12 target, `fastapi==0.165.1`, `starlette==1.10.0`, `uvicorn[standard]==0.32.1` |
| Validation & Config | Pydantic v2, Pydantic Settings | `pydantic==2.14.4`, `pydantic-settings==2.7.1`, `email-validator>=2.0.0` |
| ORM & Database | Async SQLAlchemy, asyncpg, Alembic, PostgreSQL | `sqlalchemy[asyncio]==2.0.36`, `asyncpg==0.30.0`, `alembic==1.14.0`, PostgreSQL 16 / Neon |
| Spreadsheets & Precision | Streaming Excel + CSV, `decimal.Decimal` | `openpyxl==3.1.5`, stdlib `csv`, `ROUND_HALF_UP` `NUMERIC(15,2)` |
| Auth & Uploads | PyJWT, bcrypt, python-multipart | `PyJWT==2.15.1` (`HS256`/`HS384`/`HS512`), `bcrypt==4.2.1`, `python-multipart==0.0.34` |
| Email & Monitoring | HTTPX (Brevo / Resend), SMTP, Sentry | `httpx==0.28.0`, `sentry-sdk==3.0.2` (PII disabled) |
| QA & Linting | Pytest, aiosqlite, aiosmtpd, Ruff | `pytest==9.2.0`, `pytest-asyncio==1.5.0`, `aiosqlite==0.20.0`, `ruff` (CI) |

### Frontend & Deployment

| Layer | Technology | Version / Notes |
|---|---|---|
| Core SPA | React, TypeScript, Vite | `react ^19.0.0`, `typescript ^5.7.2`, `vite ^6.0.3` |
| Styling & UI | Tailwind CSS, Lucide Icons, Dropzone | `tailwindcss ^4.0.0`, `lucide-react ^0.468.0`, `react-dropzone ^14.3.5` |
| Data & State | React Router, TanStack Query, Zustand | `react-router-dom ^7.0.2`, `@tanstack/react-query ^5.62.3`, `zustand ^5.0.2` |
| Frontend Tests | Node built-in test runner | `node --test tests/*.test.ts` (Node 22 in CI) |
| Hosting Options | Cloud Split vs. Self-Hosted Docker | Vercel + Render + Neon OR Docker Compose + nginx + Caddy 2 |

---

## System Architecture

The repository supports **two distinct deployment topologies**. They are independent alternatives rather than components of a single request chain.

### Topology A — Managed Cloud Split (Vercel + Render + Neon)

Configured via [`frontend/vercel.json`](frontend/vercel.json), [`frontend/.env.production`](frontend/.env.production), [`render.yaml`](render.yaml), and [`backend/app/db_url.py`](backend/app/db_url.py):

```mermaid
flowchart LR
    Browser["Browser Client - React 19 SPA"] -->|"HTTPS Static Assets + Security Headers"| Vercel["Vercel Edge - frontend/vercel.json"]
    Browser -->|"HTTPS Direct API via VITE_API_URL"| RenderAPI["Render Docker Web Service - FastAPI & Uvicorn"]
    Vercel -.->|"/api Rewrite Proxy in vercel.json"| RenderAPI
    RenderAPI -->|"asyncio.to_thread Offload"| Matching["openpyxl Parser & Decimal Engine"]
    RenderAPI -->|"TLS Async Pool & -pooler Config"| Neon[("Neon Managed PostgreSQL")]
    RenderAPI -->|"HTTPS Email API"| Email["Brevo or Resend Email Provider"]
```

In this configuration, [`frontend/.env.production`](frontend/.env.production) sets `VITE_API_URL` so browser requests go directly to Render over CORS, while [`frontend/vercel.json`](frontend/vercel.json) also configures a `/api/(.*)` rewrite rule to Render for `/api/*` requests.

### Topology B — Self-Hosted Docker Compose Stack

Configured via [`docker-compose.prod.yml`](docker-compose.prod.yml), [`docker-compose.https.yml`](docker-compose.https.yml), [`frontend/nginx.conf`](frontend/nginx.conf), and [`deploy/Caddyfile`](deploy/Caddyfile):

```mermaid
flowchart LR
    Browser["Browser Client"] -->|"HTTPS 443"| Caddy["Caddy 2 - Automatic Let's Encrypt TLS"]
    Caddy -->|"Internal HTTP"| Nginx["nginx 1.27 Container - SPA & /api Proxy"]
    Nginx -->|"Proxy Pass :8000"| API["FastAPI Backend Container - Multi-Worker Uvicorn"]
    API -->|"SQLAlchemy Async"| PG[("PostgreSQL 16 Container")]
    Retention["Retention Worker Container"] -->|"Scheduled Retention Job"| PG
    Backup["db-backup Container"] -->|"Daily Compressed pg_dump"| Vol[("./backups Host Directory")]
```

---

## GST Reconciliation Workflow

```mermaid
flowchart TD
    Setup["Sign In -> Select Client GSTIN -> Create Monthly Session"] --> Upload["Upload Purchase Register & GSTR-2B B2B/CDNR"]
    Upload --> Guards["ZIP/XML Safety Bounds + Portal GSTIN Verification"]
    Guards -->|"Mismatch or Unsafe File"| Reject["Reject Upload with Descriptive Error"]
    Guards -->|"Valid Records Persisted in Batches"| Run["Run Deterministic Matching Engine in asyncio.to_thread"]
    Run --> Clean["Matched / Matched Within Tolerance"]
    Run --> Flagged["Amount Mismatch / PR-Only / GSTR2B-Only / Duplicates"]
    Flagged --> Suggest["Compute Heuristic Suggestions - Same GSTIN & Doc Type"]
    Suggest --> Review["Reviewer Accept / Reject / Undo / Manual Link"]
    Clean --> SignOff["Session Sign-Off -> Complete & Lock"]
    Review --> SignOff
    SignOff --> Outputs["Export Reconciliation Workbook, Supplier Follow-Ups, IMS List & Audit Logs"]
```

### Engine Status Classification (`original_status`)

| Status | Meaning |
|---|---|
| `matched` | Key `(supplier_gstin, doc_type, normalized_doc_no)` matches exactly across taxable value, total tax, tax-head split, and CESS |
| `matched_with_tolerance` | Key matches and numeric difference falls within session rupee tolerance (`<= MAX_MATCH_TOLERANCE`) |
| `amount_mismatch` | Key matches, but taxable value, total tax, IGST vs. CGST+SGST split, or CESS differs beyond tolerance |
| `pr_only` | Present in Purchase Register only (tracked across months for vendor follow-up and indicative 30 Nov carry-forward checks) |
| `gstr2b_only` | Present in GSTR-2B only (evaluated for missing book entry or IMS Reject / Pending) |
| `duplicate_in_pr` / `duplicate_in_gstr2b` | Identical matching key appears multiple times within the same uploaded file |

Reviewer decisions update `match_status` (`accepted_by_reviewer`, `rejected_by_reviewer`, `manually_linked`) while preserving `original_status`.

---

## Project Structure

```text
GST RECONCILIATION ASSISTANT/
├── .github/workflows/ci.yml        # CI: Ruff, pip-audit, SQLite & PostgreSQL 16 pytest, Alembic checks, frontend & Docker build
├── .env.example                    # Root backend and Docker Compose environment variable template
├── render.yaml                     # Render Docker Blueprint for backend web service
├── docker-compose.yml              # Local development stack (postgres + FastAPI reload + Vite dev)
├── docker-compose.prod.yml         # Self-hosted production stack (postgres + backend + retention + db-backup + nginx)
├── docker-compose.https.yml        # Caddy automatic TLS overlay for docker-compose.prod.yml
├── deploy/
│   ├── Caddyfile                   # Caddy reverse proxy configuration
│   ├── backup.sh                   # Scheduled compressed pg_dump backup script
│   └── smoke_test.sh               # Post-deploy HTTP smoke test helper
├── docs/
│   ├── DEPLOYMENT.md               # Self-hosted VPS Docker + Caddy + backup/restore runbook
│   ├── PRE_LAUNCH_CHECKLIST.md     # Pre-launch operational checklist
│   └── PRIVACY.md                  # Privacy notice template (for legal review)
├── backend/
│   ├── Dockerfile                  # Python 3.12 non-root image, dynamic PORT + HEALTHCHECK, runs alembic upgrade head
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py                  # Async Alembic runner with Neon URL normalization and wakeup retries
│   │   └── versions/               # Revisions 0001_initial_schema through 0008_user_retention
│   ├── app/
│   │   ├── config.py               # Pydantic Settings and production safety validator
│   │   ├── database.py             # Async engine/session factory and check_database_health()
│   │   ├── db_url.py               # Scheme normalization, TLS SSLContext, Neon -pooler cache disable, URL redaction
│   │   ├── main.py                 # FastAPI app factory, CORS, middleware, /api/health and /api/health/ready
│   │   ├── dependencies/auth.py    # JWT validation, active tenant/user checks, password_changed_at revocation, RBAC guards
│   │   ├── middleware/             # error_handler.py, security_headers.py, tenant_context.py
│   │   ├── models/                 # audit, auth_token, base, client, reconciliation, retention, tenant, user
│   │   ├── routers/                # auth, tenants, clients, reconciliations, review, reports, audit, ims, retention
│   │   ├── schemas/                # Pydantic v2 request/response schemas
│   │   └── services/
│   │       ├── ingestion/          # parser.py, normalizer.py, validator.py
│   │       ├── matching/           # classifier.py, decimal_utils.py, engine.py, suggestions.py
│   │       ├── reporting/          # safe_excel.py, excel_generator.py, supplier_followup.py, ims_workbook.py
│   │       ├── account_tokens.py   # Hashed verification and password-reset token lifecycle
│   │       ├── audit_service.py    # Append-only audit writer and trusted-proxy client IP resolver
│   │       ├── email.py            # Brevo / Resend / SMTP / console / memory providers
│   │       ├── ims.py              # IMS recommendation and Section 16(4) carry-forward engine
│   │       ├── login_throttle.py   # Bounded in-memory sliding-window rate limiter
│   │       ├── retention.py        # Section 36 retention schedule, legal hold, and cleanup service
│   │       ├── session_service.py  # Tenant-scoped session locking and SQL summary queries
│   │       └── user_retention.py   # Inactive user anonymization
│   ├── scripts/
│   │   ├── seed.py                 # Development / initial firm and admin seeder
│   │   ├── retention_job.py        # Scheduled or --dry-run data-retention CLI
│   │   └── setup_db.sql            # Local PostgreSQL development role and database script
│   └── tests/                      # 23 pytest modules (278 tests)
└── frontend/
    ├── .env.example                # Frontend environment variable template
    ├── .env.production             # Default production VITE_API_URL targeting Render backend
    ├── Dockerfile                  # Multi-stage Node 22 build + nginx 1.27 runtime
    ├── Dockerfile.dev              # Vite development server container
    ├── nginx.conf                  # SPA history fallback, /api proxy to backend:8000, security headers include
    ├── security-headers.conf       # nginx CSP and security headers snippet
    ├── vercel.json                 # Vercel CSP/security headers, /api/* rewrite, and SPA rewrite
    ├── vite.config.ts              # Build-time VITE_API_URL validation plugin + /api dev proxy
    ├── src/
    │   ├── api/                    # config.ts, http.ts, client.ts
    │   ├── hooks/                  # TanStack Query v5 hooks and permission helpers
    │   ├── pages/                  # AuditLogPage, ClientsPage, DashboardPage, ForgotPasswordPage, ImsPage, LoginPage, ReportsPage, ResetPasswordPage, RetentionPage, ReviewPage, TeamPage, UploadPage, VerifyEmailPage
    │   ├── store/authStore.ts      # Zustand persisted authentication store
    │   └── components/, services/, types/, utils/, views/
    └── tests/                      # 4 Node test modules (16 tests)
```

---

## Prerequisites

### For Docker Development
- Docker Desktop (Windows/macOS) or Docker Engine with Compose v2.24+

### For Local Non-Docker Development
- **Python 3.12** (CI target; Python 3.11.9 also tested locally)
- **Node.js 22** and npm (CI target; Node 24 tested locally)
- **PostgreSQL 16** running locally (optional if running only SQLite-backed backend tests)

---

## Local Development Setup

### Option 1 — Docker Compose (Fastest End-to-End Stack)

Starts PostgreSQL 16, applies Alembic migrations, runs FastAPI with hot reload on port `8000`, and starts Vite on port `5173`. Docker Compose reads the repository-root `.env` file (`required: false`, with development fallbacks defined in [`docker-compose.yml`](docker-compose.yml)).

> **Note:** If a root `.env` file already exists, preserve your existing environment configuration and **do not overwrite it** without backing it up or reviewing changes first.

**Windows PowerShell:**
```powershell
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
} else {
    Write-Host ".env already exists. Preserving the existing configuration."
}
docker compose up --build
```

**Linux / macOS (Bash):**
```bash
if [ ! -f .env ]; then
    cp .env.example .env
else
    echo ".env already exists. Preserving the existing configuration."
fi
docker compose up --build
```

Optional: seed development demo data (`Demo CA Firm`, two sample clients, and dev accounts):

```bash
docker compose exec backend python scripts/seed.py
```

Development seed credentials created by [`seed.py`](backend/scripts/seed.py) in `ENVIRONMENT=development` (pass `--reset-passwords` only to reset existing demo passwords):

| Role | Email | Password |
|---|---|---|
| Admin | `admin@demo.com` | `admin123` |
| Reviewer | `reviewer@demo.com` | `reviewer123` |
| Viewer | `viewer@demo.com` | `viewer123` |

Local URLs:
- Frontend UI: `http://localhost:5173`
- Backend Swagger Docs: `http://localhost:8000/api/docs`
- Health Probes: `http://localhost:8000/api/health`, `http://localhost:8000/api/health/ready`

### Option 2 — Running Backend & Frontend Separately

#### Backend Setup

Create the local role and database against PostgreSQL using [`backend/scripts/setup_db.sql`](backend/scripts/setup_db.sql), and copy `.env.example` into `backend/.env`. Note that Docker Compose loads the repository-root `.env` file, whereas standalone local commands run inside `backend/` load `backend/.env` because [`backend/app/config.py`](backend/app/config.py) sets `SettingsConfigDict(env_file=".env")` relative to the working directory.

**Windows PowerShell:**
```powershell
Copy-Item .env.example backend\.env
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head
python scripts/seed.py
uvicorn app.main:app --reload --port 8000
```

> **Windows Tip:** If PowerShell execution policy blocks `Activate.ps1` or Windows App Control blocks `alembic.exe`, invoke Python directly inside the virtualenv: `.\.venv\Scripts\python.exe -m alembic upgrade head` and `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`.

**Linux / macOS (Bash):**
```bash
cp .env.example backend/.env
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
python scripts/seed.py
uvicorn app.main:app --reload --port 8000
```

#### Frontend Setup

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Vite serves the app on `http://localhost:5173` and proxies `/api/*` requests to `VITE_PROXY_TARGET` (default `http://localhost:8000`). Keep `VITE_API_URL` unset in development for same-origin proxying.

---

## Environment Variables

Reference templates: [`.env.example`](.env.example) and [`frontend/.env.example`](frontend/.env.example). Never commit `.env` files or paste live secrets into issues or docs.

### Core Application & Database

| Variable | Default / Example | Required in Prod | Description |
|---|---|---|---|
| `ENVIRONMENT` | `development` | Yes (`production`) | Enables startup security checks and disables Swagger/self-signup defaults in production |
| `DATABASE_URL` | `postgresql+asyncpg://gst_user:gst_pass@localhost:5432/gst_reconciliation` | Yes (PostgreSQL) | Automatically normalizes schemes and strips unsupported `asyncpg` params; enables TLS/pooler mode for Neon |
| `POSTGRES_PASSWORD` | `gst_pass` | Yes (Compose) | PostgreSQL container password used by Docker Compose |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `5` / `5` | No | Per-worker SQLAlchemy async pool size bounds |
| `DB_POOL_TIMEOUT` / `DB_POOL_RECYCLE` / `DB_CONNECT_TIMEOUT` | `30` / `300` / `15` | No | Pool timeout, recycle interval (seconds), and asyncpg connect timeout |
| `SECRET_KEY` | Placeholder | Yes (`>= 32` chars) | JWT signing secret; API refuses to boot in production if placeholder or `< 32` chars |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `480` | No | JWT expiration in minutes |
| `BCRYPT_ROUNDS` | `12` | Must be `>= 12` | Password hash work factor |
| `DEBUG` | `false` | Must be `false` | Verbose logging toggle; rejected if `true` in production |
| `ENABLE_API_DOCS` | Unset (off in prod) | No | Enables `/api/docs`, `/api/redoc`, and `/api/openapi.json` when `true` |

### Server, Proxy, CORS & Rate Limits

| Variable | Default / Example | Description |
|---|---|---|
| `PORT` | `8000` (local fallback) | Port bound by Uvicorn and [`backend/Dockerfile`](backend/Dockerfile) `HEALTHCHECK` (injected by Render) |
| `UVICORN_WORKERS` | `1` (Dockerfile) / `2` (`docker-compose.prod.yml`) | Worker count; keep `1` on Render for single-bucket `LoginThrottle` unless using external proxy/Redis rate limits |
| `ALLOWED_ORIGINS` | `http://localhost:5173,http://localhost:3000` | Comma-separated string or JSON array of allowed origins (must not be empty or `*` in production) |
| `ALLOWED_ORIGIN_REGEX` | Unset | Optional regex matching preview domains (for example Vercel preview URLs) |
| `APP_BASE_URL` | First `ALLOWED_ORIGINS` entry | Frontend public origin embedded inside reset/verification links |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,fc00::/7` | Shell/Docker env var consumed by [`backend/Dockerfile`](backend/Dockerfile) and passed to Uvicorn `--forwarded-allow-ips` (controls which upstream proxy IPs Uvicorn trusts for ASGI client/proto headers) |
| `TRUSTED_PROXY_IPS` | `127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,fc00::/7` | Application-level setting in [`backend/app/config.py`](backend/app/config.py) used by [`client_ip()`](backend/app/services/audit_service.py) for right-to-left `X-Forwarded-For` parsing in audit logs and `LoginThrottle` |
| `ALLOW_TENANT_SELF_REGISTRATION` | On in dev, off in prod | Toggles public firm signup (`POST /api/tenants/`) |
| `LOGIN_MAX_FAILED_ATTEMPTS` / `LOGIN_LOCKOUT_MINUTES` | `10` / `15` | Per-IP+email failed-login threshold and lockout minutes |
| `SIGNUP_MAX_PER_HOUR` / `PASSWORD_RESET_MAX_PER_HOUR` | `5` / `5` | Hourly rate limits for public registration and password-reset requests |

### Uploads, Matching, Email, Retention & Frontend

| Variable | Default / Example | Description |
|---|---|---|
| `MAX_UPLOAD_SIZE_MB` / `MAX_UPLOAD_ROWS` | `50` / `100000` | Maximum uploaded file bytes and maximum parsed rows |
| `MAX_XLSX_UNCOMPRESSED_MB` / `MAX_XLSX_COMPRESSION_RATIO` | `100` / `100` | Protects `openpyxl` parsing against ZIP/XML expansion bombs |
| `DB_INSERT_BATCH_SIZE` | `1000` | Batch chunk size (`50`–`1500`) for bulk record inserts |
| `MAX_MATCH_TOLERANCE` | `100.00` | Maximum allowed rupee matching tolerance (`Decimal`) |
| `EMAIL_PROVIDER` / `BREVO_API_KEY` / `RESEND_API_KEY` / `SMTP_*` / `EMAIL_FROM` | `console` fallback | Selects HTTP (`brevo`/`resend`) or `smtp`; logs emails to stdout when unconfigured |
| `AUTH_TOKEN_KEEP_DAYS` | `30` | Retention period in days for spent password-reset/verification records |
| `BACKUP_DIR` / `BACKUP_KEEP_DAYS` / `BACKUP_INTERVAL_HOURS` | `./backups` / `14` / `24` | Settings for `docker-compose.prod.yml` `db-backup` container |
| `RETENTION_INTERVAL_HOURS` | `24` | Sleep interval for `retention_job.py` worker container |
| `SENTRY_DSN` / `SENTRY_TRACES_SAMPLE_RATE` | Unset / `0.0` | Optional PII-redacted Sentry monitoring (`send_default_pii=False`) |
| `VITE_API_URL` *(frontend)* | Unset in dev; `https://gst-reconciliation-assistant.onrender.com` in [`frontend/.env.production`](frontend/.env.production) | Required in cross-origin Vite production builds (validated in `vite.config.ts`) |
| `VITE_ALLOW_SAME_ORIGIN_API` *(frontend)* | `false` (`true` in [`frontend/Dockerfile`](frontend/Dockerfile)) | Permits empty `VITE_API_URL` in production when served behind same-origin nginx proxy |
| `VITE_PROXY_TARGET` *(frontend dev)* | `http://localhost:8000` | Local Vite `/api` proxy target |

---

## Database Configuration and Migrations

- **Async Driver & Neon Compatibility ([`backend/app/db_url.py`](backend/app/db_url.py)):** Normalizes `postgres://`, `postgresql://`, and `postgresql+psycopg2://` URLs to `postgresql+asyncpg://`, strips query parameters unsupported by `asyncpg` (`sslmode`, `channel_binding`, `pgbouncer`, `sslrootcert`, etc.), builds a TLS 1.2+ `ssl.CERT_REQUIRED` context automatically for SSL/Neon hosts, and disables statement caching (`statement_cache_size=0`) for `-pooler` endpoints.
- **Alembic Wakeup Retries ([`backend/alembic/env.py`](backend/alembic/env.py)):** Retries initial connections cleanly up to 3 times to accommodate cold Neon compute wakeups.
- **8 Applied Revisions (`backend/alembic/versions/`):**
  1. `0001_initial_schema.py` — Core multi-tenant tables, indexes, and PostgreSQL append-only rules on `audit_logs`
  2. `0002_cess_doc_types_review_category.py` — CESS amounts, document types, engine verdicts, sign-off metadata
  3. `0003_clients.py` — Client entity scoping and per-client/period session uniqueness
  4. `0004_ims_actions.py` — IMS action recommendations and reviewer overrides
  5. `0005_account_security.py` — Email verification, password-change revocation timestamp, hashed auth tokens
  6. `0006_data_retention.py` — Section 36 retention schedule, legal hold state, retention event tracking
  7. `0007_retention_section_36.py` — Annual-return due-date overrides and hold disposal dates
  8. `0008_user_retention.py` — Inactive user retention policy and spent token pruning support

Run migrations and schema verification (from `backend/`):

```powershell
# Windows PowerShell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m alembic current
```

```bash
# Linux / macOS
alembic upgrade head
alembic check
alembic current
```

> **Important:** Revision `0003_clients.py` runs an online `SELECT` backfill against existing tenant/session records, so execute `alembic upgrade head` against a live database rather than `alembic upgrade head --sql`.

---

## Docker Instructions

Commands work identically in PowerShell and Bash from the repository root:

```bash
# Development stack (PostgreSQL 16 + FastAPI reload + Vite dev server)
docker compose up --build
docker compose down

# Self-hosted production stack (internal PostgreSQL + FastAPI + nginx + db-backup + retention)
# Ensure .env sets ENVIRONMENT=production, SECRET_KEY (>=32 chars), POSTGRES_PASSWORD, ALLOWED_ORIGINS
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec -e SEED_TENANT_NAME="Your Firm" -e SEED_ADMIN_EMAIL=partner@your-firm.in backend python scripts/seed.py

# Add Caddy 2 automatic HTTPS (requires DOMAIN in .env and ports 80/443 open)
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml up -d --build
```

> **Backup Storage Note:** In [`docker-compose.prod.yml`](docker-compose.prod.yml), the `db-backup` service runs `pg_dump --format=custom` via [`deploy/backup.sh`](deploy/backup.sh) and writes `gst-<timestamp>.dump` files to container `/backups`, bind-mounted to `${BACKUP_DIR:-./backups}` on the **same Docker host** (pruning files older than `BACKUP_KEEP_DAYS`, default `14`). Off-server/remote backup replication is not configured automatically and remains the operator's responsibility.

Verify Docker Compose configuration syntax without booting containers:

```bash
docker compose -f docker-compose.yml config --quiet
docker compose -f docker-compose.prod.yml config --quiet
```

---

## API Documentation

Interactive OpenAPI endpoints are active when `ENVIRONMENT=development` (or `ENABLE_API_DOCS=true`):
- **Swagger UI:** `http://localhost:8000/api/docs`
- **ReDoc:** `http://localhost:8000/api/redoc`
- **OpenAPI JSON:** `http://localhost:8000/api/openapi.json`

### Route Inventory (Verified from FastAPI OpenAPI Schema)

| Router Prefix | Purpose | Endpoints |
|---|---|---|
| `/api/health`, `/api/health/ready` | Probes | `GET /api/health` (liveness), `GET /api/health/ready` (DB check; HTTP `503` if unavailable) |
| `/api/auth` | Authentication | `POST /token`, `POST /login`, `GET /options`, `POST /register`, `GET /me`, `POST /change-password`, `POST /forgot-password`, `POST /reset-password`, `POST /verify-email`, `POST /resend-verification` |
| `/api/tenants` | Firm & Team | `POST /`, `GET /me`, `PATCH /me`, `GET /me/users`, `POST /me/users`, `PATCH /me/users/{user_id}` |
| `/api/clients` | Clients | `GET /`, `POST /`, `GET /{client_id}`, `PATCH /{client_id}`, `DELETE /{client_id}` |
| `/api/reconciliations` | Sessions & Pipeline | `POST /sessions`, `GET /sessions`, `GET /sessions/stats`, `GET /sessions/{id}`, `DELETE /sessions/{id}`, `POST .../upload/pr`, `POST .../upload/gstr2b`, `GET .../validation-preview`, `POST .../run-matching`, `GET .../results`, `GET .../summary`, `POST .../complete`, `POST .../reopen` |
| `/api/review` | Exceptions & Suggestions | `PATCH /matches/{id}/accept`, `/reject`, `/reset`, `POST /matches/manual-link`, `GET /sessions/{id}/summary`, `GET /sessions/{id}/suggestions` |
| `/api/reports` | Workbooks & Follow-Ups | `POST /sessions/{id}/generate`, `GET /sessions/{id}/download`, `GET /sessions/{id}/supplier-followups`, `GET /sessions/{id}/supplier-followups/download` |
| `/api/audit` | Append-Only Audit Trail | `GET /logs` (paginated with backend `action` filter), `GET /sessions/{id}/logs` |
| `/api/ims` | IMS Actions | `GET /sessions/{id}`, `PATCH /records/{id}`, `GET /sessions/{id}/download` |
| `/api/retention` | Retention Support | `GET /`, `PUT /due-dates/{fy_start}`, `PATCH /settings`, `PATCH /clients/{id}`, `POST /sessions/{id}/hold`, `POST /sessions/{id}/release`, `POST /delete`, `POST /users/{id}/anonymise` |

---

## Testing and Code Quality

CI workflow: [`.github/workflows/ci.yml`](.github/workflows/ci.yml) defines Ruff lint, `pip-audit`, backend tests on SQLite and PostgreSQL 16, Alembic checks, frontend type-check/build, and Docker Compose HTTPS verification on push/PR. *(Note: remote GitHub Actions pass/fail status is not verified locally from the workstation.)*

### Backend (from `backend/`)

**Windows PowerShell:**
```powershell
.\.venv\Scripts\python.exe -m ruff check . --select F,E9,B --ignore B008
.\.venv\Scripts\python.exe -m pytest -q

# Optional: run against local PostgreSQL 16 test DB
$env:TEST_DATABASE_URL = "postgresql+asyncpg://gst_user:gst_pass@localhost:5432/gst_test"
.\.venv\Scripts\python.exe -m pytest -q
Remove-Item Env:TEST_DATABASE_URL
```

**Linux / macOS (Bash):**
```bash
ruff check . --select F,E9,B --ignore B008
pytest -q
TEST_DATABASE_URL=postgresql+asyncpg://gst_user:gst_pass@localhost:5432/gst_test pytest -q
```

### Frontend (from `frontend/`)

```bash
npm run type-check
npm test
npm run build
```

**Locally verified workstation results:**
- Backend lint (`ruff check . --select F,E9,B --ignore B008`): `0` errors.
- Backend test suite (SQLite harness): **`278 passed`** across 23 modules (`test_account_security.py`, `test_api.py`, `test_auth_tenant_hardening.py`, `test_clients.py`, `test_dashboard_sessions.py`, `test_excel_security.py`, `test_gst_domain.py`, `test_ims.py`, `test_ingestion.py`, `test_matching_engine.py`, `test_neon_db.py`, `test_normalizer.py`, `test_pipeline_performance.py`, `test_production_hardening.py`, `test_registration.py`, `test_reports_and_audit.py`, `test_retention.py`, `test_review_summary.py`, `test_security.py`, `test_suggestions.py`, `test_supplier_followup.py`, `test_user_retention.py`, `test_workflow.py`). *(The historical [`FINAL_TEST_REPORT.md`](FINAL_TEST_REPORT.md) reflects the earlier 59-test initial milestone.)*
- Frontend checks: `tsc --noEmit` exited `0`, `npm test` passed **`16/16`** tests, and `vite build` transformed 1,692 modules cleanly.
- Alembic migrations (`0001..0008`) and container health checks were verified locally against an ephemeral Docker `postgres:16-alpine` container; the GitHub Actions PostgreSQL 16 CI workflow must be verified on GitHub after pushing.

---

## Production Deployment

Choose **one** deployment option matching your hosting target:

### Option A — Managed Cloud Split (Neon + Render + Vercel)

1. **Neon PostgreSQL:** Provision a database and copy its SSL connection string (`?sslmode=require`).
2. **Render Web Service ([`render.yaml`](render.yaml) & [`backend/Dockerfile`](backend/Dockerfile)):**
   - Deploy Docker service targeting `./backend/Dockerfile` with context `./backend` and health check `/api/health`.
   - Do not set `PORT` manually; Render injects it and `backend/Dockerfile` binds `${PORT:-8000}` dynamically.
   - Configure secrets in Render Dashboard: `DATABASE_URL`, `SECRET_KEY` (32+ random chars), `BREVO_API_KEY` (or `RESEND_API_KEY`), `EMAIL_FROM`.
   - Configure runtime settings: `ENVIRONMENT=production`, `DEBUG=false`, `UVICORN_WORKERS=1`, `APP_BASE_URL`, `ALLOWED_ORIGINS`, `ALLOWED_ORIGIN_REGEX`.
3. **Vercel Frontend ([`frontend/vercel.json`](frontend/vercel.json)):**
   - Set **Root Directory** to `frontend` so Vercel applies `frontend/vercel.json` CSP/security headers and `/api/*` rewrites.
   - Set `VITE_API_URL=https://gst-reconciliation-assistant.onrender.com` (or your active Render backend origin) in Vercel Environment Variables and trigger a redeploy.

### Option B — Self-Hosted VPS (Docker Compose + nginx + Caddy)

Follow [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) and [`docs/PRE_LAUNCH_CHECKLIST.md`](docs/PRE_LAUNCH_CHECKLIST.md) for server setup, automatic HTTPS with Caddy, local host `pg_dump` backups ([`deploy/backup.sh`](deploy/backup.sh) to `./backups`—copy off-server separately), restore steps, and [`deploy/smoke_test.sh`](deploy/smoke_test.sh).

---

## Security Considerations

- **Startup Secret & Config Guards:** Production startup refuses placeholder/short `SECRET_KEY`, default `gst_pass` DB credentials, SQLite URLs, `DEBUG=true`, wildcard CORS (`*`), empty `ALLOWED_ORIGINS`, or `BCRYPT_ROUNDS < 12`.
- **Cross-Tenant Isolation & Revocation:** Every tenant resource query filters by `current_user.tenant_id` (returning `404` across tenants). Disabled users, disabled tenants, and tokens issued prior to `password_changed_at` (microsecond precision) are rejected.
- **Spreadsheet Formula Neutralization:** [`safe_excel.py`](backend/app/services/reporting/safe_excel.py) escapes leading `=`, `+`, `-`, `@`, `\t`, and `\r` characters (even after whitespace) on user-supplied values across all exported workbooks while keeping numbers, dates, and trusted server formulas intact.
- **Upload Resource Limits:** Enforces uncompressed ZIP size/ratio guards, XML DTD blocking, row/column caps, and non-blocking `asyncio.to_thread` execution.
- **Rate Limiting & Proxy IPs:** `LoginThrottle` uses bounded in-memory sliding windows with right-to-left `TRUSTED_PROXY_IPS` resolution of `X-Forwarded-For`. Keep `UVICORN_WORKERS=1` on Render unless backed by Redis or upstream edge throttling.
- **CSP & `localStorage` JWT Trade-off:** [`frontend/vercel.json`](frontend/vercel.json) and [`frontend/security-headers.conf`](frontend/security-headers.conf) configure security headers (`script-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff`, while `style-src` currently permits `'unsafe-inline'` for Tailwind/React styling). Content Security Policy serves as an additional defense-in-depth layer against certain script-injection attacks rather than a complete XSS prevention guarantee. Because [`authStore.ts`](frontend/src/store/authStore.ts) persists JWTs in browser `localStorage` for cross-origin Vercel-to-Render calls, any script executing in the origin could still read tokens; migrating to same-origin `HttpOnly; Secure; SameSite` cookies is recommended long term.
- **Database-Level Append-Only Audit Protection & Financial Math:** Migration `0001_initial_schema.py` creates PostgreSQL `ON UPDATE` and `ON DELETE` rules on `audit_logs` to prevent ordinary application-level updates and deletions; however, privileged database administrators or superusers still retain elevated administrative capabilities outside ordinary application restrictions. Financial arithmetic uses `decimal.Decimal` (`NUMERIC(15,2)`).

---

## Troubleshooting

| Symptom | Cause & Fix |
|---|---|
| `ports are not available` on `5432`, `8000`, or `5173` | Another local process uses that port. Set `POSTGRES_HOST_PORT=55432` (or another free port) in `.env` and restart Compose. |
| Backend exits in production with `InsecureConfigurationError` | Replace placeholder `SECRET_KEY` (`>= 32` chars), set non-default PostgreSQL `DATABASE_URL`, set `DEBUG=false`, and set explicit `ALLOWED_ORIGINS`. |
| `alembic.exe` blocked on Windows | Run Alembic via Python module: `.\.venv\Scripts\python.exe -m alembic upgrade head`. |
| `alembic upgrade head --sql` fails on `0003_clients.py` | Expected because `0003` queries rows during backfill; run online `alembic upgrade head` against PostgreSQL or SQLite. |
| Vercel returns HTML `/api/*` errors or omits CSP headers | Ensure Vercel **Root Directory** is `frontend`, `VITE_API_URL` points to your live Render URL, and redeploy current commits. |
| First request to Render times out after idle period | Render free/starter services cold-start (~20–30s); retry `/api/health/ready`. |
| Docker CLI fails parsing `ALLOWED_ORIGINS` on Windows PowerShell | Pass comma-separated origins (e.g. `ALLOWED_ORIGINS=https://your-app.vercel.app`) instead of unquoted brackets `[https://...]` stripped by PowerShell. |
| `MODULE_TYPELESS_PACKAGE_JSON` warning in `npm test` | Cosmetic Node ESM notice because `frontend/package.json` omits `"type": "module"`; all tests run cleanly. |

---

## Future Improvements

- Move auth rate limiting (`LoginThrottle`) to Redis for shared state across multi-worker deployments (`UVICORN_WORKERS > 1`).
- Replace `localStorage` JWT persistence with `HttpOnly; Secure; SameSite` cookies served behind a same-origin proxy/BFF.
- Add automated Playwright or Cypress end-to-end UI tests covering browser file uploads, review actions, and downloaded Excel workbooks.
- Guard offline `--sql` backfill queries in historical migration `0003_clients.py` if offline DDL script generation is needed.

---

## Contributing and License

### Contributing
1. Fork or branch from `main`.
2. Run backend (`ruff check`, `pytest -q`, `alembic check`) and frontend (`npm run type-check`, `npm test`, `npm run build`) checks before opening a PR.
3. Never commit `.env` files, credentials, or real taxpayer GST files.

### License
Proprietary — intended for internal CA firm use. *(No standalone open-source `LICENSE` file is currently present in the repository.)*
