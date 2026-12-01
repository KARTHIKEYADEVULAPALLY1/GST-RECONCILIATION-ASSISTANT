# GST Reconciliation Assistant

A **professional-grade financial workflow automation and compliance tool** for Chartered Accountant (CA) firms, tax practitioners, and businesses in India.

> **Legal Notice**: This tool assists in data reconciliation only. It does **not** replace a Chartered Accountant or automatically determine Input Tax Credit (ITC) eligibility under Section 16/17 of the CGST Act, 2017. Data matching ≠ legal compliance.

---

## Features

- 📊 **Ingestion & Normalization** — Safe parsing of Excel/CSV files with GSTIN validation, invoice number normalization, and date standardization
- ⚙️ **Deterministic Matching Engine** — Level-1 exact matching (Supplier GSTIN + Normalized Invoice No. + Tax values) with configurable tolerance
- 🔍 **Review Workspace** — Side-by-side PR vs GSTR-2B comparison with Accept/Reject/Manual Link actions
- 📋 **Immutable Audit Trail** — Every action logged with user, timestamp, old/new values
- 📁 **Professional Excel Reports** — Color-coded multi-sheet workbooks with statutory disclaimer footer
- 🔐 **Multi-tenant Isolation** — Full row-level tenant scoping, JWT authentication

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite 6, TypeScript 5.7, Tailwind CSS 4, Lucide |
| State | Zustand 5, TanStack Query 5, React Router 7 |
| Backend | Python 3.12, FastAPI 0.115, Pydantic v2 |
| Data | Polars 1.17, openpyxl 3.1, `decimal.Decimal` (strict) |
| Database | PostgreSQL 16, SQLAlchemy 2.0 async, Alembic |
| Testing | Pytest, pytest-asyncio, httpx |

---

## Quick Start

### Prerequisites
- Docker Desktop (or Docker + Docker Compose)
- Python 3.12+ (for local backend dev)
- Node.js 22+ (for local frontend dev)

### 1. Clone & Configure

```bash
git clone <repo-url>
cd "GST RECONCILIATION ASSISTANT"

# Copy and edit environment variables
cp .env.example .env
# Edit .env — set SECRET_KEY to a random 32+ char string
```

### 2. Start with Docker Compose

```bash
docker-compose up -d
```

This starts:
- **PostgreSQL 16** on port `5432`
- **FastAPI backend** on port `8000` (with hot reload)
- **Vite frontend** on port `5173`

### 3. Run Database Migrations

```bash
docker-compose exec backend alembic upgrade head
```

### 4. Create First Tenant & Admin User

```bash
docker-compose exec backend python scripts/seed.py
```

This creates:
- Tenant: `Demo CA Firm`
- Admin user: `admin@demo.com` / `admin123` (change immediately in production)

### 5. Access the App

- **Frontend**: http://localhost:5173
- **API Docs**: http://localhost:8000/api/docs

---

## Local Development (without Docker)

### Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate      # Windows
source .venv/bin/activate   # Linux/macOS

pip install -r requirements.txt

# Configure DATABASE_URL in .env
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

---

## Running Tests

```bash
cd backend
pip install pytest pytest-asyncio httpx aiosqlite
pytest tests/ -v --tb=short
```

---

## Project Structure

```
GST RECONCILIATION ASSISTANT/
├── backend/
│   ├── app/
│   │   ├── models/          # SQLAlchemy ORM models
│   │   ├── schemas/         # Pydantic v2 request/response schemas
│   │   ├── routers/         # FastAPI route handlers
│   │   ├── services/
│   │   │   ├── ingestion/   # Polars parser + normalizer + validator
│   │   │   ├── matching/    # Deterministic matching engine
│   │   │   └── reporting/   # Excel report generator (openpyxl)
│   │   ├── dependencies/    # FastAPI auth dependencies
│   │   └── middleware/      # Tenant context + error handlers
│   ├── alembic/             # Database migration scripts
│   └── tests/               # Pytest test suite
├── frontend/
│   └── src/
│       ├── pages/           # Route-level page components
│       ├── components/      # Reusable UI components
│       ├── hooks/           # TanStack Query hooks
│       ├── api/             # Typed fetch-based API client
│       ├── store/           # Zustand auth store
│       └── types/           # TypeScript interfaces
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Workflow Overview

```
1. Create Session (Month/Year period)
       ↓
2. Upload Purchase Register (Excel/CSV)
       ↓
3. Upload GSTR-2B (Govt. portal Excel)
       ↓
4. Review Validation Warnings
       ↓
5. Run Matching Engine
       ↓
6. Review Workspace (Accept / Reject / Manual Link)
       ↓
7. Generate & Download Excel Report
       ↓
8. Audit Log (immutable, full history)
```

---

## Matching Engine Logic

The matching engine performs **deterministic Level-1 matching**:

1. **Key**: `(Supplier GSTIN, Normalized Invoice Number)`
2. **Normalize**: Strip `-`, `/`, `\`, space from invoice numbers; uppercase
3. **Match**: Exact equality on `taxable_value` and `total_tax` (using `decimal.Decimal`)
4. **Result Classification**:

| Status | Meaning |
|---|---|
| `MATCHED` | Exact match on all fields |
| `MATCHED_WITH_TOLERANCE` | Within configurable rupee tolerance |
| `AMOUNT_MISMATCH` | Key matches but amounts differ |
| `PR_ONLY` | In Purchase Register, missing in GSTR-2B |
| `GSTR2B_ONLY` | In GSTR-2B, missing in Purchase Register |
| `DUPLICATE_IN_PR` | Duplicate invoice number in PR |
| `DUPLICATE_IN_GSTR2B` | Duplicate in GSTR-2B |
| `MANUALLY_LINKED` | Reviewer manually matched |
| `ACCEPTED_BY_REVIEWER` | Reviewer accepted a discrepancy |
| `REJECTED_BY_REVIEWER` | Reviewer rejected/disputed |

> **Important**: `float` is strictly forbidden in all financial arithmetic. All amounts use `decimal.Decimal` with `ROUND_HALF_UP` to 2 decimal places.

---

## Security Considerations

- Change `SECRET_KEY` to a random 32+ character value before production
- Change default admin password immediately after first login
- Keep `.env` out of version control (`.gitignore` covers this)
- The audit log table has PostgreSQL-level `RULE` preventing `UPDATE`/`DELETE`

---

## Data Privacy

- All data is scoped by `tenant_id` — no cross-tenant data leakage
- Uploaded files are parsed in-memory and not stored on disk
- Raw row data is stored in JSONB for traceability, not separately on disk

---

## License

Proprietary. For CA firm internal use. Contact the development team for licensing.
