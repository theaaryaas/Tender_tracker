import base64
import hashlib
import json
import logging
import re
import time
from typing import Any, Dict, List, Optional

try:
    import httpx
except ImportError:  # pragma: no cover - local minimal env fallback
    httpx = None

from backend.core.config import settings

logger = logging.getLogger(__name__)

# GeM standard boilerplate boundaries that add thousands of noisy tokens without tender-specific rules.
_GEM_DISCLAIMER_RE = re.compile(
    r"(?:अस्वीकरण\s*/?\s*Disclaimer|The Additional Terms and Conditions \(ATC\) have been incorporated by the Buyer).*?"
    r"(?:would not be allowed to open bids if he fails to reply to such representations\.)",
    re.DOTALL | re.IGNORECASE,
)

_GEM_LABOUR_BOILERPLATE_RE = re.compile(
    r"All GeM Sellers/Service Providers shall ensure full compliance with all applicable labour laws.*?"
    r"(?:appropriate action in accordance with the contract and applicable law\.|until their complete substitution\.)",
    re.DOTALL | re.IGNORECASE,
)

_HIGH_SIGNAL_KEYWORDS = (
    "eligibility", "turnover", "experience", "past performance", "emd", "earnest money",
    "epbg", "performance security", "relaxation", "exemption", "mse", "msme", "startup",
    "make in india", "mii", "local supplier", "office", "service centre", "service center",
    "site visit", "site inspection", "pre-bid", "pre bid", "maf", "oem authorization",
    "stqc", "bis", "is 13252", "chinese", "indian origin", "scope of work", "bill of quantities", "boq",
    "bill of material", "bom", "specification", "technical specification", "functional requirement",
    "software", "license", "licence", "subscription", "named user", "module", "integration", "api",
    "architecture", "deployment", "consumable", "manpower", "resident engineer", "technician", "solvency", "black list",
    "blacklist", "gst", "itr", "audited", "iso", "qcbs", "penalty", "payment",
    "police verification", "sap", "gstr", "air-gap", "air gap", "nda", "non-disclosure",
    "confidentiality", "database", "developer", "qa engineer", "project manager",
    "document required", "upload", "enclosure", "checklist", "check list", "annexure", "schedule",
    "milestone", "training", "sla", "malicious", "escalation", "labour", "end user certificate", "euc", "timeline",
    "warranty", "amc", "compliance report", "signed and stamped",
    "khadc", "trade licence", "trade license", "datasheet", "ik10", "ip66", "ip67", "nema",
    "spares", "24 hours", "consignee", "address", "details of cctv", "site 1", "site 2", "site 3",
    "अतिरिक्त", "अनिवार्य", "शर्तें", "सर्टिफिकेट", "अनुभव", "स्थानीय",
)

_ANALYSIS_SCHEMA_PROMPT = """You are a senior Indian GeM & government tender analyst for Bitvivid Solutions Pvt. Ltd. (IT, CCTV surveillance, networking, and software development company).

Analyze the provided tender document excerpts and the Verified GeM Header Facts. Extract ONLY facts explicitly written in the tender text. Do NOT copy placeholder text, do NOT invent requirements, and do NOT include items that are absent from this tender. If something is absent, return null, false, or [].

CRITICAL RULES:
1. Never assume MSE Turnover Relaxation unless "MSE Relaxation for Turnover" explicitly says Yes. If only Years of Experience is relaxed for MSE, turnover is NOT relaxed.
2. Bitvivid Solutions Pvt. Ltd. is an MSE. Whenever MSE Experience Relaxation, MSE Turnover Relaxation, MSE EMD Exemption, or MSE Purchase Preference (L1+15%) is granted, treat it as a POSITIVE advantage for fit_score and verdict_recommendation (do NOT mark MSE relaxations as negative traps).
3. For local_office.location and site_visit.venue / pre_bid_meeting.venue, ALWAYS report the actual physical City/State/Address (or Consignee Address / Place of Tender), NEVER a ministry or department name.
4. Note that an optional scheduled pre-bid date ("if required") is NOT a mandatory blocker — set mandatory=false unless attendance is explicitly required.
5. Never put QCBS evaluation/scoring marks (e.g. "20 points", "30 marks") into hardware_and_scope_items. Only list real supply/AMC/software deliverables found in the Scope/BOQ.
6. Only include a document in documents_to_collect or documents_to_prepare if that specific requirement or clause actually appears in THIS tender. Never add generic GeM slot names ("Additional Doc 1/2/3/4", "Certificate (Requested in ATC)").
7. Check BOTH the Main GeM PDF (Page 1 "Document required from seller" and Buyer Added ATC) AND all attached/linked ATC, Scope of Work, or NDA documents when extracting documents_to_collect, documents_to_prepare, local_office, pre_bid_meeting, site_visit, and scope_summary.
8. NEVER copy placeholder values. If EMD Required is "No" for all bidders and MSE Relaxation is "No", set relaxations.emd_exempt_mse=false.

Return STRICT JSON matching this exact schema:
{
  "executive_summary": "2-3 sentence summary strictly grounded in this tender (scope, buyer/consignee location, value if disclosed, eligibility, key traps)",
  "verdict_recommendation": "BID_RECOMMENDED | CONDITIONAL_BID | HIGH_RISK_BLOCKER",
  "fit_score": "integer 0-100 matching verdict_recommendation",
  "verdict_title": "short decision headline",
  "consignee_address": "exact consignee city/state/address from the bid document or null",
  "financials": {
    "estimated_value": "exact INR amount ONLY if explicitly written in text, else null",
    "emd_amount": "exact INR amount or 'Nil / Exempt (Not Required)' ONLY if written in text, else null",
    "epbg_summary": "exact ePBG percentage and duration ONLY if written in text, else null"
  },
  "conflicts_and_traps": ["Only real contradictions/traps explicitly found in THIS tender, else []"],
  "site_visit": {
    "required": false,
    "proof_required": false,
    "venue": "exact site visit / consignee address or null",
    "details": "exact requirement or null"
  },
  "pre_bid_meeting": {
    "mandatory": false,
    "date": "date/time or null",
    "venue": "exact pre-bid venue/address or null",
    "details": "details or null"
  },
  "local_office": {
    "required": false,
    "location": "actual City/District/State from consignee address or ATC (never Ministry name), or null",
    "carry_in_only_exception": false,
    "source_quote": "short verbatim clause mentioning the office/service centre & required licence/proof, or null",
    "details": "exact office/service-centre proof/licence rule or null"
  },
  "maf_oem": {
    "required": false,
    "conditional": false,
    "details": "exact OEM authorization rule in this tender or null"
  },
  "stqc_bis": {
    "stqc_required": false,
    "bis_required": false,
    "details": "exact STQC / BIS / CE / FCC / IP66 / datasheet rule in this tender or null"
  },
  "certifications": {
    "iso_9001": false,
    "iso_27001": false,
    "iso_20000_1": false,
    "cmmi_level": null,
    "other": ["any product/company certs explicitly required in this tender, else []"]
  },
  "turnover_requirement": {
    "amount_display": "exact turnover threshold stated in this tender, or null if not stipulated",
    "each_year_mandatory": false,
    "net_worth_required": false,
    "details": "exact turnover clause or relaxation stated in this tender, or null"
  },
  "experience_requirement": {
    "years_required": "exact years required or null",
    "summary": "exact experience rule from this tender",
    "eligible_clients": "eligible clients stated in this tender or null",
    "submission_proof": "exact proof required or null",
    "exclusions": "explicit exclusions stated in this tender or null"
  },
  "workforce_requirement": {
    "mandated": false,
    "title": "short workforce mandate title or null",
    "roles": ["only mandated named roles explicitly stated in this tender, else []"],
    "security_vetting": "exact security vetting stated in this tender or null",
    "summary": "concise workforce/resident engineer rule or null"
  },
  "relaxations": {
    "emd_exempt_mse": null,
    "mse_turnover_relaxation": "exact MSE turnover rule or null",
    "mse_experience_relaxation": "exact MSE experience rule or null",
    "startup_relaxation": "exact startup rule or null"
  },
  "scope_summary": "concise technical scope summary strictly from this tender",
  "documents_to_collect": ["<only external certificates/licences/proofs explicitly required by this tender>"],
  "documents_to_prepare": ["<only bidder undertakings/forms/post-award declarations explicitly required by this tender>"],
  "hardware_and_scope_items": ["<real equipment/consumables with quantities OR concrete deliverables explicitly listed in this tender>"]
}"""


_BOQ_EXTRACTION_PROMPT = """You are a technical tender BOM/BOQ & Scope extractor.

Extract ALL deliverables from the provided Scope of Work, Equipment Schedule, Technical Specification, or Software RFQ text:
- For **tabular hardware / CCTV / networking / AMC** tenders: extract EVERY item row across all sites (Site 1, Site 2, Site 3, etc.) with exact product name, specs, approved make/brand, numeric quantity, and unit.
- For **non-table / prose software / IT / licensing** tenders: extract EVERY concrete software module, software licence (perpetual / annual / named users / CALs), API or third-party integration (e.g. SAP / SSO / OCR), cloud/hosting component, training/UAT milestone, and AMC/SLA deliverable with clear scope/quantity (e.g. "1 Lot", "50 Users", "Annual", "Perpetual").

RULES:
1. Extract EVERY real item or software/licence deliverable — if a table lists 10, 24, or 43 numbered rows across Site 1 / Site 2 / Site 3, output EVERY single numbered row as its own object in deliverable_items. NEVER combine or merge multiple numbered items into one row, and NEVER collapse them into generic labels like "Software / Hardware / Consumables".
2. NEVER include QCBS evaluation criteria or scoring marks (e.g., "20 points", "30 marks"), GeM contract metadata parameters ("Minimum Floor Price", "Option Clause", "Type of Premises"), or legal affidavits / compliance declarations (MAF, MII, Land Border, Non-Blacklisting, Warranty Undertaking, Test Reports) as deliverable_items.
3. Return STRICT JSON:
{
  "scope_headline": "short accurate title for the work/AMC/supply/software scope",
  "scope_overview": "2-3 sentence summary of deliverables, material specs/software modules, sites, and AMC/warranty scope",
  "deliverable_items": [
    {
      "item_no": "1",
      "site_or_group": "Site 1 / General / Core Platform",
      "product": "exact equipment, software module, or licence name",
      "description": "technical specs, site, or functional deliverable details",
      "make": "brand / OEM / tech stack if specified else empty string",
      "quantity": "numeric string e.g. 7, or scope e.g. 50 Users / Annual / 1 Lot / As Fitted",
      "unit": "Nos / Mtr / Box / Set / Users / Licences / Year / Lot",
      "category": "pick ONE category name such as CCTV Cameras, Network Video Recorders (NVR), Surveillance Storage (HDD), Networking & PoE Switches, Cabling & Fiber Infrastructure, Power & UPS, Display Monitors, Racks & Enclosures, Software & Licenses, API & System Integration, Cloud & Hosting, AMC & Support, or Spares & Services"
    }
  ]
}"""


class OllamaService:
    """Client for local or containerized Ollama LLM inference with safe fallback."""

    _models_cache: List[str] = []
    _models_cache_ts: float = 0.0

    @classmethod
    def is_enabled(cls) -> bool:
        return bool(settings.OLLAMA_ENABLED and settings.OLLAMA_BASE_URL)

    @classmethod
    def get_available_models(cls, force_refresh: bool = False) -> List[str]:
        """Queries /api/tags (cached 60s) to discover installed local/server Ollama models."""
        if not cls.is_enabled():
            return []
        now = time.time()
        if not force_refresh and cls._models_cache and (now - cls._models_cache_ts) < 60.0:
            return list(cls._models_cache)

        url = settings.OLLAMA_BASE_URL.rstrip("/") + "/api/tags"
        try:
            if httpx is not None:
                with httpx.Client(timeout=httpx.Timeout(3.0, connect=2.0)) as client:
                    resp = client.get(url)
                    resp.raise_for_status()
                    data = resp.json()
            else:  # pragma: no cover
                import urllib.request
                with urllib.request.urlopen(url, timeout=3.0) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            names = [m.get("name") for m in (data.get("models") or []) if m.get("name")]
            cls._models_cache = names
            cls._models_cache_ts = now
            return names
        except Exception:
            return list(cls._models_cache)

    @classmethod
    def resolve_text_model(cls) -> str:
        """Selects OLLAMA_MODEL from .env/env if installed, else best installed Qwen/Llama text model."""
        installed = cls.get_available_models()
        preferred = (settings.OLLAMA_MODEL or "").strip()
        if not installed:
            return preferred or "qwen2.5:7b-instruct"
        if preferred and preferred in installed:
            return preferred
        for candidate in (
            "qwen2.5:14b", "qwen2.5:7b-instruct", "qwen2.5:7b",
            "qwen3:14b", "qwen3:8b", "qwen3:4b", "llama3.1:8b",
        ):
            if candidate in installed:
                return candidate
        for name in installed:
            low = name.lower()
            if "-vl" not in low and "vision" not in low and "135m" not in low and ":cloud" not in low:
                return name
        return preferred or installed[0]

    @classmethod
    def resolve_vision_model(cls) -> Optional[str]:
        """Selects OLLAMA_VISION_MODEL from .env/env or any installed Vision-Language model, else None."""
        installed = cls.get_available_models()
        if not installed:
            return None
        preferred = (getattr(settings, "OLLAMA_VISION_MODEL", "") or "").strip()
        if preferred and preferred in installed:
            return preferred
        for candidate in ("qwen3-vl:4b", "qwen3-vl:8b", "qwen2.5vl:7b", "qwen2.5vl:3b", "llama3.2-vision", "minicpm-v"):
            if candidate in installed:
                return candidate
        for name in installed:
            low = name.lower()
            if "-vl" in low or "vision" in low:
                return name
        return None

    @classmethod
    def clean_tender_text_for_llm(cls, text: str) -> str:
        """Strips boilerplate GeM disclaimer/labour walls, deduplicates uploaded blocks, and collapses whitespace."""
        if not text:
            return ""
        # Deduplicate repeated === DOCUMENT: <name> === sections by header AND normalized body hash
        # (catches identical PDFs attached under multiple filenames like 1797061883.pdf & 1797061887.pdf)
        doc_parts = re.split(r"(?==== DOCUMENT: )", text)
        if len(doc_parts) > 1:
            seen_docs = set()
            seen_body_hashes = set()
            unique_parts = []
            for part in doc_parts:
                lines = part.splitlines()
                first_line = lines[0].strip() if lines else ""
                if first_line.startswith("=== DOCUMENT:"):
                    if first_line in seen_docs:
                        continue
                    body_norm = re.sub(r"\s+", " ", "\n".join(lines[1:])).strip().lower()
                    body_hash = hashlib.sha1(body_norm.encode("utf-8", "ignore")).hexdigest() if len(body_norm) > 120 else ""
                    if body_hash and body_hash in seen_body_hashes:
                        continue
                    seen_docs.add(first_line)
                    if body_hash:
                        seen_body_hashes.add(body_hash)
                unique_parts.append(part)
            text = "\n".join(unique_parts)

        cleaned = _GEM_DISCLAIMER_RE.sub(
            "\n[GeM Standard Disclaimer Block Omitted]\n", text
        )
        cleaned = _GEM_LABOUR_BOILERPLATE_RE.sub(
            "\n[GeM Standard Labour Law Clauses Omitted]\n", cleaned
        )
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()

    @classmethod
    def _split_tender_documents(cls, cleaned_text: str) -> tuple[str, List[str]]:
        """
        Separates Main GeM Bid text from supplementary attached/linked documents (ATC, SoW, BOQ, NDA),
        automatically dropping duplicate uploaded GeM-Bidding-*.pdf copies when Main GeM pages already exist.
        """
        doc_splits = re.split(r"(?==== DOCUMENT: )", cleaned_text)
        base_gem = (doc_splits[0] or "").strip() if doc_splits else cleaned_text.strip()
        uploaded_blocks = [d.strip() for d in doc_splits[1:] if d.strip()]

        has_base_gem = len(base_gem) > 1200 and (
            "official gem bid details" in base_gem.lower()
            or "bid end date/time" in base_gem.lower()
            or "bid number:" in base_gem.lower()
        )

        supplementary: List[str] = []
        fallback_gem_blocks: List[str] = []
        for blk in uploaded_blocks:
            first_line = blk.splitlines()[0].lower() if blk.splitlines() else ""
            is_gem_copy = bool(re.search(r"gem[-_\s]*bidding|bid[-_\s]*document", first_line))
            if has_base_gem and is_gem_copy:
                # Duplicate of the already-synced GeM bid PDF; omit so ATC/SoW/BOQ never get truncated
                continue
            if not has_base_gem and is_gem_copy and not base_gem:
                fallback_gem_blocks.append(blk)
            else:
                supplementary.append(blk)

        main_gem = base_gem
        if not main_gem and fallback_gem_blocks:
            main_gem = fallback_gem_blocks[0]
            supplementary.extend(fallback_gem_blocks[1:])
        return main_gem, supplementary

    @classmethod
    def build_focused_context(cls, text: str, max_chars: Optional[int] = None) -> str:
        """
        Builds a token-bounded context balancing Main GeM Header/Buyer ATC pages with ALL
        supplementary ATC/SoW/BOQ/Vision-OCR documents proportionally so none are starved.
        """
        limit = max_chars or settings.OLLAMA_MAX_CHARS
        cleaned = cls.clean_tender_text_for_llm(text)
        if len(cleaned) <= limit:
            return cleaned

        main_gem, supplementary_docs = cls._split_tender_documents(cleaned)
        if supplementary_docs:
            supp_budget = int(limit * 0.58)
            total_supp = sum(len(d) for d in supplementary_docs)
            if total_supp <= supp_budget:
                uploaded_joined = "\n\n".join(supplementary_docs)
            else:
                # Proportional allocation per supplementary doc with a fair floor so small BOQs survive intact
                per_doc_floor = min(3500, supp_budget // max(1, len(supplementary_docs)))
                allocated_parts: List[str] = []
                remaining = supp_budget
                # Keep shorter docs (e.g., 1-page BOQ scans / ATC sheets) 100% first, then divide remaining
                ordered = sorted(range(len(supplementary_docs)), key=lambda i: len(supplementary_docs[i]))
                doc_slices: Dict[int, str] = {}
                for pos, idx in enumerate(ordered):
                    docs_left = len(ordered) - pos
                    fair_share = max(per_doc_floor, remaining // max(1, docs_left))
                    doc_txt = supplementary_docs[idx]
                    take = min(len(doc_txt), fair_share, remaining)
                    if take > 0:
                        doc_slices[idx] = doc_txt[:take]
                        remaining -= take
                allocated_parts = [doc_slices[i] for i in range(len(supplementary_docs)) if i in doc_slices]
                uploaded_joined = "\n\n".join(allocated_parts)

            rem_budget = max(1000, limit - len(uploaded_joined) - 120)
            gem_head = int(rem_budget * 0.55)
            gem_tail = rem_budget - gem_head
            gem_part = cls._score_paragraphs(main_gem[:gem_head], main_gem[gem_head:], gem_tail)
            return f"{gem_part}\n\n[... Attached / Uploaded Scope, ATC & BOQ Documents ...]\n\n{uploaded_joined}"

        head_budget = int(limit * 0.45)
        tail_budget = limit - head_budget - 100
        return cls._score_paragraphs(cleaned[:head_budget], cleaned[head_budget:], tail_budget)

    @classmethod
    def _score_paragraphs(cls, head: str, remainder: str, tail_budget: int) -> str:
        if tail_budget <= 0 or not remainder:
            return head
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", remainder) if p.strip()]
        scored: List[tuple[int, int, str]] = []
        for idx, para in enumerate(paragraphs):
            lower_p = para.lower()
            hits = sum(1 for kw in _HIGH_SIGNAL_KEYWORDS if kw in lower_p)
            if hits > 0:
                scored.append((hits, idx, para))

        scored.sort(key=lambda x: (-x[0], x[1]))
        selected: List[tuple[int, str]] = []
        used = 0
        for _, idx, para in scored:
            if used + len(para) + 2 > tail_budget:
                continue
            selected.append((idx, para))
            used += len(para) + 2

        selected.sort(key=lambda x: x[0])
        middle = "\n\n".join(p for _, p in selected)
        if not middle:
            middle = remainder[:tail_budget]

        return f"{head}\n\n[... High-Signal Excerpts From Remaining Pages ...]\n\n{middle}"

    @classmethod
    def _post_chat(
        cls,
        messages: List[Dict[str, Any]],
        json_mode: bool = False,
        timeout: Optional[float] = None,
        model_override: Optional[str] = None,
        num_ctx: int = 8192,
        think: Optional[bool] = None,
    ) -> Optional[str]:
        """Executes a synchronous Ollama /api/chat request; returns content or None."""
        if not cls.is_enabled():
            return None

        chosen_model = model_override or cls.resolve_text_model()
        url = settings.OLLAMA_BASE_URL.rstrip("/") + "/api/chat"
        payload: Dict[str, Any] = {
            "model": chosen_model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": 0,
                "num_ctx": num_ctx,
            },
        }
        if think is not None:
            payload["think"] = think
        if json_mode:
            payload["format"] = "json"

        req_timeout = timeout or settings.OLLAMA_TIMEOUT_SECONDS
        try:
            if httpx is not None:
                client_timeout = httpx.Timeout(req_timeout, connect=3.0)
                with httpx.Client(timeout=client_timeout) as client:
                    resp = client.post(url, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
            else:  # pragma: no cover - fallback when httpx is absent
                import urllib.request

                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))

            return (data.get("message") or {}).get("content")
        except Exception as exc:
            logger.warning("Ollama chat request failed (%s, model=%s): %s", url, chosen_model, exc)
            return None

    @classmethod
    def ocr_page_image_with_vision(
        cls,
        image_bytes: bytes,
        page_num: int = 1,
        compact: bool = False,
        timeout: Optional[float] = None,
    ) -> Optional[str]:
        """Transcribes a scanned PDF page or stripe image into clean Markdown text & tables using Ollama Vision."""
        if not cls.is_enabled() or not image_bytes:
            return None
        vision_model = cls.resolve_vision_model()
        if not vision_model:
            return None

        b64 = base64.b64encode(image_bytes).decode("ascii")
        is_qwen3 = "qwen3" in vision_model.lower()
        no_think_prefix = "/no_think\n" if is_qwen3 else ""
        prompt = (
            f"{no_think_prefix}"
            f"You are transcribing Page {page_num} of an official Indian government tender document.\n"
            "Transcribe EVERY clause, heading, line, number, and table verbatim (Hindi & English).\n"
            "For any table, output clean Markdown pipe rows (`| Sl.No | Description | Make | Qty | Unit |`) keeping all quantities and columns accurately aligned.\n"
            "Do NOT summarize, skip rows, or invent items."
        )
        default_t = 150.0 if compact else min(90.0, float(getattr(settings, "OLLAMA_VISION_TIMEOUT_SECONDS", 180.0)))
        return cls._post_chat(
            messages=[{"role": "user", "content": prompt, "images": [b64]}],
            json_mode=False,
            timeout=timeout or default_t,
            model_override=vision_model,
            num_ctx=8192,
            think=False if is_qwen3 else None,
        )

    @classmethod
    def _parse_json_response(cls, raw: Optional[str]) -> Optional[Dict[str, Any]]:
        if not raw:
            return None
        text = raw.strip()
        # Strip accidental markdown code fences if a model emits them despite format=json
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL).strip()
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if not match:
                return None
            try:
                parsed = json.loads(match.group(0))
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None

    @classmethod
    def extract_structured_insights(
        cls,
        text: str,
        tender_id: str = "",
        title: str = "",
        organisation: str = "",
        grounded_facts: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Extracts structured tender insights using local Ollama LLM."""
        if not cls.is_enabled() or not (text or "").strip():
            return None

        focused = cls.build_focused_context(text)
        facts_block = ""
        if grounded_facts:
            facts_lines = [f"- {k}: {v}" for k, v in grounded_facts.items() if v is not None and v != ""]
            if facts_lines:
                facts_block = "=== VERIFIED GEM HEADER FACTS (DO NOT CONTRADICT) ===\n" + "\n".join(facts_lines) + "\n\n"

        user_prompt = (
            f"Tender ID: {tender_id or 'Unknown'}\n"
            f"Title: {title or 'N/A'}\n"
            f"Organisation: {organisation or 'N/A'}\n\n"
            f"{facts_block}"
            f"=== TENDER DOCUMENT CONTENT ===\n{focused}"
        )

        used_model = cls.resolve_text_model()
        raw = cls._post_chat(
            messages=[
                {"role": "system", "content": _ANALYSIS_SCHEMA_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            json_mode=True,
            model_override=used_model,
        )
        parsed = cls._parse_json_response(raw)
        if not parsed:
            return None

        parsed["_provider"] = "ollama"
        parsed["_model"] = used_model
        return parsed

    @staticmethod
    def _chunk_text_blocks(text: str, chunk_size: int = 9500, max_chunks: int = 4) -> List[str]:
        """Splits Scope / BOQ text along paragraph/page boundaries into manageable chunks for Map-Reduce."""
        if len(text) <= chunk_size:
            return [text]
        paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        chunks: List[str] = []
        current: List[str] = []
        cur_len = 0
        for p in paras:
            if cur_len + len(p) + 2 > chunk_size and current:
                chunks.append("\n\n".join(current))
                current = [p]
                cur_len = len(p)
                if len(chunks) >= max_chunks:
                    break
            else:
                current.append(p)
                cur_len += len(p) + 2
        if current and len(chunks) < max_chunks:
            chunks.append("\n\n".join(current))
        return chunks or [text[:chunk_size]]

    @classmethod
    def extract_boq_and_deliverables(
        cls,
        text: str,
        title: str = "",
        organisation: str = "",
    ) -> Optional[Dict[str, Any]]:
        """
        Dedicated Map-Reduce Ollama pass focusing strictly on Scope of Work, material specs,
        multi-site hardware BOQs, and non-table software/licence/integration deliverables.
        """
        if not cls.is_enabled() or not (text or "").strip():
            return None

        cleaned = cls.clean_tender_text_for_llm(text)
        main_gem, supplementary_docs = cls._split_tender_documents(cleaned)

        # Put Scope / BOQ / Vision OCR supplementary documents FIRST so GeM headers never truncate them
        def _doc_priority(doc: str) -> tuple[int, int]:
            low = doc[:1000].lower()
            is_boq_sow = any(k in low for k in ("boq", "details of cctv", "site 1", "scope of work", "bill of quantit", "specification", "software", "module", "vision ocr", "btsbid"))
            is_nda = "non-disclosure" in low or "nda_" in low[:120]
            return (0 if is_boq_sow else (2 if is_nda else 1), len(doc))

        boq_chunks: List[str] = sorted(supplementary_docs, key=_doc_priority)

        # Also extract SoW / Technical Spec / Software / Functional paragraphs from Main GeM (Buyer Added ATC)
        _SOW_KEYS = (
            "scope of work", "bill of quantities", "bill of material", "boq", "bom", "details of cctv",
            "consumable", "deliverable", "technical specification", "functional requirement", "software",
            "license", "licence", "subscription", "module", "integration", "api", "hardware",
            "architecture", "deployment", "site 1", "site 2", "site 3", "annexure", "milestone", "training",
        )
        # Only pull Scope/Spec paragraphs from Main GeM if no substantive supplementary SoW/BOQ PDF exists
        total_supp_len = sum(len(c) for c in boq_chunks)
        if total_supp_len < 400 and main_gem:
            gem_scope_paras: List[str] = []
            for para in re.split(r"\n\s*\n", main_gem):
                low = para.lower()
                if any(k in low for k in _SOW_KEYS):
                    gem_scope_paras.append(para.strip())
            boq_chunks.extend(gem_scope_paras if gem_scope_paras else [main_gem])

        combined_scope = "\n\n".join(c for c in boq_chunks if c).strip()
        if len(combined_scope) < 60:
            return None

        chunks = cls._chunk_text_blocks(combined_scope, chunk_size=13500, max_chunks=4)
        used_model = cls.resolve_text_model()

        merged_items: List[Dict[str, Any]] = []
        seen_keys = set()
        headlines: List[str] = []
        overviews: List[str] = []

        for chunk in chunks:
            user_prompt = (
                f"Title: {title or 'N/A'}\n"
                f"Organisation: {organisation or 'N/A'}\n\n"
                f"=== SCOPE / MATERIAL SPECS / SOFTWARE / BOQ SECTIONS ===\n{chunk}"
            )
            raw = cls._post_chat(
                messages=[
                    {"role": "system", "content": _BOQ_EXTRACTION_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                json_mode=True,
                model_override=used_model,
            )
            parsed = cls._parse_json_response(raw)
            if not parsed or not isinstance(parsed.get("deliverable_items"), list):
                continue
            if parsed.get("scope_headline"):
                headlines.append(str(parsed["scope_headline"]).strip())
            if parsed.get("scope_overview"):
                overviews.append(str(parsed["scope_overview"]).strip())
            for it in parsed["deliverable_items"]:
                if not isinstance(it, dict):
                    continue
                prod = str(it.get("product") or "").strip()
                qty = str(it.get("quantity") or "").strip()
                site = str(it.get("site_or_group") or "").strip()
                dkey = (re.sub(r"[^a-z0-9]", "", prod.lower())[:32], qty.lower(), site.lower())
                if prod and dkey not in seen_keys:
                    seen_keys.add(dkey)
                    merged_items.append(it)

        if not merged_items:
            return None
        return {
            "scope_headline": headlines[0] if headlines else f"Scope of Work & Deliverables ({len(merged_items)} Items)",
            "scope_overview": overviews[0] if overviews else "",
            "deliverable_items": merged_items,
            "_model": used_model,
        }

    @classmethod
    def answer_tender_question(
        cls,
        tender_data: Dict[str, Any],
        retrieved_chunks: List[str],
        query: str,
    ) -> Optional[str]:
        """Generates a grounded answer to a tender Q&A prompt using Ollama."""
        if not cls.is_enabled():
            return None

        context_parts = [
            f"Tender ID: {tender_data.get('tender_id') or 'N/A'}",
            f"Title: {tender_data.get('title') or 'N/A'}",
            f"Organisation: {tender_data.get('organisation') or 'N/A'}",
            f"Estimated Value: {tender_data.get('estimated_value') or 'N/A'}",
            f"EMD: {tender_data.get('emd_amount') or 'N/A'} (Exemption: {tender_data.get('emd_exemption') or 'N/A'})",
            f"Turnover: {tender_data.get('turnover_required') or 'N/A'}",
            f"Experience: {tender_data.get('experience_required') or 'N/A'}",
            f"MSE Relaxation: {tender_data.get('mse_relaxation') or 'N/A'}",
            f"Startup Relaxation: {tender_data.get('startup_relaxation') or 'N/A'}",
            f"Closing Date: {tender_data.get('closing_date') or 'N/A'}",
        ]
        if retrieved_chunks:
            context_parts.append(
                "\nRelevant Excerpts:\n" + "\n---\n".join(retrieved_chunks[:4])
            )

        raw_text = tender_data.get("extracted_pdf_text") or ""
        if raw_text and not retrieved_chunks:
            context_parts.append(
                "\nDocument Context:\n" + cls.build_focused_context(raw_text, max_chars=8000)
            )

        system_prompt = (
            "You are the BitVivid Tender AI Assistant. Answer ONLY using the provided tender data and excerpts. "
            "If the document does not state a requested figure (such as camera count or turnover), state clearly that it is not specified in the provided text. "
            "Be concise, cite clause/page numbers when visible, and format clearly in Markdown."
        )
        user_prompt = f"{chr(10).join(context_parts)}\n\nQuestion: {query}"
        return cls._post_chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            json_mode=False,
        )
