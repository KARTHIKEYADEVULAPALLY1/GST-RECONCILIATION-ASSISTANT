"""Clients per firm: CRUD, per-client sessions, archiving, tenant isolation and the
GSTR-2B "is this the right client?" check."""

import io

import openpyxl

from app.models.user import UserRole
from app.services.ingestion.parser import detect_recipient_gstin
from tests.conftest import add_user, create_tenant_with_user, login, make_excel_bytes, new_client

CLIENT_GSTIN = "27AAPFU0939F1ZV"
OTHER_GSTIN = "29GGGGG1314R9Z6"


async def _admin(client, db_session, email="admin@a.com"):
    tenant, _ = await create_tenant_with_user(db_session, email=email, tenant_name=email.split("@")[1])
    return tenant, await login(client, email, "AdminPass123!")


async def _session(client, headers, client_id, month=4, year=2024):
    return await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": client_id, "period_month": month, "period_year": year, "name": f"{month}/{year}"},
        headers=headers,
    )


def _portal_2b(recipient_gstin: str | None) -> bytes:
    wb = openpyxl.Workbook()
    readme = wb.active
    readme.title = "Read me"
    readme.append(["Goods and Services Tax - GSTR-2B"])
    readme.append(["Financial Year", "2024-25"])
    readme.append(["Tax Period", "April"])
    if recipient_gstin:
        readme.append(["GSTIN", recipient_gstin])
    readme.append(["Legal Name", "Acme Traders"])
    b2b = wb.create_sheet("B2B")
    b2b.append(["GSTIN of supplier", "Trade/Legal name", "Invoice number", "Invoice Date", "Taxable Value (₹)", "Integrated Tax(₹)"])
    b2b.append([OTHER_GSTIN, "Supplier", "S-1", "01/04/2024", 100, 18])
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


async def test_client_crud_and_listing(client, db_session):
    _, h = await _admin(client, db_session)
    res = await client.post("/api/clients", json={"name": "  Acme Traders ", "gstin": " 27aapfu0939f1zv "}, headers=h)
    assert res.status_code == 201
    acme = res.json()
    assert acme["name"] == "Acme Traders" and acme["gstin"] == CLIENT_GSTIN and acme["session_count"] == 0

    assert (await client.post("/api/clients", json={"name": "Dup", "gstin": CLIENT_GSTIN}, headers=h)).status_code == 409
    assert (await client.post("/api/clients", json={"name": "Bad", "gstin": "NOTAGSTIN"}, headers=h)).status_code == 400
    no_gstin = await client.post("/api/clients", json={"name": "Beta Stores"}, headers=h)
    assert no_gstin.status_code == 201 and no_gstin.json()["gstin"] is None
    # Several clients may have no GSTIN yet.
    assert (await client.post("/api/clients", json={"name": "Gamma"}, headers=h)).status_code == 201

    names = [c["name"] for c in (await client.get("/api/clients", headers=h)).json()]
    assert names == ["Acme Traders", "Beta Stores", "Gamma"]
    assert [c["name"] for c in (await client.get("/api/clients?search=0939", headers=h)).json()] == ["Acme Traders"]

    await _session(client, h, acme["id"], 4, 2024)
    await _session(client, h, acme["id"], 6, 2024)
    got = (await client.get(f"/api/clients/{acme['id']}", headers=h)).json()
    assert got["session_count"] == 2 and got["latest_period"] == "06/2024"


async def test_sessions_are_per_client_per_month(client, db_session):
    _, h = await _admin(client, db_session)
    a = await new_client(client, h, "Acme", CLIENT_GSTIN)
    b = await new_client(client, h, "Beta", OTHER_GSTIN)

    first = await _session(client, h, a)
    assert first.status_code == 201
    assert first.json()["client_name"] == "Acme" and first.json()["client_gstin"] == CLIENT_GSTIN
    assert (await _session(client, h, b)).status_code == 201  # same month, other client: fine
    dup = await _session(client, h, a)
    assert dup.status_code == 409 and "Acme" in dup.json()["detail"]

    only_b = (await client.get(f"/api/reconciliations/sessions?client_id={b}", headers=h)).json()
    assert only_b["total"] == 1 and only_b["items"][0]["client_name"] == "Beta"
    assert (await client.get("/api/reconciliations/sessions", headers=h)).json()["total"] == 2


async def test_archive_edit_and_delete_rules(client, db_session):
    tenant, admin_h = await _admin(client, db_session)
    await add_user(db_session, tenant.id, email="rev@a.com", role=UserRole.REVIEWER)
    await add_user(db_session, tenant.id, email="view@a.com", role=UserRole.VIEWER)
    rev_h = await login(client, "rev@a.com", "Password123!")
    view_h = await login(client, "view@a.com", "Password123!")

    cid = await new_client(client, rev_h, "Acme", CLIENT_GSTIN)  # reviewers can add clients
    assert (await client.post("/api/clients", json={"name": "Nope"}, headers=view_h)).status_code == 403
    assert (await client.get("/api/clients", headers=view_h)).status_code == 200

    # Reviewers can rename, but only admins archive.
    assert (await client.patch(f"/api/clients/{cid}", json={"name": "Acme Traders Pvt Ltd"}, headers=rev_h)).status_code == 200
    assert (await client.patch(f"/api/clients/{cid}", json={"is_active": False}, headers=rev_h)).status_code == 403

    assert (await _session(client, rev_h, cid)).status_code == 201
    # GSTIN is locked once sessions exist; deleting is refused (archive instead).
    assert (await client.patch(f"/api/clients/{cid}", json={"gstin": OTHER_GSTIN}, headers=admin_h)).status_code == 409
    assert (await client.delete(f"/api/clients/{cid}", headers=admin_h)).status_code == 409

    archived = await client.patch(f"/api/clients/{cid}", json={"is_active": False}, headers=admin_h)
    assert archived.status_code == 200 and archived.json()["is_active"] is False
    assert (await client.get("/api/clients", headers=admin_h)).json() == []
    assert len((await client.get("/api/clients?include_inactive=true", headers=admin_h)).json()) == 1
    blocked = await _session(client, admin_h, cid, month=5)
    assert blocked.status_code == 409 and "archived" in blocked.json()["detail"]

    empty = await new_client(client, admin_h, "Temp")
    assert (await client.patch(f"/api/clients/{empty}", json={"gstin": OTHER_GSTIN}, headers=admin_h)).status_code == 200
    assert (await client.delete(f"/api/clients/{empty}", headers=rev_h)).status_code == 403
    assert (await client.delete(f"/api/clients/{empty}", headers=admin_h)).status_code == 204

    actions = [log["action"] for log in (await client.get("/api/audit/logs", headers=admin_h)).json()["items"]]
    assert "client_created" in actions and "client_updated" in actions


async def test_clients_are_tenant_isolated(client, db_session):
    _, a_h = await _admin(client, db_session, "a@firm-a.in")
    _, b_h = await _admin(client, db_session, "b@firm-b.in")
    a_client = await new_client(client, a_h, "Acme", CLIENT_GSTIN)

    assert (await client.get("/api/clients", headers=b_h)).json() == []
    assert (await client.get(f"/api/clients/{a_client}", headers=b_h)).status_code == 404
    assert (await client.patch(f"/api/clients/{a_client}", json={"name": "x y"}, headers=b_h)).status_code == 404
    assert (await _session(client, b_h, a_client)).status_code == 404
    # The same GSTIN can be a client of two different firms.
    assert (await client.post("/api/clients", json={"name": "Acme", "gstin": CLIENT_GSTIN}, headers=b_h)).status_code == 201


def test_detect_recipient_gstin():
    assert detect_recipient_gstin({"Read me": [["GSTIN", CLIENT_GSTIN]]}) == CLIENT_GSTIN
    assert detect_recipient_gstin({"Read me": [["GSTIN of the taxpayer :", " 27aapfu0939f1zv "]]}) == CLIENT_GSTIN
    # A data header row and data rows are never mistaken for the taxpayer GSTIN.
    sheets = {"B2B": [["GSTIN of supplier", "Invoice number"], [OTHER_GSTIN, "S-1"]]}
    assert detect_recipient_gstin(sheets) is None
    assert detect_recipient_gstin({"Read me": [["GSTIN", "not given"]]}) is None


async def test_gstr2b_upload_checks_client_gstin(client, db_session):
    _, h = await _admin(client, db_session)
    cid = await new_client(client, h, "Acme", CLIENT_GSTIN)
    sid = (await _session(client, h, cid)).json()["id"]
    url = f"/api/reconciliations/sessions/{sid}/upload/gstr2b"

    wrong = await client.post(url, files={"file": ("2b.xlsx", _portal_2b(OTHER_GSTIN))}, headers=h)
    assert wrong.status_code == 400 and OTHER_GSTIN in wrong.json()["detail"] and "Acme" in wrong.json()["detail"]

    right = await client.post(url, files={"file": ("2b.xlsx", _portal_2b(CLIENT_GSTIN))}, headers=h)
    assert right.status_code == 200
    assert any("Verified" in n for n in right.json()["notices"])

    unstated = await client.post(url, files={"file": ("2b.xlsx", _portal_2b(None))}, headers=h)
    assert unstated.status_code == 200
    assert any("Could not confirm" in n for n in unstated.json()["notices"])

    flat = make_excel_bytes(["GSTIN of supplier", "Invoice number", "Taxable Value"], [[OTHER_GSTIN, "S-1", 100]])
    assert (await client.post(url, files={"file": ("2b.xlsx", flat)}, headers=h)).status_code == 200


async def test_gstr2b_hint_when_client_has_no_gstin(client, db_session):
    _, h = await _admin(client, db_session)
    cid = await new_client(client, h, "No GSTIN yet")
    sid = (await _session(client, h, cid)).json()["id"]
    res = await client.post(
        f"/api/reconciliations/sessions/{sid}/upload/gstr2b",
        files={"file": ("2b.xlsx", _portal_2b(CLIENT_GSTIN))},
        headers=h,
    )
    assert res.status_code == 200
    assert any(CLIENT_GSTIN in n and "add it" in n for n in res.json()["notices"])


async def test_report_names_the_client(client, db_session):
    _, h = await _admin(client, db_session)
    cid = await new_client(client, h, "Acme & Sons (Pune)", CLIENT_GSTIN)
    sid = (await _session(client, h, cid)).json()["id"]
    res = await client.get(f"/api/reports/sessions/{sid}/download", headers=h)
    assert res.status_code == 200
    assert 'filename="GST_Reconciliation_Acme_Sons_Pune_2024_04.xlsx"' in res.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(res.content), read_only=True)
    cells = [c for row in wb["Summary"].iter_rows(max_row=6, values_only=True) for c in row if c]
    assert any(isinstance(c, str) and c.startswith("Client: Acme & Sons (Pune) (27AAPFU0939F1ZV)") for c in cells)
