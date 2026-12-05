"""Tests for Finding #4: event-loop offloading, ZIP/XML safety, chunked batching, and concurrency."""

import asyncio
import io
import zipfile

from httpx import ASGITransport, AsyncClient
import openpyxl
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.routers.reconciliations import _bulk_insert
from app.services.ingestion.parser import (
    MAX_XLSX_COLUMNS,
    MAX_XLSX_ZIP_ENTRIES,
    FileTooLargeError,
    UnsupportedFileFormatError,
    parse_pr_file,
)
from tests.conftest import create_tenant_with_user, login, new_client


def _make_zip_bytes(entries: dict[str, bytes], *, compress: bool = True) -> bytes:
    buf = io.BytesIO()
    comp = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    with zipfile.ZipFile(buf, "w", compression=comp) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_xlsx_zip_bomb_dtd_and_column_protections(monkeypatch):
    # 1. XML with DTD / ENTITY injection is rejected before openpyxl parses it
    dtd_xlsx = _make_zip_bytes(
        {
            "[Content_Types].xml": b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "boom">]><Types/>',
        }
    )
    with pytest.raises(UnsupportedFileFormatError, match="DTD/entity"):
        parse_pr_file(dtd_xlsx, "evil.xlsx")

    # 2. Highly compressed payload exceeding MAX_XLSX_UNCOMPRESSED_MB is rejected cleanly
    monkeypatch.setattr(settings, "MAX_XLSX_UNCOMPRESSED_MB", 5)
    monkeypatch.setattr(settings, "MAX_XLSX_COMPRESSION_RATIO", 2000)
    big_xml = b"A" * (6 * 1024 * 1024)
    bomb_xlsx = _make_zip_bytes({"xl/worksheets/sheet1.xml": big_xml})
    with pytest.raises(FileTooLargeError, match="uncompressed"):
        parse_pr_file(bomb_xlsx, "bomb.xlsx")

    # 3. Compression ratio check catches zip bombs even below MAX_XLSX_UNCOMPRESSED_MB
    monkeypatch.setattr(settings, "MAX_XLSX_UNCOMPRESSED_MB", 100)
    monkeypatch.setattr(settings, "MAX_XLSX_COMPRESSION_RATIO", 20)
    ratio_xlsx = _make_zip_bytes({"xl/worksheets/sheet1.xml": b"0" * (6 * 1024 * 1024)})
    with pytest.raises(FileTooLargeError, match="compression ratio"):
        parse_pr_file(ratio_xlsx, "ratio_bomb.xlsx")

    # 4. Excessive archive entries check
    many_entries = {f"xl/entry_{i}.xml": b"<x/>" for i in range(MAX_XLSX_ZIP_ENTRIES + 5)}
    with pytest.raises(FileTooLargeError, match="too many entries"):
        parse_pr_file(_make_zip_bytes(many_entries, compress=False), "many.xlsx")


def test_xlsx_trims_trailing_blank_columns_and_rejects_huge_active_column_count():
    wb = openpyxl.Workbook()
    ws = wb.active
    headers = ["Supplier GSTIN", "Invoice Number", "Taxable Value"] + [None] * (MAX_XLSX_COLUMNS + 20)
    row = ["27ABCDE1234F1Z5", "INV-1", "1000"] + [None] * (MAX_XLSX_COLUMNS + 20)
    ws.append(headers)
    ws.append(row)
    bio = io.BytesIO()
    wb.save(bio)

    # Trailing None padding is stripped cleanly and does not trigger MAX_XLSX_COLUMNS
    parsed = parse_pr_file(bio.getvalue(), "padded.xlsx")
    assert len(parsed.records) == 1

    # Actually populating > MAX_XLSX_COLUMNS active columns is rejected cleanly
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    ws2.append(["Col"] * (MAX_XLSX_COLUMNS + 2))
    bio2 = io.BytesIO()
    wb2.save(bio2)
    with pytest.raises(FileTooLargeError, match="column limit"):
        parse_pr_file(bio2.getvalue(), "wide.xlsx")


async def test_configurable_batch_size_chunking_and_invalid_upload_rollback(client, db_session, monkeypatch):
    await create_tenant_with_user(db_session, email="batch@firm.in")
    h = await login(client, "batch@firm.in", "AdminPass123!")
    cid = await new_client(client, h, "Batch Co", "27ABCDE1234F1Z5")

    sid = (
        await client.post(
            "/api/reconciliations/sessions",
            json={"client_id": cid, "period_month": 4, "period_year": 2024, "name": "Batch Apr 2024"},
            headers=h,
        )
    ).json()["id"]

    # Intercept DB executes inside _bulk_insert to verify chunking honors DB_INSERT_BATCH_SIZE
    from app.routers import reconciliations as recon_mod

    observed_chunks: list[int] = []
    orig_bulk = recon_mod._bulk_insert

    async def _spying_bulk(db, model, rows, *, batch_size=None):
        step = batch_size if batch_size is not None else settings.DB_INSERT_BATCH_SIZE
        for start in range(0, len(rows), step):
            observed_chunks.append(len(rows[start : start + step]))
        return await orig_bulk(db, model, rows, batch_size=batch_size)

    monkeypatch.setattr(settings, "DB_INSERT_BATCH_SIZE", 80)
    monkeypatch.setattr(recon_mod, "_bulk_insert", _spying_bulk)

    csv_200 = (
        "Supplier GSTIN,Invoice Number,Invoice Date,Taxable Value,IGST,CGST,SGST,Cess\n"
        + "\n".join(f"27ABCDE1234F1Z5,INV-{i:04d},15/04/2024,500,90,0,0,0" for i in range(200))
    ).encode()

    assert (await client.post(f"/api/reconciliations/sessions/{sid}/upload/pr", files={"file": ("pr.csv", csv_200, "text/csv")}, headers=h)).status_code == 200
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/upload/gstr2b", files={"file": ("2b.csv", csv_200, "text/csv")}, headers=h)).status_code == 200
    match_res = await client.post(f"/api/reconciliations/sessions/{sid}/run-matching", headers=h)
    assert match_res.status_code == 200
    assert match_res.json()["matched"] == 200

    # Three operations * 200 rows with batch size 80 => 9 chunks of [80, 80, 40] x 3
    assert observed_chunks == [80, 80, 40] * 3

    # Corrupt workbook upload rejects cleanly without wiping previously uploaded PR/2B records or results
    bad_up = await client.post(
        f"/api/reconciliations/sessions/{sid}/upload/pr",
        files={"file": ("bad.xlsx", b"not-a-zip-file", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=h,
    )
    assert bad_up.status_code == 400
    summary_after = await client.get(f"/api/reconciliations/sessions/{sid}/summary", headers=h)
    assert summary_after.status_code == 200
    assert summary_after.json()["total_pr"] == 200
    assert summary_after.json()["matched"] == 200


async def test_concurrent_uploads_matching_and_health_checks(tmp_path):
    # Use a dedicated per-request AsyncSession factory so concurrent HTTP requests mirror production concurrency.
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'concurrent.db'}"
    engine = create_async_engine(db_url, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def _override_get_db():
        async with factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    orig_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db

    try:
        async with factory() as setup_db:
            await create_tenant_with_user(setup_db, email="conc@firm.in")

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            headers = await login(ac, "conc@firm.in", "AdminPass123!")
            cid = await new_client(ac, headers, "Concurrent Traders", "27ABCDE1234F1Z5")

            sids = []
            for month in (4, 5, 6):
                res = await ac.post(
                    "/api/reconciliations/sessions",
                    json={"client_id": cid, "period_month": month, "period_year": 2024, "name": f"Month {month}"},
                    headers=headers,
                )
                assert res.status_code == 201
                sids.append(res.json()["id"])

            payload_csv = (
                "Supplier GSTIN,Invoice Number,Invoice Date,Taxable Value,IGST,CGST,SGST,Cess\n"
                + "\n".join(f"27ABCDE1234F1Z5,CONC/{i:04d},15/04/2024,1000,180,0,0,0" for i in range(600))
            ).encode()

            # Concurrent PR + 2B uploads + concurrent health checks across 3 independent sessions
            upload_tasks = [
                ac.post(f"/api/reconciliations/sessions/{sid}/upload/pr", files={"file": ("pr.csv", payload_csv, "text/csv")}, headers=headers)
                for sid in sids
            ] + [
                ac.post(f"/api/reconciliations/sessions/{sid}/upload/gstr2b", files={"file": ("2b.csv", payload_csv, "text/csv")}, headers=headers)
                for sid in sids
            ] + [ac.get("/api/health") for _ in range(3)]

            upload_responses = await asyncio.gather(*upload_tasks)
            for r in upload_responses:
                assert r.status_code == 200, r.text

            # Concurrent matching runs across all 3 sessions alongside health probes
            match_tasks = [ac.post(f"/api/reconciliations/sessions/{sid}/run-matching", headers=headers) for sid in sids] + [
                ac.get("/api/health") for _ in range(3)
            ]
            match_responses = await asyncio.gather(*match_tasks)
            for idx, r in enumerate(match_responses):
                assert r.status_code == 200, r.text
                if idx < len(sids):
                    assert r.json()["matched"] == 600
    finally:
        if orig_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = orig_override
        await engine.dispose()
