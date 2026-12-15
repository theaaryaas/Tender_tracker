import httpx
import os
import re
import io
from typing import Dict, Any, List, Optional, Set
from urllib.parse import urlparse, parse_qs, unquote
from pypdf import PdfReader
from backend.core.config import settings

class PDFService:
    _EXCLUDED_LINK_MARKERS = (
        "gtc/pdfbydate",
        "downloadomppdfile",
        "/bidding/bid/bidsla/",
        "downloadcaapprovalqcbs",
    )

    @staticmethod
    def extract_linked_attachment_urls(pdf_bytes: bytes) -> List[Dict[str, str]]:
        """
        Extracts buyer-uploaded attachment links (Scope of Work, ATC, Technical Specs, BOQ, NDA)
        embedded inside a GeM Bid PDF via PyMuPDF URI link annotations.
        Excludes generic GeM boilerplate links (GTC, OM PPD, SLA templates).
        """
        if not pdf_bytes:
            return []
        try:
            import fitz
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        except Exception:
            return []

        found: List[Dict[str, str]] = []
        seen_urls: Set[str] = set()
        try:
            for page_idx, page in enumerate(doc):
                for link in page.get_links() or []:
                    uri = (link.get("uri") or "").strip()
                    if not uri or not uri.lower().startswith(("http://", "https://")):
                        continue
                    low_uri = uri.lower()
                    if any(excl in low_uri for excl in PDFService._EXCLUDED_LINK_MARKERS):
                        continue

                    is_buyer_doc = (
                        "/resources/upload_nas/" in low_uri
                        or "/downloadbuyerdoc/" in low_uri
                        or "filedownloadpath=" in low_uri
                        or low_uri.split("?", 1)[0].endswith((".pdf", ".xlsx", ".xls", ".csv"))
                    )
                    if not is_buyer_doc or uri in seen_urls:
                        continue
                    seen_urls.add(uri)

                    parsed = urlparse(uri)
                    qs = parse_qs(parsed.query)
                    if "fileDownloadPath" in qs and qs["fileDownloadPath"]:
                        fname = os.path.basename(unquote(qs["fileDownloadPath"][0]))
                    else:
                        fname = os.path.basename(unquote(parsed.path))
                    if not fname or "." not in fname:
                        fname = f"gem_attachment_p{page_idx + 1}.pdf"

                    anchor = ""
                    try:
                        if link.get("from"):
                            anchor = page.get_textbox(link["from"]).strip()
                    except Exception:
                        anchor = ""

                    found.append({
                        "url": uri,
                        "filename": fname,
                        "anchor": anchor,
                        "page": str(page_idx + 1),
                    })
        finally:
            try:
                doc.close()
            except Exception:
                pass
        return found

    @classmethod
    async def fetch_linked_attachments(
        cls,
        pdf_bytes: bytes,
        existing_filenames: Optional[Set[str]] = None,
        client: Optional[httpx.AsyncClient] = None,
        enable_vision_ocr: bool = True,
        max_files: int = 6,
    ) -> Dict[str, Any]:
        """
        Downloads embedded GeM Scope of Work / ATC / BOQ / NDA PDFs or spreadsheets
        linked inside a GeM Bid PDF and extracts their full text (including Vision OCR).
        """
        links = cls.extract_linked_attachment_urls(pdf_bytes)
        if not links:
            return {"documents_text": [], "boq_texts": [], "documents_meta": []}

        from backend.services.deep_analysis_service import TenderDeepAnalyzerService

        seen_names = {n.lower().strip() for n in (existing_filenames or set()) if n}
        close_client = False
        if client is None:
            client = httpx.AsyncClient(timeout=25.0, follow_redirects=True)
            close_client = True

        headers = {"User-Agent": settings.USER_AGENT, "Accept": "application/pdf,*/*"}
        documents_text: List[str] = []
        boq_texts: List[str] = []
        documents_meta: List[Dict[str, Any]] = []

        try:
            for entry in links[:max_files]:
                fname = entry["filename"]
                if fname.lower().strip() in seen_names:
                    continue
                try:
                    resp = await client.get(entry["url"], headers=headers)
                    if resp.status_code != 200 or not resp.content or len(resp.content) > 15 * 1024 * 1024:
                        continue
                    data = resp.content
                    low_name = fname.lower()
                    ctype = (resp.headers.get("content-type") or "").lower()

                    extracted = ""
                    is_excel = low_name.endswith((".xlsx", ".xls", ".csv")) or "spreadsheet" in ctype or "excel" in ctype
                    is_pdf = low_name.endswith(".pdf") or data[:5] == b"%PDF-" or "pdf" in ctype
                    if is_excel:
                        extracted = TenderDeepAnalyzerService.extract_text_from_excel_bytes(data, fname)
                        if extracted:
                            boq_texts.append(extracted)
                    elif is_pdf:
                        extracted = TenderDeepAnalyzerService.extract_text_from_pdf_bytes(
                            data, enable_vision_ocr=enable_vision_ocr
                        )
                    if not extracted or not extracted.strip():
                        continue

                    seen_names.add(fname.lower().strip())
                    documents_text.append(f"=== DOCUMENT: {fname} ===\n{extracted.strip()}")
                    documents_meta.append({
                        "name": fname,
                        "title": "Linked BOQ / Schedule" if is_excel else "Linked GeM SoW / ATC Document",
                        "category": "Uploaded BOQ / Excel" if is_excel else "Linked GeM Annexure",
                        "size": f"{round(len(data) / 1024, 1)} KB",
                        "url": entry["url"],
                    })
                except Exception:
                    continue
        finally:
            if close_client:
                await client.aclose()

        return {
            "documents_text": documents_text,
            "boq_texts": boq_texts,
            "documents_meta": documents_meta,
        }

    @staticmethod
    async def extract_clauses_from_url(
        pdf_url: str,
        client: Optional[httpx.AsyncClient] = None,
        keyword: Optional[str] = None,
        tender_id: Optional[str] = None,
        tender_title: Optional[str] = None,
        fetch_linked_attachments: bool = False,
        enable_vision_ocr: bool = False,
    ) -> Dict[str, Any]:
        """
        Downloads a tender notice PDF or parses an HTML tender detail page.
        Returns structured commercial, financial, and technical clauses.
        """
        result = {
            "estimated_value": "Not Disclosed by Buyer on GeM",
            "emd_amount": "Check tender PDF / ATC",
            "emd_exemption": "Verify MSME / Startup rules",
            "epbg_required": "Not Required",
            "turnover_required": "No Minimum Turnover Mandated",
            "bidder_turnover": None,
            "oem_turnover": None,
            "experience_required": "Relevant past project experience certificates required",
            "experience_years": None,
            "mse_relaxation": "Verify in ATC / Standard MSME rules",
            "startup_relaxation": "Verify in ATC / DPIIT certificate required",
            "scope_summary": "",
            "extracted_pdf_text": ""
        }

        if not pdf_url:
            return result

        try:
            close_client = False
            if client is None:
                client = httpx.AsyncClient(timeout=35.0, follow_redirects=True)
                close_client = True

            is_gepnic = any(dom in pdf_url for dom in ("etenders.gov.in", "eprocure.gov.in", "nicgep", "/eprocure", "/nicgep"))

            headers = {
                "User-Agent": settings.USER_AGENT,
                "Accept": "application/pdf,*/*"
            }
            try:
                response = await client.get(pdf_url, headers=headers)
            except Exception as net_err:
                if is_gepnic:
                    from backend.services.html_extractor_service import HTMLExtractorService
                    html_data = await HTMLExtractorService.extract_from_url(
                        pdf_url,
                        keyword=keyword,
                        tender_id=tender_id,
                        tender_title=tender_title,
                        client=client
                    )
                    for k, v in html_data.items():
                        if v:
                            result[k] = v
                    return result
                result["scope_summary"] = f"Could not retrieve document ({net_err})"
                return result

            if response.status_code != 200 or len(response.content) < 100:
                if is_gepnic:
                    from backend.services.html_extractor_service import HTMLExtractorService
                    html_data = await HTMLExtractorService.extract_from_url(
                        pdf_url,
                        keyword=keyword,
                        tender_id=tender_id,
                        tender_title=tender_title,
                        client=client
                    )
                    for k, v in html_data.items():
                        if v:
                            result[k] = v
                    return result
                result["scope_summary"] = f"Could not retrieve document (HTTP {response.status_code})"
                return result

            # If response is HTML web page (e.g. CPPP / GePNIC portal details), parse with HTMLExtractorService
            content_type = response.headers.get("content-type", "").lower()
            is_html = (
                is_gepnic
                or "text/html" in content_type 
                or response.content.strip().startswith(b"<!DOCTYPE") 
                or response.content.strip().startswith(b"<html")
                or b"<table" in response.content[:1024].lower()
                or b"stale session" in response.content[:2048].lower()
            )

            if is_html:
                from backend.services.html_extractor_service import HTMLExtractorService
                if "stale session" in response.text.lower() or len(response.text) < 2000 or is_gepnic:
                    html_data = await HTMLExtractorService.extract_from_url(
                        pdf_url,
                        keyword=keyword,
                        tender_id=tender_id,
                        tender_title=tender_title,
                        client=client
                    )
                else:
                    html_data = HTMLExtractorService.parse_html_content(response.text, base_url=str(response.url))

                for k, v in html_data.items():
                    if v:
                        result[k] = v
                return result

            # Parse PDF bytes (use shared PyMuPDF/pdfplumber + OCR extractor for scanned/mixed PDFs)
            from backend.services.deep_analysis_service import TenderDeepAnalyzerService

            extracted_full = TenderDeepAnalyzerService.extract_text_from_pdf_bytes(
                response.content, enable_vision_ocr=enable_vision_ocr
            )
            if extracted_full and not extracted_full.startswith("Error extracting text from PDF:"):
                pages_text = [extracted_full]
                num_pages = max(1, extracted_full.count("--- [PAGE "))
                full_text = extracted_full
            else:
                reader = PdfReader(io.BytesIO(response.content))
                num_pages = len(reader.pages)
                pages_text = [(reader.pages[i].extract_text() or "") for i in range(num_pages)]
                full_text = "\n".join(pages_text)

            if not full_text.strip():
                result["scope_summary"] = "PDF document contains scanned images without readable text."
                return result

            # Clean readable text for user inspection in UI drawer
            page_blocks = []
            for i, p in enumerate(pages_text):
                clean_p = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', p.strip())
                if clean_p.strip():
                    if len(pages_text) == 1 and "--- [PAGE " in clean_p:
                        page_blocks.append(clean_p.strip())
                    else:
                        page_blocks.append(f"\n--- [PAGE {i+1} OF {num_pages}] ---\n" + clean_p.strip())

            clean_t = "\n\n".join(page_blocks)
            clean_t = re.sub(r'Turnover\s+of\s+the\s+bidder\s*\(For\s+the\s+last\s+3:?\s*Financial\s+Years\)', 'Turnover of the bidder (For 3 Years)', clean_t, flags=re.I)
            clean_t = re.sub(r'MSE\s+Relaxation\s+for\s+Years\s+Of\s+Experience:?\s+and\s+Turnover:?\s+Yes', 'MSE Relaxation for Years of Experience and Turnover: Yes', clean_t, flags=re.I)
            clean_t = re.sub(r'Startup\s+Relaxation\s+for\s+Years\s+Of:?\s+Experience\s+and\s+Turnover:?\s+Yes', 'Startup Relaxation for Years of Experience and Turnover: Yes', clean_t, flags=re.I)

            valid_words = {'to', 'in', 'of', 'on', 'at', 'by', 'no', 'as', 'is', 'or', 'if', 'an', 'we', 'do', 'up', 'us', 'rs', 're'}
            filtered_lines = []
            for line in clean_t.split('\n'):
                l = re.sub(r'^[\s/:\-]+|[\s/:\-]+$', '', line).strip()
                if not l:
                    continue
                # Drop isolated icon font glyphs / table bullets (E, F, H, I, J, L, P, FJ, X, Y, a, c, e)
                if len(l) <= 2 and l.lower() not in valid_words and not l.isdigit():
                    continue
                if re.match(r'^[^\w\s]+$', l) and not l.startswith('---'):
                    continue
                if filtered_lines and filtered_lines[-1].lower() == l.lower():
                    continue
                filtered_lines.append(l)

            # Strip leading Bid / Details / table debris
            while filtered_lines and filtered_lines[0].lower() in ('bid', 'details', 'bid details', 'bid document', 'document'):
                filtered_lines.pop(0)

            # Merge broken lines and pair key headers with values
            formatted_lines = ['=== OFFICIAL GeM BID DETAILS & SPECIFICATIONS ===\n']
            key_headers = [
                'Bid End Date/Time', 'Bid Opening Date/Time', 'Bid Offer Validity',
                'Ministry/State Name', 'Department Name', 'Organisation Name', 'Office Name',
                'Total Quantity', 'Item Category', 'Minimum Average Annual Turnover of the bidder',
                'OEM Average Turnover', 'Years of Past Experience Required',
                'Turnover eligibility criteria', 'MSE Relaxation', 'Startup Relaxation',
                'Primary product category', 'Type of Bid', 'Evaluation Method', 'RA Qualification Rule',
                'Advisory Bank', 'ePBG Percentage', 'EMD Amount', 'Beneficiary',
                'Buyer Email id', 'HOD Email id', 'Email id', 'Contact Email'
            ]

            idx = 0
            while idx < len(filtered_lines):
                line = filtered_lines[idx]
                matched_kh = None
                for kh in key_headers:
                    if line.lower().startswith(kh.lower()):
                        matched_kh = kh
                        break
                
                if matched_kh and idx + 1 < len(filtered_lines):
                    val = filtered_lines[idx + 1]
                    is_other_kh = any(val.lower().startswith(kh.lower()) for kh in key_headers)
                    if not is_other_kh and len(val) < 180:
                        formatted_lines.append(f"{line}: {val}")
                        idx += 2
                        continue
                formatted_lines.append(line)
                idx += 1

            # Store the complete multi-page document text layer across all pages
            base_doc_text = "\n".join(formatted_lines)
            if fetch_linked_attachments:
                linked = await PDFService.fetch_linked_attachments(
                    response.content,
                    client=client,
                    enable_vision_ocr=enable_vision_ocr,
                )
                if linked.get("documents_text"):
                    base_doc_text = base_doc_text + "\n\n" + "\n\n".join(linked["documents_text"])
                if linked.get("documents_meta"):
                    result["linked_documents"] = linked["documents_meta"]
                if linked.get("boq_texts"):
                    result["linked_boq_text"] = "\n\n".join(linked["boq_texts"])
            result["extracted_pdf_text"] = base_doc_text

            # 1. EMD Amount & Exemption Parsing (Schedule-wise & general)
            emd_schedules = re.findall(r"Schedule\s+(\d+)[\s\S]*?EMD\s+Amount\s*(?:\(In\s*INR\))?\s*[:\-]?\s*([0-9]+)", full_text, re.I)
            if emd_schedules:
                seen_scheds = {}
                for s_num, s_amt in emd_schedules:
                    n = int(s_num)
                    if n not in seen_scheds:
                        seen_scheds[n] = int(s_amt)
                total_emd = sum(seen_scheds.values())
                result["emd_amount"] = f"₹ {total_emd:,} ({len(seen_scheds)} Schedules)"
                result["emd_exemption"] = "Exemption granted for registered MSE Manufacturers & DPIIT Startups"
            else:
                amt_match = None
                emd_section = re.search(r"/(?:EMD Detail|ईएमड[\s\S]*?ववरण)[\s\S]{1,150}?(?:आवPयकता|Required)[\s\S]{1,40}?(No|Yes)", full_text, re.I)
                if emd_section:
                    val = emd_section.group(1).strip().capitalize()
                    if val == "No":
                        result["emd_amount"] = "Nil / Not Required"
                        result["emd_exemption"] = "EMD is not required for this bid"
                    else:
                        amt_match = re.search(r"EMD\s+Amount[\s\S]{1,60}?(?:INR|Rs\.?|₹)?\s*([0-9,]+(?:\.\d{2})?)", full_text, re.I)
                        if amt_match and amt_match.group(1).replace(",", "") not in ("0", "00"):
                            result["emd_amount"] = f"₹ {amt_match.group(1).strip()}"
                            result["emd_exemption"] = "EMD mandatory (Verify MSME / Startup exemption in ATC)"
                        else:
                            result["emd_amount"] = "Required (See ATC for Amount)"
                else:
                    amt_match = re.search(r"EMD\s+(?:Amount|Required|Value)?\s*[:\-]?\s*(?:INR|Rs\.?|₹)?\s*([0-9,]+(?:\.\d{2})?)", full_text, re.I)
                    if amt_match and amt_match.group(1).replace(",", "") not in ("0", "00"):
                        result["emd_amount"] = f"₹ {amt_match.group(1).strip()}"

            # 2. ePBG / Performance Bank Guarantee
            epbg_pct = re.search(r"ePBG\s+Percentage\s*(?:\(%?\))?\s*[\r\n\s]*([0-9.]+)", full_text, re.I)
            epbg_section = re.search(r"/(?:ePBG Detail|ईपीबीजी[\s\S]*?ववरण)[\s\S]{1,150}?(?:आवPयकता|Required)[\s\S]{1,40}?(No|Yes)", full_text, re.I)
            if epbg_pct and float(epbg_pct.group(1)) > 0:
                result["epbg_required"] = f"Required ({epbg_pct.group(1)}%)"
            elif epbg_section:
                epbg_val = epbg_section.group(1).strip().capitalize()
                result["epbg_required"] = "Not Required" if epbg_val == "No" else "Required (Performance Security)"
            else:
                result["epbg_required"] = "Not Required"

            # 3. Startup & MSE Relaxations
            mse_match = re.search(r"MSE\s+Relaxation(?:\s+for\s+Years\s+of\s+Experience\s+and\s+Turnover)?[\s\S]{1,80}?\n\s*(Yes|No)", full_text, re.I)
            if mse_match:
                mse_val = mse_match.group(1).strip().capitalize()
                if mse_val == "Yes":
                    result["mse_relaxation"] = "Yes (Relaxation for Experience & Turnover)"
                else:
                    result["mse_relaxation"] = "No (No Relaxation for MSEs)"
            elif re.search(r"Purchase\s+preference\s+to\s+Micro\s+and\s+Small\s+Enterprises[\s\S]{1,60}?(Yes|No)", full_text, re.I):
                pref_m = re.search(r"Purchase\s+preference\s+to\s+Micro\s+and\s+Small\s+Enterprises[\s\S]{1,60}?(Yes|No)", full_text, re.I)
                if pref_m.group(1).strip().capitalize() == "Yes":
                    result["mse_relaxation"] = "Yes (MSE Purchase Preference applicable)"
                else:
                    result["mse_relaxation"] = "No (Purchase preference not applicable)"
            else:
                result["mse_relaxation"] = "Verify in ATC / Standard MSME rules"

            startup_match = re.search(r"Startup\s+Relaxation(?:\s+for\s+Years\s+of\s+Experience\s+and\s+Turnover)?[\s\S]{1,80}?\n\s*(Yes|No)", full_text, re.I)
            if startup_match:
                st_val = startup_match.group(1).strip().capitalize()
                if st_val == "Yes":
                    result["startup_relaxation"] = "Yes (Relaxation for Experience & Turnover)"
                else:
                    result["startup_relaxation"] = "No (No Relaxation for Startups)"
            else:
                result["startup_relaxation"] = "Verify in ATC / DPIIT certificate required"

            startup_rel = (startup_match and startup_match.group(1).lower() == "yes")
            mse_rel = (mse_match and mse_match.group(1).lower() == "yes")

            # 4. Turnover Requirement
            m_bidder = re.search(r"Minimum\s+Average\s+Annual\s+Turnover\s+of\s+the\s+bidder(?:\s*\([^)]*\))*\s*[:\-]?\s*\n\s*([0-9.]+\s*(?:Lakh|Crore|Cr|Lakhs)?(?:\s*\(s\))?)", full_text, re.I)
            m_oem = re.search(r"OEM\s+(?:Average\s+)?Turnover(?:\s*\([^)]*\))*\s*[:\-]?\s*\n\s*([0-9.]+\s*(?:Lakh|Crore|Cr|Lakhs)?(?:\s*\(s\))?)", full_text, re.I)

            if m_bidder or m_oem:
                to_parts = []
                if m_bidder:
                    result["bidder_turnover"] = m_bidder.group(1).strip()
                    to_parts.append(f"Bidder: ₹ {m_bidder.group(1).strip()}")
                if m_oem:
                    result["oem_turnover"] = m_oem.group(1).strip()
                    to_parts.append(f"OEM: ₹ {m_oem.group(1).strip()}")
                to_text = " | ".join(to_parts)
                if startup_rel or mse_rel:
                    to_text += " (Exempt/Relaxed for DPIIT Startups & MSEs)"
                result["turnover_required"] = to_text
            else:
                seller_docs_m = re.search(r"Document required\s+from seller[\s\S]{1,100}?\n\s*([^\n\r*]+)", full_text, re.I)
                seller_docs = seller_docs_m.group(1).strip() if seller_docs_m else ""
                if "Turnover" not in seller_docs and "टन%ओवर" not in seller_docs:
                    result["turnover_required"] = "No Minimum Turnover Mandated (Only Past Experience & OEM Auth required)"
                elif startup_rel or mse_rel:
                    result["turnover_required"] = "Exempt for DPIIT Startups / MSEs (Standard GeM Terms)"
                else:
                    turnover_explicit = re.search(r"(?:Annual|Bidder)\s+Turnover\s*[:\-]?\s*(?:INR|Rs\.?|₹)\s*([0-9,.]+\s*(?:Lakh|Crore|Cr|Lakhs))", full_text, re.I)
                    if turnover_explicit:
                        result["turnover_required"] = f"₹ {turnover_explicit.group(1).strip()}"
                    else:
                        result["turnover_required"] = "As per ATC / GeM Verified Turnover (No minimum cap published)"

            # 5. Estimated Tender Value & Order Criteria
            est_match = re.search(r"(?:Estimated\s+(?:Bid|Tender|Contract)?\s*Value|Total\s+Estimated\s+Value)\s*[:\-]?\s*(?:INR|Rs\.?|₹)?\s*([0-9,.]+\s*(?:Lakh|Crore|Cr|Lakhs)?)", full_text, re.I)
            if est_match:
                result["estimated_value"] = f"₹ {est_match.group(1).strip()}"
            else:
                # Check 3-order formula (1 order of 80%, 2 of 50%, 3 of 40%)
                m1 = re.search(r"One\s+(?:same\s*/\s*similar|similar)?[^\n\r]*?valuing not less than[^\d]*?Rs\.?\s*([0-9, ]+)", full_text, re.I)
                m2 = re.search(r"Two\s+(?:same\s*/\s*similar|similar)?[^\n\r]*?valuing not less than[^\d]*?Rs\.?\s*([0-9, ]+)", full_text, re.I)
                m3 = re.search(r"Three\s+(?:same\s*/\s*similar|similar)?[^\n\r]*?valuing not less than[^\d]*?Rs\.?\s*([0-9, ]+)", full_text, re.I)

                if m1 and m2 and m3:
                    o1 = m1.group(1).strip()
                    o2 = m2.group(1).strip()
                    o3 = m3.group(1).strip()
                    try:
                        clean_num = float(re.sub(r"[^\d.]", "", o1))
                        est_calc = round((clean_num / 0.8) / 100000, 2)
                        result["estimated_value"] = f"~ ₹ {est_calc} Lakhs (Derived from 80% threshold)"
                    except Exception:
                        result["estimated_value"] = f"1 Order of ₹{o1} / 2 of ₹{o2} / 3 of ₹{o3}"

                    result["experience_required"] = (
                        f"Order thresholds: 1 order of ₹{o1} | 2 orders of ₹{o2} | 3 orders of ₹{o3}."
                    )

            # 4. Startup / MSME Relaxation & Exemption
            if re.search(r"For Startups party need to submit DPIIT certificate to get exemption", full_text, re.I):
                if result["experience_required"] != "Check tender PDF / ATC":
                    result["experience_required"] += " (DPIIT Startups exempt with PoC / relevant PO)"
                else:
                    result["experience_required"] = "DPIIT Startups exempt with PoC / relevant PO"
                    # Check total quantity
                    m_qty = re.search(r"Total\s+Quantity\s*\n\s*([0-9,]+)", full_text, re.I)
                    if m_qty:
                        result["estimated_value"] = f"Qty: {m_qty.group(1).strip()} Units (Buyer unquoted)"

            if "Startup Relaxation for Years of Experience and Turnover\nYes" in full_text:
                result["emd_exemption"] = "Startups / MSME Exempted from Prior Turnover & Experience"

            # 5. Specific Experience Criteria
            if "Check tender PDF" in result["experience_required"]:
                spec_exp = re.search(r"Experience Criteria[\s\S]{1,40}?(Successfully supplied[^\n\r]{20,250})", full_text, re.I)
                if spec_exp:
                    result["experience_required"] = spec_exp.group(1).strip()
            # 6. Past Experience Criteria (Years or Thresholds)
            if "Order thresholds" not in result["experience_required"]:
                m_exp = re.search(r"Years\s+of\s+Past\s+Experience\s+Required[\s\S]{1,80}?\n\s*(\d+\s*Years?(?:\s*\(s\))?)", full_text, re.I)
                if m_exp:
                    result["experience_years"] = m_exp.group(1).strip()
                    result["experience_required"] = f"Minimum {m_exp.group(1).strip()} past experience in similar domain required."
                else:
                    exp_years = re.search(r"(?:Years\s+of\s+)?Past\s+Experience\s+Required\s*[:\-]?\s*(\d+\s*Years?)", full_text, re.I)
                    if exp_years:
                        result["experience_years"] = exp_years.group(1).strip()
                        result["experience_required"] = f"Minimum {exp_years.group(1).strip()} past experience required."
                    spec_exp = re.search(r"Experience Criteria[\s\S]{1,40}?(Successfully supplied[^\n\r]{20,250})", full_text, re.I)
                    if spec_exp:
                        result["experience_required"] = spec_exp.group(1).strip()
                    else:
                        result["experience_required"] = "Relevant past project experience certificates & OEM authorization required."

            # Startup / MSME Relaxation Note for Experience
            if re.search(r"For Startups party need to submit DPIIT certificate to get exemption", full_text, re.I):
                result["experience_required"] += " (DPIIT Startups exempt with PoC / relevant PO)"
            elif startup_rel:
                result["experience_required"] += " (Exempted for DPIIT Recognized Startups)"

            # 7. Scope Summary / Item Category (Capture clean equipment list without clause or Hindi bleed)
            scope_cat = re.search(
                r"(?:/|\b)Item\s+Category\s*[:\-]?\s*\n?\s*([\s\S]{5,2500}?)(?=\n\s*(?:Bid\s+Number|Bid\s+Document|Total\s+Quantity|Minimum\s+Average|Years\s+of\s+Past|Contract\s+Period|Past\s+Experience|MSE\s+Relaxation|Startup\s+Relaxation|Document\s+required|Estimated\s+Bid|BOQ\s+Title|GeMARPTS|\d+\s*/\s*\d+|Turnover|Relaxation|[\u0900-\u097F]|[\x00-\x08\x0B\x0C\x0E-\x1F]|\Z))",
                full_text,
                re.I
            )
            raw_scope = ""
            if scope_cat:
                raw_scope = scope_cat.group(1).strip()
            else:
                scope_alt = re.search(r"(?:Scope\s+of\s+Work|Brief\s+Description)[:\-]?\s*([^\n\r]{10,250})", full_text, re.I)
                if scope_alt:
                    raw_scope = scope_alt.group(1).strip()

            if raw_scope:
                s = raw_scope
                s = re.split(r'[\u0900-\u097F]', s)[0]
                s = re.split(r'[\x00-\x08\x0B\x0C\x0E-\x1F]', s)[0]
                s = re.split(r'(?i)(?:/|\b)(?:Minimum\s+Average|Turnover|Experience|Relaxation|Past\s+Performance|GeMARPTS)', s)[0]
                s = re.sub(r'(?i)\s*\(\s*Q\s*\d+\s*\)', '', s)
                cleaned_cat = re.sub(r'[\s\n\r]+', ' ', s).strip(" :,-;")
                result["scope_summary"] = cleaned_cat

        except Exception as e:
            result["scope_summary"] = f"Extraction note: {str(e)[:100]}"

        return result
