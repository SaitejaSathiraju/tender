"""
TenderWizard (tenderwizard.com) — large aggregator covering many state + central
govt portals. Playwright based, headed mode for any captcha.
"""

import asyncio
import logging
from playwright.async_api import async_playwright, TimeoutError as PWTimeout
from .base import BaseScraper, Callback

logger = logging.getLogger(__name__)

SEARCH_URL = "https://www.tenderwizard.com/INDIA"


class TenderWizardScraper(BaseScraper):
    name     = "TenderWizard"
    home_url = "https://www.tenderwizard.com"

    async def search(self, keywords: str, date_from: str, date_to: str,
                     callback: Callback) -> None:
        count = 0

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=False, slow_mo=150)
            ctx     = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36"
                )
            )
            page = await ctx.new_page()

            try:
                await callback({"type": "progress", "portal": self.name,
                                "message": "Opening TenderWizard…"})
                await page.goto(SEARCH_URL, wait_until="domcontentloaded", timeout=30000)

                # Search box varies; try common selectors
                for sel in ['input[name="kw"]', 'input[name="keyword"]',
                            'input[placeholder*="keyword" i]', '#txtKeyword']:
                    if await page.locator(sel).count() > 0:
                        await page.fill(sel, keywords)
                        break

                # Date range
                for sel in ['input[name="fromDate"]', '#fromDate', 'input[placeholder*="From" i]']:
                    if await page.locator(sel).count() > 0:
                        await page.fill(sel, date_from)
                        break
                for sel in ['input[name="toDate"]', '#toDate', 'input[placeholder*="To" i]']:
                    if await page.locator(sel).count() > 0:
                        await page.fill(sel, date_to)
                        break

                # Submit
                for sel in ['input[type="submit"]', 'button[type="submit"]',
                            'button:has-text("Search")', 'a:has-text("Search")']:
                    if await page.locator(sel).count() > 0:
                        await page.click(sel)
                        break

                # Captcha check
                await asyncio.sleep(2)
                if await page.locator("img[src*='captcha' i], #captcha, .g-recaptcha").count() > 0:
                    await callback({"type": "captcha", "portal": self.name,
                                    "message": "CAPTCHA detected — please solve it in the browser window."})
                    try:
                        await page.wait_for_selector(
                            "table.tenderTable, .tender-row, .bid-list, table tr td",
                            timeout=180_000
                        )
                    except PWTimeout:
                        await callback({"type": "error", "portal": self.name,
                                        "message": "Timed out waiting for CAPTCHA."})
                        return
                else:
                    try:
                        await page.wait_for_selector(
                            "table tr td, .tender-row, .bid-row",
                            timeout=20000
                        )
                    except PWTimeout:
                        await callback({"type": "error", "portal": self.name,
                                        "message": "No results page loaded."})
                        return

                await callback({"type": "progress", "portal": self.name,
                                "message": "Extracting results…"})

                while True:
                    # Generic row extraction — works across many TenderWizard layouts
                    rows = await page.locator("table tr").all()
                    for row in rows:
                        cells = await row.locator("td").all()
                        if len(cells) < 3:
                            continue
                        try:
                            texts = [(await c.inner_text()).strip() for c in cells]
                            link_el = await cells[0].locator("a").first.get_attribute("href")
                            if not link_el:
                                link_el = await row.locator("a").first.get_attribute("href")

                            title    = texts[0] or texts[1]
                            end_date = next((t for t in texts[2:] if "/" in t or "-" in t), "")
                            url = (self.home_url + link_el
                                   if link_el and link_el.startswith("/")
                                   else (link_el or self.home_url))

                            if title and len(title) > 5:
                                count += 1
                                await callback({"type": "result", "tender": {
                                    "title":      title,
                                    "portal":     self.name,
                                    "ref_no":     texts[1] if len(texts) > 1 else "",
                                    "start_date": date_from,
                                    "end_date":   end_date,
                                    "url":        url,
                                }})
                        except Exception:
                            pass

                    # Next page
                    nxt = page.locator("a:has-text('Next'), a:has-text('»'), .pagination a[rel='next']")
                    if await nxt.count() > 0:
                        await nxt.first.click()
                        await page.wait_for_load_state("networkidle", timeout=15000)
                        await asyncio.sleep(1)
                    else:
                        break

            except Exception as e:
                logger.exception(f"TenderWizard error: {e}")
                await callback({"type": "error", "portal": self.name, "message": str(e)})
            finally:
                await browser.close()

        await callback({"type": "done", "portal": self.name, "count": count})
