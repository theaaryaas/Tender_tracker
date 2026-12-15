import json
import re
from typing import Dict, Any, List, Optional
import httpx

from backend.core.config import settings
from target_company.discovery_service import infer_sector
from target_company.presets import load_bitvivid_profile
from target_company.schemas import OllamaStatus


class OllamaAnalyzer:
    """
    Strict Ollama-only fit & pitch analyzer for discovered target companies.
    Intentionally has NO rule-based/keyword fallback: if Ollama is offline or fails,
    companies stay marked as 'Pending AI Analysis' or 'Analysis Failed'.
    """

    @staticmethod
    def _clean_base_url(base_url: Optional[str] = None) -> str:
        return (base_url or settings.OLLAMA_BASE_URL or "http://localhost:11434").rstrip("/")

    @classmethod
    async def check_status(cls, model: Optional[str] = None) -> OllamaStatus:
        base_url = cls._clean_base_url()
        target_model = model or settings.OLLAMA_MODEL or "qwen2.5:7b"
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.get(f"{base_url}/api/tags")
                resp.raise_for_status()
                data = resp.json()
                models = [m.get("name") for m in data.get("models", []) if m.get("name")]
                return OllamaStatus(
                    available=True,
                    base_url=base_url,
                    configured_model=target_model,
                    installed_models=models,
                )
        except Exception as exc:
            return OllamaStatus(
                available=False,
                base_url=base_url,
                configured_model=target_model,
                installed_models=[],
                error=f"Ollama unreachable at {base_url}: {exc}",
            )

    @staticmethod
    def _extract_json_object(raw_text: str) -> Dict[str, Any]:
        """Parses JSON returned by Ollama, stripping markdown fences and allowing control chars."""
        text = (raw_text or "").strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)
        for strict in (True, False):
            try:
                return json.loads(text, strict=strict)
            except json.JSONDecodeError:
                pass
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            snippet = match.group(0)
            for strict in (True, False):
                try:
                    return json.loads(snippet, strict=strict)
                except json.JSONDecodeError:
                    pass
        return json.loads(text)

    @classmethod
    def _extract_email_draft_fields(cls, raw_text: str, default_subject: str) -> Dict[str, str]:
        """Extracts subject/body from Ollama output even if small models emit unescaped newlines or quotes."""
        try:
            parsed = cls._extract_json_object(raw_text)
            subj = str(parsed.get("subject") or default_subject).strip()
            body = str(parsed.get("body") or "").strip()
            if body:
                return {"subject": subj, "body": body}
        except Exception:
            pass

        text = (raw_text or "").strip()
        subj_match = re.search(r'"subject"\s*:\s*"((?:[^"\\]|\\.)*)"', text, re.DOTALL)
        subj = subj_match.group(1) if subj_match else default_subject
        subj = subj.replace('\\"', '"').replace("\\n", " ").strip() or default_subject

        body_match = re.search(r'"body"\s*:\s*"(.*)', text, re.DOTALL)
        if body_match:
            body_raw = body_match.group(1).strip()
            body_raw = re.sub(r'"\s*\}\s*```?\s*$', "", body_raw, flags=re.DOTALL)
            body_raw = re.sub(r'"\s*$', "", body_raw)
            body = body_raw.replace("\\r\\n", "\n").replace("\\n", "\n").replace('\\"', '"').strip()
            if body:
                return {"subject": subj, "body": body}

        # Plain-text Subject: / Body fallback if model didn't wrap in valid JSON
        lines = [ln for ln in text.splitlines() if ln.strip() not in ("{", "}")]
        if lines and lines[0].lower().startswith("subject:"):
            subj = lines[0].split(":", 1)[1].strip() or default_subject
            body = "\n".join(lines[1:]).strip()
            if body:
                return {"subject": subj, "body": body}

        raise ValueError("Ollama returned an incomplete email draft. Please click Regenerate Email.")

    @staticmethod
    def compute_score_breakdown(
        ai_parsed: Dict[str, Any],
        domain: str,
        website_text: str,
        discovery_source: Optional[str] = None,
        location_hint: Optional[str] = None,
        people_list: Optional[List[Dict[str, Any]]] = None,
        mx_valid: Optional[bool] = None,
    ) -> tuple[int, Dict[str, Any]]:
        """
        Computes a transparent 4-part 0-100 Fit Score from Ollama's classification + verifiable signals:
        - Active Buyer Intent (0-35)
        - Ollama Product & Role Fit (0-35)
        - India Presence (0-15)
        - Contactability (0-15)
        """
        is_rel = bool(ai_parsed.get("is_relevant", False))
        fit_level = str(ai_parsed.get("fit_level") or ("Strong" if is_rel else "Irrelevant")).strip()

        # 1. Active Buyer Intent (0-35)
        low_text = (website_text or "").lower()
        strong_intent_terms = (
            "vms", "video management", "aitms", "itms", "atms", "anpr",
            "iccc", "safe city", "smart city", "cctv", "video surveillance", "traffic management",
        )
        moderate_intent_terms = (
            "surveillance", "security", "highway", "toll", "port", "airport",
            "municipal", "metro", "logistics", "warehouse", "command center", "system integrator",
        )
        if (discovery_source or "") == "Project News" or any(t in low_text for t in strong_intent_terms):
            intent_pts = 35
            intent_note = "Active VMS/AITMS/CCTV/Smart City project or solution evidence"
        elif any(t in low_text for t in moderate_intent_terms):
            intent_pts = 22
            intent_note = "Relevant physical security, transit, or infrastructure signals"
        else:
            intent_pts = 10
            intent_note = "Indirect enterprise/infrastructure profile"

        # 2. Ollama Product & Role Fit (0-35)
        level_low = fit_level.lower()
        if not is_rel or "irrelevant" in level_low:
            ai_pts = 0
            fit_level = "Irrelevant"
        elif "strong" in level_low:
            ai_pts = 35
            fit_level = "Strong"
        elif "moderate" in level_low:
            ai_pts = 24
            fit_level = "Moderate"
        else:
            ai_pts = 12
            fit_level = "Weak"

        # 3. India Presence (0-15)
        d_low = (domain or "").lower()
        loc_low = (location_hint or ai_parsed.get("location") or "").lower()
        indian_markers = ("india", "delhi", "mumbai", "pune", "bengaluru", "bangalore", "hyderabad", "chennai", "noida", "ahmedabad", "lucknow", "bhopal", "jaipur", "surat", "nagpur", "kolkata")
        if d_low.endswith((".in", ".co.in", ".gov.in", ".nic.in", ".aero", ".ac.in", ".res.in", ".org.in")) or any(
            m in loc_low or m in low_text for m in indian_markers
        ):
            india_pts = 15
            india_note = "India domain or operations"
        else:
            india_pts = 5
            india_note = "International / non-India primary domain"

        # 4. Contactability (0-15)
        people = people_list or []
        has_named_personal = any(p.get("full_name") and p.get("email") for p in people)
        has_any_email = any(p.get("email") for p in people)
        if has_named_personal:
            contact_pts = 15
            contact_note = "Named decision-maker email found"
        elif has_any_email and mx_valid is not False:
            contact_pts = 10
            contact_note = "Corporate email & valid mail domain"
        elif has_any_email:
            contact_pts = 5
            contact_note = "Unverified email found"
        else:
            contact_pts = 0
            contact_note = "No email found yet"

        if not is_rel:
            total_score = min(25, intent_pts)
        else:
            total_score = max(0, min(100, intent_pts + ai_pts + india_pts + contact_pts))

        return total_score, {
            "intent": intent_pts,
            "intent_max": 35,
            "intent_note": intent_note,
            "ai_fit": ai_pts,
            "ai_fit_max": 35,
            "fit_level": fit_level,
            "india": india_pts,
            "india_max": 15,
            "india_note": india_note,
            "contacts": contact_pts,
            "contacts_max": 15,
            "contacts_note": contact_note,
        }

    @classmethod
    async def analyze_company(
        cls,
        company_name: str,
        domain: str,
        website_text: str,
        product_focus: str,
        model: Optional[str] = None,
        discovery_source: Optional[str] = None,
        location_hint: Optional[str] = None,
        people_list: Optional[List[Dict[str, Any]]] = None,
        mx_valid: Optional[bool] = None,
        sector: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Calls local Ollama (/api/chat) to evaluate whether the company is a target buyer/partner
        for BitVivid. Raises RuntimeError if Ollama is offline or returns invalid JSON.
        """
        base_url = cls._clean_base_url()
        chosen_model = model or settings.OLLAMA_MODEL or "qwen2.5:7b"
        profile = load_bitvivid_profile()

        system_prompt = (
            "You are a B2B sales intelligence analyst for BitVivid Solutions Private Limited. "
            "BitVivid develops and sells VMS (Video Management Software), AITMS (AI Traffic Management System), "
            "ANPR, crowd analytics, Safe City ICCC software, and AI Video Surveillance Software.\n"
            f"Known BitVivid experience: {', '.join(profile.get('known_project_experience', []))}.\n\n"
            "Evaluate the target company's website to decide if BitVivid can sell VMS, AITMS, or AI surveillance software TO them or THROUGH them.\n"
            "IMPORTANT: A target company does NOT need to mention BitVivid or VMS on its website to be a good fit!\n"
            "Mark is_relevant=true (fit_score 65-95) for:\n"
            "- Government / PSU authorities (Smart City SPVs, Municipal Corporations, Police, Airports, Metro Rail, Port Trusts, Transport/BRTS)\n"
            "- Smart City / Safe City / ICCC / GovTech system integrators & IT infrastructure providers\n"
            "- Highway / toll / metro / airport / infrastructure EPC contractors & operators\n"
            "- CCTV / IP camera / electronic security hardware OEMs, distributors, or BMS integrators\n"
            "- Ports, logistics parks, warehouses, or large industrial campuses\n\n"
            "Mark is_relevant=false (fit_score <= 25) ONLY for unrelated businesses:\n"
            "- IT cybersecurity / penetration testing / network MITM proxy tools\n"
            "- News websites, blogs, social media apps, gaming, or consumer e-commerce\n\n"
            "Respond strictly with valid JSON containing ONLY these keys:\n"
            "{\n"
            '  "is_relevant": boolean,\n'
            '  "fit_level": "Strong" | "Moderate" | "Weak" | "Irrelevant",\n'
            '  "buyer_type": "Government / PSU Buyer" | "System Integrator / EPC" | "Direct Enterprise Buyer" | "Channel Partner" | "Other",\n'
            '  "matched_products": ["list of relevant BitVivid offerings"],\n'
            '  "industry": "concise industry label",\n'
            '  "location": "city/state/country if evident or empty string",\n'
            '  "fit_reason": "2-sentence explanation of why they fit or do not fit BitVivid",\n'
            '  "pitch_angle": "1-2 line tailored cold outreach pitch for BitVivid to send them"\n'
            "}"
        )

        excerpt = (website_text or "").strip()[:4500]
        if not excerpt:
            raise ValueError("No website content available to analyze.")

        resolved_sector = sector or infer_sector(domain, company_name)
        is_govt = resolved_sector == "Government / PSU"
        sector_hint = (
            "Government / PSU organization (must classify buyer_type as 'Government / PSU Buyer')"
            if is_govt
            else "Private company (must NOT classify as 'Government / PSU Buyer'; pick System Integrator / EPC, Direct Enterprise Buyer, Channel Partner, or Other)"
        )

        user_prompt = (
            f"Target Company: {company_name} ({domain})\n"
            f"Organization Sector: {sector_hint}\n"
            f"Sales Campaign Product Focus: {product_focus}\n\n"
            f"Crawled Website Content:\n{excerpt}"
        )

        payload = {
            "model": chosen_model,
            "stream": False,
            "format": "json",
            "keep_alive": "10m",
            "options": {
                "temperature": 0.1,
                "num_ctx": 2048,
                "num_predict": 320,
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                resp = await client.post(f"{base_url}/api/chat", json=payload)
                if resp.status_code == 404:
                    raise RuntimeError(
                        f"Ollama model '{chosen_model}' not found at {base_url}. Run: ollama pull {chosen_model}"
                    )
                resp.raise_for_status()
                body = resp.json()
        except httpx.ConnectError as exc:
            raise RuntimeError(f"Ollama is offline at {base_url}: {exc}") from exc
        except httpx.HTTPError as exc:
            detail = str(exc) or type(exc).__name__
            raise RuntimeError(f"Ollama HTTP error: {detail}") from exc

        content = (body.get("message") or {}).get("content") or body.get("response") or ""
        parsed = cls._extract_json_object(content)

        score, breakdown = cls.compute_score_breakdown(
            ai_parsed=parsed,
            domain=domain,
            website_text=website_text,
            discovery_source=discovery_source,
            location_hint=location_hint,
            people_list=people_list,
            mx_valid=mx_valid,
        )

        matched = parsed.get("matched_products") or []
        if not isinstance(matched, list):
            matched = [str(matched)]

        buyer_type = cls._normalize_buyer_type(
            raw_buyer_type=parsed.get("buyer_type"),
            domain=domain,
            company_name=company_name,
            website_text=website_text,
            sector=resolved_sector,
        )

        return {
            "is_relevant": bool(parsed.get("is_relevant", False)),
            "buyer_type": buyer_type[:80],
            "fit_score": score,
            "score_breakdown": breakdown,
            "matched_products": [str(x) for x in matched[:8]],
            "industry": str(parsed.get("industry") or "").strip()[:120] or None,
            "location": str(parsed.get("location") or "").strip()[:150] or None,
            "fit_reason": str(parsed.get("fit_reason") or "").strip(),
            "pitch_angle": str(parsed.get("pitch_angle") or "").strip(),
            "ollama_model_used": chosen_model,
        }

    @staticmethod
    def _normalize_buyer_type(
        raw_buyer_type: Optional[str],
        domain: str,
        company_name: str,
        website_text: str,
        sector: Optional[str] = None,
    ) -> str:
        """Prevents small models from defaulting Private companies to 'Government / PSU Buyer'."""
        bt = str(raw_buyer_type or "Other").strip()
        is_govt = (sector or infer_sector(domain, company_name)) == "Government / PSU"
        if is_govt:
            if bt == "Other" or "government" in bt.lower() or "psu" in bt.lower():
                return "Government / PSU Buyer"
            return bt

        if "government" in bt.lower() or "psu" in bt.lower():
            low = (website_text or "").lower()
            if any(k in low for k in ("system integrator", "epc", "turnkey", "iccc", "smart city")):
                return "System Integrator / EPC"
            if any(k in low for k in ("oem", "distributor", "reseller", "hardware", "camera manufacturer")):
                return "Channel Partner"
            return "Direct Enterprise Buyer"
        return bt

    @classmethod
    async def draft_cold_email(
        cls,
        company_name: str,
        domain: str,
        buyer_type: Optional[str],
        matched_products: List[str],
        fit_reason: Optional[str],
        pitch_angle: Optional[str],
        recipient_name: Optional[str] = None,
        recipient_designation: Optional[str] = None,
        tone: str = "professional",
        model: Optional[str] = None,
    ) -> Dict[str, str]:
        """Uses local Ollama to draft a ready-to-send B2B/Govt outreach email for BitVivid."""
        base_url = cls._clean_base_url()
        chosen_model = model or settings.OLLAMA_MODEL or "qwen2.5:1.5b"
        profile = load_bitvivid_profile()

        system_prompt = (
            "You are a senior B2B & Government sales executive at BitVivid Solutions Private Limited. "
            "BitVivid provides VMS (Video Management Software), AITMS (AI Traffic Management System), "
            "ANPR, crowd analytics, Safe City ICCC software, and AI Video Surveillance Software.\n"
            f"Proven projects: {', '.join(profile.get('known_project_experience', [])[:4])}.\n\n"
            "Write a concise, persuasive, ready-to-send cold outreach email (under 140 words in body) "
            "proposing a short 15-minute demo or partnership call. Keep tone "
            f"{tone}. Always sign off the email with:\n"
            "Best regards,\n"
            "Rishabh Sharma\n"
            "Regional Sales Manager\n"
            "BitVivid Solutions Pvt. Ltd.\n"
            "Do NOT use placeholders like [Your Name], [Your Contact Information], or [Your Company Name].\n"
            "Return strictly valid JSON with ONLY:\n"
            '{"subject": "concise email subject line", "body": "complete email body with greeting and sign-off"}'
        )

        greeting_target = recipient_name or "Team"
        role_hint = f" ({recipient_designation})" if recipient_designation else ""
        user_prompt = (
            f"Target Organization: {company_name} ({domain})\n"
            f"Buyer Type: {buyer_type or 'Prospect'}\n"
            f"Recipient: {greeting_target}{role_hint}\n"
            f"Relevant BitVivid Offerings: {', '.join(matched_products or ['VMS', 'AITMS', 'AI Surveillance Software'])}\n"
            f"Context / Why Fit: {fit_reason or 'Strong alignment with urban/enterprise surveillance & traffic needs.'}\n"
            f"Pitch Hook: {pitch_angle or ''}"
        )

        payload = {
            "model": chosen_model,
            "stream": False,
            "format": "json",
            "keep_alive": "10m",
            "options": {"temperature": 0.3, "num_ctx": 2048, "num_predict": 600},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                resp = await client.post(f"{base_url}/api/chat", json=payload)
                if resp.status_code == 404:
                    raise RuntimeError(
                        f"Ollama model '{chosen_model}' not found at {base_url}. Run: ollama pull {chosen_model}"
                    )
                resp.raise_for_status()
                body_json = resp.json()
        except httpx.ConnectError as exc:
            raise RuntimeError(f"Ollama is offline at {base_url}: {exc}") from exc
        except httpx.HTTPError as exc:
            detail = str(exc) or type(exc).__name__
            raise RuntimeError(f"Ollama HTTP error: {detail}") from exc

        content = (body_json.get("message") or {}).get("content") or body_json.get("response") or ""
        default_subject = f"VMS & AI Surveillance Partnership for {company_name}"
        fields = cls._extract_email_draft_fields(content, default_subject)
        return {
            "subject": fields["subject"],
            "body": cls._apply_sender_signature(fields["body"]),
            "ollama_model_used": chosen_model,
        }

    @staticmethod
    def _apply_sender_signature(body: str) -> str:
        """Replaces generic LLM sign-off placeholders with Rishabh Sharma's BitVivid signature."""
        text = (body or "").strip()
        replacements = [
            (r"\[Your Name\]", "Rishabh Sharma"),
            (r"\[(?:Your\s+)?(?:Title|Designation|Position|Role)\]", "Regional Sales Manager"),
            (r"\[Your Contact Information\]", "Regional Sales Manager"),
            (r"\[Your Company Name\]|\[Company Name\]", "BitVivid Solutions Pvt. Ltd."),
            (r"\[Your (?:Email|Phone|Contact)[^\]]*\]", ""),
        ]
        for pattern, repl in replacements:
            text = re.sub(pattern, repl, text, flags=re.IGNORECASE)
        # Clean up any empty lines created by removed contact placeholders
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if "rishabh sharma" not in text.lower():
            text = (
                f"{text}\n\n"
                "Best regards,\n"
                "Rishabh Sharma\n"
                "Regional Sales Manager\n"
                "BitVivid Solutions Pvt. Ltd."
            )
        return text
