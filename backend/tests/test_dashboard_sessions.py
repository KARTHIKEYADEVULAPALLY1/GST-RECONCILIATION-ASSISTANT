"""Tests for Audit Finding #11: >100 sessions dashboard KPIs, pagination, search, and isolation."""

from sqlalchemy import event

from app.models.client import Client
from app.models.reconciliation import ReconciliationSession, SessionStatus
from tests.conftest import create_tenant_with_user, login


async def test_dashboard_kpis_pagination_search_and_isolation_with_over_100_sessions(client, db_session):
    tenant_a, user_a = await create_tenant_with_user(db_session, tenant_name="Firm Scale A", email="admin@scalea.in")
    tenant_b, user_b = await create_tenant_with_user(db_session, tenant_name="Firm Scale B", email="admin@scaleb.in")

    c1 = Client(tenant_id=tenant_a.id, name="Alpha Manufacturing", gstin="27ABCDE1234F1Z5", is_active=True)
    c2 = Client(tenant_id=tenant_a.id, name="Beta Logistics", gstin="29XYZAB5678G1Z9", is_active=True)
    cb = Client(tenant_id=tenant_b.id, name="Other Firm Client", gstin=None, is_active=True)
    db_session.add_all([c1, c2, cb])
    await db_session.flush()

    statuses = [
        SessionStatus.DRAFT,
        SessionStatus.FILES_UPLOADED,
        SessionStatus.MATCHING_IN_PROGRESS,
        SessionStatus.REVIEW_PENDING,
        SessionStatus.COMPLETED,
    ]
    # 75 sessions for Client 1 (15 of each status) + 50 for Client 2 (10 of each status) = 125 total for Tenant A
    year_base = 2018
    idx = 0
    rows: list[ReconciliationSession] = []
    for target_client, count, prefix in ((c1, 75, "AlphaInv"), (c2, 50, "BetaShip")):
        for k in range(count):
            month = (idx % 12) + 1
            year = year_base + (idx // 12)
            idx += 1
            rows.append(
                ReconciliationSession(
                    tenant_id=tenant_a.id,
                    client_id=target_client.id,
                    period_month=month,
                    period_year=year,
                    name=f"{prefix} #{k + 1}",
                    status=statuses[k % len(statuses)],
                    created_by=user_a.id,
                )
            )

    # 10 sessions for Tenant B (must never leak into Tenant A stats or list)
    for k in range(10):
        rows.append(
            ReconciliationSession(
                tenant_id=tenant_b.id,
                client_id=cb.id,
                period_month=(k % 12) + 1,
                period_year=2024,
                name=f"TenantB #{k + 1}",
                status=SessionStatus.COMPLETED,
                created_by=user_b.id,
            )
        )

    db_session.add_all(rows)
    await db_session.commit()

    h_a = await login(client, "admin@scalea.in", "AdminPass123!")
    h_b = await login(client, "admin@scaleb.in", "AdminPass123!")

    # Verify /sessions/stats executes aggregate GROUP BY without SELECTing all 125 rows
    executed_sql: list[str] = []
    sync_engine = db_session.get_bind()

    def _capture_sql(conn, cursor, statement, parameters, context, executemany):
        if "reconciliation_sessions" in statement:
            executed_sql.append(statement)

    event.listen(sync_engine, "before_cursor_execute", _capture_sql)
    try:
        stats_res = await client.get("/api/reconciliations/sessions/stats", headers=h_a)
    finally:
        event.remove(sync_engine, "before_cursor_execute", _capture_sql)

    assert stats_res.status_code == 200
    stats = stats_res.json()
    assert stats["total"] == 125
    assert stats["draft"] == 25
    assert stats["files_uploaded"] == 25
    assert stats["matching_in_progress"] == 25
    assert stats["ready_to_match"] == 50  # files_uploaded + matching_in_progress
    assert stats["review_pending"] == 25
    assert stats["completed"] == 25
    assert any("GROUP BY" in sql.upper() and "COUNT" in sql.upper() for sql in executed_sql)
    assert not any("OFFSET" in sql.upper() for sql in executed_sql)

    # Client-filtered stats reflect exact DB totals for Client 1 (75 across pages)
    c1_stats = (await client.get(f"/api/reconciliations/sessions/stats?client_id={c1.id}", headers=h_a)).json()
    assert c1_stats["total"] == 75
    assert c1_stats["completed"] == 15
    assert c1_stats["review_pending"] == 15
    assert c1_stats["ready_to_match"] == 30

    # Paginated list returns 20 items on page 1 AND full aggregate KPIs (total=125)
    page1 = (await client.get("/api/reconciliations/sessions?page=1&page_size=20", headers=h_a)).json()
    assert len(page1["items"]) == 20
    assert page1["total"] == 125
    assert page1["total_pages"] == 7
    assert page1["stats"]["total"] == 125
    assert page1["stats"]["completed"] == 25

    page7 = (await client.get("/api/reconciliations/sessions?page=7&page_size=20", headers=h_a)).json()
    assert len(page7["items"]) == 5
    assert page7["stats"]["total"] == 125

    # Server-side search scans all 125 sessions (matches Client 2's 50 sessions across pages)
    search_res = (await client.get("/api/reconciliations/sessions?search=Beta&page=1&page_size=15", headers=h_a)).json()
    assert len(search_res["items"]) == 15
    assert search_res["total"] == 50
    assert search_res["total_pages"] == 4
    assert search_res["stats"]["total"] == 125

    # Strict tenant isolation on both /stats and /sessions
    stats_b = (await client.get("/api/reconciliations/sessions/stats", headers=h_b)).json()
    assert stats_b["total"] == 10
    assert stats_b["completed"] == 10
    list_b = (await client.get("/api/reconciliations/sessions?page=1&page_size=20", headers=h_b)).json()
    assert list_b["total"] == 10
    assert len(list_b["items"]) == 10
