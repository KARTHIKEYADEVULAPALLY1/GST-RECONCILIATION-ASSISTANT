"""Tests for production hardening: Neon URLs, auth edge cases, throttling, reporting, and scale."""

import io
from datetime import date
from decimal import Decimal
import ssl
from uuid import uuid4

import openpyxl
import pytest

from app.config import InsecureConfigurationError, Settings
from app.db_url import build_async_database_config
from app.models.reconciliation import MatchStatus
from app.models.user import UserRole
from app.schemas.ims import ImsActionList, ImsItem, ImsSummary
from app.services.ingestion.normalizer import parse_date
from app.services.matching.engine import MatchInput, ReconciliationEngine
from app.services.reporting.excel_generator import generate_reconciliation_report, sanitize_excel_text
from app.services.reporting.ims_workbook import build_ims_workbook
from app.services.reporting.supplier_followup import (
    FollowUpItem,
    SupplierFollowUp,
    build_followup_workbook,
)
from tests.conftest import add_user, create_tenant_with_user, login, make_excel_bytes, new_client


# ─── Database URL & Production Config ───────────────────────────────────────────


def test_neon_pooler_url_normalization():
    url, connect_args = build_async_database_config(
        "postgresql://user:pass@ep-cool-rain-123456-pooler.ap-southeast-1.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )
    assert url.startswith("postgresql+asyncpg://user:pass@ep-cool-rain-123456-pooler")
    assert "sslmode" not in url
    assert "channel_binding" not in url
    assert connect_args["statement_cache_size"] == 0
    assert isinstance(connect_args["ssl"], ssl.SSLContext)


def test_postgres_scheme_and_local_url_normalization():
    url, connect_args = build_async_database_config("postgres://gst:secret@localhost:5432/gst_reconciliation")
    assert url == "postgresql+asyncpg://gst:secret@localhost:5432/gst_reconciliation"
    assert "ssl" not in connect_args
    assert "statement_cache_size" not in connect_args


def test_production_problems_rejects_sqlite_and_accepts_postgres():
    with pytest.raises(InsecureConfigurationError, match="PostgreSQL"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="x" * 40,
            BCRYPT_ROUNDS=12,
            ALLOWED_ORIGINS=["https://app.example.com"],
            DATABASE_URL="sqlite+aiosqlite:///./dev.db",
        )

    pg_prod = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="x" * 40,
        BCRYPT_ROUNDS=12,
        ALLOWED_ORIGINS=["https://app.example.com"],
        DATABASE_URL="postgresql://user:pass@ep-cool-pooler.us-east-2.aws.neon.tech/db?sslmode=require",
    )
    assert pg_prod.production_problems() == []


# ─── Auth, Tenant Suspension & Password Rotation ────────────────────────────────


async def test_inactive_tenant_blocks_existing_jwt(client, db_session):
    tenant, _ = await create_tenant_with_user(db_session, email="admin@firm.in")
    headers = await login(client, "admin@firm.in", "AdminPass123!")
    assert (await client.get("/api/auth/me", headers=headers)).status_code == 200

    tenant.is_active = False
    await db_session.commit()

    res = await client.get("/api/auth/me", headers=headers)
    assert res.status_code == 403
    assert "inactive" in res.json()["detail"].lower()


async def test_same_second_password_change_invalidates_prior_token_and_keeps_new_one(client, db_session):
    await create_tenant_with_user(db_session, email="rotate@firm.in", password="OldPassword123!")
    old_headers = await login(client, "rotate@firm.in", "OldPassword123!")

    change = await client.post(
        "/api/auth/change-password",
        json={"current_password": "OldPassword123!", "new_password": "NewPassword456!"},
        headers=old_headers,
    )
    assert change.status_code == 200, change.text
    new_headers = {"Authorization": f"Bearer {change.json()['access_token']}"}

    # Pre-change token issued earlier (even in the same second) must fail immediately.
    assert (await client.get("/api/auth/me", headers=old_headers)).status_code == 401
    # Token issued by the password-change response and a fresh login must both work.
    assert (await client.get("/api/auth/me", headers=new_headers)).status_code == 200
    relogin = await login(client, "rotate@firm.in", "NewPassword456!")
    assert (await client.get("/api/auth/me", headers=relogin)).status_code == 200


async def test_multitenant_login_prefers_active_membership_over_older_inactive(client, db_session):
    tenant_old, _ = await create_tenant_with_user(db_session, tenant_name="Old Firm", email="old-owner@a.in")
    old_user = await add_user(db_session, tenant_old.id, email="ca.staff@firm.in", password="SharedPass123!")
    old_user.is_active = False
    await db_session.commit()

    tenant_new, _ = await create_tenant_with_user(db_session, tenant_name="New Firm", email="new-owner@b.in")
    new_user = await add_user(db_session, tenant_new.id, email="ca.staff@firm.in", password="SharedPass123!")

    headers = await login(client, "ca.staff@firm.in", "SharedPass123!")
    me = await client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["tenant_id"] == str(new_user.tenant_id)


async def test_tenant_creation_endpoint_is_throttled(client, monkeypatch):
    from app.services.login_throttle import signup_throttle

    monkeypatch.setattr(signup_throttle, "max_attempts", 2)
    assert (await client.post("/api/tenants/", json={"name": "Firm One"})).status_code == 201
    assert (await client.post("/api/tenants/", json={"name": "Firm Two"})).status_code == 201
    blocked = await client.post("/api/tenants/", json={"name": "Firm Three"})
    assert blocked.status_code == 429
    assert "retry-after" in blocked.headers


# ─── Reports & Audit Endpoints ──────────────────────────────────────────────────


async def test_report_download_include_sections_false_and_audit_action_filter(client, db_session):
    _, admin = await create_tenant_with_user(db_session, email="admin@audit.in")
    h = await login(client, "admin@audit.in", "AdminPass123!")
    cid = await new_client(client, h, "Audit Traders", "27ABCDE1234F1Z5")

    created = await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": cid, "period_month": 4, "period_year": 2024, "name": "Audit April 2024"},
        headers=h,
    )
    assert created.status_code == 201
    sid = created.json()["id"]

    # Default download includes all tabs; include_sections=false limits to Summary + All Records
    full_wb = openpyxl.load_workbook(
        io.BytesIO((await client.get(f"/api/reports/sessions/{sid}/download", headers=h)).content),
        read_only=True,
    )
    assert len(full_wb.sheetnames) > 2

    minimal_wb = openpyxl.load_workbook(
        io.BytesIO((await client.get(f"/api/reports/sessions/{sid}/download?include_sections=false", headers=h)).content),
        read_only=True,
    )
    assert minimal_wb.sheetnames == ["Summary", "All Records"]

    # Server-side AuditLog action filter
    logs_created = (await client.get(f"/api/audit/sessions/{sid}/logs?action=session_created", headers=h)).json()
    assert logs_created["total"] == 1
    assert logs_created["items"][0]["action"] == "session_created"

    logs_reports = (await client.get("/api/audit/logs?action=report_generated", headers=h)).json()
    assert logs_reports["total"] == 2
    assert all(item["action"] == "report_generated" for item in logs_reports["items"])

    logs_none = (await client.get(f"/api/audit/sessions/{sid}/logs?action=not_a_real_action", headers=h)).json()
    assert logs_none["total"] == 0
    assert logs_none["items"] == []


# ─── Excel Formula-Injection Protection ─────────────────────────────────────────


def test_excel_formula_injection_neutralized_across_all_workbooks():
    assert sanitize_excel_text("=CMD|'/C calc'!A0") == "'=CMD|'/C calc'!A0"
    assert sanitize_excel_text("  +1+1") == "'  +1+1"
    assert sanitize_excel_text("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert sanitize_excel_text("-100+200") == "'-100+200"
    assert sanitize_excel_text(123.45) == 123.45

    report_bytes = generate_reconciliation_report(
        session_name="=EVIL_TITLE()",
        summary={"total_pr": 1, "total_gstr2b": 0, "matched": 0, "amount_mismatch": 0, "pr_only": 1, "gstr2b_only": 0},
        match_results=[{
            "category": "pr_only",
            "match_status": "pr_only",
            "original_status": "pr_only",
            "taxable_diff": Decimal("0"),
            "tax_diff": Decimal("0"),
            "mismatch_reason": "+injected reason",
            "reviewer_note": "@HYPERLINK(\"http://evil\")",
            "reviewed_at": None,
            "pr_record": {
                "supplier_gstin": "27ABCDE1234F1Z5",
                "supplier_name": "=1+1",
                "invoice_number": "INV-1",
                "invoice_date": date(2024, 4, 15),
                "taxable_value": Decimal("1000"),
                "igst": Decimal("180"),
                "cgst": Decimal("0"),
                "sgst": Decimal("0"),
                "cess": Decimal("0"),
                "total_tax": Decimal("180"),
            },
            "gstr2b_record": None,
        }],
        period="04/2024",
    )
    wb = openpyxl.load_workbook(io.BytesIO(report_bytes), read_only=True)
    summary_vals = [c for row in wb["Summary"].iter_rows(values_only=True) for c in row if isinstance(c, str)]
    assert any(v == "'=EVIL_TITLE()" for v in summary_vals)
    detail_vals = [c for row in wb["All Records"].iter_rows(values_only=True) for c in row if isinstance(c, str)]
    assert "'=1+1" in detail_vals
    assert "'+injected reason" in detail_vals
    assert "'@HYPERLINK(\"http://evil\")" in detail_vals

    followup_bytes = build_followup_workbook(
        [
            SupplierFollowUp(
                supplier_gstin="27ABCDE1234F1Z5",
                supplier_name="=cmd()",
                items=[
                    FollowUpItem(
                        kind="missing_in_2b",
                        invoice_number="=INV1",
                        invoice_date=date(2024, 4, 15),
                        document_type="INV",
                        our_taxable=Decimal("100"),
                        our_tax=Decimal("18"),
                        reported_taxable=None,
                        reported_tax=None,
                        reported_invoice_number=None,
                        detail="+detail",
                        review_status="pending",
                    )
                ],
            )
        ],
        meta={"client_name": "Test Client", "client_gstin": None, "period_label": "04/2024", "firm_name": "=Firm"},
    )
    fwb = openpyxl.load_workbook(io.BytesIO(followup_bytes), read_only=True)
    fvals = [c for row in fwb["Index"].iter_rows(values_only=True) for c in row if isinstance(c, str)]
    assert "'=cmd()" in fvals

    ims_bytes = build_ims_workbook(
        ImsActionList(
            client_name="=Client",
            client_gstin=None,
            period_label="04/2024",
            summary=ImsSummary(accept=1, reject=0, pending=0, not_in_ims=0),
            items=[
                ImsItem(
                    gstr2b_record_id=uuid4(),
                    supplier_gstin="27ABCDE1234F1Z5",
                    supplier_name="@Sup",
                    invoice_number="=INV2",
                    invoice_date=date(2024, 4, 15),
                    document_type="INV",
                    taxable_value=Decimal("100"),
                    total_tax=Decimal("18"),
                    reverse_charge=False,
                    action="accept",
                    recommended_action="accept",
                    source="engine",
                    reason="+reason",
                    warnings=["=warn"],
                    override_action=None,
                    override_note=None,
                    override_at=None,
                )
            ],
            carry_forward=[],
        )
    )
    iwb = openpyxl.load_workbook(io.BytesIO(ims_bytes), read_only=True)
    ivals = [c for row in iwb["Accept"].iter_rows(values_only=True) for c in row if isinstance(c, str)]
    assert "'@Sup" in ivals
    assert "'=INV2" in ivals
    assert "'+reason" in ivals
    assert "'=warn" in ivals


# ─── Date Parsing, Matching Accuracy & Scale ────────────────────────────────────


def test_parse_date_bounds_excel_serial():
    assert parse_date(45397) == date(2024, 4, 15)
    assert parse_date(-1) is None
    assert parse_date(0) is None
    assert parse_date(99999999) is None


def test_matching_detects_cgst_sgst_swap_and_preserves_multi_head_diagnostics():
    pr_swap = MatchInput(
        id="pr1",
        supplier_gstin="27ABCDE1234F1Z5",
        invoice_number_normalized="INV1",
        invoice_date=date(2024, 4, 10),
        taxable_value=Decimal("1000.00"),
        igst=Decimal("0.00"),
        cgst=Decimal("90.00"),
        sgst=Decimal("90.00"),
        cess=Decimal("0.00"),
        total_tax=Decimal("180.00"),
    )
    g2b_swap = MatchInput(
        id="g1",
        supplier_gstin="27ABCDE1234F1Z5",
        invoice_number_normalized="INV1",
        invoice_date=date(2024, 4, 10),
        taxable_value=Decimal("1000.00"),
        igst=Decimal("0.00"),
        cgst=Decimal("100.00"),
        sgst=Decimal("80.00"),
        cess=Decimal("0.00"),
        total_tax=Decimal("180.00"),
    )
    res_swap = ReconciliationEngine().run([pr_swap], [g2b_swap])
    assert len(res_swap) == 1
    assert res_swap[0].match_status == MatchStatus.AMOUNT_MISMATCH
    assert "CGST/SGST" in (res_swap[0].mismatch_reason or "")

    # Taxable differs AND tax head (IGST vs CGST+SGST) + cess both differ: all reasons preserved.
    pr_multi = MatchInput(
        id="pr2",
        supplier_gstin="27ABCDE1234F1Z5",
        invoice_number_normalized="INV2",
        invoice_date=date(2024, 4, 10),
        taxable_value=Decimal("1000.00"),
        igst=Decimal("180.00"),
        cgst=Decimal("0.00"),
        sgst=Decimal("0.00"),
        cess=Decimal("10.00"),
        total_tax=Decimal("190.00"),
    )
    g2b_multi = MatchInput(
        id="g2",
        supplier_gstin="27ABCDE1234F1Z5",
        invoice_number_normalized="INV2",
        invoice_date=date(2024, 4, 10),
        taxable_value=Decimal("1100.00"),
        igst=Decimal("0.00"),
        cgst=Decimal("90.00"),
        sgst=Decimal("90.00"),
        cess=Decimal("0.00"),
        total_tax=Decimal("180.00"),
    )
    res_multi = ReconciliationEngine().run([pr_multi], [g2b_multi])
    reason = res_multi[0].mismatch_reason or ""
    assert "Taxable value" in reason
    assert "Tax head mismatch" in reason
    assert "Cess" in reason


async def test_max_upload_rows_rejected_and_large_chunked_upload_succeeds(client, db_session, monkeypatch):
    from app.config import settings

    await create_tenant_with_user(db_session, email="scale@firm.in")
    h = await login(client, "scale@firm.in", "AdminPass123!")
    cid = await new_client(client, h, "Scale Co", "27ABCDE1234F1Z5")

    sid = (
        await client.post(
            "/api/reconciliations/sessions",
            json={"client_id": cid, "period_month": 4, "period_year": 2024, "name": "Scale April 2024"},
            headers=h,
        )
    ).json()["id"]

    # Enforce MAX_UPLOAD_ROWS cleanly via HTTP 413
    monkeypatch.setattr(settings, "MAX_UPLOAD_ROWS", 5)
    over_limit_csv = (
        "Supplier GSTIN,Invoice Number,Invoice Date,Taxable Value,IGST,CGST,SGST,Cess\n"
        + "\n".join(f"27ABCDE1234F1Z5,INV/{i},15/04/2024,1000,180,0,0,0" for i in range(6))
    ).encode()
    too_many = await client.post(
        f"/api/reconciliations/sessions/{sid}/upload/pr",
        files={"file": ("big.csv", over_limit_csv, "text/csv")},
        headers=h,
    )
    assert too_many.status_code == 413

    # Upload > 1000 rows cleanly via chunked bulk insert and run reconciliation
    monkeypatch.setattr(settings, "MAX_UPLOAD_ROWS", 100_000)
    rows_csv = (
        "Supplier GSTIN,Invoice Number,Invoice Date,Taxable Value,IGST,CGST,SGST,Cess\n"
        + "\n".join(f"27ABCDE1234F1Z5,INV/{i:04d},15/04/2024,1000,180,0,0,0" for i in range(1100))
    ).encode()
    up_pr = await client.post(
        f"/api/reconciliations/sessions/{sid}/upload/pr",
        files={"file": ("pr.csv", rows_csv, "text/csv")},
        headers=h,
    )
    assert up_pr.status_code == 200, up_pr.text
    assert up_pr.json()["imported_count"] == 1100

    up_2b = await client.post(
        f"/api/reconciliations/sessions/{sid}/upload/gstr2b",
        files={"file": ("2b.csv", rows_csv, "text/csv")},
        headers=h,
    )
    assert up_2b.status_code == 200, up_2b.text
    assert up_2b.json()["imported_count"] == 1100

    run_res = await client.post(f"/api/reconciliations/sessions/{sid}/run-matching", headers=h)
    assert run_res.status_code == 200, run_res.text
    assert run_res.json()["matched"] == 1100
    assert run_res.json()["total_pr"] == 1100


async def test_dockerfile_port_healthcheck_and_trusted_proxy_headers():
    from pathlib import Path
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text(encoding="utf-8")
    assert "${PORT:-8000}" in dockerfile
    assert "os.environ.get('PORT') or '8000'" in dockerfile
    assert "--proxy-headers" in dockerfile
    assert "--forwarded-allow-ips='*'" not in dockerfile
    assert "ENTRYPOINT" not in dockerfile

    seen_scopes: list[dict] = []

    async def _dummy_app(scope, receive, send):
        seen_scopes.append(dict(scope))

    trusted = "127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,fc00::/7"
    mw = ProxyHeadersMiddleware(_dummy_app, trusted_hosts=trusted)

    # Trusted Render/VPC proxy preserves real rightmost client IP (ignores spoofed leftmost IP) and scheme
    await mw(
        {
            "type": "http",
            "scheme": "http",
            "client": ("100.64.12.5", 41234),
            "headers": [
                (b"x-forwarded-for", b"1.2.3.4, 203.0.113.55, 10.1.0.8"),
                (b"x-forwarded-proto", b"https"),
            ],
        },
        None,
        None,
    )
    assert seen_scopes[-1]["client"][0] == "203.0.113.55"
    assert seen_scopes[-1]["scheme"] == "https"

    # Untrusted direct client cannot spoof X-Forwarded-For or X-Forwarded-Proto
    await mw(
        {
            "type": "http",
            "scheme": "http",
            "client": ("198.51.100.99", 55555),
            "headers": [
                (b"x-forwarded-for", b"127.0.0.1"),
                (b"x-forwarded-proto", b"https"),
            ],
        },
        None,
        None,
    )
    assert seen_scopes[-1]["client"][0] == "198.51.100.99"
    assert seen_scopes[-1]["scheme"] == "http"
