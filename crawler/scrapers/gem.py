"""
GeM — Government e-Marketplace (bidplus.gem.gov.in/all-bids)

Structure confirmed:
  - Search input : #searchBid  (Enter to submit, no CAPTCHA)
  - Each bid     : a.bid_no_hover  href="/showbidDocument/<id>"
  - Card text    : BID NO | Items | Quantity | Department | Start Date | End Date
"""

import re
import random
import logging
from playwright.async_api import async_playwright, TimeoutError as PWTimeout
from .base import BaseScraper, Callback
from .stealth import apply_stealth, human_delay, human_type

logger = logging.getLogger(__name__)

BASE    = "https://bidplus.gem.gov.in"
SEARCH  = f"{BASE}/all-bids"

_DATE_RE = re.compile(
    r'(?:Start\s*Date|End\s*Date)\s*[:\xa0]*\s*([0-9\-/ :APMapm]+)',
    re.IGNORECASE
)
_ITEM_RE = re.compile(r'Items?\s*[:\xa0]+\s*(.+)', re.IGNORECASE)


def _parse_card(text: str, bid_no: str, href: str) -> dict:
    """Extract structured fields from a raw card text block."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]

    # Title = Items line
    title = bid_no
    for line in lines:
        m = _ITEM_RE.search(line)
        if m:
            title = m.group(1).strip().rstrip('…').strip()
            break

    # Dates
    dates = _DATE_RE.findall(text)
    start_date = dates[0].strip() if len(dates) > 0 else ""
    end_date   = dates[1].strip() if len(dates) > 1 else ""

    # Department (line after "Department Name And Address:")
    dept = ""
    for i, line in enumerate(lines):
        if "department name" in line.lower() and i + 1 < len(lines):
            dept = lines[i + 1]
            break

    url = (BASE + href) if href and href.startswith("/") else (href or SEARCH)

    return {
        "title":      f"{title}",
        "portal":     "GeM",
        "ref_no":     bid_no,
        "start_date": start_date,
        "end_date":   end_date,
        "url":        url,
        "dept":       dept,
    }


class GeMScraper(BaseScraper):
    name     = "GeM"
    home_url = BASE

    async def _extract_page(self, page, keyword: str, seen: set, callback: Callback) -> int:
        """Extract all unique bids from the current results page."""
        new = 0
        bid_links = await page.locator("a.bid_no_hover").all()
        for link in bid_links:
            try:
                href   = await link.get_attribute("href") or ""
                bid_no = (await link.inner_text()).strip()
                if (not bid_no or not bid_no.startswith("GEM/")
                        or "/R/" in bid_no or bid_no in seen):
                    continue
                seen.add(bid_no)
                card = link.locator(
                    "xpath=ancestor::div[contains(@class,'panel') "
                    "or contains(@class,'card') "
                    "or contains(@class,'bid')][1]"
                )
                card_text = (
                    await card.inner_text()
                    if await card.count() > 0
                    else await link.locator("xpath=ancestor::div[4]").inner_text()
                )
                tender = _parse_card(card_text, bid_no, href)
                tender["keyword"] = keyword
                new += 1
                await callback({"type": "result", "tender": tender})
            except Exception as e:
                logger.debug(f"GeM extract error: {e}")
        return new

    async def _search_keyword(self, page, keyword: str,
                               seen: set, callback: Callback) -> int:
        """Search one keyword on an already-open GeM page. Returns count."""
        await callback({"type": "progress", "portal": self.name,
                        "message": f"Searching GeM: '{keyword}'…"})
        await page.wait_for_selector("#searchBid", timeout=10000)
        await human_type(page, "#searchBid", keyword)
        await page.keyboard.press("Enter")
        try:
            await page.wait_for_selector("a.bid_no_hover, .no-data", timeout=18000)
        except PWTimeout:
            return 0

        count = 0
        page_num = 1
        consecutive_empty = 0
        while page_num <= 15:
            n = await self._extract_page(page, keyword, seen, callback)
            count += n
            if n == 0:
                consecutive_empty += 1
                if consecutive_empty >= 2:
                    break
            else:
                consecutive_empty = 0

            nxt = page.locator(
                "li.active + li a, "
                ".pagination li:not(.disabled) a:has-text('›'), "
                ".pagination a:has-text('Next'), "
                "a[aria-label='Next page'], a[rel='next']"
            )
            if await nxt.count() > 0:
                page_num += 1
                await nxt.first.click()
                try:
                    await page.wait_for_selector("a.bid_no_hover", timeout=12000)
                except PWTimeout:
                    break
                await human_delay(0.8, 1.5)
            else:
                break
        return count

    async def search(self, keywords, date_from: str = "", date_to: str = "",
                     callback: Callback = None) -> None:
        """Search all keywords in ONE browser session (no repeated setup overhead)."""
        del date_from, date_to  # GeM basic search has no date filter
        if isinstance(keywords, str):
            keywords = [keywords]

        await callback({"type": "progress", "portal": self.name,
                        "message": "Opening GeM…"})

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=False,
                slow_mo=random.randint(80, 140),
                args=["--disable-blink-features=AutomationControlled"],
            )
            ctx = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                locale="en-IN",
                timezone_id="Asia/Kolkata",
            )
            page = await ctx.new_page()
            await apply_stealth(page)

            count = 0
            seen: set = set()   # global dedup across all keywords

            try:
                await page.goto(SEARCH, wait_until="domcontentloaded", timeout=30000)
                await human_delay(2, 3)
                await page.wait_for_selector("#searchBid", timeout=15000)

                kw_total = len(keywords)
                for kw_idx, keyword in enumerate(keywords):
                    await callback({"type": "keyword_start", "keyword": keyword,
                                    "kw_index": kw_idx + 1, "kw_total": kw_total})
                    try:
                        n = await self._search_keyword(page, keyword, seen, callback)
                        count += n
                    except Exception as e:
                        logger.warning(f"[GeM] keyword '{keyword}' error: {e}")
                    await callback({"type": "keyword_done", "keyword": keyword,
                                    "kw_index": kw_idx + 1, "kw_total": kw_total})
                    await human_delay(1.5, 2.5)

            except Exception as e:
                logger.exception(f"[GeM] {e}")
                await callback({"type": "error", "portal": self.name, "message": str(e)})
            finally:
                await browser.close()

        await callback({"type": "done", "portal": self.name, "count": count})
