import pytest
from datetime import date
from fastapi.testclient import TestClient

from backend.main import app
from backend.core.db import SessionLocal
from backend.models.user import User
from backend.models.crm_record import CRMRecord
from backend.services.auth_service import AuthService

client = TestClient(app)


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def auth_admin(db_session):
    admin = db_session.query(User).filter(User.username == "admin").first()
    if not admin:
        admin = User(
            username="admin",
            email="admin@bitvivid.com",
            hashed_password="dummy",
            role="super_admin",
            permissions=["can_view_audit", "can_export"],
            is_active=True,
        )
        db_session.add(admin)
        db_session.commit()
        db_session.refresh(admin)

    app.dependency_overrides[AuthService.get_current_user] = lambda: admin
    yield admin
    app.dependency_overrides.pop(AuthService.get_current_user, None)


@pytest.fixture
def seeded_crm_records(db_session, auth_admin):
    created_ids = []
    samples = [
        ("PaginateCo_Jan10", date(2026, 1, 10)),
        ("PaginateCo_Jan15", date(2026, 1, 15)),
        ("PaginateCo_Jan20", date(2026, 1, 20)),
        ("PaginateCo_Feb05", date(2026, 2, 5)),
    ]
    for company, entered in samples:
        rec = CRMRecord(
            user_id=auth_admin.id,
            company_name=company,
            entered_date=entered,
            lead_status="Warm",
            bidding_status="Reviewing",
            visibility="all",
        )
        db_session.add(rec)
        db_session.commit()
        db_session.refresh(rec)
        created_ids.append(rec.id)

    yield created_ids

    db_session.query(CRMRecord).filter(CRMRecord.id.in_(created_ids)).delete(synchronize_session=False)
    db_session.commit()


def test_crm_pagination(auth_admin, seeded_crm_records):
    res_p1 = client.get("/api/v1/crm-records", params={"search": "PaginateCo_", "page": 1, "limit": 2})
    assert res_p1.status_code == 200
    data_p1 = res_p1.json()
    assert data_p1["total"] == 4
    assert data_p1["page"] == 1
    assert data_p1["limit"] == 2
    assert [item["company_name"] for item in data_p1["items"]] == ["PaginateCo_Feb05", "PaginateCo_Jan20"]

    res_p2 = client.get("/api/v1/crm-records", params={"search": "PaginateCo_", "page": 2, "limit": 2})
    assert res_p2.status_code == 200
    data_p2 = res_p2.json()
    assert data_p2["total"] == 4
    assert data_p2["page"] == 2
    assert [item["company_name"] for item in data_p2["items"]] == ["PaginateCo_Jan15", "PaginateCo_Jan10"]


def test_crm_date_and_date_range_filter(auth_admin, seeded_crm_records):
    # Single-date filter (date_from == date_to)
    res_single = client.get(
        "/api/v1/crm-records",
        params={"search": "PaginateCo_", "date_from": "2026-01-15", "date_to": "2026-01-15"},
    )
    assert res_single.status_code == 200
    assert [item["company_name"] for item in res_single.json()["items"]] == ["PaginateCo_Jan15"]

    # Date-range filter
    res_range = client.get(
        "/api/v1/crm-records",
        params={"search": "PaginateCo_", "date_from": "2026-01-12", "date_to": "2026-01-25"},
    )
    assert res_range.status_code == 200
    assert [item["company_name"] for item in res_range.json()["items"]] == ["PaginateCo_Jan20", "PaginateCo_Jan15"]

    # CSV export respects date range
    res_csv = client.get(
        "/api/v1/crm-records/export/csv",
        params={"search": "PaginateCo_", "date_from": "2026-01-12", "date_to": "2026-01-25"},
    )
    assert res_csv.status_code == 200
    csv_text = res_csv.text
    assert "PaginateCo_Jan20" in csv_text
    assert "PaginateCo_Jan15" in csv_text
    assert "PaginateCo_Feb05" not in csv_text
