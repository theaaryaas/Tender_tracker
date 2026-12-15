from unittest.mock import patch

from backend.services.ollama_service import OllamaService
from backend.services.deep_analysis_service import TenderDeepAnalyzerService
from chatbot.rag_engine import LocalRAGEngine


def test_clean_tender_text_strips_gem_disclaimer():
    raw = (
        "GeM Bid No: GEM/2026/B/8339515\n"
        "Buyer Added ATC: Local office in Kachchh required.\n"
        "अस्वीकरण/Disclaimer\n"
        "The Additional Terms and Conditions (ATC) have been incorporated by the Buyer after approval. "
        "1. Publishing Custom / BOQ bids... 14. In a category based bid... "
        "Buyer is duty bound to reply to all such representations and would not be allowed to open bids if he fails to reply to such representations.\n"
        "Scope of Work: Supply and AMC of 15 4MP CCTV Cameras."
    )
    cleaned = OllamaService.clean_tender_text_for_llm(raw)
    assert "Local office in Kachchh required." in cleaned
    assert "Scope of Work: Supply and AMC of 15 4MP CCTV Cameras." in cleaned
    assert "Publishing Custom / BOQ bids" not in cleaned


def test_build_focused_context_respects_budget_and_keeps_high_signal():
    head = "GeM Bid Number: GEM/2026/B/9999999\nEstimated Value: 500000\n" + ("Filler line. " * 200)
    middle = "\n\n".join(["Unrelated administrative boilerplate paragraph."] * 40)
    high_signal = "\n\nMandatory Site Visit: Bidder must inspect control room and submit signed proof.\n\n"
    full = head + "\n\n" + middle + high_signal
    focused = OllamaService.build_focused_context(full, max_chars=2500)
    assert len(focused) <= 2700
    assert "Mandatory Site Visit" in focused


def test_parse_json_response_handles_fences_and_invalid():
    assert OllamaService._parse_json_response('```json\n{"executive_summary": "ok"}\n```') == {
        "executive_summary": "ok"
    }
    assert OllamaService._parse_json_response("not json at all") is None


def test_deep_analysis_merges_ollama_insights():
    sample_text = (
        "Bid Number: GEM/2026/B/8339515\n"
        "Estimated Bid Value: 575000\n"
        "EMD Amount: 17250\n"
        "Scope of Work: Bidder must conduct on-site inspection at Mandvi Kutch before bidding.\n"
        "Bidder must have office in Kachchh.\n"
    )
    mocked_llm = {
        "_provider": "ollama",
        "_model": "qwen2.5:7b-instruct",
        "executive_summary": "1-year CCTV AMC + 15 new 4MP cameras for SDH Mandvi Kutch.",
        "verdict_recommendation": "CONDITIONAL_BID",
        "conflicts_and_traps": ["GeM EMD is Rs 17,250 vs SoW physical EMD Rs 18,000"],
        "site_visit": {"required": True, "proof_required": True, "details": "Inspect SDH Mandvi Kutch & upload signed proof"},
        "pre_bid_meeting": {"mandatory": False, "date": None, "details": None},
        "local_office": {"required": True, "location": "Kachchh, Gujarat", "carry_in_only_exception": False, "details": "Any 2 office proofs in Kachchh"},
        "maf_oem": {"required": True, "details": "Back-to-back OEM authorization required"},
        "stqc_bis": {"stqc_required": False, "bis_required": False, "details": None},
        "relaxations": {"emd_exempt_mse": True},
        "documents_to_collect": ["Signed & Stamped Site Inspection Certificate from SDH Mandvi"],
        "documents_to_prepare": ["Filled Annexure-A Kachchh Office & OEM Support Table"],
        "hardware_and_scope_items": ["1x 32CH NVR 4K", "15x 4MP Dome/Bullet Camera"],
    }

    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "extract_structured_insights", return_value=mocked_llm):
        res = TenderDeepAnalyzerService.analyze(
            text=sample_text,
            tender_id="GEM/2026/B/8339515",
            title="CCTV AMC Mandvi Kutch",
            organisation="Health Dept Gujarat",
        )

    assert res["analysis_engine"] == "hybrid_ollama (qwen2.5:7b-instruct)"
    alerts_joined = " | ".join(res["overall_verdict"]["key_alerts"])
    assert "Rs 17,250 vs SoW physical EMD Rs 18,000" in alerts_joined
    assert "MANDATORY SITE VISIT" in alerts_joined
    assert res["criteria_checks"]["local_office"]["is_local_mandatory"] is True
    assert "Site Inspection Certificate" in " | ".join(c["document_name"] for c in res["mandatory_documents_checklist"])
    assert any(c.get("prep_category") == "Prepare" and "Annexure-A" in c["document_name"] for c in res["mandatory_documents_checklist"])
    assert "15x 4MP Dome/Bullet Camera" in res["deliverables_summary"]["equipment_highlights"]


def test_deep_analysis_ollama_overrides_pillars_and_filters_gem_slots():
    sample_text = (
        "Bid Number: GEM/2026/B/8378875\n"
        "Estimated Bid Value: 7080000\n"
        "EMD Amount: 53100\n"
        "MSE Relaxation for Years Of Experience: Yes | Complete\n"
    )
    mocked_llm = {
        "_provider": "ollama",
        "_model": "qwen2.5:7b-instruct",
        "executive_summary": "BDL air-gapped Bill Tracking System on SUSE Linux/PostgreSQL/Node.js.",
        "verdict_recommendation": "HIGH_RISK_BLOCKER",
        "fit_score": 35,
        "verdict_title": "HIGH RISK BLOCKER (Rs 5 Cr Turnover + ISO 27001 Required)",
        "certifications": {"iso_9001": True, "iso_27001": True, "iso_20000_1": False, "cmmi_level": None},
        "turnover_requirement": {"amount_display": "₹ 5 Cr in each of last 3 FYs", "each_year_mandatory": True, "net_worth_required": False, "details": "Audited BS + ITR for last 3 FYs"},
        "experience_requirement": {"years_required": "3 Years", "summary": "Completed SAP ECC 6.0 BTS project", "eligible_clients": "Govt / PSU / Corporate", "submission_proof": "WO + Client Completion Cert", "exclusions": "Ongoing projects excluded"},
        "workforce_requirement": {"mandated": True, "title": "4 Technical Roles + Police Verification", "roles": ["Project Manager (3 yrs)", "QA Engineer (1 yr)"], "security_vetting": "Police Verification + Aadhaar/PAN", "summary": "CVs + Police Verification"},
        "scope_summary": "Air-gapped BTS with local OCR/IDP, SAP MIGO/MIRO, GSTR-2B/2A, 3m impl + 1yr AMC.",
        "documents_to_collect": ["Additional Doc 1 (Requested in ATC)", "ISO/IEC 27001:2013 Certificate"],
        "documents_to_prepare": ["Signed & Stamped Scope of Work (Every Page)"],
        "hardware_and_scope_items": ["Air-gapped BTS Web Application + Source Code", "SAP ECC 6.0 MIGO/MIRO Integration"],
    }
    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "extract_structured_insights", return_value=mocked_llm):
        res = TenderDeepAnalyzerService.analyze(
            text=sample_text,
            tender_id="GEM/2026/B/8378875",
            title="BTS Automation",
            organisation="Bharat Dynamics Limited",
        )

    assert res["overall_verdict"]["verdict"] == "HIGH_RISK_BLOCKER"
    assert res["overall_verdict"]["score"] == 35
    assert res["six_pillars"]["corporate_certifications"]["iso_27001"]["required"] is True
    assert res["six_pillars"]["experience_criteria"]["experience_slabs"][0]["requirement"] == "Completed SAP ECC 6.0 BTS project"
    assert res["six_pillars"]["workforce_criteria"]["manpower_mandated"] is True
    assert "Police Verification" in res["six_pillars"]["workforce_criteria"]["verification_document"]
    checklist_names = [c["document_name"] for c in res["mandatory_documents_checklist"]]
    assert not any("Additional Doc 1" in n for n in checklist_names)
    assert any("Signed & Stamped Scope of Work" in n for n in checklist_names)
    assert "Air-gapped BTS Web Application + Source Code" in res["deliverables_summary"]["equipment_highlights"]


def test_deep_analysis_falls_back_cleanly_when_ollama_fails():
    sample_text = (
        "Bid Number: GEM/2026/B/123456\n"
        "Estimated Bid Value: 500000\n"
        "STQC certification required for CCTV cameras.\n"
        "MSE Relaxation for Years of Experience and Turnover: Yes\n"
    )
    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "extract_structured_insights", return_value=None):
        res = TenderDeepAnalyzerService.analyze(
            text=sample_text,
            tender_id="GEM/2026/B/123456",
            title="CCTV Supply",
        )

    assert res["analysis_engine"] == "deterministic"
    assert res["criteria_checks"]["software_certifications"]["stqc"]["required"] is True


def test_chatbot_uses_ollama_and_falls_back():
    tender_data = {
        "tender_id": "GEM/2026/B/8367235",
        "title": "CCTV AMC Sainik School",
        "estimated_value": "350000",
        "emd_amount": "No",
        "extracted_pdf_text": "ATC Clause 8: Service provider must deploy 1 representative at the school.",
    }
    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "answer_tender_question", return_value="Service provider deploys **1 representative** per ATC Clause 8."):
        ans = LocalRAGEngine.answer_query(tender_data, "Who provides the technician?")
    assert "ATC Clause 8" in ans["answer"]
    assert "Ollama Local LLM" in ans["sources"]

    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "answer_tender_question", return_value=None):
        fallback_ans = LocalRAGEngine.answer_query(tender_data, "What is the EMD?")
    assert "EMD" in fallback_ans["answer"]


def test_ollama_merge_drops_ungrounded_hallucinations_and_duplicates():
    sample_text = (
        "Bid Number: GEM/2026/B/8334578\n"
        "Estimated Bid Value: 298000\n"
        "EMD Detail\nRequired: No\n"
        "Malicious Code Certificate:\n"
        "Service/support centre in Meghalaya with valid KHADC Trade Licence.\n"
        "Consignee: Hq Eastern Air Command Unit, Upper Shillong, Meghalaya 739009\n"
    )
    hallucinated_llm = {
        "_provider": "ollama",
        "_model": "qwen2.5:7b-instruct",
        "executive_summary": "CCTV AMC in Upper Shillong, Meghalaya.",
        "verdict_recommendation": "CONDITIONAL_BID",
        "documents_to_collect": [
            "SAP Work Orders & Completion Certs",
            "ISO 9001",
            "Team CVs",
            "CA Turnover Cert",
            "KHADC / Municipal Trade Licence",
        ],
        "documents_to_prepare": [
            "Post-Award NDA/ePBG/EUC",
            "Malicious Code Cert",
            "Indian Origin / Non-Chinese Declaration",
        ],
    }
    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "extract_structured_insights", return_value=hallucinated_llm):
        res = TenderDeepAnalyzerService.analyze(
            text=sample_text,
            tender_id="GEM/2026/B/8334578",
            title="CCTV AMC",
            organisation="Ministry of Defence",
        )

    names = [c["document_name"] for c in res["mandatory_documents_checklist"]]
    assert not any("SAP Work Orders" in n for n in names)
    assert not any(n == "ISO 9001" for n in names)
    assert not any("Team CVs" in n for n in names)
    assert not any("NDA" in n for n in names)
    assert not any(n == "CA Turnover Cert" for n in names)
    assert not any(n == "Malicious Code Cert" for n in names)
    assert any("KHADC" in n for n in names)
    assert any("Indian Origin" in n for n in names)


def test_resolve_models_from_available_tags():
    server_models = ["smollm2:135m", "qwen3:4b", "qwen2.5:7b", "qwen2.5:14b", "qwen3-vl:4b"]
    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "get_available_models", return_value=server_models):
        assert OllamaService.resolve_text_model() == "qwen2.5:14b"
        assert OllamaService.resolve_vision_model() == "qwen3-vl:4b"


def test_build_focused_context_keeps_uploaded_documents_over_long_gem_header():
    gem_part = "GeM Header\n" + ("Standard GeM bidder line.\n" * 600)
    uploaded_part = "\n=== DOCUMENT: scanned_boq.pdf ===\nDETAILS OF CCTV FOR AMC SITEWISE\n01 IP DOME CAMERA 4MP FULL HD 07\n"
    focused = OllamaService.build_focused_context(gem_part + uploaded_part, max_chars=2000)
    assert "DETAILS OF CCTV FOR AMC SITEWISE" in focused
    assert "01 IP DOME CAMERA 4MP FULL HD 07" in focused


def test_map_reduce_boq_extraction_populates_items_and_filters_qcbs():
    long_text = (
        "Bid Number: GEM/2026/B/8334578\n"
        "MSE Relaxation for Years Of Experience and Turnover: Yes | Complete\n"
        "Estimated Bid Value: 298000\n"
        + ("Tender general clause.\n" * 30)
        + "\n=== DOCUMENT: 1796373277.pdf ===\n"
        "DETAILS OF CCTV FOR AMC SITEWISE\n"
    )
    mocked_insights = {
        "_provider": "ollama",
        "_model": "qwen2.5:14b",
        "executive_summary": "IAF Upper Shillong CCTV AMC with MSE complete relaxation.",
        "verdict_recommendation": "CONDITIONAL_BID",
        "fit_score": 65,
    }
    mocked_boq = {
        "_model": "qwen2.5:14b",
        "scope_headline": "Sitewise CCTV AMC Across Sites 1, 2 & 3",
        "scope_overview": "Comprehensive AMC of 43 CCTV & networking items across 3 sites.",
        "deliverable_items": [
            {"item_no": "1", "site_or_group": "Site 1", "product": "IP DOME CAMERA 4MP FULL HD", "description": "Site 1 dome camera", "make": "", "quantity": "7", "unit": "Nos", "category": "CCTV Cameras"},
            {"item_no": "2", "site_or_group": "Site 3", "product": "IP BULLET CAMERA 2MP 50 MTR IR", "description": "Tyco Illustra bullet camera", "make": "Tyco Illustra", "quantity": "13", "unit": "Nos", "category": "CCTV Cameras"},
            {"item_no": "3", "site_or_group": "General", "product": "QCBS Evaluation Criteria", "description": "Max marks 20 points", "make": "", "quantity": "20", "unit": "Points", "category": "Services"},
        ],
    }
    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "extract_structured_insights", return_value=mocked_insights), \
         patch.object(OllamaService, "extract_boq_and_deliverables", return_value=mocked_boq):
        res = TenderDeepAnalyzerService.analyze(
            text=long_text,
            tender_id="GEM/2026/B/8334578",
            title="AMC of Integrated Security and Surveillance System",
            organisation="Indian Air Force",
        )

    assert res["total_boq_count"] == 2
    assert res["boq_items"][0]["product"] == "IP DOME CAMERA 4MP FULL HD"
    assert res["boq_items"][1]["make"] == "Tyco Illustra"
    assert not any("QCBS" in it["product"] for it in res["boq_items"])
    assert res["deliverables_summary"]["has_itemized_boq"] is True
    assert "Sitewise CCTV AMC" in res["deliverables_summary"]["scope_headline"]


def test_ollama_primary_kpi_local_office_and_mse_exempt_checklist():
    sample_text = (
        "Bid Number: GEM/2026/B/9990001\n"
        "Total Contract Value: INR 2,98,000 | ePBG: 5.00%\n"
        "MSE Relaxation for Years Of Experience and Turnover: Yes | Complete\n"
        "EMD Exemption: Yes\n"
        "Service/support centre required in Upper Shillong, Meghalaya.\n"
    )
    mocked_llm = {
        "_provider": "ollama",
        "_model": "qwen2.5:14b",
        "executive_summary": "CCTV AMC with complete MSE exemptions and Shillong service centre.",
        "verdict_recommendation": "CONDITIONAL_BID",
        "fit_score": 70,
        "financials": {
            "estimated_value": "₹ 2,98,000",
            "emd_amount": "Nil / Exempt (Not Required)",
            "epbg_summary": "5.00% ePBG for 14 Months",
        },
        "local_office": {
            "required": True,
            "location": "Upper Shillong, Meghalaya (Khasi Hills East)",
            "carry_in_only_exception": False,
            "source_quote": "ATC Cl. 1: Service centre in Meghalaya with KHADC Trade Licence.",
            "details": "Valid KHADC / Municipal Trade Licence required.",
        },
    }
    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "extract_structured_insights", return_value=mocked_llm):
        res = TenderDeepAnalyzerService.analyze(
            text=sample_text,
            tender_id="GEM/2026/B/9990001",
            title="CCTV AMC",
            organisation="Ministry of Defence",
        )

    assert res["core_stats"]["estimated_value"] == "₹ 2,98,000"
    assert res["core_stats"]["emd_amount"] == "Nil / Exempt (Not Required)"
    assert res["core_stats"]["epbg_summary"] == "5.00% ePBG for 14 Months"
    assert res["criteria_checks"]["local_office"]["jurisdiction"] == "Upper Shillong, Meghalaya (Khasi Hills East)"
    assert res["six_pillars"]["legal_registration"]["gumasta_mandate_scope"] == "MUNICIPAL_ALL_BIDDERS"
    assert "Upper Shillong" in res["six_pillars"]["legal_registration"]["gumasta_title"]

    turnover_item = next(c for c in res["mandatory_documents_checklist"] if "Turnover" in c["document_name"])
    exp_item = next(c for c in res["mandatory_documents_checklist"] if "Past Experience" in c["document_name"])
    assert "EXEMPT FOR MSE" in turnover_item["requirement_type"]
    assert "EXEMPT FOR MSE" in exp_item["requirement_type"]


def test_build_focused_context_drops_duplicate_gem_and_preserves_small_sow():
    base_gem = (
        "=== OFFICIAL GeM BID DETAILS & SPECIFICATIONS ===\n"
        "Bid Number: GEM/2026/B/8334578\nBid End Date/Time: 25-12-2026\n"
        + ("GeM header clause line.\n" * 1200)
    )
    dup_gem = "\n=== DOCUMENT: GeM-Bidding-10236294.pdf ===\nBid Details\n" + ("Duplicate GeM body line.\n" * 1200)
    atc_doc = "\n=== DOCUMENT: 1796373272.pdf ===\nADDITIONAL TERMS AND CONDITIONS\nService centre in Meghalaya required.\n"
    sow_doc = "\n=== DOCUMENT: 1796373277.pdf ===\nDETAILS OF CCTV FOR AMC SITEWISE\n01 IP DOME CAMERA 4MP FULL HD 07\n"

    combined = base_gem + dup_gem + atc_doc + sow_doc
    focused = OllamaService.build_focused_context(combined, max_chars=8000)
    assert "Duplicate GeM body line" not in focused
    assert "ADDITIONAL TERMS AND CONDITIONS" in focused
    assert "DETAILS OF CCTV FOR AMC SITEWISE" in focused
    assert "01 IP DOME CAMERA 4MP FULL HD 07" in focused


def test_extract_boq_and_deliverables_chunked_and_prose_software():
    huge_sow = (
        "=== DOCUMENT: GeM-Bidding-10286946.pdf ===\nBid Number: GEM/2026/B/8378875\n" + ("GeM clause.\n" * 1500)
        + "\n=== DOCUMENT: BTSBid_123.pdf ===\n"
        "Scope of Work: Enterprise Bill Tracking System (BTS) software platform.\n"
        + ("Functional requirement details.\n" * 600)
        + "\nSoftware Licensing: 100 Named User Licences (Perpetual) + 1 Year Enterprise AMC & SAP ECC Integration API.\n"
    )
    responses = [
        '{"scope_headline": "BTS Software & Licensing", "scope_overview": "Air-gapped BTS + SAP integration.", "deliverable_items": [{"item_no": "1", "site_or_group": "Core Platform", "product": "BTS Core Web Application", "description": "Bill Tracking System workflow engine", "make": "Custom / Node.js", "quantity": "1", "unit": "Lot", "category": "Software & Licenses"}]}',
        '{"scope_headline": "BTS Software & Licensing", "scope_overview": "Air-gapped BTS + SAP integration.", "deliverable_items": [{"item_no": "2", "site_or_group": "Licensing", "product": "Enterprise User CALs & SAP MIGO/MIRO API", "description": "100 Named User Licences + SAP ECC REST Integration", "make": "OEM / Custom", "quantity": "100 Users", "unit": "Licences", "category": "API & System Integration"}]}',
    ]
    call_idx = {"i": 0}

    def _fake_chat(*args, **kwargs):
        idx = min(call_idx["i"], len(responses) - 1)
        call_idx["i"] += 1
        return responses[idx]

    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "resolve_text_model", return_value="qwen2.5:7b-instruct"), \
         patch.object(OllamaService, "_post_chat", side_effect=_fake_chat):
        res = OllamaService.extract_boq_and_deliverables(huge_sow, title="BTS Automation", organisation="BDL")

    assert res is not None
    assert len(res["deliverable_items"]) == 2
    assert res["deliverable_items"][1]["category"] == "API & System Integration"
    assert res["deliverable_items"][1]["quantity"] == "100 Users"


def test_extract_linked_attachment_urls_filters_boilerplate():
    import fitz
    from backend.services.pdf_service import PDFService

    doc = fitz.open()
    pg = doc.new_page()
    pg.insert_text((50, 50), "Scope of Work & ATC")
    pg.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(50, 70, 200, 90), "uri": "https://bidplus.gem.gov.in/resources/upload_nas/DecQ426/bidding/biddoc/bid-10236294/1796373277.pdf"})
    pg.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(50, 100, 200, 120), "uri": "https://fulfilment.gem.gov.in/contract/slafds?fileDownloadPath=SLA_UPLOAD_PATH/NDA_DGMCC.pdf"})
    pg.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(50, 130, 200, 150), "uri": "https://admin.gem.gov.in/apis/v1/gtc/pdfByDate/?date=20261204"})
    pg.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(50, 160, 200, 180), "uri": "https://bidplus.gem.gov.in/bidding/bid/bidsla/1047817"})
    pdf_bytes = doc.tobytes()
    doc.close()

    links = PDFService.extract_linked_attachment_urls(pdf_bytes)
    names = [l["filename"] for l in links]
    assert names == ["1796373277.pdf", "NDA_DGMCC.pdf"]


def test_ocr_pdf_page_falls_back_to_stripes_when_full_page_empty():
    import fitz

    doc = fitz.open()
    pg = doc.new_page()
    pg.insert_text((50, 50), "Simulated scanned image")

    calls = []

    def _fake_vision(image_bytes, page_num=1, compact=False, timeout=None):
        calls.append(compact)
        if not compact:
            return ""
        return f"| 0{len(calls)} | IP DOME CAMERA 4MP | 07 |"

    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "resolve_vision_model", return_value="qwen3-vl:4b"), \
         patch.object(OllamaService, "ocr_page_image_with_vision", side_effect=_fake_vision):
        txt, used_vis = TenderDeepAnalyzerService._ocr_pdf_page(fitz_page=pg, page_num=1, enable_vision_ocr=True)

    doc.close()
    assert used_vis is True
    assert calls == [False, True, True, True]
    assert "IP DOME CAMERA 4MP" in txt


def test_clean_tender_text_deduplicates_identical_body_across_filenames():
    dossier_body = "TECHNICAL SPECIFICATIONS & GEM PORTAL COMPLIANCE DOSSIER\n" + ("Line of spec text.\n" * 30)
    raw = (
        "=== OFFICIAL GeM BID DETAILS & SPECIFICATIONS ===\nBid Number: GEM/2026/B/8387458\n\n"
        f"=== DOCUMENT: file_a.pdf ===\n{dossier_body}\n\n"
        f"=== DOCUMENT: file_b.pdf ===\n{dossier_body}\n"
    )
    cleaned = OllamaService.clean_tender_text_for_llm(raw)
    assert cleaned.count("TECHNICAL SPECIFICATIONS & GEM PORTAL COMPLIANCE DOSSIER") == 1


def test_rejects_ungrounded_estimated_value_and_fixes_8387458_signals():
    sample_text = (
        "Bid Number: GEM/2026/B/8387458\n"
        "EMD Detail\nRequired\nNo\n"
        "ePBG Detail\nRequired\nNo\n"
        "MSE Relaxation for Years of Experience and Turnover: No\n"
        "MSE Purchase Preference: No\n"
        "Technical Manpower Required: Yes\n"
        "Network Video Recorder (NVR): ONVIF Profile S/G/T compliant.\n"
        "FORMAT 1: NON-BLACK LISTING & NON-DEBARMENT AFFIDAVIT (To be executed on ₹100 Non-Judicial Stamp Paper and Notarized)\n"
        "Spare parts availability for a minimum period of 5 years from commissioning.\n"
    )
    hallucinated_llm = {
        "_provider": "ollama",
        "_model": "qwen2.5:7b-instruct",
        "executive_summary": "Integrated security bid with an estimated value of ₹2,98,000.",
        "verdict_recommendation": "BID_RECOMMENDED",
        "fit_score": 0,
        "financials": {"estimated_value": "₹2,98,000", "emd_amount": "Nil / Exempt (Not Required)"},
    }
    mocked_boq = {
        "_model": "qwen2.5:7b-instruct",
        "scope_headline": "CCTV & Inverter Backup",
        "deliverable_items": [
            {"item_no": "1", "product": "Indoor IP Dome Camera", "description": "2MP Dome", "quantity": "N/A", "unit": "Nos", "category": "CCTV Cameras"},
            {"item_no": "2", "product": "Indoor IP Dome Camera", "description": "2MP Dome", "quantity": "As Fitted", "unit": "Nos", "category": "CCTV Cameras"},
            {"item_no": "3", "product": "Non-Black Listing & Non-Debarment Affidavit", "description": "Legal affidavit", "quantity": "1 Lot", "unit": "Set", "category": "AMC & Support"},
        ],
    }
    with patch.object(OllamaService, "is_enabled", return_value=True), \
         patch.object(OllamaService, "extract_structured_insights", return_value=hallucinated_llm), \
         patch.object(OllamaService, "extract_boq_and_deliverables", return_value=mocked_boq):
        res = TenderDeepAnalyzerService.analyze(
            text=sample_text,
            tender_id="GEM/2026/B/8387458",
            title="Integrated Security Surveillance",
            organisation="Department of Panchayati Raj",
        )

    assert res["core_stats"]["estimated_value"] == "Not Disclosed by Buyer"
    assert "2,98,000" not in res["overall_verdict"]["llm_summary"]
    assert res["six_pillars"]["corporate_certifications"]["onvif"]["profiles"] == ["Profile S", "Profile G", "Profile T"]
    assert res["six_pillars"]["workforce_criteria"]["manpower_mandated"] is True
    assert "5 years" not in res["six_pillars"]["legal_registration"]["presence_requirement"]
    assert not any("Gumasta" in a for a in res["overall_verdict"]["key_alerts"])
    assert res["total_boq_count"] == 1
    assert res["boq_items"][0]["product"] == "Indoor IP Dome Camera"
    assert not any("MANDATORY FOR EXEMPTION" in c["requirement_type"] for c in res["mandatory_documents_checklist"])
