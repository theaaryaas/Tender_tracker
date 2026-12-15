from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.core.db import Base, get_db
from backend.core.security import create_access_token
from backend.main import app
from backend.models.tender import Tender
from backend.models.user import User
from backend.models.crm_record import CRMRecord


@pytest.fixture
def isolated_contacts_client(tmp_path):
    db_file = tmp_path / "test_contacts.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    db = TestingSessionLocal()
    user = User(
        username="contacts_tester",
        email="contacts_tester@bitvivid.com",
        hashed_password="dummy",
        role="super_admin",
        permissions=["can_export"],
        is_active=True,
    )
    db.add(user)
    db.add(Tender(
        tender_id="GEM/2026/B/1001",
        portal="GeM BidPlus",
        site_key="gem",
        title="Supply of AI CCTV & VMS for City Police",
        organisation="Lucknow Municipal Corporation",
        extracted_pdf_text="Buyer Email: officer@lucknow.nic.in",
        closing_date="2026-12-30",
    ))
    db.add(Tender(
        tender_id="GEM/2026/B/1002",
        portal="GeM BidPlus",
        site_key="gem",
        title="IP Camera & NVR Installation",
        organisation="Acme Infra Systems Pvt Ltd",
        extracted_pdf_text="",
        closing_date="2026-12-31",
    ))
    db.commit()
    db.refresh(user)
    token = create_access_token({"sub": str(user.id), "username": user.username, "role": user.role})
    db.close()

    yield client, TestingSessionLocal, token

    app.dependency_overrides.clear()
    engine.dispose()


def test_contacts_sector_draft_crm_and_website_lookup(isolated_contacts_client):
    client, SessionMaker, token = isolated_contacts_client

    # 1. Sector filtering
    all_res = client.get("/api/v1/contacts")
    assert all_res.status_code == 200
    assert all_res.json()["total"] == 2

    govt_res = client.get("/api/v1/contacts", params={"sector": "Government / PSU"})
    assert govt_res.status_code == 200
    assert govt_res.json()["total"] == 1
    assert govt_res.json()["items"][0]["company_name"] == "Lucknow Municipal Corporation"
    assert govt_res.json()["items"][0]["sector"] == "Government / PSU"

    priv_res = client.get("/api/v1/contacts", params={"sector": "Private"})
    assert priv_res.status_code == 200
    assert priv_res.json()["total"] == 1
    assert priv_res.json()["items"][0]["company_name"] == "Acme Infra Systems Pvt Ltd"

    # 2. Draft cold email via mocked Ollama
    with patch("target_company.ollama_analyzer.OllamaAnalyzer.check_status", new=AsyncMock(return_value=type("S", (), {"available": True, "error": None})())), \
         patch("target_company.ollama_analyzer.OllamaAnalyzer.draft_cold_email", new=AsyncMock(return_value={
             "subject": "AI CCTV & VMS Demo for Tender GEM/2026/B/1001",
             "body": "Dear Officer,\n\nRegards,\nRishabh Sharma\nRegional Sales Manager\nBitVivid Solutions Pvt. Ltd.",
             "ollama_model_used": "qwen2.5:1.5b",
         })):
        draft_res = client.post(
            "/api/v1/contacts/draft-email",
            json={
                "company_name": "Lucknow Municipal Corporation",
                "recipient_email": "officer@lucknow.nic.in",
                "tender_id": "GEM/2026/B/1001",
                "tender_title": "Supply of AI CCTV & VMS for City Police",
            },
        )
        assert draft_res.status_code == 200
        assert "GEM/2026/B/1001" in draft_res.json()["subject"]
        assert "Rishabh Sharma" in draft_res.json()["body"]

    # 3. Push to Bidding CRM
    crm_res = client.post(
        "/api/v1/contacts/push-to-crm",
        json={
            "company_name": "Lucknow Municipal Corporation",
            "email": "officer@lucknow.nic.in",
            "role": "Buyer / Consignee Officer",
            "tender_id": "GEM/2026/B/1001",
            "lead_status": "Hot",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert crm_res.status_code == 200
    db = SessionMaker()
    crm_row = db.query(CRMRecord).filter(CRMRecord.id == crm_res.json()["crm_record_id"]).first()
    assert crm_row is not None
    assert crm_row.client_email == "officer@lucknow.nic.in"
    assert crm_row.tender_id is not None
    db.close()

    # 4. Website / who-is-who fallback email lookup
    with patch("target_company.discovery_service.DiscoveryService.resolve_company_via_wikidata", new=AsyncMock(return_value=[])), \
         patch("target_company.discovery_service.DiscoveryService.resolve_company_via_clearbit", new=AsyncMock(return_value=[{
             "company_name": "Acme Infra Systems Pvt Ltd",
             "domain": "acmeinfra.in",
             "website_url": "https://acmeinfra.in",
             "discovery_source": "Clearbit Resolver",
         }])), \
         patch("target_company.email_finder_service.EmailFinderService.crawl_company_site", new=AsyncMock(return_value={
             "summary": "Acme Infra",
             "mx_valid": True,
             "people": [{
                 "email": "projects@acmeinfra.in",
                 "full_name": "Anil Verma",
                 "designation": "Head of Projects",
                 "phone": None,
                 "source_url": "https://acmeinfra.in/contact",
                 "verification_status": "Found on Site",
             }],
         })):
        web_res = client.post(
            "/api/v1/contacts/find-website-emails",
            json={"company_name": "Acme Infra Systems Pvt Ltd"},
        )
        assert web_res.status_code == 200
        assert web_res.json()["emails_found"] == 1
        assert web_res.json()["people"][0]["email"] == "projects@acmeinfra.in"

    # Verify cached website email now appears in GET /api/v1/contacts
    refreshed = client.get("/api/v1/contacts", params={"search": "Acme Infra"})
    assert refreshed.status_code == 200
    item = refreshed.json()["items"][0]
    assert item["email"] == "projects@acmeinfra.in"
    assert item["email_source"] == "Official Website"
