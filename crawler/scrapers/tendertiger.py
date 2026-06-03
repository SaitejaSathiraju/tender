"""
Tender Tiger (tendertiger.com) — private aggregator with thousands of tenders
from central + state + PSU portals. Headed Playwright.
"""

import asyncio
import logging
from playwright.async_api import async_playwright, TimeoutError as PWTimeout
from .base import BaseScraper, Callback

logger = logging.getLogger(__name__)


class TenderTigerScraper(BaseScraper):
    name     = "Tender Tiger"
    home_url = "https://www.tendertiger.com"

    async def search(self, keywords: str, date_from: str, date_to: str,
                     callback: Callback) -> None:
        count = 0
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=False, slow_mo=120)
            ctx     = await browser.new_context(user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ))
            page = await ctx.new_page()

            try:
                await callback({"type": "progress", "portal": self.name,
                                "message": "Opening Tender Tiger…"})
                await page.goto(f"{self.home_url}/", wait_until="domcontentloaded", timeout=30000)

                # Try search box
                for sel in ['input[name="kw"]', '#kw', 'input[name="keyword"]',
                            'input[placeholder*="keyword" i]', 'input[placeholder*="search" i]']:
                    if await page.locator(sel).count() > 0:
                        await page.fill(sel, keywords)
                        break

                # Date fields
                for sel in ['#bidsubdate', 'input[name="bidsubdate"]',
                            'input[name="todate"]', '#todate']:
                    if await page.locator(sel).count() > 0:
                        await page.fill(sel, date_to)
                        break

                # Submit
                for sel in ['input[type="submit"]', 'button[type="submit"]',
                            'button:has-text("Search")', '#searchBtn', 'a:has-text("Search Tender")']:
                    if await page.locator(sel).count() > 0:
                        await page.click(sel)
                        break

                await asyncio.sleep(2)

                # CAPTCHA check
                if await page.locator(".g-recaptcha, #captcha, img[src*='captcha' i]").count() > 0:
                    await callback({"type": "captcha", "portal": self.name,
                                    "message": "Solve CAPTCHA in the Tender Tiger browser window."})
                    try:
                        await page.wait_for_selector(
                            "table tr td, .tender-list, .result-row",
                            timeout=180_000
                        )
                    except PWTimeout:
                        await callback({"type": "error", "portal": self.name,
                                        "message": "Timed out waiting for CAPTCHA."})
                        return
                else:
                    try:
                        await page.wait_for_selector(
                            "table tr, .tender-row, .result-row, .bid-list",
                            timeout=20000
                        )
                    except PWTimeout:
                        pass

                await callback({"type": "progress", "portal": self.name,
                                "message": "Extracting results…"})

                while True:
                    rows = await page.locator("table tr").all()
                    for row in rows:
                        cells = await row.locator("td").all()
                        if len(cells) < 3:
                            continue
                        try:
                            texts = [(await c.inner_text()).strip() for c in cells]
                            title = texts[1] if len(texts) > 1 and len(texts[1]) > 5 else texts[0]
                            if not title or len(title) < 6:
                                continue

                            link = None
                            for c in cells:
                                a = await c.locator("a").first.get_attribute("href")
                                if a:
                                    link = a
                                    break

                            url = (self.home_url + link
                                   if link and link.startswith("/")
                                   else (link or self.home_url))

                            # Try to find dates in cells
                            dates = [t for t in texts if "/" in t and len(t) < 25]
                            start_date = dates[0] if len(dates) > 0 else ""
                            end_date   = dates[1] if len(dates) > 1 else dates[0] if dates else ""

                            count += 1
                            await callback({"type": "result", "tender": {
                                "title":      title,
                                "portal":     self.name,
                                "ref_no":     texts[0] if texts else "",
                                "start_date": start_date,
                                "end_date":   end_date,
                                "url":        url,
                            }})
                        except Exception:
                            pass

                    nxt = page.locator("a:has-text('Next'), .pagination a[rel='next'], li.next a")
                    if await nxt.count() > 0:
                        await nxt.first.click()
                        await page.wait_for_load_state("networkidle", timeout=15000)
                        await asyncio.sleep(1)
                    else:
                        break

            except Exception as e:
                logger.exception(f"[{self.name}] error: {e}")
                await callback({"type": "error", "portal": self.name, "message": str(e)})
            finally:
                await browser.close()

        await callback({"type": "done", "portal": self.name, "count": count})
