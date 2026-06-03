"""
Telangana eProcurement (tender.telangana.gov.in)

Flow confirmed by inspection:
  1. Login page  → click "More..." (a.viewCurrentall) → guest session
  2. TenderDetailsHome.html# loads with a full search form
  3. Search input : #nTenderID  (Tender ID / IFB No / Name of Work)
  4. Submit       : input[value="Search"]  (NOT "Advanced Search")
  5. Results table: Dept | Tender ID | IFB No | Category | Name of Work |
                    ECV | Published Date | Bid Start | Bid Close
"""

import asyncio
import random
import logging
from playwright.async_api import async_playwright, TimeoutError as PWTimeout
from .base import BaseScraper, Callback
from .stealth import human_delay, human_type, human_click

logger = logging.getLogger(__name__)

LOGIN_URL = "https://tender.telangana.gov.in/login.html"
HOME_URL  = "https://tender.telangana.gov.in/TenderDetailsHome.html#"
BASE      = "https://tender.telangana.gov.in"


class TelanganaScraper(BaseScraper):
    name     = "Telangana"
    home_url = BASE

    async def _results_table(self, page):
        """Return the specific results table — the one containing the 'Tender ID' column."""
        # Telangana page has many tables (nav, header, content).
        # The results table is the one whose header row contains "Tender ID".
        for tbl in await page.locator("table").all():
            headers = await tbl.locator("th").all()
            for h in headers:
                if "tender id" in (await h.inner_text()).lower():
                    return tbl
        return None

    async def _extract_results(self, page, keyword: str, callback: Callback) -> int:
        """Extract all rows from the results table only."""
        count = 0
        tbl = await self._results_table(page)
        if not tbl:
            logger.info(f"[{self.name}] '{keyword}': _results_table returned None")
            return 0
        rows = await tbl.locator("tr").all()
        tds  = await tbl.locator("td").all()
        logger.info(f"[{self.name}] '{keyword}': {len(rows)} rows, {len(tds)} td cells")
        for row in rows[1:]:
            cells = await row.locator("td").all()
            logger.info(f"[{self.name}] row has {len(cells)} cells")
            if len(cells) < 5:
                continue
            try:
                texts = [(await c.inner_text()).strip() for c in cells]
                dept       = texts[0] if len(texts) > 0 else ""
                tender_id  = texts[1] if len(texts) > 1 else ""
                ifb_no     = texts[2] if len(texts) > 2 else ""
                work_name  = texts[4] if len(texts) > 4 else texts[-1]
                pub_date   = texts[6] if len(texts) > 6 else ""
                close_date = texts[8] if len(texts) > 8 else ""

                logger.info(f"[{self.name}] work_name='{work_name[:50]}' tender_id='{tender_id}'")

                if not work_name or len(work_name) < 5:
                    continue

                # Action column (last) has "View Tender Details" link
                link = None
                # Check action cell (last column) for "View Tender Details"
                for a in await cells[-1].locator("a").all():
                    if "View Tender" in (await a.inner_text()).strip():
                        link = await a.get_attribute("href")
                        break
                # Fallback: check Tender ID cell — use .all() not .first to avoid timeout
                if not link:
                    id_links = await cells[1].locator("a").all()
                    if id_links:
                        link = await id_links[0].get_attribute("href")
                url = (BASE + link if link and link.startswith("/")
                       else (link or HOME_URL))

                count += 1
                logger.info(f"[{self.name}] FIRING result callback count={count} url={url[:60]}")
                await callback({"type": "result", "tender": {
                    "title":      work_name,
                    "portal":     self.name,
                    "keyword":    keyword,
                    "ref_no":     tender_id or ifb_no,
                    "start_date": pub_date,
                    "end_date":   close_date,
                    "url":        url,
                    "dept":       dept,
                }})
            except Exception as e:
                logger.info(f"[{self.name}] row parse error: {e}")
        return count

    async def search(self, keywords, date_from: str = "", date_to: str = "",
                     callback: Callback = None) -> None:
        del date_from, date_to   # Telangana basic search has no date filter
        if isinstance(keywords, str):
            keywords = [keywords]

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=False,
                slow_mo=random.randint(100, 180),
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
            # No stealth — apply_stealth breaks Telangana's ASP.NET AJAX

            total = 0
            try:
                # ── Step 1: Login page → click "More..." ──────────────────────
                await callback({"type": "progress", "portal": self.name,
                                "message": "Opening Telangana portal (guest session)…"})
                await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
                await human_delay(2, 3)

                # Click "More..." to get guest session
                await page.click("a.viewCurrentall")
                await page.wait_for_load_state("domcontentloaded", timeout=15000)
                await human_delay(2, 3)

                if "TenderDetailsHome" not in page.url:
                    await callback({"type": "error", "portal": self.name,
                                    "message": "Could not navigate to tender home after clicking More."})
                    return

                async def _clear():
                    """Clear search — use JS funclear() directly; never wait on hidden button."""
                    try:
                        await page.evaluate("if(typeof funclear==='function') funclear();")
                    except Exception:
                        pass
                    # Also clear the input directly as fallback
                    try:
                        await page.fill("#nTenderID", "")
                    except Exception:
                        pass
                    await human_delay(0.5, 1.0)

                # ── Step 2: Search each keyword in the same session ───────────
                kw_total = len(keywords)
                for kw_idx, keyword in enumerate(keywords):
                    await callback({"type": "keyword_start", "keyword": keyword,
                                    "kw_index": kw_idx + 1, "kw_total": kw_total})
                    await callback({"type": "progress", "portal": self.name,
                                    "message": f"Searching Telangana: '{keyword}'…"})
                    try:
                        await page.wait_for_selector("#nTenderID", timeout=10000)
                        await human_type(page, "#nTenderID", keyword)
                        await page.click('input[value="Search"]:not([value="Advanced Search"])')

                        # Fixed 5s wait — enough for Telangana's AJAX to return.
                        # debug confirmed results load within ~4s.
                        await asyncio.sleep(5)
                        tbl = await self._results_table(page)
                        td_count = await tbl.locator("td").count() if tbl else 0
                        # td_count=1 means "No matching records found" colspan row — not real results
                        has_results = td_count > 1
                        logger.info(f"[{self.name}] '{keyword}': td_count={td_count} has_results={has_results}")

                        if not has_results:
                            await _clear()
                            continue

                        # Extract + paginate
                        n = await self._extract_results(page, keyword, callback)
                        total += n

                        page_num = 1
                        while page_num < 20:
                            # Scope Next button to the pager row below the results table
                            # to avoid matching nav links elsewhere on the page
                            nxt = page.locator(
                                "table + * a:has-text('Next'), "
                                "table + * a:has-text('»'), "
                                ".rgCurrentPage + * a, "
                                "a.rgPageNext"
                            )
                            if await nxt.count() > 0:
                                await nxt.first.click()
                                await page.wait_for_load_state("domcontentloaded", timeout=12000)
                                await human_delay(0.8, 1.5)
                                n = await self._extract_results(page, keyword, callback)
                                total += n
                                page_num += 1
                                if n == 0:
                                    break
                            else:
                                break

                        await _clear()
                        await human_delay(0.8, 1.5)

                    except Exception as e:
                        logger.warning(f"[{self.name}] keyword '{keyword}': {e}")
                        await _clear()
                        await human_delay(1, 2)

                    await callback({"type": "keyword_done", "keyword": keyword,
                                    "kw_index": kw_idx + 1, "kw_total": kw_total})

            except Exception as e:
                logger.exception(f"[{self.name}] {e}")
                await callback({"type": "error", "portal": self.name, "message": str(e)})
            finally:
                await browser.close()

        await callback({"type": "done", "portal": self.name, "count": total})
