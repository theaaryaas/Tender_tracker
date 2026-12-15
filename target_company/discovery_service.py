import asyncio
import re
import xml.etree.ElementTree as ET
from typing import Dict, Any, List, Optional
from urllib.parse import urlparse, quote
import httpx
from bs4 import BeautifulSoup

from backend.core.config import settings
from target_company.presets import get_preset_by_id
from target_company.schemas import DiscoverRequest

# Platforms, directories, news, or job boards rather than target client websites
EXCLUDED_DOMAINS = {
    "google.com", "google.co.in", "bing.com", "duckduckgo.com", "yahoo.com",
    "youtube.com", "youtu.be", "linkedin.com", "facebook.com", "instagram.com",
    "twitter.com", "x.com", "reddit.com", "quora.com", "pinterest.com",
    "wikipedia.org", "wikidata.org", "wikimedia.org", "medium.com",
    "indiamart.com", "tradeindia.com", "justdial.com", "sulekha.com", "exportersindia.com",
    "clutch.co", "goodfirms.co", "ambitionbox.com", "glassdoor.com", "glassdoor.co.in",
    "naukri.com", "indeed.com", "foundit.in", "shine.com", "zaubacorp.com",
    "tofler.in", "thecompanycheck.com", "tracxn.com", "crunchbase.com",
    "bloomberg.com", "reuters.com", "economictimes.indiatimes.com", "livemint.com",
    "business-standard.com", "moneycontrol.com", "timesofindia.indiatimes.com",
    "ndtv.com", "thehindu.com", "hindustantimes.com", "amazon.in", "amazon.com",
    "flipkart.com", "github.com", "play.google.com", "apps.apple.com",
    "gem.gov.in", "eprocure.gov.in", "etenders.gov.in", "screener.in",
    "microsoft.com", "support.microsoft.com", "wikihow.com", "forbes.com",
    "directorsdirectory.com", "videolan.org", "videogameschronicle.com",
    "crowdstrike.com", "crowdfireapp.com", "crowdtangle.com",
    "securitysystemsnews.com", "delltechnologiescapital.com", "nectarsleep.com",
    "trafficinfratech.com", "exploringindia.org",
    "uidai.gov.in", "pmjay.gov.in", "jansuraksha.gov.in", "bhamashah.rajasthan.gov.in",
    "indiastudychannel.com", "tatanagar.com", "india.gov.in",
}

NON_COMPANY_NAME_WORDS = {
    "smart city", "safe city", "india", "delhi", "mumbai", "pune", "bengaluru",
    "noida", "ghaziabad", "traffic", "police", "government", "ministry", "covid",
    "news", "express", "times", "construction week", "tech observer",
}

POSITIVE_RELEVANCE_TERMS = (
    "cctv", "surveillance", "vms", "video management", "aitms", "itms", "atms",
    "anpr", "traffic management", "smart city", "safe city", "iccc",
    "command center", "command and control", "system integrator", "epc",
    "turnkey", "highway", "toll", "logistics", "warehouse", "container",
    "port", "terminal", "industrial", "perimeter", "access control",
    "camera", "nvr", "security solution", "infrastructure", "brts", "metro",
    "municipal", "corporation", "airport", "police", "transport", "rail", "authority",
)

NEGATIVE_NOISE_TERMS = (
    "penetration testing", "bug bounty", "ethical hacking", "cybersecurity training",
    "antivirus", "endpoint detection", "social media management", "web3",
    "cryptocurrency", "video game", "gaming", "mattress", "dvd ripper",
    "news publication", "subscribe to our magazine",
)


def normalize_domain(url: str) -> Optional[str]:
    """Extracts clean root-like hostname (without www.) from a URL or domain string."""
    raw = (url or "").strip()
    if not raw:
        return None
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    try:
        parsed = urlparse(raw)
        host = (parsed.netloc or "").lower().split(":")[0].strip()
        if host.startswith("www."):
            host = host[4:]
        if not host or "." not in host or " " in host:
            return None
        return host
    except Exception:
        return None


def is_excluded_domain(domain: str) -> bool:
    if not domain:
        return True
    is_indian_govt = domain.endswith((".gov.in", ".nic.in"))
    if not is_indian_govt and (domain.endswith(".gov") or ".gov." in domain):
        return True
    for bad in EXCLUDED_DOMAINS:
        if domain == bad or domain.endswith("." + bad):
            return True
    return False


def infer_sector(domain: str, company_name: str = "", buyer_type: str = "") -> str:
    """Classifies a target into 'Government / PSU' vs 'Private'."""
    d = (domain or "").lower()
    n = (company_name or "").lower()
    b = (buyer_type or "").lower()
    if d.endswith((".gov.in", ".nic.in", ".aero", ".res.in", ".ac.in")):
        return "Government / PSU"
    govt_markers = (
        "authority", "municipal", "corporation", "ministry", "department",
        "police", "metro rail", "port trust", "smart city", "brts",
        "railways", "bharat petroleum", "steel authority", "coal india",
        "ntpc", "ongc", "gail", "iocl", "nhai", "dimts", "refinery", "power grid",
    )
    if any(m in n for m in govt_markers) or "corp." in d or "mc." in d or "government" in b or "psu" in b:
        return "Government / PSU"
    return "Private"


def build_base_url(url_or_domain: str) -> str:
    raw = (url_or_domain or "").strip()
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    parsed = urlparse(raw)
    return f"{parsed.scheme}://{parsed.netloc}"


class DiscoveryService:
    """
    100% external internet B2B & Government discovery (does NOT pull from tenders DB):
    1. Seed URLs
    2. Project & Contract News (Google News RSS + Company Resolver — active buyer intent)
    3. Verified Wikipedia Directories (Smart Cities, Municipal Corps, Metro, Ports, PSUs, IT)
    4. Wikipedia Search + Wikidata Official Website Lookup
    5. OpenStreetMap Nominatim (Ports / Logistics / Industrial Parks / SEZs)
    6. GitHub Organizations (VMS / ANPR / Surveillance)
    """

    @staticmethod
    def _browser_headers() -> Dict[str, str]:
        return {
            "User-Agent": settings.USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-IN,en;q=0.9",
        }

    @staticmethod
    def _api_headers() -> Dict[str, str]:
        return {
            "User-Agent": "BitVividTenderTracker/1.0 (https://bitvividsolutions.com)",
            "Accept": "application/json",
        }

    @staticmethod
    def is_site_worth_analyzing(summary_text: str, is_seed: bool = False) -> tuple[bool, Optional[str]]:
        if is_seed:
            return (True, None) if len((summary_text or "").strip()) >= 40 else (False, "Website unreachable or empty.")

        text = (summary_text or "").strip()
        if len(text) < 80:
            return False, "Could not extract enough website content."

        low = text.lower()
        pos_hits = sum(1 for t in POSITIVE_RELEVANCE_TERMS if t in low)
        neg_hits = sum(1 for t in NEGATIVE_NOISE_TERMS if t in low)

        if neg_hits >= 1 and pos_hits < 2:
            return False, "Filtered out unrelated cybersecurity, media, or consumer site."
        if pos_hits == 0:
            return False, "No surveillance, VMS, AITMS, traffic, integrator, govt, or industrial signals found."
        return True, None

    @staticmethod
    def _extract_company_names_from_headline(headline: str) -> List[str]:
        core = re.split(r"\s+-\s+[^-]+$", headline or "")[0].strip()
        candidates: List[str] = []

        m_lead = re.match(
            r"^([A-Z][A-Za-z0-9&.\-']+(?:\s+[A-Z][A-Za-z0-9&.\-']+){0,4})\s+"
            r"(?:wins|bags|secures|deploys|launches|implements|partners|to\s+build|to\s+deploy|awarded|selected)\b",
            core,
        )
        if m_lead:
            candidates.append(m_lead.group(1).strip())

        m_obj = re.search(
            r"\b(?:onboards|selects|awards|hires|engages|taps|partners\s+with|roped\s+in)\s+"
            r"([A-Z][A-Za-z0-9&.\-']+(?:\s+[A-Z][A-Za-z0-9&.\-']+){0,4})",
            core,
        )
        if m_obj:
            candidates.append(m_obj.group(1).strip())

        for m_corp in re.findall(
            r"\b([A-Z][A-Za-z0-9&.\-]+(?:\s+[A-Z][A-Za-z0-9&.\-]+){0,3}\s+"
            r"(?:Technologies|Systems|Solutions|Infra|Infratech|Limited|Ltd|Pvt|Enterprises|Networks|Projects|India))\b",
            core,
        ):
            candidates.append(m_corp.strip())

        cleaned: List[str] = []
        seen = set()
        for c in candidates:
            low = c.lower()
            if len(c) < 4 or low in seen:
                continue
            if c.isupper() and len(c) <= 4:
                continue
            if any(bad == low or (len(c.split()) == 1 and bad in low) for bad in NON_COMPANY_NAME_WORDS):
                continue
            seen.add(low)
            cleaned.append(c)
        return cleaned

    @staticmethod
    def _is_indian_wikidata_entity(ent: Dict[str, Any], require_india: bool) -> bool:
        if not require_india:
            return True
        p17 = (ent.get("claims") or {}).get("P17") or []
        if not p17:
            return True
        country_ids = {
            ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value", {}).get("id")
            for c in p17
            if isinstance(((c.get("mainsnak") or {}).get("datavalue") or {}).get("value"), dict)
        }
        return "Q668" in country_ids

    @classmethod
    async def resolve_company_via_clearbit(
        cls, client: httpx.AsyncClient, company_name: str, limit: int = 1
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        try:
            resp = await client.get(
                "https://autocomplete.clearbit.com/v1/companies/suggest",
                params={"query": company_name},
                headers=cls._api_headers(),
                timeout=7.0,
            )
            if resp.status_code != 200:
                return results
            for item in (resp.json() or [])[:limit]:
                domain = normalize_domain(item.get("domain") or "")
                if not domain or is_excluded_domain(domain):
                    continue
                resolved_name = (item.get("name") or domain).strip()
                query_tokens = [t.lower() for t in re.findall(r"[A-Za-z]{3,}", company_name)]
                if query_tokens and not any(t in resolved_name.lower() or t in domain for t in query_tokens):
                    continue
                results.append({
                    "company_name": resolved_name[:255],
                    "domain": domain,
                    "website_url": f"https://{domain}",
                    "sector": infer_sector(domain, resolved_name),
                    "snippet": "",
                    "source_query": company_name,
                    "source_url": "https://autocomplete.clearbit.com",
                    "discovery_source": "Clearbit Resolver",
                })
        except Exception:
            pass
        return results

    @classmethod
    async def resolve_company_via_wikidata(
        cls, client: httpx.AsyncClient, name: str, limit: int = 1, require_india: bool = True
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        try:
            sr = await client.get(
                "https://www.wikidata.org/w/api.php",
                params={"action": "wbsearchentities", "search": name, "language": "en", "format": "json", "limit": 4},
                headers=cls._api_headers(),
                timeout=7.0,
            )
            if sr.status_code != 200:
                return results
            qids = [x["id"] for x in (sr.json().get("search") or []) if x.get("id")]
            if not qids:
                return results
            ent_resp = await client.get(
                "https://www.wikidata.org/w/api.php",
                params={"action": "wbgetentities", "ids": "|".join(qids), "props": "labels|claims", "languages": "en", "format": "json"},
                headers=cls._api_headers(),
                timeout=7.0,
            )
            if ent_resp.status_code != 200:
                return results
            for ent in (ent_resp.json().get("entities") or {}).values():
                if not cls._is_indian_wikidata_entity(ent, require_india=require_india):
                    continue
                p856 = (ent.get("claims") or {}).get("P856") or []
                if not p856:
                    continue
                site = (p856[0].get("mainsnak") or {}).get("datavalue", {}).get("value")
                domain = normalize_domain(site or "")
                if not domain or is_excluded_domain(domain):
                    continue
                label = ((ent.get("labels") or {}).get("en") or {}).get("value") or name
                results.append({
                    "company_name": label[:255],
                    "domain": domain,
                    "website_url": build_base_url(site),
                    "sector": infer_sector(domain, label),
                    "snippet": "",
                    "source_query": name,
                    "source_url": f"https://www.wikidata.org/wiki/{ent.get('id', '')}",
                    "discovery_source": "Wikidata",
                })
                if len(results) >= limit:
                    break
        except Exception:
            pass
        return results

    @classmethod
    async def _resolve_wiki_titles_to_websites(
        cls,
        client: httpx.AsyncClient,
        titles: List[str],
        source_label: str,
        source_query: str,
        require_india: bool,
        limit: int,
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        if not titles:
            return results
        for i in range(0, len(titles), 40):
            batch_titles = titles[i : i + 40]
            pp = await client.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "query", "titles": "|".join(batch_titles), "prop": "pageprops", "ppprop": "wikibase_item", "format": "json"},
                headers=cls._api_headers(),
            )
            if pp.status_code != 200:
                continue
            qids = [
                v.get("pageprops", {}).get("wikibase_item")
                for v in (pp.json().get("query") or {}).get("pages", {}).values()
                if v.get("pageprops", {}).get("wikibase_item")
            ]
            if not qids:
                continue
            for j in range(0, len(qids), 40):
                ent_resp = await client.get(
                    "https://www.wikidata.org/w/api.php",
                    params={
                        "action": "wbgetentities",
                        "ids": "|".join(qids[j : j + 40]),
                        "props": "labels|claims|descriptions",
                        "languages": "en",
                        "format": "json",
                    },
                    headers=cls._api_headers(),
                )
                if ent_resp.status_code != 200:
                    continue
                for qid, ent in (ent_resp.json().get("entities") or {}).items():
                    if not cls._is_indian_wikidata_entity(ent, require_india=require_india):
                        continue
                    p856 = (ent.get("claims") or {}).get("P856") or []
                    if not p856:
                        continue
                    site = (p856[0].get("mainsnak") or {}).get("datavalue", {}).get("value")
                    domain = normalize_domain(site or "")
                    if not domain or is_excluded_domain(domain):
                        continue
                    label = ((ent.get("labels") or {}).get("en") or {}).get("value") or domain
                    desc = ((ent.get("descriptions") or {}).get("en") or {}).get("value") or ""
                    wiki_slug = quote(label.replace(" ", "_"))
                    results.append({
                        "company_name": label[:255],
                        "domain": domain,
                        "website_url": build_base_url(site),
                        "sector": infer_sector(domain, label, desc),
                        "snippet": desc,
                        "source_query": source_query,
                        "source_url": f"https://en.wikipedia.org/wiki/{wiki_slug}",
                        "discovery_source": source_label,
                    })
                    if len(results) >= limit:
                        return results
        return results

    @classmethod
    async def search_wikipedia_list_companies(
        cls, list_pages: List[str], location: str, limit: int = 25
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        if not list_pages:
            return results
        require_india = "india" in (location or "india").lower()
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                for page_title in list_pages[:3]:
                    resp = await client.get(
                        "https://en.wikipedia.org/w/api.php",
                        params={"action": "query", "titles": page_title, "prop": "links", "plnamespace": 0, "pllimit": 120, "format": "json"},
                        headers=cls._api_headers(),
                    )
                    if resp.status_code != 200:
                        continue
                    pages = (resp.json().get("query") or {}).get("pages", {})
                    links = []
                    for p in pages.values():
                        for lnk in p.get("links") or []:
                            t = lnk.get("title", "")
                            if t and not t.startswith(("List of", "Category:", "Portal:")) and t not in ("India",):
                                links.append(t)
                    resolved = await cls._resolve_wiki_titles_to_websites(
                        client,
                        links[:100],
                        source_label="Wikipedia Directory",
                        source_query=page_title,
                        require_india=require_india,
                        limit=limit - len(results),
                    )
                    results.extend(resolved)
                    if len(results) >= limit:
                        break
        except Exception:
            pass
        return results

    @classmethod
    async def search_wikipedia_companies(cls, query: str, location: str = "India", limit: int = 10) -> List[Dict[str, Any]]:
        require_india = "india" in (location or "india").lower()
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                sr = await client.get(
                    "https://en.wikipedia.org/w/api.php",
                    params={"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": 15},
                    headers=cls._api_headers(),
                )
                if sr.status_code != 200:
                    return []
                titles = [x["title"] for x in (sr.json().get("query") or {}).get("search", [])]
                return await cls._resolve_wiki_titles_to_websites(
                    client,
                    titles,
                    source_label="Wikipedia + Wikidata",
                    source_query=query,
                    require_india=require_india,
                    limit=limit,
                )
        except Exception:
            return []

    @classmethod
    async def search_google_news_companies(
        cls, query: str, location: str, limit: int = 15
    ) -> List[Dict[str, Any]]:
        """Finds companies exhibiting active buyer intent in project/contract news via Google News RSS."""
        results: List[Dict[str, Any]] = []
        gl = "IN" if "india" in (location or "india").lower() else "US"
        require_india = gl == "IN"
        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                resp = await client.get(
                    "https://news.google.com/rss/search",
                    params={"q": query, "hl": f"en-{gl}", "gl": gl, "ceid": f"{gl}:en"},
                    headers=cls._browser_headers(),
                )
                if resp.status_code != 200:
                    return results
                root = ET.fromstring(resp.text)
                headlines = [
                    (it.findtext("title") or "", it.findtext("link") or "")
                    for it in root.findall(".//item")[:35]
                ]
                company_names: List[tuple[str, str, str]] = []
                seen_names = set()
                for title, article_link in headlines:
                    for name in cls._extract_company_names_from_headline(title):
                        if name.lower() not in seen_names:
                            seen_names.add(name.lower())
                            company_names.append((name, title, article_link))

                for name, headline, article_link in company_names[: limit * 2]:
                    resolved = await cls.resolve_company_via_clearbit(client, name, limit=1)
                    if not resolved:
                        resolved = await cls.resolve_company_via_wikidata(client, name, limit=1, require_india=require_india)
                    for item in resolved:
                        item["snippet"] = headline
                        item["source_query"] = query
                        item["source_url"] = article_link or item.get("source_url")
                        item["discovery_source"] = "Project News"
                        results.append(item)
                    if len(results) >= limit:
                        break
        except Exception:
            pass
        return results

    @classmethod
    def _parse_tradeindia_companies(cls, html_text: str) -> List[tuple[str, str]]:
        """Extracts unique (company_name, city) pairs from TradeIndia __NEXT_DATA__ JSON."""
        soup = BeautifulSoup(html_text, "html.parser")
        nd = soup.select_one("script#__NEXT_DATA__")
        if not nd or not nd.string:
            return []
        pairs: List[tuple[str, str]] = []
        seen = set()
        # Match nearby co_name and optional city inside seller objects
        for block in re.findall(r'\{[^{}]{0,600}"co_name"\s*:\s*"[^"]+"[^{}]{0,600}\}', nd.string):
            m_name = re.search(r'"co_name"\s*:\s*"([^"]+)"', block)
            if not m_name:
                continue
            name = m_name.group(1).encode("utf-8").decode("unicode_escape", "ignore").strip()
            if len(name) < 3 or name.lower() in seen:
                continue
            seen.add(name.lower())
            m_city = re.search(r'"city"\s*:\s*"([^"]+)"', block)
            city = m_city.group(1).strip() if m_city else ""
            pairs.append((name, city))
        if not pairs:
            for raw_name in re.findall(r'"co_name"\s*:\s*"([^"]+)"', nd.string):
                name = raw_name.encode("utf-8").decode("unicode_escape", "ignore").strip()
                if len(name) >= 3 and name.lower() not in seen:
                    seen.add(name.lower())
                    pairs.append((name, ""))
        return pairs

    @classmethod
    async def search_tradeindia_smbs(
        cls, preset_id: Optional[str], target_industry: str, location: str, limit: int = 15
    ) -> List[Dict[str, Any]]:
        """Finds small and mid-size private Indian B2B firms from TradeIndia public category pages."""
        slug_map = {
            "smart_city_si": ["cctv-surveillance-system", "ip-camera"],
            "highway_anpr_itms": ["boom-barrier", "cctv-surveillance-system"],
            "security_partners": ["ip-camera", "cctv-surveillance-system"],
            "logistics_ports": ["warehouse-management-system", "boom-barrier"],
            "industrial_campus": ["industrial-automation-system", "cctv-surveillance-system"],
        }
        ind_low = (target_industry or "").lower()
        if preset_id and preset_id in slug_map:
            slugs = slug_map[preset_id]
        elif "warehouse" in ind_low or "logistics" in ind_low or "port" in ind_low:
            slugs = ["warehouse-management-system", "boom-barrier"]
        elif "industrial" in ind_low or "plant" in ind_low or "factory" in ind_low:
            slugs = ["industrial-automation-system", "cctv-surveillance-system"]
        else:
            slugs = ["cctv-surveillance-system", "ip-camera"]

        results: List[Dict[str, Any]] = []
        loc_filter = (location or "India").split(",")[0].strip().lower()
        is_pan_india = loc_filter in ("india", "")

        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                smb_candidates: List[tuple[str, str, str]] = []
                seen_names = set()
                for slug in slugs[:2]:
                    cat_url = f"https://www.tradeindia.com/manufacturers/{slug}.html"
                    resp = await client.get(cat_url, headers=cls._browser_headers())
                    if resp.status_code != 200:
                        continue
                    for name, city in cls._parse_tradeindia_companies(resp.text):
                        if name.lower() in seen_names:
                            continue
                        if not is_pan_india and city and loc_filter not in city.lower():
                            continue
                        seen_names.add(name.lower())
                        smb_candidates.append((name, city, cat_url))

                for name, city, cat_url in smb_candidates[: limit * 3]:
                    clean_query = re.sub(
                        r"\b(?:PVT\.?|PRIVATE|LIMITED|LTD\.?|INDIA)\b",
                        "",
                        name,
                        flags=re.IGNORECASE,
                    ).strip(" .,")
                    if len(clean_query) < 3:
                        continue
                    resolved = await cls.resolve_company_via_clearbit(client, clean_query, limit=1)
                    if not resolved:
                        resolved = await cls.resolve_company_via_wikidata(
                            client, clean_query, limit=1, require_india=True
                        )
                    for item in resolved:
                        item["company_name"] = name[:255]
                        item["sector"] = "Private"
                        if city:
                            item["location"] = f"{city}, India"
                        item["source_query"] = cat_url.rsplit("/", 1)[-1]
                        item["source_url"] = cat_url
                        item["discovery_source"] = "TradeIndia SMB Directory"
                        results.append(item)
                    if len(results) >= limit:
                        break
        except Exception:
            pass
        return results

    @classmethod
    async def search_github_orgs(cls, location: str, limit: int = 6) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        loc_word = (location or "India").split(",")[0].strip()
        q = f'(surveillance OR cctv OR anpr OR vms OR "smart city") location:{loc_word} type:org'
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                sr = await client.get(
                    "https://api.github.com/search/users",
                    params={"q": q, "per_page": min(limit + 3, 12)},
                    headers=cls._api_headers(),
                )
                if sr.status_code != 200:
                    return results
                for item in (sr.json().get("items") or [])[:limit]:
                    org_url = item.get("url")
                    if not org_url:
                        continue
                    org_resp = await client.get(org_url, headers=cls._api_headers(), timeout=7.0)
                    if org_resp.status_code != 200:
                        continue
                    org = org_resp.json()
                    blog = (org.get("blog") or "").strip()
                    domain = normalize_domain(blog)
                    if not domain or is_excluded_domain(domain):
                        continue
                    name = (org.get("name") or org.get("login") or domain)[:255]
                    results.append({
                        "company_name": name,
                        "domain": domain,
                        "website_url": build_base_url(blog),
                        "sector": infer_sector(domain, name),
                        "snippet": org.get("description") or "",
                        "location": org.get("location") or loc_word,
                        "tagged_email": org.get("email"),
                        "source_query": q,
                        "source_url": org.get("html_url") or "https://github.com",
                        "discovery_source": "GitHub Organizations",
                    })
        except Exception:
            pass
        return results

    @classmethod
    async def search_osm_nominatim(cls, queries: List[str], location: str, limit: int = 8) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        loc = (location or "India").strip()
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                for q in queries[:3]:
                    resp = await client.get(
                        "https://nominatim.openstreetmap.org/search",
                        params={"q": f"{q} {loc}", "format": "json", "extratags": 1, "limit": 12},
                        headers=cls._api_headers(),
                    )
                    if resp.status_code != 200:
                        continue
                    for el in resp.json() or []:
                        et = el.get("extratags") or {}
                        website = et.get("website") or et.get("contact:website") or et.get("url") or ""
                        domain = normalize_domain(website)
                        if not domain or is_excluded_domain(domain):
                            continue
                        display = (el.get("display_name") or "").split(",")[0].strip() or domain
                        osm_type = el.get("osm_type", "node")
                        osm_id = el.get("osm_id", "")
                        results.append({
                            "company_name": display[:255],
                            "domain": domain,
                            "website_url": build_base_url(website),
                            "sector": infer_sector(domain, display),
                            "snippet": el.get("display_name") or "",
                            "location": loc,
                            "tagged_email": et.get("email") or et.get("contact:email"),
                            "tagged_phone": et.get("phone") or et.get("contact:phone"),
                            "source_query": f"{q} {loc}",
                            "source_url": f"https://www.openstreetmap.org/{osm_type}/{osm_id}" if osm_id else "https://nominatim.openstreetmap.org",
                            "discovery_source": "OpenStreetMap",
                        })
                        if len(results) >= limit:
                            return results
        except Exception:
            pass
        return results

    @classmethod
    def build_queries(cls, req: DiscoverRequest) -> List[str]:
        queries: List[str] = []
        if req.custom_queries:
            queries.extend([q.strip() for q in req.custom_queries if q and q.strip()])

        preset = get_preset_by_id(req.preset_id) if req.preset_id else None
        if preset and not queries:
            loc = (req.location or "India").strip()
            for q in preset.default_queries:
                queries.append(q if loc.lower() in q.lower() else f"{q} {loc}")

        if not queries:
            loc = (req.location or "India").strip()
            industry = (req.target_industry or "system integrator").strip()
            product = (req.product_focus or "VMS surveillance").strip()
            queries = [
                f"{industry} {loc}",
                f"{product.split(',')[0].strip()} company {loc}",
            ]
        return queries[:4]

    @classmethod
    async def discover_candidates(cls, req: DiscoverRequest) -> List[Dict[str, Any]]:
        """Collects external internet prospects based strictly on the user's selected source toggles."""
        seen_domains: Dict[str, Dict[str, Any]] = {}
        pool_target = min(80, max(req.max_companies * 2, req.max_companies + 15))

        def add_candidate(item: Dict[str, Any]):
            domain = item.get("domain")
            if not domain or is_excluded_domain(domain):
                return
            if domain not in seen_domains:
                if not item.get("sector"):
                    item["sector"] = infer_sector(domain, item.get("company_name", ""))
                seen_domains[domain] = item

        # 1. Direct Seed URLs / Domains
        for raw_seed in req.seed_urls:
            domain = normalize_domain(raw_seed)
            if domain and not is_excluded_domain(domain):
                add_candidate({
                    "company_name": domain,
                    "domain": domain,
                    "website_url": build_base_url(raw_seed),
                    "sector": infer_sector(domain, domain),
                    "snippet": "",
                    "is_seed": True,
                    "source_query": "Direct Seed URL",
                    "source_url": build_base_url(raw_seed),
                    "discovery_source": "Seed URL",
                })

        queries = cls.build_queries(req)
        loc = (req.location or "India").strip()
        preset = get_preset_by_id(req.preset_id) if req.preset_id else None
        wiki_lists = preset.osm_tags if preset and preset.osm_tags else ["Smart Cities Mission", "List of Indian IT companies"]

        tasks = []
        if req.include_tradeindia:
            tasks.append(
                cls.search_tradeindia_smbs(
                    req.preset_id, req.target_industry, loc, limit=max(12, req.max_companies // 2 + 5)
                )
            )

        if req.include_news:
            news_query = f"({queries[0]}) OR (system integrator wins CCTV OR smart city OR ITMS {loc})"
            tasks.append(cls.search_google_news_companies(news_query, loc, limit=18))
            for extra_q in queries[1:3]:
                tasks.append(cls.search_google_news_companies(extra_q, loc, limit=12))

        if req.include_wiki_lists:
            tasks.append(cls.search_wikipedia_list_companies(wiki_lists, loc, limit=25))

        if req.include_wiki_search:
            tasks.append(cls.search_wikipedia_companies(queries[0], location=loc, limit=10))
            for extra_q in queries[1:3]:
                tasks.append(cls.search_wikipedia_companies(extra_q, location=loc, limit=8))

        if req.include_osm:
            ind_low = (req.target_industry or "").lower()
            osm_queries = (
                ["logistics park", "container terminal", "port"]
                if ("logistics" in ind_low or "port" in ind_low or "warehouse" in ind_low)
                else ["industrial estate", "SEZ tech park", "municipal corporation"]
            )
            tasks.append(cls.search_osm_nominatim(osm_queries, loc, limit=8))

        if req.include_github:
            tasks.append(cls.search_github_orgs(loc, limit=6))

        if not tasks:
            return list(seen_domains.values())[:pool_target]

        batches = await asyncio.gather(*tasks, return_exceptions=True)
        valid_batches = [b for b in batches if isinstance(b, list) and b]
        max_len = max((len(b) for b in valid_batches), default=0)
        for i in range(max_len):
            for batch in valid_batches:
                if i < len(batch):
                    add_candidate(batch[i])
                    if len(seen_domains) >= pool_target:
                        return list(seen_domains.values())[:pool_target]

        return list(seen_domains.values())[:pool_target]
