"""
CPPP — Central Public Procurement Portal (eprocure.gov.in)
Session-aware: always loads home first to establish the Java session cookie,
then navigates to the search form.
"""

import asyncio
import logging
from playwright.async_api import async_playwright, TimeoutError as PWTimeout
from .base import BaseScraper, Callback

logger = logging.getLogger(__name__)

HOME_URL   = "https://eprocure.gov.in/eprocure/app"
SEARCH_URL = "https://eprocure.gov.in/eprocure/app?page=FrontEndTenderSearchDocument&service=page"


class CPPPScraper(BaseScraper):
    name     = "CPPP"
    home_url = HOME_URL

    async def search(self, keywords: str, date_from: str, date_to: str,
                     callback: Callback) -> None:
        count = 0
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=False, slow_mo=200)
            ctx = await browser.new_context(user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ))
            page = await ctx.new_page()

            try:
                # ── Step 1: Land on homepage to get session cookie ────────────
                await callback({"type": "progress", "portal": self.name,
                                "message": "Establishing session on CPPP…"})
                await page.goto(HOME_URL, wait_until="networkidle", timeout=40000)
                await asyncio.sleep(2)

                # ── Step 2: Navigate to BASIC search (not Advance Search) ────
                found_search = False
                for sel in [
                    # Exact text matches — avoids picking "Advance Search" by mistake
                    'a:text-is("Search Tender")',
                    'a:text-is("Tender Search")',
                    # href-based — FrontEndTenderSearch = basic; Advanced = captcha-gated
                    'a[href*="FrontEndTenderSearch"]:not([href*="Advanced"])',
                    'a[href*="SearchDocument"]:not([href*="Advanc"])',
                    # Fallback: any search link that isn't "Advanced"
                    'a:has-text("Search Tender"):not(:has-text("Advanc"))',
                ]:
                    if await page.locator(sel).count() > 0:
                        await page.click(sel)
                        await page.wait_for_load_state("domcontentloaded", timeout=15000)
                        await asyncio.sleep(1)
                        found_search = True
                        break

                if not found_search:
                    # fallback direct navigation — session should now be set
                    await page.goto(SEARCH_URL, wait_until="domcontentloaded", timeout=30000)
                    await asyncio.sleep(2)

                # ── Step 3: Detect session-expired page and retry once ────────
                body = await page.content()
                if "session" in body.lower() and ("timeout" in body.lower() or "expired" in body.lower()):
                    await callback({"type": "progress", "portal": self.name,
                                    "message": "Session expired — reloading…"})
                    await page.goto(HOME_URL, wait_until="networkidle", timeout=40000)
                    await asyncio.sleep(3)
                    await page.goto(SEARCH_URL, wait_until="domcontentloaded", timeout=30000)
                    await asyncio.sleep(2)

                # ── Step 4: Fill keyword ──────────────────────────────────────
                kw_sel = 'input[name="searchFormInput"], #searchInput, input[type="text"]'
                try:
                    await page.wait_for_selector(kw_sel, timeout=15000)
                    await page.fill(kw_sel, keywords)
                except PWTimeout:
                    await callback({"type": "error", "portal": self.name,
                                    "message": "Search form not found. The portal may have changed its layout."})
                    return

                # ── Step 5: CAPTCHA ───────────────────────────────────────────
                if await page.locator("#captchaImage, img[src*='captcha']").count() > 0:
                    await callback({"type": "captcha", "portal": self.name,
                                    "message": "Solve the CAPTCHA in the CPPP browser window, then click Search."})
                    try:
                        await page.wait_for_selector("table.list_table, .tableheader",
                                                      timeout=180_000)
                    except PWTimeout:
                        await callback({"type": "error", "portal": self.name,
                                        "message": "Timed out waiting for CAPTCHA."})
                        return
                else:
                    for sel in [
                        'input[type="submit"]:not([value*="Advanc" i])',
                        'button[type="submit"]:not(:has-text("Advanc"))',
                        'button:has-text("Search"):not(:has-text("Advanc"))',
                        'input[value="Search"]',
                        '#searchBtn',
                    ]:
                        if await page.locator(sel).count() > 0:
                            await page.click(sel)
                            break
                    try:
                        await page.wait_for_selector("table.list_table, .no-records",
                                                      timeout=25000)
                    except PWTimeout:
                        await callback({"type": "error", "portal": self.name,
                                        "message": "Results page did not load."})
                        return

                await callback({"type": "progress", "portal": self.name, "message": "Extracting…"})

                # ── Step 6: Paginate & extract ────────────────────────────────
                while True:
                    rows = await page.locator("table.list_table tr").all()
                    for row in rows[1:]:
                        cells = await row.locator("td").all()
                        if len(cells) < 3:
                            continue
                        try:
                            ref_no     = (await cells[0].inner_text()).strip()
                            title      = (await cells[1].inner_text()).strip()
                            start_date = (await cells[2].inner_text()).strip() if len(cells) > 2 else ""
                            end_date   = (await cells[3].inner_text()).strip() if len(cells) > 3 else ""
                            link = await cells[1].locator("a").first.get_attribute("href")
                            url  = ("https://eprocure.gov.in" + link
                                    if link and link.startswith("/") else (link or HOME_URL))
                            if title and len(title) > 4:
                                count += 1
                                await callback({"type": "result", "tender": {
                                    "title": title, "portal": self.name,
                                    "ref_no": ref_no, "start_date": start_date,
                                    "end_date": end_date, "url": url,
                                }})
                        except Exception:
                            pass

                    nxt = page.locator("a:has-text('Next'), a.nextpage")
                    if await nxt.count() > 0:
                        await nxt.first.click()
                        await page.wait_for_load_state("networkidle", timeout=15000)
                        await asyncio.sleep(1)
                    else:
                        break

            except Exception as e:
                logger.exception(f"[CPPP] {e}")
                await callback({"type": "error", "portal": self.name, "message": str(e)})
            finally:
                await browser.close()

        await callback({"type": "done", "portal": self.name, "count": count})
