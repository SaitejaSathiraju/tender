"""
Multi-portal Indian government tender scraper.
Keyword search only — no downloads, no CAPTCHA handling.
Covers Central, State, Metro, and Other portals.
"""

import asyncio
import logging
import re
from dataclasses import asdict, dataclass
from urllib.parse import quote_plus, urljoin

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

TIMEOUT = 20
MAX_CONCURRENT = 5
MAX_RESULTS_PER_PORTAL = 25

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-IN,en;q=0.9",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}


@dataclass
class Tender:
    title: str
    organization: str = ""
    tender_id: str = ""
    closing_date: str = ""
    published_date: str = ""
    portal_id: str = ""
    portal_name: str = ""
    portal_category: str = ""
    portal_url: str = ""
    detail_url: str = ""
    value: str = ""
    status: str = "active"

    def to_dict(self):
        return asdict(self)


# ── Portal registry ────────────────────────────────────────────────────────────
# type key:
#   "nic"        — NIC eProcurement platform (most state/PSU portals)
#   "nic_cppp"   — Central Public Procurement Portal (eprocure.gov.in)
#   "gem"        — Government e-Marketplace
#   "tender_tiger" — Tender Tiger aggregator
#   "nprocure"   — nprocure.com (Gujarat-style)
#   "static"     — JS-heavy / CAPTCHA / auth-wall → returns portal link only

PORTALS: dict[str, dict] = {

    # ── CENTRAL ──────────────────────────────────────────────────────────────
    "cppp": {
        "name": "Central Public Procurement Portal (CPPP)",
        "url": "https://eprocure.gov.in",
        "category": "Central",
        "type": "nic_cppp",
    },
    "defproc": {
        "name": "Defence eProcurement (MoD)",
        "url": "https://defproc.gov.in",
        "category": "Central",
        "type": "nic",
    },
    "gem": {
        "name": "GeM — Government e-Marketplace",
        "url": "https://gem.gov.in",
        "category": "Central",
        "type": "gem",
    },
    "eauction": {
        "name": "eAuction India",
        "url": "https://eauction.gov.in",
        "category": "Central",
        "type": "static",
    },
    "cpse": {
        "name": "Central Public Sector Enterprises",
        "url": "https://cpse.gov.in",
        "category": "Central",
        "type": "static",
    },
    "gem_cppp": {
        "name": "GeM – CPPP (ePublishing)",
        "url": "https://epublish.gov.in",
        "category": "Central",
        "type": "static",
    },
    "ireps": {
        "name": "Indian Railways E-Procurement (IREPS)",
        "url": "https://www.ireps.gov.in",
        "category": "Central",
        "type": "ireps",
    },
    "nmdc": {
        "name": "NMDC — National Mineral Development Corporation",
        "url": "https://www.nmdc.co.in",
        "category": "Central",
        "type": "static",
    },
    "railways": {
        "name": "Indian Railways",
        "url": "https://www.indianrailways.gov.in",
        "category": "Central",
        "type": "static",
    },
    "tender_tiger": {
        "name": "Tender Tiger (aggregator)",
        "url": "https://www.tendertiger.com",
        "category": "Central",
        "type": "tender_tiger",
    },

    # ── STATE ─────────────────────────────────────────────────────────────────
    "ap": {
        "name": "Andhra Pradesh eProcurement",
        "url": "https://apeprocurement.gov.in",
        "category": "State",
        "type": "nic",
    },
    "ap_ctd": {
        "name": "AP Commercial Taxes Dept (APCTD)",
        "url": "https://www.apctd.gov.in",
        "category": "State",
        "type": "static",
    },
    "apcrda": {
        "name": "AP Capital Region Development Authority",
        "url": "https://www.apcrda.gov.in",
        "category": "State",
        "type": "static",
    },
    "apsrtc": {
        "name": "APSRTC eProcurement",
        "url": "https://www.apsrtceprocurement.gov.in",
        "category": "State",
        "type": "static",
    },
    "arunachal": {
        "name": "Arunachal Pradesh eProcurement",
        "url": "https://arunachalpradesh.gov.in",
        "category": "State",
        "type": "nic",
    },
    "assam": {
        "name": "Assam Government eProcurement",
        "url": "https://assamtenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "bihar": {
        "name": "Bihar Govt. eProcurement",
        "url": "https://eproc.bihar.gov.in",
        "category": "State",
        "type": "nic",
    },
    "delhi": {
        "name": "Delhi eTendering System",
        "url": "https://govtprocurement.delhi.gov.in",
        "category": "State",
        "type": "nic",
    },
    "goa": {
        "name": "Goa Government eProcurement",
        "url": "https://goa.gov.in",
        "category": "State",
        "type": "static",
    },
    "gujarat": {
        "name": "Gujarat eProc-Suite (nprocure)",
        "url": "https://www.nprocure.com",
        "category": "State",
        "type": "nprocure",
    },
    "haryana": {
        "name": "Haryana eProcurement",
        "url": "https://etenders.hry.nic.in",
        "category": "State",
        "type": "nic",
    },
    "hp": {
        "name": "Himachal Pradesh eProcurement",
        "url": "https://hptenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "jk": {
        "name": "Jammu & Kashmir eProcurement",
        "url": "https://jktenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "jharkhand": {
        "name": "Jharkhand eProcurement",
        "url": "https://jharkhandtenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "karnataka": {
        "name": "Karnataka KPPP Portal",
        "url": "https://kppp.karnataka.gov.in",
        "category": "State",
        "type": "static",
    },
    "kerala": {
        "name": "Kerala eTendering System",
        "url": "https://etenders.kerala.gov.in",
        "category": "State",
        "type": "nic",
    },
    "mp": {
        "name": "Madhya Pradesh eProcurement",
        "url": "https://mptenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "maharashtra": {
        "name": "Maharashtra eProcurement",
        "url": "https://mahatenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "manipur": {
        "name": "Manipur eProcurement",
        "url": "https://manipurtenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "meghalaya": {
        "name": "Meghalaya eProcurement",
        "url": "https://meghalayatenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "mizoram": {
        "name": "Mizoram eProcurement",
        "url": "https://mizoramtenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "nagaland": {
        "name": "Nagaland Tenders",
        "url": "https://nagalandtenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "odisha": {
        "name": "Odisha eProcurement (tendersodisha)",
        "url": "https://tendersodisha.gov.in",
        "category": "State",
        "type": "nic",
    },
    "punjab": {
        "name": "Punjab eProcurement",
        "url": "https://etenders.punjab.gov.in",
        "category": "State",
        "type": "nic",
    },
    "rajasthan": {
        "name": "Rajasthan SPPP eProcurement",
        "url": "https://sppp.rajasthan.gov.in",
        "category": "State",
        "type": "nic",
    },
    "tn": {
        "name": "Tamil Nadu eProcurement (tntenders)",
        "url": "https://tntenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "telangana": {
        "name": "Telangana State eProcurement Portal",
        "url": "https://tender.telangana.gov.in",
        "category": "State",
        "type": "nic",
    },
    "tgsrtc": {
        "name": "TGSRTC Tenders",
        "url": "https://tgsrtc.com",
        "category": "State",
        "type": "static",
    },
    "tripura": {
        "name": "Tripura eProcurement",
        "url": "https://tripuratenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "up": {
        "name": "Uttar Pradesh eProcurement",
        "url": "https://etender.up.nic.in",
        "category": "State",
        "type": "nic",
    },
    "uttarakhand": {
        "name": "Uttarakhand eProcurement (uktenders)",
        "url": "https://uktenders.gov.in",
        "category": "State",
        "type": "nic",
    },
    "wb_fin": {
        "name": "West Bengal Finance Department",
        "url": "https://wbfin.nic.in",
        "category": "State",
        "type": "static",
    },
    "wb": {
        "name": "West Bengal eProcurement (wbtenders)",
        "url": "https://wbtenders.gov.in",
        "category": "State",
        "type": "nic",
    },

    # ── METRO ─────────────────────────────────────────────────────────────────
    "bangalore_metro": {
        "name": "Bangalore Metro (BMRCL)",
        "url": "https://www.bmrc.co.in",
        "category": "Metro",
        "type": "static",
    },
    "mumbai_metro": {
        "name": "Mumbai Metro (MMMOCL)",
        "url": "https://mmmocl.com",
        "category": "Metro",
        "type": "static",
    },
    "nagpur_metro": {
        "name": "Nagpur + Pune Metro (Maha Metro)",
        "url": "https://mahametro.org",
        "category": "Metro",
        "type": "static",
    },
    "chennai_metro": {
        "name": "Chennai Metro Rail (CMRL)",
        "url": "https://www.chennaimetrorail.org",
        "category": "Metro",
        "type": "static",
    },
    "gujarat_metro": {
        "name": "Gujarat Metro Rail Corporation (GMRC)",
        "url": "https://www.gujaratmetrorail.com",
        "category": "Metro",
        "type": "static",
    },
    "bengaluru_airport": {
        "name": "Bengaluru Airport (BIAL) eProcurement",
        "url": "https://bialtenders.com",
        "category": "Metro",
        "type": "static",
    },

    # ── OTHER ─────────────────────────────────────────────────────────────────
    "goa_shipyard": {
        "name": "Goa Shipyard Ltd",
        "url": "https://eprocuregsl.nic.in",
        "category": "Other",
        "type": "nic",
    },
    "midhani": {
        "name": "Mishra Dhatu Nigam (MIDHANI)",
        "url": "https://eprocuremidhani.nic.in",
        "category": "Other",
        "type": "nic",
    },
    "hsl": {
        "name": "Hindustan Shipyard Ltd",
        "url": "https://eprocurehsl.nic.in",
        "category": "Other",
        "type": "nic",
    },
    "bel": {
        "name": "Bharat Electronics Ltd",
        "url": "https://eprocurebel.co.in",
        "category": "Other",
        "type": "nic",
    },
    "chandigarh": {
        "name": "Chandigarh UT",
        "url": "https://chd.nic.in",
        "category": "Other",
        "type": "nic",
    },
    "puducherry": {
        "name": "Puducherry eTendering",
        "url": "https://pudutenders.gov.in",
        "category": "Other",
        "type": "nic",
    },
    "diu_daman": {
        "name": "Diu & Daman eProcurement",
        "url": "https://ddtenders.gov.in",
        "category": "Other",
        "type": "nic",
    },
    "dnh": {
        "name": "Dadra & Nagar Haveli eProcurement",
        "url": "https://dnhtenders.gov.in",
        "category": "Other",
        "type": "nic",
    },
    "andaman": {
        "name": "Andaman & Nicobar UT",
        "url": "https://andaman.gov.in",
        "category": "Other",
        "type": "nic",
    },
    "lakshadweep": {
        "name": "Lakshadweep eProcurement",
        "url": "https://tendersutl.gov.in",
        "category": "Other",
        "type": "nic",
    },
    "ladakh": {
        "name": "Ladakh UT eProcurement",
        "url": "https://ladakh.nic.in",
        "category": "Other",
        "type": "nic",
    },
    "bhel": {
        "name": "BHEL eProcurement",
        "url": "https://www.bhel.com",
        "category": "Other",
        "type": "static",
    },
    "ecil": {
        "name": "ECIL — Electronics Corporation of India",
        "url": "https://www.ecil.co.in",
        "category": "Other",
        "type": "static",
    },
    "railtel": {
        "name": "RailTel (eNivida)",
        "url": "https://www.envida.com",
        "category": "Other",
        "type": "static",
    },
    "iocl": {
        "name": "IOCL eProcurement",
        "url": "https://iocletenders.nic.in",
        "category": "Other",
        "type": "nic",
    },
}


# ── Helpers ────────────────────────────────────────────────────────────────────

def _kw_match(text: str, keyword: str) -> bool:
    return keyword.lower() in text.lower()


def _abs_url(base: str, href: str) -> str:
    if not href:
        return base
    if href.startswith("http"):
        return href
    return urljoin(base, href)


def _clean(text: str) -> str:
    return " ".join(text.split())


DATE_RE = re.compile(r"\d{1,2}[-/]\d{1,2}[-/]\d{2,4}")


def _parse_nic_table(html: str, base_url: str, keyword: str, portal_id: str, portal: dict) -> list[Tender]:
    """Parse NIC eProcurement result tables (shared across most portals)."""
    soup = BeautifulSoup(html, "lxml")
    results: list[Tender] = []

    # NIC uses several table class names across versions
    table = (
        soup.find("table", {"class": "list_table"})
        or soup.find("table", {"id": "table"})
        or soup.find("table", {"class": "tablebg"})
        or soup.find("table", {"class": "Table_lft"})
        or soup.find("table", {"summary": re.compile(r"tender", re.I)})
    )

    if not table:
        # Fallback: any table that has "tender" in its text
        for t in soup.find_all("table"):
            if "tender" in t.get_text().lower() and len(t.find_all("tr")) > 2:
                table = t
                break

    if not table:
        return results

    rows = table.find_all("tr")
    for row in rows[1:]:
        cells = row.find_all("td")
        if len(cells) < 3:
            continue

        texts = [_clean(c.get_text()) for c in cells]
        all_text = " ".join(texts)

        if not _kw_match(all_text, keyword):
            continue

        # Extract link from any anchor in the row
        link = ""
        for cell in cells:
            a = cell.find("a", href=True)
            if a:
                link = _abs_url(base_url, a["href"])
                break

        # Heuristic column mapping — NIC typically: SNo | Org | TenderId | Title | ... | Closing
        title = texts[3] if len(texts) > 3 else texts[-1]
        org = texts[1] if len(texts) > 1 else ""
        tender_id = texts[2] if len(texts) > 2 else ""
        closing = ""
        for t in reversed(texts):
            if DATE_RE.search(t):
                closing = t
                break

        if not title or len(title) < 5:
            continue

        results.append(Tender(
            title=title[:300],
            organization=org[:200],
            tender_id=tender_id[:100],
            closing_date=closing[:30],
            portal_id=portal_id,
            portal_name=portal["name"],
            portal_category=portal["category"],
            portal_url=base_url,
            detail_url=link,
        ))

        if len(results) >= MAX_RESULTS_PER_PORTAL:
            break

    return results


# ── Per-type scrapers ──────────────────────────────────────────────────────────

async def _scrape_nic_cppp(
    client: httpx.AsyncClient, portal_id: str, portal: dict, keyword: str
) -> tuple[list[Tender], str]:
    """Central Public Procurement Portal search."""
    base = portal["url"]
    kw_enc = quote_plus(keyword)

    # CPPP advanced search URL (works without CAPTCHA for keyword search)
    search_url = (
        f"{base}/eprocure/app?component=%24SearchString"
        f"&page=FrontEndTendersByOrganisation&service=page"
        f"&searchList_searchCriteria={kw_enc}"
        f"&searchList_searchCriteriaList=0&searchList_searchCriteriaList=1"
        f"&type=regular"
    )
    try:
        r = await client.get(search_url, headers=HEADERS, timeout=TIMEOUT, follow_redirects=True)
        if r.status_code == 200 and len(r.text) > 500:
            results = _parse_nic_table(r.text, base, keyword, portal_id, portal)
            if results:
                return results, "ok"
    except Exception as e:
        logger.debug(f"CPPP scrape error: {e}")

    return [], "limited"


async def _scrape_nic(
    client: httpx.AsyncClient, portal_id: str, portal: dict, keyword: str
) -> tuple[list[Tender], str]:
    """Generic NIC eProcurement portal search."""
    base = portal["url"]
    kw_enc = quote_plus(keyword)

    paths = [
        # NIC v2 (nicgep)
        f"/nicgep/app?component=%24SearchString&page=FrontEndAdvancedSearchResult"
        f"&service=page&searchList_searchCriteria={kw_enc}&searchList_searchCriteriaList=0",
        # NIC v1 (eprocure)
        f"/eprocure/app?component=%24SearchString&page=FrontEndAdvancedSearchResult"
        f"&service=page&searchList_searchCriteria={kw_enc}&searchList_searchCriteriaList=0",
        # Latest tenders (filter client-side)
        "/nicgep/app?page=FrontEndLatestActiveTenders&service=page",
        "/eprocure/app?page=FrontEndLatestActiveTenders&service=page",
    ]

    for path in paths:
        try:
            url = base + path
            r = await client.get(url, headers=HEADERS, timeout=TIMEOUT, follow_redirects=True)
            if r.status_code != 200 or len(r.text) < 500:
                continue
            results = _parse_nic_table(r.text, base, keyword, portal_id, portal)
            if results:
                return results, "ok"
        except Exception as e:
            logger.debug(f"NIC scrape error for {base}: {e}")
            continue

    return [], "limited"


async def _scrape_gem(
    client: httpx.AsyncClient, portal_id: str, portal: dict, keyword: str
) -> tuple[list[Tender], str]:
    """GeM public bid search."""
    kw_enc = quote_plus(keyword)
    results: list[Tender] = []

    # GeM public search endpoint
    try:
        api_url = (
            f"https://mkp.gem.gov.in/api/v1/bid_list_services/bids"
            f"?keyword={kw_enc}&page=1&page_size=25&active_bids=true"
        )
        r = await client.get(
            api_url,
            headers={**HEADERS, "Accept": "application/json"},
            timeout=TIMEOUT,
            follow_redirects=True,
        )
        if r.status_code == 200:
            try:
                data = r.json()
                bids = data.get("bids") or data.get("data") or data.get("results") or []
                for b in bids[:MAX_RESULTS_PER_PORTAL]:
                    results.append(Tender(
                        title=b.get("bid_title") or b.get("title") or b.get("name", ""),
                        organization=b.get("buyer_name") or b.get("organisation") or "GeM Buyer",
                        tender_id=b.get("bid_number") or b.get("id", ""),
                        closing_date=str(b.get("bid_closing_date") or b.get("closing_date") or ""),
                        published_date=str(b.get("bid_start_date") or b.get("start_date") or ""),
                        value=str(b.get("estimated_value") or b.get("value") or ""),
                        portal_id=portal_id,
                        portal_name=portal["name"],
                        portal_category=portal["category"],
                        portal_url=portal["url"],
                        detail_url=f"https://mkp.gem.gov.in/bids/alpha/{b.get('bid_number', '')}",
                    ))
                if results:
                    return results, "ok"
            except Exception:
                pass
    except Exception as e:
        logger.debug(f"GeM API error: {e}")

    # Fallback: scrape the public bids HTML page
    try:
        html_url = f"https://mkp.gem.gov.in/bids/alpha?keyword={kw_enc}"
        r = await client.get(html_url, headers=HEADERS, timeout=TIMEOUT, follow_redirects=True)
        if r.status_code == 200 and keyword.lower() in r.text.lower():
            soup = BeautifulSoup(r.text, "lxml")
            for card in soup.select(".bid-card, .gem-bid, [class*='bid'], [class*='tender']")[:MAX_RESULTS_PER_PORTAL]:
                title_el = card.select_one("h3, h4, .title, .bid-title")
                title = _clean(title_el.get_text()) if title_el else ""
                if title and _kw_match(title, keyword):
                    a = card.find("a", href=True)
                    results.append(Tender(
                        title=title,
                        portal_id=portal_id,
                        portal_name=portal["name"],
                        portal_category=portal["category"],
                        portal_url=portal["url"],
                        detail_url=_abs_url(portal["url"], a["href"]) if a else portal["url"],
                    ))
            if results:
                return results, "ok"
    except Exception as e:
        logger.debug(f"GeM HTML scrape error: {e}")

    return [], "limited"


async def _scrape_tender_tiger(
    client: httpx.AsyncClient, portal_id: str, portal: dict, keyword: str
) -> tuple[list[Tender], str]:
    """Tender Tiger public search."""
    kw_enc = quote_plus(keyword)
    results: list[Tender] = []

    try:
        url = f"https://www.tendertiger.com/new_tenders.aspx?keyword={kw_enc}&category=&state="
        r = await client.get(url, headers=HEADERS, timeout=TIMEOUT, follow_redirects=True)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "lxml")
            table = soup.find("table", {"id": "grdTender"}) or soup.find("table", {"class": re.compile(r"grid|tender", re.I)})
            if table:
                rows = table.find_all("tr")
                for row in rows[1:]:
                    cells = row.find_all("td")
                    if len(cells) < 3:
                        continue
                    texts = [_clean(c.get_text()) for c in cells]
                    if not _kw_match(" ".join(texts), keyword):
                        continue
                    a = row.find("a", href=True)
                    results.append(Tender(
                        title=texts[1] if len(texts) > 1 else texts[0],
                        organization=texts[2] if len(texts) > 2 else "",
                        closing_date=texts[-1] if DATE_RE.search(texts[-1]) else "",
                        portal_id=portal_id,
                        portal_name=portal["name"],
                        portal_category=portal["category"],
                        portal_url=portal["url"],
                        detail_url=_abs_url(portal["url"], a["href"]) if a else portal["url"],
                    ))
                    if len(results) >= MAX_RESULTS_PER_PORTAL:
                        break
                if results:
                    return results, "ok"
    except Exception as e:
        logger.debug(f"TenderTiger scrape error: {e}")

    return [], "limited"


async def _scrape_nprocure(
    client: httpx.AsyncClient, portal_id: str, portal: dict, keyword: str
) -> tuple[list[Tender], str]:
    """nprocure.com (Gujarat) search."""
    kw_enc = quote_plus(keyword)
    results: list[Tender] = []
    try:
        url = f"https://www.nprocure.com/FrontEnd/SearchTenders.aspx?query={kw_enc}"
        r = await client.get(url, headers=HEADERS, timeout=TIMEOUT, follow_redirects=True)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "lxml")
            for row in soup.select("table tr")[1:]:
                cells = row.find_all("td")
                if len(cells) < 3:
                    continue
                texts = [_clean(c.get_text()) for c in cells]
                if not _kw_match(" ".join(texts), keyword):
                    continue
                a = row.find("a", href=True)
                results.append(Tender(
                    title=texts[2] if len(texts) > 2 else texts[0],
                    organization=texts[1] if len(texts) > 1 else "",
                    tender_id=texts[0],
                    portal_id=portal_id,
                    portal_name=portal["name"],
                    portal_category=portal["category"],
                    portal_url=portal["url"],
                    detail_url=_abs_url(portal["url"], a["href"]) if a else portal["url"],
                ))
                if len(results) >= MAX_RESULTS_PER_PORTAL:
                    break
            if results:
                return results, "ok"
    except Exception as e:
        logger.debug(f"nprocure scrape error: {e}")
    return [], "limited"


async def _scrape_ireps(
    client: httpx.AsyncClient, portal_id: str, portal: dict, keyword: str
) -> tuple[list[Tender], str]:
    """IREPS (Indian Railways E-Procurement) search."""
    kw_enc = quote_plus(keyword)
    results: list[Tender] = []
    try:
        url = f"https://www.ireps.gov.in/ireps/tenderdetail?keyword={kw_enc}"
        r = await client.get(url, headers=HEADERS, timeout=TIMEOUT, follow_redirects=True)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "lxml")
            for row in soup.select("table tr")[1:]:
                cells = row.find_all("td")
                if len(cells) < 3:
                    continue
                texts = [_clean(c.get_text()) for c in cells]
                if not _kw_match(" ".join(texts), keyword):
                    continue
                a = row.find("a", href=True)
                results.append(Tender(
                    title=" ".join(texts[1:3])[:300],
                    organization="Indian Railways",
                    tender_id=texts[0],
                    portal_id=portal_id,
                    portal_name=portal["name"],
                    portal_category=portal["category"],
                    portal_url=portal["url"],
                    detail_url=_abs_url(portal["url"], a["href"]) if a else portal["url"],
                ))
                if len(results) >= MAX_RESULTS_PER_PORTAL:
                    break
            if results:
                return results, "ok"
    except Exception as e:
        logger.debug(f"IREPS scrape error: {e}")
    return [], "limited"


def _static_result(portal_id: str, portal: dict, keyword: str) -> tuple[list[Tender], str]:
    """For portals that require JS/auth, return a navigation entry."""
    return [
        Tender(
            title=f'Search "{keyword}" on {portal["name"]}',
            organization=portal["name"],
            portal_id=portal_id,
            portal_name=portal["name"],
            portal_category=portal["category"],
            portal_url=portal["url"],
            detail_url=portal["url"],
            status="manual",
        )
    ], "manual"


# ── Main search engine ─────────────────────────────────────────────────────────

async def _scrape_one(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    portal_id: str,
    portal: dict,
    keyword: str,
) -> dict:
    """Scrape a single portal and return a result envelope."""
    async with sem:
        ptype = portal.get("type", "static")
        try:
            if ptype == "nic_cppp":
                tenders, status = await _scrape_nic_cppp(client, portal_id, portal, keyword)
            elif ptype == "nic":
                tenders, status = await _scrape_nic(client, portal_id, portal, keyword)
            elif ptype == "gem":
                tenders, status = await _scrape_gem(client, portal_id, portal, keyword)
            elif ptype == "tender_tiger":
                tenders, status = await _scrape_tender_tiger(client, portal_id, portal, keyword)
            elif ptype == "nprocure":
                tenders, status = await _scrape_nprocure(client, portal_id, portal, keyword)
            elif ptype == "ireps":
                tenders, status = await _scrape_ireps(client, portal_id, portal, keyword)
            else:
                tenders, status = _static_result(portal_id, portal, keyword)
        except Exception as e:
            logger.error(f"Unexpected error scraping {portal_id}: {e}")
            tenders, status = [], "error"

        return {
            "portal_id": portal_id,
            "portal_name": portal["name"],
            "portal_category": portal["category"],
            "portal_url": portal["url"],
            "status": status,
            "count": len(tenders),
            "tenders": [t.to_dict() for t in tenders],
        }


async def search_tenders(
    keyword: str,
    portal_ids: list[str] | None = None,
    categories: list[str] | None = None,
    progress_cb=None,
) -> dict:
    """
    Search tenders across all (or selected) portals.

    Args:
        keyword:     Search keyword(s)
        portal_ids:  List of portal IDs to search (None = all)
        categories:  Filter by category list (None = all)
        progress_cb: Optional async callback(done, total, partial_result)

    Returns:
        {
          "keyword": str,
          "total_found": int,
          "portals_searched": int,
          "portals_limited": int,   # JS/auth-wall portals
          "results": [ portal_result, ... ]
        }
    """
    if not keyword.strip():
        return {"keyword": keyword, "total_found": 0, "portals_searched": 0, "portals_limited": 0, "results": []}

    # Build target portal list
    targets = {
        pid: p for pid, p in PORTALS.items()
        if (portal_ids is None or pid in portal_ids)
        and (categories is None or p["category"] in categories)
    }

    sem = asyncio.Semaphore(MAX_CONCURRENT)
    results = []
    done = 0
    total = len(targets)

    async with httpx.AsyncClient(verify=False, timeout=TIMEOUT) as client:
        tasks = [
            _scrape_one(client, sem, pid, portal, keyword)
            for pid, portal in targets.items()
        ]

        for coro in asyncio.as_completed(tasks):
            result = await coro
            results.append(result)
            done += 1
            if progress_cb:
                try:
                    await progress_cb(done, total, result)
                except Exception:
                    pass

    total_found = sum(r["count"] for r in results if r["status"] != "manual")
    portals_limited = sum(1 for r in results if r["status"] in ("limited", "error", "manual"))

    return {
        "keyword": keyword,
        "total_found": total_found,
        "portals_searched": total,
        "portals_limited": portals_limited,
        "results": results,
    }
