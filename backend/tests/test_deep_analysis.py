import pytest
from backend.services.deep_analysis_service import TenderDeepAnalyzerService

def test_deep_analysis_bhopal_tender():
    sample_text = """
    कार्यालय, प्रधानाचार्य एवं मुख्य कार्यपालन अधिकारी
    हकीम सैयद जियाउल हसन, शासकीय (स्वशासी) यूनानी चिकित्सा महाविद्यालय, भोपाल
    (CCTV कैमरों एवं इंटरनेट व्यवस्था के मेन्टेनेन्स हेतु द्वितीय ई-निविदा के नियम एवं शर्तें)
    ई-निविदा प्रपत्र प्राप्त करने एवं जमा करने की अंतिम तिथि 10.12.2026 को सायं 05.00 बजे तक है
    ई-निविदा राशि रू. 1000/- का भुगतान कर सकते हैं।
    ई.एम.डी. राशि रूपये 2000.00 शब्दों में (दो हजार मात्र) म.प्र. के लघु उद्यम तथा स्टार्टअप को ई.एम.डी. राशि के भुगतान में छूट रहेगी।
    निविदाकर्ता फर्म भोपाल नगर निगम सीमा में स्थापित होना चाहिये जिसका गुमास्ता तकनीकी निविदा के अभिलेखों के साथ संलग्न करना आवश्यक होगा।
    निविदाकर्ता फर्म का वित्तीय वर्ष 2024-25/2025-26 का टर्न ओवर न्यूनतम 05 लाख होना आवश्यक है जिसका चार्टर्ड एकाउन्टेंट द्वारा प्रमाणित टर्नओवर सर्टिफिकेट आवश्यक है।
    ब्लैक लिस्टेड न होने का शपथ पत्र राशि रू. 100.00 के नॉन ज्यूडिशियल स्टांप पर नोटराइज संलग्न करना अनिवार्य होगा।
    """

    sample_boq = """
    1.01,DVR 16 PORT,item1,1.0,Nos
    1.02,DVR 32 PORT,item2,1.0,Nos
    1.05,CAMERA BULLET,item5,1.0,Nos
    1.07,POE Switch 4 Port,item7,1.0,Nos
    1.24,CCTV Cable per meter CAT-6,item24,1.0,Nos
    1.32,Router,item32,1.0,Nos
    """

    analysis = TenderDeepAnalyzerService.analyze(
        text=sample_text,
        tender_id="2026_GUMC_BHOPAL_1",
        title="CCTV & Internet Maintenance",
        organisation="Govt Unani Medical College Bhopal",
        boq_content=sample_boq
    )

    # 1. Check MSME Relaxation
    msme = analysis["criteria_checks"]["msme_relaxation"]
    assert msme["emd_exempt"] is True
    assert msme["is_state_restricted"] is True
    assert "Madhya Pradesh" in msme["state_name"]

    # 2. Check Software Certifications (None required)
    software = analysis["criteria_checks"]["software_certifications"]
    assert software["stqc"]["required"] is False
    assert software["onvif"]["required"] is False
    assert software["cert_in"]["required"] is False

    # 3. Check Local Office Blocker (Bhopal Gumasta)
    local = analysis["criteria_checks"]["local_office"]
    assert local["is_local_mandatory"] is True
    assert "Bhopal" in local["jurisdiction"]
    assert local["gumasta_required"] is True

    # 4. Check Hardware / BOQ
    hw = analysis["criteria_checks"]["hardware_scope"]
    assert hw["hardware_mandatory"] is True
    assert analysis["total_boq_count"] >= 6

    # 5. Check Overall Verdict
    verdict = analysis["overall_verdict"]
    assert verdict["verdict"] in ("CONDITIONAL_BID", "HIGH_RISK_BLOCKER")
    assert any("Bhopal" in alert for alert in verdict["key_alerts"])

def test_deep_analysis_open_gem_tender():
    sample_text = """
    Bid Number: GEM/2026/B/123456
    Item Category: CCTV Surveillance Camera System with VMS Software
    Bid End Date/Time: 25-12-2026 15:00:00
    Minimum Average Annual Turnover of the bidder: 50 Lakhs
    MSE Relaxation for Years of Experience and Turnover: Yes
    Startup Relaxation for Years of Experience and Turnover: Yes
    EMD Amount: 50,000
    EMD Exemption: Yes
    STQC certification required for video analytics software.
    ONVIF Profile S and G conformance mandatory.
    """

    analysis = TenderDeepAnalyzerService.analyze(
        text=sample_text,
        tender_id="GEM/2026/B/123456",
        title="CCTV Surveillance Camera System with VMS Software"
    )

    # MSME Full Exemption
    msme = analysis["criteria_checks"]["msme_relaxation"]
    assert msme["emd_exempt"] is True
    assert msme["is_state_restricted"] is False

    # Software Certifications required
    software = analysis["criteria_checks"]["software_certifications"]
    assert software["stqc"]["required"] is True
    assert software["onvif"]["required"] is True

    # No local office restriction
    local = analysis["criteria_checks"]["local_office"]
    assert local["is_local_mandatory"] is False

def test_upload_document_slashed_tender_id():
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.models.tender import Tender
    from backend.core.db import SessionLocal

    db = SessionLocal()
    slashed_code = "F4.15(30)/RISL/Tech/2026/4066 Dated- 05.11.2026"
    existing = db.query(Tender).filter(Tender.tender_id == slashed_code).first()
    if not existing:
        t = Tender(
            tender_id=slashed_code,
            title="RISL Tech Surveillance",
            portal="eProc Rajasthan",
            site_key="rajasthan",
            estimated_value="₹ 10,00,000",
            emd_amount="₹ 20,000"
        )
        db.add(t)
        db.commit()
    db.close()

    client = TestClient(app)
    encoded_code = "F4.15(30)%2FRISL%2FTech%2F2026%2F4066%20Dated-%2005.11.2026"
    res = client.post(
        f"/api/v1/tenders/{encoded_code}/upload-document",
        files={"file": ("tender_notice.txt", b"EMD Amount: 20000. MSME Relaxation: Yes. No STQC required.", "text/plain")}
    )
    assert res.status_code == 200
    data = res.json()
    assert data["tender_id"] == slashed_code
    assert "criteria_checks" in data


def test_deep_analysis_mandvi_kutch_gem_8339515():
    sample_text = """
    Bid Number: GEM/2026/B/8339515
    Dated: 05-12-2026
    Ministry/State Name: Gujarat
    Office Name: Sub District Hospital Mandvi Kutch
    Minimum Average Annual Turnover of the bidder (For the last 3 Financial Years): 12 Lakh (s)
    MSE Relaxation for Turnover | Yes | Partial | Turn over value - 12 (in lakhs)
    Startup Relaxation for Years Of Experience | Yes | Partial | Experience - 3 year (s)
    Estimated Bid Value in INR (Inclusive of all taxes) 575000
    EMD Detail
    EMD Amount 17250
    ePBG Detail
    Required No
    MII Compliance Yes
    List of Consumable - 1796143609.xlsx
    1 | Kanani Chirag Dilipbhai | 370465, OFFICE OF THE SUPERINTENDENT CLASS-I, SUB - DISTRICT HOSPITAL, MANDVI - KUTCH | Project / Lumpsum Based | N/A
    AVAILABILITY OF OFFICE OF SERVICE PROVIDER: An office of the Service Provider must be located in the state of Consignee.
    Escalation Matrix For Service Support: Bidder/OEM must provide Escalation Matrix of Telephone Numbers for Service Support.
    Bidder financial standing: The bidder should not be under liquidation.
    Malicious Code Certificate:
    Scope of Work
    1.1 Eligibility Criteria:
    1. The bidder should have a minimum turnover of Rs. 25 Lakh in the last three financial years.
    2. The bidder must have an office in Kachchh. Please attach copies of any two of the following documents: Property tax bill, Electricity bills, Telephone bills, GST registration, Valid lease agreement.
    3. The bidder should have experience in at least one project... Rs. 5 Lakh for a single order, or Two projects with a minimum value of Rs. 3 Lakh each.
    4. The bidder must submit an OEM authorization certificate for back-to-back OEM support for all items.
    1.2 Earnest Money Deposit (EMD): The bidder must submit an Earnest Money Deposit (EMD) of Rs. 18,000 in a sealed envelope.
    1.3 Scope of Work:
    b) Before participating in the bid, the Bidder must conduct an on-site inspection of the condition of the components of the Control Center at MANDVI - KUTCH, including the site infrastructure with sign & stamp proof must be submit on portal.
    Annexure - A
    Annexure - B
    Sr. No. | Item | Qty | Replace Equivalent Model Number | Replacement Rate
    1 | 32CH NVR 4K 2 SATA | 1 | Equivalent
    2 | 4MP DOME/BULLET | 15 | Equivalent
    5 | 8 PORT SWITCH | 4 | Equivalent
    6 | CAT 6 CABLE INDOOR | 1220 | Equivalent
    """

    res = TenderDeepAnalyzerService.analyze(
        text=sample_text,
        tender_id="GEM/2026/B/8339515",
        title="AMC of Integrated Security and Surveillance System",
        organisation="Health & Family Welfare Department Gujarat",
        use_llm=False,
    )

    stats = res["core_stats"]
    assert stats["estimated_value"] == "₹ 5,75,000"
    assert stats["emd_amount"] == "₹ 17,250"
    assert stats["epbg_required"] is False
    assert stats["site_visit_required"] is True
    assert stats["site_visit_proof_required"] is True
    assert any("17,250" in c and "18,000" in c for c in stats["conflicts"])
    assert any("12" in c and "25" in c for c in stats["conflicts"])

    local = res["criteria_checks"]["local_office"]
    assert local["is_local_mandatory"] is True
    assert "Kachchh" in local["jurisdiction"]
    assert "Gujarat" in local["jurisdiction"]
    assert local["gumasta_required"] is False
    assert "Electricity Bill" in local["office_proof_note"]

    boq = res["boq_items"]
    assert not any("kanani" in (b.get("description") or "").lower() for b in boq)
    assert not any((b.get("quantity") or "").lower() == "equivalent" for b in boq)
    sw = next(b for b in boq if "8 PORT SWITCH" in b["product"])
    assert sw["quantity"] == "4"
    cat6 = next(b for b in boq if "CAT 6 CABLE" in b["product"])
    assert cat6["quantity"] == "1220"

    checklist_names = [c["document_name"] for c in res["mandatory_documents_checklist"]]
    assert not any("ePBG" in n for n in checklist_names)
    assert any("Site Inspection" in n for n in checklist_names)
    assert any("OEM Authorization" in n for n in checklist_names)
    assert any("Malicious Code" in n for n in checklist_names)
    assert all(c.get("prep_category") in ("Collect", "Prepare") for c in res["mandatory_documents_checklist"])


def test_deep_analysis_bdl_software_bts_gem_8378875():
    sample_text = """
    Bid Number: GEM/2026/B/8378875
    Dated: 10-12-2026
    Bid End Date/Time: 21-12-2026 17:00:00
    Bid Opening Date/Time: 22-12-2026 17:00:00
    Organisation: Bharat Dynamics Limited
    Item Category: Custom Bid for Services - Implementation of Automation of GR and Invoice Processing system (or) Bill Tracking System (BTS)
    Years of Past Experience Required for same/similar service: 3 Year (s)
    MSE Relaxation for Years Of Experience: Yes | Complete
    Startup Relaxation for Years of Experience and Turnover: No
    Estimated Bid Value: 7080000
    EMD Detail
    EMD Amount: 53100
    ePBG Detail
    ePBG Percentage(%): 5.00
    Duration of ePBG required (Months): 6
    All the bidders are required to attend the Pre-bid meeting.
    Malicious Code Certificate:
    In case of Authorised distributor / service provider submitting quotation, please upload Manufacturer Authorization.
    Submit duly completed Compliance Report for SoW, signed and stamped on each page of the entire Scope of Work.
    Successful Bidder must submit Non-Disclosure Agreement (NDA).
    End User Certificate (EUC) in Buyer format.
    Section 5: Deployed software engineers must submit Police Verification Certificate along with Aadhaar/PAN.
    Section 8:
    2. Minimum turnover of Rs. 5 Crore in each of the last 3 financial years (Audited Balance Sheets, ITR).
    3. Completed at least 1 Bill tracking system or similar project integrated with SAP system (ongoing projects will not be considered).
    4. Manpower CVs: Project Manager (3yrs exp), Database experts (1yr exp), Software developers (1yr exp), QA Engineer (1yr exp).
    5. Valid PAN, GST, ISO 9001:2015, ISO/IEC 27001:2013 or higher.
    Section 9: QCBS Evaluation [80:20] Cutoff >= 70
    1 | Functional compliance (section 3.1 to 3.1.15) | 20
    2 | Methodology & project planning demo/presentation in Pre-bid meeting | 10
    3 | Past experience in accounting or bill tracking system integrated with SAP system | 30
    """

    res = TenderDeepAnalyzerService.analyze(
        text=sample_text,
        tender_id="GEM/2026/B/8378875",
        title="Implementation of Automation of GR and Invoice Processing system (BTS)",
        organisation="Bharat Dynamics Limited",
        use_llm=False,
    )

    stats = res["core_stats"]
    assert stats["estimated_value"] == "₹ 70,80,000"
    assert stats["emd_amount"] == "₹ 53,100"
    assert stats["epbg_required"] is True
    assert "5.00% ePBG" in stats["epbg_summary"]

    msme = res["criteria_checks"]["msme_relaxation"]
    assert msme["mse_exp_relaxed"] is True
    assert msme["mse_turnover_relaxed"] is False

    # QCBS evaluation table marks (20, 10, 30) must NOT leak into BOQ items
    assert res["boq_items"] == []
    assert "Turnkey Software" in res["deliverables_summary"]["scope_headline"]

    # Pillar 1, 3, 4, 5
    certs = res["six_pillars"]["corporate_certifications"]
    assert certs["iso_9001"]["required"] is True
    assert certs["iso_27001"]["required"] is True

    fin = res["six_pillars"]["financial_criteria"]
    assert "5 Crore" in fin["turnover_slabs"][0]["annual_turnover"]
    assert fin["net_worth"]["required"] is False

    exp = res["six_pillars"]["experience_criteria"]
    assert "40% - 80%" not in exp["experience_slabs"][0]["requirement"]
    assert "SAP" in exp["experience_slabs"][0]["requirement"]
    assert not any("Annexure-14" in f for f in exp["submission_formats"])

    wf = res["six_pillars"]["workforce_criteria"]
    assert wf["manpower_mandated"] is True
    assert any("Project Manager" in q["code"] for q in wf["resource_qualifications"])

    # Verdict must NOT be BID_RECOMMENDED when ISO 27001 + Pre-Bid apply
    assert res["overall_verdict"]["verdict"] != "BID_RECOMMENDED"

    # Checklist contains SoW compliance, ISO, CVs, NDA, EUC, Malicious Code with prep_category
    checklist_names = [c["document_name"] for c in res["mandatory_documents_checklist"]]
    assert any("ISO/IEC 27001" in n for n in checklist_names)
    assert any("Scope of Work (Every Page)" in n for n in checklist_names)
    assert any("Non-Disclosure Agreement (NDA)" in n for n in checklist_names)
    assert any("End User Certificate (EUC)" in n for n in checklist_names)
    assert any("Team CVs" in n for n in checklist_names)
    assert any(c["prep_category"] == "Prepare" for c in res["mandatory_documents_checklist"])


def test_deep_analysis_cgst_delhi_south_gem_8314451():
    sample_text = """
    Bid Number: GEM/2026/B/8314451
    Dated: 26-11-2026
    Bid End Date/Time: 17-12-2026 13:00:00
    Bid Opening Date/Time: 18-12-2026 13:00:00
    Ministry/State Name: Ministry Of Finance
    Department Name: Department Of Revenue
    Organisation Name: Central Board Of Excise And Customs (cbec)
    Office Name: Cgst Delhi South
    Minimum Average Annual Turnover of the bidder (For the last 3 Financial Years): 0.75 Lakh (s)
    Years of Past Experience Required for same/similar service: 3 Year (s)
    EMD Detail
    Required: No
    ePBG Detail
    Required: No
    Public Procurement Policy for Micro and Small Enterprises
    Consignee: Devender Sharma | 110066, O/o the Principal Commissioner, CGST Delhi South, Plot No.2, EIL Annexe Building, Bhikaji Cama Place, new Delhi 110066.
    AVAILABILITY OF OFFICE OF SERVICE PROVIDER: An office of the Service Provider must be located in the state of Consignee.
    1) Bidder ISO 9001:2015 certification.
    2) The bidder must submit Bid Specific Manufacturer Authorization Form (MAF) of at least 3 OEMs out of 4 OEMs products offered for AMC.
    3) The bidder should be registered in Delhi-NCR. Documentary evidence, including a telephone number.
    4) Mention the bid number on the e-stamp paper of Rs. 50 and commit to complete required service within ten working days.
    6) Bidder should not be blacklisted... e-stamp paper of Rs. 50.
    7) Financial standing undertaking... e-stamp paper of Rs. 50.
    9) Bid against at least 3 OEM malicious code on their letter head must be submitted.
    10) The OEM and Bidder turn over for last 3 years to be submitted certified by CA (2023-24, 2024-25 & 2025-26).

    BRAND | ITEM | QTY
    WSTERN DIGITAL | 4TB SURVEILLANCE HDD | 1
    CP Plus | 4PORT DVR | 1
    Sparsh | IP DOME CAMERA | 12
    Sparsh | IP BULLET CAMERA | 16
    D-LINK | 16PORT POE SWITCH | 2
    """

    res = TenderDeepAnalyzerService.analyze(
        text=sample_text,
        tender_id="GEM/2026/B/8314451",
        title="Custom Bid for Services - CCTV",
        organisation="Central Board Of Excise And Customs (cbec)",
        use_llm=False,
    )

    local = res["criteria_checks"]["local_office"]
    assert local["is_local_mandatory"] is True
    assert "Delhi" in local["jurisdiction"]
    assert "Ministry" not in local["jurisdiction"]

    boq = res["boq_items"]
    assert not any(b.get("quantity") == "189" for b in boq)
    dome = next(b for b in boq if "IP DOME CAMERA" in b["product"])
    assert dome["quantity"] == "12"
    assert dome["make"] == "Sparsh"
    assert any(c["prep_category"] == "Prepare" for c in res["mandatory_documents_checklist"])


def test_deep_analysis_iaf_shillong_gem_8334578():
    sample_text = """
    Bid Number: GEM/2026/B/8334578
    Dated: 04-12-2026
    Bid End Date/Time: 25-12-2026 15:00:00
    Bid Opening Date/Time: 26-12-2026 15:00:00
    Ministry/State Name: Ministry Of Defence
    Department Name: Department Of Military Affairs
    Organisation Name: Indian Air Force
    MSE Relaxation for Years Of Experience and Turnover: Yes | Complete
    Estimated Bid Value in INR (Inclusive of all taxes): 298000
    EMD Detail
    आवश्यकता/Required No
    ePBG Detail
    ePBG Percentage(%): 5.00
    Duration of ePBG required (Months): 14
    Beneficiary:
    COMMANDING OFFICER
    Hq Eastern Air Command Unit, Upper Shillong, Meghalaya 739009
    Pre Bid Detail(s)
    15-12-2026 10:00:00 | Security Section, HQ EAC(U) AF, Upper Shillong, Meghalaya-793009
    1 | *********** | ***********KHASI HILLS EAST | Project / Lumpsum Based | N/A
    ATC Clauses:
    1. The bidder shall have a well-established service/support centre in Meghalaya... including a valid KHADC/Municipal Trade Licence.
    2. Written undertaking confirming a qualified technical representative available within twenty-four (24) hours and repairs within subsequent 24 hours.
    6. All replacement CCTV cameras shall comply with CE, FCC, BIS, IK10, IP66/IP67, NEMA 4X and STQC certification/testing along with technical datasheets.
    10. All replacement items shall be of Indian origin. Products of Chinese origin shall not be accepted.
    SoW:
    10.2 Maintaining a minimum stock of specified spare parts at the installation site, including 3 bullet cameras, 1 NVR, 2 SFP modules, and 3 8-port PoE switches upon award.

    DETAILS OF CCTV FOR AMC SITEWISE
    01 IP DOME CAMERA 4MP FULL HD 07
    02 IP BULLET CAMERA 2MP 50 MTR IR MAKE TYCO ILLUSTRA 13
    06 24 PORT POE GB ETHERNET WEB SMART MANAGED SWITCH 01
    """

    res = TenderDeepAnalyzerService.analyze(
        text=sample_text,
        tender_id="GEM/2026/B/8334578",
        title="AMC of Integrated Security and Surveillance System - Outdoor Perimeter Security; Software, Hardware",
        organisation="Ministry of Defence",
        use_llm=False,
    )

    stats = res["core_stats"]
    assert stats["estimated_value"] == "₹ 2,98,000"
    assert stats["emd_amount"] == "Nil / Exempt (Not Required)"
    assert stats["pre_bid_date"] == "15-12-2026 10:00:00"
    assert "Upper Shillong" in stats["pre_bid_venue"]
    assert "Upper Shillong" in stats["consignee_address"]

    # Local office must resolve to Consignee Place / Meghalaya — NEVER "Ministry of Defence"
    local = res["criteria_checks"]["local_office"]
    assert local["is_local_mandatory"] is True
    assert "Ministry" not in local["jurisdiction"]
    assert "Shillong" in local["jurisdiction"] or "Meghalaya" in local["jurisdiction"]
    assert "KHADC" in local["office_proof_note"]

    # Financial turnover must NOT pick up random digit "₹ 1"
    fin = res["six_pillars"]["financial_criteria"]
    assert fin["turnover_slabs"][0]["annual_turnover"] != "₹ 1"
    assert "Not Stipulated" in fin["turnover_slabs"][0]["annual_turnover"]

    # CCTV AMC must NOT be labeled Turnkey Software Implementation & OCR items must parse
    assert "Software Implementation" not in res["deliverables_summary"]["scope_headline"]
    assert len(res["boq_items"]) >= 3
    bullet = next(b for b in res["boq_items"] if "BULLET" in b["product"])
    assert bullet["quantity"] == "13"

    # Checklist must include KHADC/certs/24-hr/Indian-origin/spares
    checklist_names = [c["document_name"] for c in res["mandatory_documents_checklist"]]
    assert any("CE, FCC, BIS" in n for n in checklist_names)
    assert any("24-Hr" in n for n in checklist_names)
    assert any("Non-Chinese" in n for n in checklist_names)
    assert any("Spares Stock" in n for n in checklist_names)
