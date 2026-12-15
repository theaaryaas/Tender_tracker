import asyncio
import json
from unittest.mock import AsyncMock, patch
import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.core.db import Base, get_db
from backend.core.security import create_access_token
from backend.main import app
from backend.models.user import User
from backend.models.crm_record import CRMRecord
from target_company.discovery_service import normalize_domain, is_excluded_domain, infer_sector, DiscoveryService
from target_company.email_finder_service import EmailFinderService, decode_cf_email
from target_company.models import TargetCompany, CompanyPerson
from target_company.ollama_analyzer import OllamaAnalyzer
from target_company.routes import _apply_ollama_analysis
from target_company.schemas import DiscoverRequest


@pytest.fixture
def isolated_client(tmp_path):
    db_file = tmp_path / "test_target_company.db"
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
        username="tc_tester",
        email="tc_tester@bitvivid.com",
        hashed_password="dummy",
        role="super_admin",
        permissions=["can_export"],
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token({"sub": str(user.id), "username": user.username, "role": user.role})
    db.close()

    yield client, TestingSessionLocal, token

    app.dependency_overrides.clear()
    engine.dispose()


def test_domain_normalization_and_exclusions():
    assert normalize_domain("https://www.AcmeSystems.in/about-us") == "acmesystems.in"
    assert normalize_domain("smartcityintegrator.com") == "smartcityintegrator.com"
    assert is_excluded_domain("linkedin.com") is True
    assert is_excluded_domain("dir.indiamart.com") is True
    assert is_excluded_domain("dfs.ny.gov") is True
    assert is_excluded_domain("homeaffairs.gov.au") is True
    assert is_excluded_domain("mumbaipolice.gov.in") is False
    assert is_excluded_domain("smartcity.nic.in") is False
    assert is_excluded_domain("acmesystems.in") is False
    assert infer_sector("mumbaipolice.gov.in", "Mumbai Police") == "Government / PSU"
    assert infer_sector("translineindia.com", "Transline Technologies") == "Private"
    assert infer_sector("kapricorp.com", "KAPRI CORP") == "Private"


def test_email_and_people_extraction_and_pattern_inference():
    html = """
    <html><body>
      <div class="team-card">
        <h3>Rahul Sharma</h3>
        <p>Chief Technology Officer</p>
        <a href="mailto:rahul.sharma@acmesystems.in">Email</a>
      </div>
      <div class="team-card">
        <h3>Priya Nair</h3>
        <p>Head of Procurement</p>
      </div>
      <p>General inquiries: sales [at] acmesystems [dot] in</p>
    </body></html>
    """
    soup = BeautifulSoup(html, "html.parser")
    people = EmailFinderService.extract_people_from_html(soup, "https://acmesystems.in/team")
    assert len(people) == 2
    assert people[0]["full_name"] == "Rahul Sharma"
    assert people[0]["email"] == "rahul.sharma@acmesystems.in"

    extracted = EmailFinderService.extract_emails_from_text(soup.get_text(" ", strip=True))
    assert "sales@acmesystems.in" in extracted

    # Ensure URL-encoded query strings like %22@domain in Bing HTML never become 22@domain
    bogus_bing = 'href="https://www.bing.com/search?q=%22%40acmesystems.in%22" %22@acmesystems.in'
    assert EmailFinderService.extract_emails_from_text(bogus_bing) == []

    # Ensure Private companies are never tagged as Government / PSU Buyer
    assert OllamaAnalyzer._normalize_buyer_type(
        "Government / PSU Buyer", "translineindia.com", "Transline Technologies", "Smart city system integrator"
    ) == "System Integrator / EPC"
    assert OllamaAnalyzer._normalize_buyer_type(
        "Government / PSU Buyer", "mumbaipolice.gov.in", "Mumbai Police", "City police surveillance"
    ) == "Government / PSU Buyer"

    # Ensure draft-email parser handles raw newlines & unterminated JSON strings from small Ollama models
    broken_draft = '{\n  "subject": "BitVivid VMS Demo",\n  "body": "Hi Team,\n\nWe deploy "smart" VMS.\nBest,\nBitVivid'
    draft_fields = OllamaAnalyzer._extract_email_draft_fields(broken_draft, "Fallback Subject")
    assert draft_fields["subject"] == "BitVivid VMS Demo"
    assert "Hi Team," in draft_fields["body"]
    assert "BitVivid" in draft_fields["body"]

    # Ensure sender signature replaces generic LLM placeholders
    signed = OllamaAnalyzer._apply_sender_signature(
        "Hello,\n\nBest regards,\n[Your Name]\n[Your Contact Information]\n[Your Company Name]"
    )
    assert "Rishabh Sharma" in signed
    assert "Regional Sales Manager" in signed
    assert "BitVivid Solutions Pvt. Ltd." in signed
    assert "[Your Name]" not in signed

    pattern = EmailFinderService.infer_email_pattern("acmesystems.in", ["rahul.sharma@acmesystems.in"])
    assert pattern == "first.last"
    assert EmailFinderService.build_inferred_email("Priya Nair", "acmesystems.in", pattern) == "priya.nair@acmesystems.in"


def test_cloudflare_email_and_json_ld_extraction():
    # Encode "sales@vmsinfra.in" with key 0x2A
    key = 0x2A
    encoded = f"{key:02x}" + "".join(f"{ord(c) ^ key:02x}" for c in "sales@vmsinfra.in")
    assert decode_cf_email(encoded) == "sales@vmsinfra.in"

    html = f"""
    <html>
      <head>
        <title>VMS Infra Systems</title>
        <meta name="description" content="Smart City VMS and AITMS turnkey system integrator." />
        <script type="application/ld+json">
          {{"@type": "Organization", "name": "VMS Infra", "email": "mailto:projects@vmsinfra.in", "telephone": "+91-9811122233"}}
        </script>
      </head>
      <body>
        <a data-cfemail="{encoded}">[email protected]</a>
      </body>
    </html>
    """
    soup = BeautifulSoup(html, "html.parser")
    texts, emails, phones = [], {}, []

    def reg(em, url):
        emails[em] = url

    EmailFinderService._parse_html_page(soup, "https://vmsinfra.in", texts, reg, [], phones)
    assert "projects@vmsinfra.in" in emails
    assert "sales@vmsinfra.in" in emails
    assert "+91-9811122233" in phones
    assert any("AITMS turnkey system integrator" in t for t in texts)


def test_pre_ollama_relevance_gate():
    ok_si, _ = DiscoveryService.is_site_worth_analyzing(
        "We are a leading Smart City system integrator deploying centralized VMS, CCTV surveillance, and highway AITMS across India."
    )
    assert ok_si is True

    bad_cyber, _ = DiscoveryService.is_site_worth_analyzing(
        "We offer cybersecurity training, penetration testing, ethical hacking workshops, and bug bounty assessments for developers."
    )
    assert bad_cyber is False

    bad_empty, _ = DiscoveryService.is_site_worth_analyzing("")
    assert bad_empty is False


def test_ollama_offline_has_no_keyword_fallback():
    company = TargetCompany(
        company_name="Acme Highway Infra",
        domain="acmeinfra.in",
        website_url="https://acmeinfra.in",
        summary="We build ANPR and smart city ITMS projects across India.",
        status="New",
    )
    analyzed = asyncio.run(_apply_ollama_analysis(company, "ANPR, ITMS", "qwen2.5:7b", ollama_online=False))
    assert analyzed is False
    assert company.analysis_status == "Pending AI Analysis"
    assert company.fit_score is None
    assert "offline" in (company.analysis_error or "").lower()


def test_ollama_json_parsing():
    raw = """```json
    {
      "is_relevant": true,
      "fit_level": "Strong",
      "buyer_type": "System Integrator / EPC",
      "matched_products": ["ANPR", "ITMS"],
      "industry": "Traffic Infrastructure",
      "location": "Pune, India",
      "fit_reason": "Executes highway toll and ATMS contracts across Maharashtra.",
      "pitch_angle": "Partner with BitVivid for multi-language ANPR & ITMS software on your highway bids."
    }
    ```"""
    parsed = OllamaAnalyzer._extract_json_object(raw)
    assert parsed["is_relevant"] is True
    assert parsed["fit_level"] == "Strong"
    assert "ANPR" in parsed["matched_products"]

    score, breakdown = OllamaAnalyzer.compute_score_breakdown(
        ai_parsed=parsed,
        domain="acmeinfra.in",
        website_text="We deploy smart city VMS, ANPR and highway ATMS across Maharashtra, India.",
        discovery_source="Project News",
        people_list=[{"full_name": "Amit Joshi", "email": "amit@acmeinfra.in"}],
        mx_valid=True,
    )
    assert score == 100
    assert breakdown["intent"] == 35
    assert breakdown["ai_fit"] == 35
    assert breakdown["india"] == 15
    assert breakdown["contacts"] == 15


def test_target_company_api_crud_crm_and_csv(isolated_client):
    client, SessionMaker, token = isolated_client

    db = SessionMaker()
    comp = TargetCompany(
        company_name="MetroGrid Integrators Pvt Ltd",
        domain="metrogrid.in",
        website_url="https://metrogrid.in",
        industry="Smart City SI",
        location="Bengaluru, India",
        summary="Smart city command center and CCTV integrator.",
        analysis_status="Analyzed",
        is_relevant=True,
        buyer_type="System Integrator / EPC",
        fit_score=91,
        matched_products=["Safe City ICCC", "AI Video Analytics"],
        fit_reason="Active ICCC contractor.",
        pitch_angle="Integrate BitVivid crowd & video analytics into your Safe City bids.",
        ollama_model_used="qwen2.5:7b",
        mx_valid=True,
        status="New",
    )
    db.add(comp)
    db.flush()
    comp_id = comp.id
    db.commit()
    db.close()

    # Presets endpoint (mock Ollama offline check)
    with patch("target_company.ollama_analyzer.OllamaAnalyzer.check_status", new=AsyncMock(return_value={
        "available": False, "base_url": "http://localhost:11434", "configured_model": "qwen2.5:7b", "installed_models": [], "error": "offline"
    })):
        res = client.get("/api/v1/target-companies/presets")
        assert res.status_code == 200
        assert len(res.json()["presets"]) >= 4

    # List companies
    list_res = client.get("/api/v1/target-companies")
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1
    assert list_res.json()["items"][0]["fit_score"] == 91

    # Add contact person
    person_res = client.post(
        f"/api/v1/target-companies/{comp_id}/people",
        json={
            "full_name": "Vikram Rao",
            "designation": "VP Projects",
            "email": "vikram.rao@metrogrid.in",
            "phone": "+91-9876543210",
        },
    )
    assert person_res.status_code == 200
    person_id = person_res.json()["id"]

    # Draft cold email with mocked Ollama
    with patch("target_company.ollama_analyzer.OllamaAnalyzer.check_status", new=AsyncMock(return_value=type("S", (), {"available": True, "error": None})())), \
         patch("target_company.ollama_analyzer.OllamaAnalyzer.draft_cold_email", new=AsyncMock(return_value={
             "subject": "VMS & Safe City AI Surveillance for MetroGrid",
             "body": "Hi Vikram,\n\nLet's connect for a 15-min demo of BitVivid VMS & AITMS.\n\nBest,\nBitVivid",
             "ollama_model_used": "qwen2.5:1.5b",
         })):
        draft_res = client.post(
            f"/api/v1/target-companies/{comp_id}/draft-email",
            json={"person_id": person_id},
        )
        assert draft_res.status_code == 200
        assert "MetroGrid" in draft_res.json()["subject"]
        assert draft_res.json()["recipient_email"] == "vikram.rao@metrogrid.in"

    # Push to CRM
    crm_res = client.post(
        f"/api/v1/target-companies/{comp_id}/push-to-crm",
        json={"person_id": person_id, "lead_status": "Hot"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert crm_res.status_code == 200
    assert crm_res.json()["company_status"] == "In CRM"

    db = SessionMaker()
    crm_row = db.query(CRMRecord).filter(CRMRecord.id == crm_res.json()["crm_record_id"]).first()
    assert crm_row is not None
    assert crm_row.client_email == "vikram.rao@metrogrid.in"
    db.close()

    # Export CSV
    csv_res = client.get("/api/v1/target-companies/export/csv")
    assert csv_res.status_code == 200
    assert "metrogrid.in" in csv_res.text
    assert "vikram.rao@metrogrid.in" in csv_res.text

    # Stop / reset scan lock
    stop_res = client.post("/api/v1/target-companies/stop")
    assert stop_res.status_code == 200
    assert stop_res.json()["is_running"] is False


def test_discovery_seed_urls_deduplication():
    req = DiscoverRequest(
        seed_urls=["https://www.metrogrid.in/about", "metrogrid.in", "https://linkedin.com/company/foo"],
        custom_queries=[],
        include_news=False,
        include_tradeindia=False,
        include_wiki_lists=False,
        include_wiki_search=False,
        include_osm=False,
        include_github=False,
        max_companies=10,
    )
    candidates = asyncio.run(DiscoveryService.discover_candidates(req))
    assert len(candidates) == 1
    assert candidates[0]["domain"] == "metrogrid.in"


def test_tradeindia_smb_parser():
    fake_html = """
    <html><head><script id="__NEXT_DATA__" type="application/json">
    {"props":{"pageProps":{"sellers":[{"co_name":"KAPRI CORP","city":"Mumbai"},{"co_name":"MATRIX COMSEC PVT. LTD.","city":"Vadodara"}]}}}
    </script></head><body></body></html>
    """
    pairs = DiscoveryService._parse_tradeindia_companies(fake_html)
    assert ("KAPRI CORP", "Mumbai") in pairs
    assert ("MATRIX COMSEC PVT. LTD.", "Vadodara") in pairs
