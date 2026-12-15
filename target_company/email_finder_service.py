import asyncio
import io
import json
import re
from typing import Dict, Any, List, Optional, Tuple
from urllib.parse import urljoin, urlparse, quote_plus
import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader

from backend.core.config import settings
from backend.services.contact_service import IGNORED_DOMAINS, IGNORED_PREFIXES

try:
    import dns.resolver
except ImportError:
    dns = None

EMAIL_PATTERN = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9][A-Za-z0-9._+-]*@[A-Za-z0-9.-]+\.[A-Za-z]{2,7}\b")
OBFUSCATED_EMAIL_PATTERN = re.compile(
    r"\b([A-Za-z0-9._%+-]+)\s*(?:\[at\]|\(at\)|\sat\s)\s*([A-Za-z0-9.-]+)\s*(?:\[dot\]|\(dot\)|\sdot\s)\s*([A-Za-z]{2,7})\b",
    re.IGNORECASE,
)
PHONE_PATTERN = re.compile(r"(?:\+91[\-\s]?)?[6-9]\d{4}[\-\s]?\d{5}|\+?\d{1,3}[\-\s]\d{2,4}[\-\s]\d{6,8}")

ROLE_PREFIXES = {
    "info", "sales", "contact", "hello", "support", "admin", "office",
    "enquiry", "enquiries", "inquiry", "marketing", "business", "bd",
    "projects", "project", "procurement", "purchase", "careers", "hr",
    "press", "media", "connect", "mail", "team",
}

LEADERSHIP_TITLES = [
    "Chief Executive Officer", "Chief Technology Officer", "Chief Operating Officer",
    "Chief Information Officer", "Managing Director", "Executive Director",
    "Vice President", "Head of IT", "Head of Security", "Head of Projects",
    "Head of Procurement", "Project Director", "Operations Manager",
    "IT Manager", "Security Manager", "Procurement Manager", "Business Development",
    "Founder", "Co-Founder", "Director", "CEO", "CTO", "COO", "CIO", "VP",
]
TITLE_REGEX = re.compile(
    r"\b(" + "|".join(re.escape(t) for t in LEADERSHIP_TITLES) + r")\b",
    re.IGNORECASE,
)
PERSON_NAME_REGEX = re.compile(r"\b([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20}){1,2})\b")

TARGET_SUBPATHS = [
    "", "/about", "/about-us", "/company", "/solutions", "/services",
    "/products", "/projects", "/clients", "/team", "/leadership",
    "/management", "/directors", "/who-is-who", "/whoiswho",
    "/directory", "/officers", "/nodal-officers", "/contact", "/contact-us", "/reach-us",
]


def is_valid_business_email(email: str) -> bool:
    em = (email or "").strip().lower().rstrip(".")
    if "@" not in em:
        return False
    local, domain = em.split("@", 1)
    if not local or "%" in local or not local[0].isalnum():
        return False
    if domain in IGNORED_DOMAINS:
        return False
    if any(local.startswith(p) for p in IGNORED_PREFIXES):
        return False
    if em.endswith((".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".pdf", ".css", ".js")):
        return False
    return bool(EMAIL_PATTERN.fullmatch(em))


def classify_email_type(email: str) -> str:
    local = email.split("@", 1)[0].lower()
    if local in ROLE_PREFIXES:
        return "role"
    return "personal"


def decode_cf_email(encoded_hex: str) -> Optional[str]:
    """Decodes Cloudflare data-cfemail hex strings into plain email addresses."""
    try:
        hex_str = (encoded_hex or "").strip()
        if len(hex_str) < 4:
            return None
        key = int(hex_str[:2], 16)
        chars = [
            chr(int(hex_str[i : i + 2], 16) ^ key)
            for i in range(2, len(hex_str), 2)
        ]
        decoded = "".join(chars).strip().lower()
        return decoded if is_valid_business_email(decoded) else None
    except Exception:
        return None


def check_domain_mx(domain: str) -> Optional[bool]:
    """Checks DNS MX records using dnspython if installed. Returns True/False, or None if unavailable."""
    if not dns or not domain:
        return None
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=3.0)
        return len(list(answers)) > 0
    except Exception:
        return False


class EmailFinderService:
    """Crawls a company's public pages, extracts clean text/metadata/JSON-LD, people/roles, emails, and checks MX records."""

    @staticmethod
    def _headers() -> Dict[str, str]:
        return {
            "User-Agent": settings.USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-IN,en;q=0.9",
        }

    @classmethod
    def extract_emails_from_text(cls, text: str) -> List[str]:
        found: List[str] = []
        if not text:
            return found
        for raw in EMAIL_PATTERN.findall(text):
            em = raw.strip().lower().rstrip(".")
            if is_valid_business_email(em) and em not in found:
                found.append(em)
        for local, host, tld in OBFUSCATED_EMAIL_PATTERN.findall(text):
            em = f"{local}@{host}.{tld}".lower()
            if is_valid_business_email(em) and em not in found:
                found.append(em)
        return found

    @classmethod
    def extract_people_from_html(cls, soup: BeautifulSoup, source_url: str) -> List[Dict[str, Any]]:
        """Extracts probable leadership/decision-maker names & designations from team/about/contact cards."""
        people: List[Dict[str, Any]] = []
        seen_names = set()

        for block in soup.select("div, li, article, section, tr"):
            block_text = block.get_text("\n", strip=True)
            if not block_text or len(block_text) > 260 or len(block_text) < 8:
                continue
            title_match = TITLE_REGEX.search(block_text)
            if not title_match:
                continue
            designation = title_match.group(1).strip()
            name_match = None
            for seg in re.split(r"[\n\|\-\–,]+", block_text):
                seg_clean = TITLE_REGEX.sub("", seg).strip()
                if not seg_clean:
                    continue
                m = PERSON_NAME_REGEX.search(seg_clean)
                if m:
                    name_match = m
                    break
            if not name_match:
                continue
            full_name = name_match.group(1).strip()
            if full_name.lower() in designation.lower():
                continue
            if any(bad in full_name.lower() for bad in ("read more", "learn more", "contact us", "about us", "our team")):
                continue
            key = full_name.lower()
            if key in seen_names:
                continue
            seen_names.add(key)

            emails_in_block = cls.extract_emails_from_text(block_text)
            for a in block.select("a[href^='mailto:']"):
                em = a.get("href", "").replace("mailto:", "").split("?")[0].strip().lower()
                if is_valid_business_email(em) and em not in emails_in_block:
                    emails_in_block.append(em)
            for cf_el in block.select("[data-cfemail]"):
                decoded = decode_cf_email(cf_el.get("data-cfemail", ""))
                if decoded and decoded not in emails_in_block:
                    emails_in_block.append(decoded)

            linkedin = None
            for a in block.select("a[href*='linkedin.com/in/']"):
                linkedin = a.get("href")
                break

            people.append({
                "full_name": full_name,
                "designation": designation,
                "email": emails_in_block[0] if emails_in_block else None,
                "linkedin_url": linkedin,
                "source_url": source_url,
            })
            if len(people) >= 15:
                break
        return people

    @classmethod
    def infer_email_pattern(cls, domain: str, known_personal_emails: List[str]) -> Optional[str]:
        """Detects observed email format ('first.last', 'first_last', 'first') from corporate personal emails."""
        for em in known_personal_emails:
            if not em.endswith("@" + domain):
                continue
            local = em.split("@", 1)[0]
            if "." in local:
                return "first.last"
            if "_" in local:
                return "first_last"
            if len(local) >= 4:
                return "first"
        return None

    @classmethod
    def build_inferred_email(cls, full_name: str, domain: str, pattern: str) -> Optional[str]:
        parts = [re.sub(r"[^a-z]", "", p.lower()) for p in full_name.split() if p.strip()]
        parts = [p for p in parts if p]
        if len(parts) < 2:
            return None
        first, last = parts[0], parts[-1]
        if pattern == "first.last":
            candidate = f"{first}.{last}@{domain}"
        elif pattern == "first_last":
            candidate = f"{first}_{last}@{domain}"
        else:
            candidate = f"{first}@{domain}"
        return candidate if is_valid_business_email(candidate) else None

    @classmethod
    async def search_domain_email_mentions(cls, domain: str) -> List[Dict[str, str]]:
        """Searches public web for '@domain' email mentions via Bing."""
        found: List[Dict[str, str]] = []
        search_term = f'"@{domain}"'
        url = f"https://www.bing.com/search?q={quote_plus(search_term)}&setlang=en"
        try:
            async with httpx.AsyncClient(
                timeout=8.0,
                follow_redirects=True,
                headers=cls._headers(),
            ) as client:
                resp = await client.get(url)
                if resp.status_code != 200:
                    return found
                soup = BeautifulSoup(resp.text, "html.parser")
                visible_text = soup.get_text(" ", strip=True)
                for em in cls.extract_emails_from_text(visible_text):
                    if em.endswith("@" + domain):
                        found.append({"email": em, "source_url": url})
        except Exception:
            pass
        return found

    @classmethod
    async def _fetch_pdf_emails(cls, client: httpx.AsyncClient, pdf_url: str) -> Tuple[List[str], str]:
        emails: List[str] = []
        text_excerpt = ""
        try:
            resp = await client.get(pdf_url, timeout=8.0)
            if resp.status_code == 200 and len(resp.content) < 2_500_000:
                def _parse_pdf(raw_bytes: bytes) -> str:
                    reader = PdfReader(io.BytesIO(raw_bytes))
                    return "\n".join((page.extract_text() or "") for page in reader.pages[:4])

                text_excerpt = await asyncio.wait_for(asyncio.to_thread(_parse_pdf, resp.content), timeout=8.0)
                emails = cls.extract_emails_from_text(text_excerpt)
        except Exception:
            pass
        return emails, text_excerpt[:1500]

    @classmethod
    async def _fetch_first_working_home(cls, client: httpx.AsyncClient, website_url: str, domain: str) -> Optional[httpx.Response]:
        candidates = [
            website_url,
            f"https://www.{domain}",
            f"https://{domain}",
            f"http://www.{domain}",
            f"http://{domain}",
        ]
        seen = set()
        for url in candidates:
            if url in seen:
                continue
            seen.add(url)
            try:
                resp = await client.get(url)
                if resp.status_code == 200 and "text/html" in resp.headers.get("content-type", ""):
                    return resp
            except Exception:
                continue
        return None

    @classmethod
    async def crawl_company_site(
        cls,
        website_url: str,
        domain: str,
        include_web_mentions: bool = True,
    ) -> Dict[str, Any]:
        """
        Crawls key pages of a company website (including meta/JSON-LD and Cloudflare email decoding),
        extracts clean text summary for Ollama, discovers emails/phones/people, and checks DNS MX records.
        """
        collected_texts: List[str] = []
        emails_map: Dict[str, Dict[str, Any]] = {}
        people_candidates: List[Dict[str, Any]] = []
        phones: List[str] = []
        pdf_urls: List[str] = []
        visited_urls = set()

        def register_email(em: str, source_url: str, verification: str = "Found on Site"):
            em_clean = (em or "").strip().lower()
            if not is_valid_business_email(em_clean):
                return
            if em_clean not in emails_map:
                emails_map[em_clean] = {
                    "email": em_clean,
                    "email_type": classify_email_type(em_clean),
                    "verification_status": verification,
                    "source_url": source_url,
                }

        async with httpx.AsyncClient(
            timeout=settings.TARGET_COMPANY_REQUEST_TIMEOUT,
            follow_redirects=True,
            headers=cls._headers(),
        ) as client:
            home_resp = await cls._fetch_first_working_home(client, website_url, domain)
            base_origin = str(home_resp.url) if home_resp else website_url
            candidate_urls = [urljoin(base_origin.rstrip("/") + "/", p.lstrip("/")) for p in TARGET_SUBPATHS]

            if home_resp:
                visited_urls.add(str(home_resp.url))
                soup = BeautifulSoup(home_resp.text, "html.parser")
                for a in soup.select("a[href]"):
                    href = a.get("href", "")
                    if href.startswith("mailto:"):
                        register_email(href.replace("mailto:", "").split("?")[0], str(home_resp.url))
                        continue
                    abs_url = urljoin(str(home_resp.url), href)
                    parsed = urlparse(abs_url)
                    if parsed.netloc.lower().lstrip("www.") != domain:
                        continue
                    lower_href = abs_url.lower()
                    if lower_href.endswith(".pdf") and len(pdf_urls) < 2:
                        pdf_urls.append(abs_url)
                    elif any(
                        k in lower_href
                        for k in (
                            "about", "solution", "service", "project", "team",
                            "leader", "director", "board", "contact", "reach",
                            "product", "client", "company", "who-is-who", "whoiswho",
                            "directory", "officer", "nodal",
                        )
                    ):
                        if abs_url not in candidate_urls:
                            candidate_urls.insert(1, abs_url)

                cls._parse_html_page(soup, str(home_resp.url), collected_texts, register_email, people_candidates, phones)

            # Crawl subpages concurrently in batches of 4 for speed
            sub_targets = [u for u in candidate_urls if u not in visited_urls][:8]
            for i in range(0, len(sub_targets), 4):
                batch = sub_targets[i : i + 4]
                responses = await asyncio.gather(*(client.get(u) for u in batch), return_exceptions=True)
                for u, resp in zip(batch, responses):
                    visited_urls.add(u)
                    if isinstance(resp, Exception) or resp.status_code != 200:
                        continue
                    if "text/html" not in resp.headers.get("content-type", ""):
                        continue
                    soup = BeautifulSoup(resp.text, "html.parser")
                    cls._parse_html_page(soup, str(resp.url), collected_texts, register_email, people_candidates, phones)
                if len(" ".join(collected_texts)) > 8500:
                    break

            for pdf_url in pdf_urls[:1]:
                pdf_emails, pdf_text = await cls._fetch_pdf_emails(client, pdf_url)
                for em in pdf_emails:
                    register_email(em, pdf_url)
                if pdf_text:
                    collected_texts.append(pdf_text)

        if include_web_mentions and len(emails_map) < 5:
            mentions = await cls.search_domain_email_mentions(domain)
            for m in mentions:
                register_email(m["email"], m["source_url"])

        mx_valid = await asyncio.to_thread(check_domain_mx, domain)

        known_personal = [
            em for em, meta in emails_map.items() if meta["email_type"] == "personal"
        ]
        inferred_pattern = cls.infer_email_pattern(domain, known_personal)

        final_people: List[Dict[str, Any]] = []
        used_emails = set()

        for person in people_candidates:
            em = person.get("email")
            verification = "Found on Site"
            if not em and inferred_pattern:
                em = cls.build_inferred_email(person["full_name"], domain, inferred_pattern)
                verification = "Pattern Inferred"
            if em and em not in used_emails:
                used_emails.add(em)
                final_people.append({
                    "full_name": person["full_name"],
                    "designation": person.get("designation"),
                    "email": em,
                    "email_type": "personal",
                    "verification_status": verification,
                    "phone": phones[0] if phones else None,
                    "linkedin_url": person.get("linkedin_url"),
                    "source_url": person.get("source_url"),
                })

        for em, meta in emails_map.items():
            if em in used_emails:
                continue
            used_emails.add(em)
            v_status = meta["verification_status"]
            if v_status == "Found on Site" and mx_valid:
                v_status = "MX Validated"
            final_people.append({
                "full_name": None,
                "designation": None,
                "email": em,
                "email_type": meta["email_type"],
                "verification_status": v_status,
                "phone": phones[0] if phones else None,
                "linkedin_url": None,
                "source_url": meta["source_url"],
            })

        summary_text = "\n\n".join(collected_texts).strip()
        summary_text = re.sub(r"\s{2,}", " ", summary_text)[:6000]

        return {
            "summary": summary_text,
            "mx_valid": mx_valid,
            "people": final_people,
            "phones": phones,
        }

    @classmethod
    def _extract_structured_metadata(
        cls,
        soup: BeautifulSoup,
        page_url: str,
        collected_texts: List[str],
        register_email,
        phones: List[str],
    ) -> None:
        """Extracts title, meta/OG descriptions, Cloudflare emails, and JSON-LD Organization data before script removal."""
        if soup.title and soup.title.string:
            title_txt = soup.title.string.strip()
            if title_txt:
                collected_texts.append(title_txt)

        for selector in ("meta[name='description']", "meta[property='og:description']", "meta[name='keywords']"):
            tag = soup.select_one(selector)
            if tag and tag.get("content"):
                content = tag["content"].strip()
                if content:
                    collected_texts.append(content)

        # Decode Cloudflare email protection spans/links
        for cf_el in soup.select("[data-cfemail]"):
            decoded = decode_cf_email(cf_el.get("data-cfemail", ""))
            if decoded:
                register_email(decoded, page_url)

        # Extract JSON-LD Organization / ContactPoint fields
        for ld_script in soup.select("script[type='application/ld+json']"):
            raw_json = (ld_script.string or "").strip()
            if not raw_json:
                continue
            try:
                data = json.loads(raw_json)
            except Exception:
                continue
            items = data if isinstance(data, list) else [data]
            for obj in items:
                if not isinstance(obj, dict):
                    continue
                if isinstance(obj.get("@graph"), list):
                    items.extend(g for g in obj["@graph"] if isinstance(g, dict))
                for key in ("description", "name", "legalName"):
                    val = obj.get(key)
                    if isinstance(val, str) and val.strip():
                        collected_texts.append(val.strip())
                em = obj.get("email")
                if isinstance(em, str):
                    register_email(em.replace("mailto:", ""), page_url)
                tel = obj.get("telephone")
                if isinstance(tel, str) and tel.strip() and tel.strip() not in phones and len(phones) < 3:
                    phones.append(tel.strip())
                cp = obj.get("contactPoint")
                cps = cp if isinstance(cp, list) else ([cp] if isinstance(cp, dict) else [])
                for c in cps:
                    if isinstance(c, dict):
                        if isinstance(c.get("email"), str):
                            register_email(c["email"].replace("mailto:", ""), page_url)
                        if isinstance(c.get("telephone"), str) and c["telephone"].strip() not in phones and len(phones) < 3:
                            phones.append(c["telephone"].strip())

    @classmethod
    def _parse_html_page(
        cls,
        soup: BeautifulSoup,
        page_url: str,
        collected_texts: List[str],
        register_email,
        people_candidates: List[Dict[str, Any]],
        phones: List[str],
    ) -> None:
        cls._extract_structured_metadata(soup, page_url, collected_texts, register_email, phones)

        for a in soup.select("a[href^='mailto:']"):
            em = a.get("href", "").replace("mailto:", "").split("?")[0].strip().lower()
            register_email(em, page_url)

        people_candidates.extend(cls.extract_people_from_html(soup, page_url))

        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        clean_text = soup.get_text(" ", strip=True)
        for em in cls.extract_emails_from_text(clean_text):
            register_email(em, page_url)
        for ph in PHONE_PATTERN.findall(clean_text):
            ph_clean = ph.strip()
            if ph_clean not in phones and len(phones) < 3:
                phones.append(ph_clean)

        if clean_text:
            collected_texts.append(clean_text[:1200])
