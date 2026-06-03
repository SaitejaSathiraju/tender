"""
Generic NIC eProcurement scraper — stealth + multi-keyword + one session per portal.

Architecture: ONE browser session per portal, searches ALL keywords sequentially.
This is ~100x fewer browser sessions vs opening a new browser per keyword,
and looks far more human to bot-detection systems.
"""

import asyncio
import random
import logging
from playwright.async_api import async_playwright, TimeoutError as PWTimeout, Error as PWError
from .base import BaseScraper, Callback
from .stealth import apply_stealth, human_delay, human_type, human_click

logger = logging.getLogger(__name__)

CANDIDATE_PATHS = [
    "/nicgep/app",
    "/kppp/app",
    "/sppp/app",
    "/eprocure/app",
    "/app",
    "/eproc/app",
]

_SESSION_PHRASES = ("timed out", "expired", "timeout", "inactive", "has expired", "restart")
_NOT_FOUND       = ("page not found", "page-not-found", "404", "could not be found",
                    "does not exist", "no page found", "requested url was not found",
                    "error 404")


def _is_session_error(html: str) -> bool:
    lc = html.lower()
    return "session" in lc and any(p in lc for p in _SESSION_PHRASES)


def _is_not_found(html: str) -> bool:
    lc = html.lower()
    return any(p in lc for p in _NOT_FOUND)


def _has_search_form(html: str) -> bool:
    if _is_not_found(html):
        return False
    lc = html.lower()
    return "searchforminput" in lc or (
        "search tender" in lc and "procurement" in lc
    )


class NICPortalScraper(BaseScraper):
    domain:      str = ""
    search_path: str = ""   # empty = auto-detect
    home_url:    str = ""

    @property
    def _base(self):
        return f"https://{self.domain}"

    def _search_url(self, path: str) -> str:
        return (f"{self._base}{path}"
                "?page=FrontEndTenderSearchDocument&service=page")

    # ── Browser factory ───────────────────────────────────────────────────────

    async def _make_browser(self, playwright):
        browser = await playwright.chromium.launch(
            headless=False,
            slow_mo=random.randint(80, 150),
            args=["--start-maximized", "--disable-blink-features=AutomationControlled"],
        )
        ctx = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1366, "height": 768},
            locale="en-IN",
            timezone_id="Asia/Kolkata",
            extra_http_headers={
                "Accept-Language": "en-IN,en;q=0.9,hi;q=0.8",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            },
        )
        page = await ctx.new_page()
        await apply_stealth(page)
        await page.evaluate(
            f"document.title = '🔍 {self.name} — TenderCrawler'"
        )
        return browser, page

    # ── Path detection ────────────────────────────────────────────────────────

    async def _detect_path(self, page) -> str | None:
        """Navigate home to get session cookie, then probe paths for the search form."""
        # Home page first — establishes session + cookies
        first_path = self.search_path or CANDIDATE_PATHS[0]
        try:
            await page.goto(f"{self._base}{first_path}",
                            wait_until="domcontentloaded", timeout=35000)
            await human_delay(3, 5)
        except (PWTimeout, PWError) as e:
            logger.warning(f"[{self.name}] Home load error: {e}")
            return None

        paths = ([self.search_path] if self.search_path else []) + \
                [p for p in CANDIDATE_PATHS if p != self.search_path]

        for path in paths:
            try:
                resp = await page.goto(
                    self._search_url(path),
                    wait_until="domcontentloaded",
                    timeout=20000,
                    referer=f"{self._base}{first_path}",
                )
                if resp and resp.status >= 400:
                    logger.debug(f"[{self.name}] {path} → HTTP {resp.status}")
                    continue
                await human_delay(1, 2)
                html = await page.content()
                if _has_search_form(html) and not _is_session_error(html):
                    logger.info(f"[{self.name}] ✓ working path: {path}")
                    return path
            except (PWTimeout, PWError) as e:
                logger.debug(f"[{self.name}] path {path}: {e}")
            await asyncio.sleep(random.uniform(0.5, 1.2))

        return None

    # ── Single-keyword search on already-open page ────────────────────────────

    async def _search_one_keyword(self, page, keyword: str, working_path: str,
                                   callback: Callback) -> int:
        """Fill and submit the search form for one keyword. Returns result count."""
        count = 0

        # Navigate to search form (reuse session)
        try:
            resp = await page.goto(
                self._search_url(working_path),
                wait_until="domcontentloaded",
                timeout=25000,
                referer=f"{self._base}{working_path}",
            )
            if resp and resp.status >= 400:
                await callback({"type": "error", "portal": self.name,
                                "message": f"HTTP {resp.status} on search page."})
                return 0
        except (PWTimeout, PWError) as e:
            await callback({"type": "error", "portal": self.name,
                            "message": f"Navigation error: {e}"})
            return 0

        await human_delay(1.5, 3)

        # Session-expired check
        html = await page.content()
        if _is_session_error(html):
            await callback({"type": "progress", "portal": self.name,
                            "message": "Session expired — reloading…"})
            await page.goto(f"{self._base}{working_path}",
                            wait_until="domcontentloaded", timeout=30000)
            await human_delay(4, 6)
            await page.goto(self._search_url(working_path),
                            wait_until="domcontentloaded", timeout=25000,
                            referer=f"{self._base}{working_path}")
            await human_delay(2, 3)

        # Fill keyword
        kw_sel = (
            'input[name="searchFormInput"], '
            '#searchInput, input[name="keyword"], '
            'input[placeholder*="keyword" i]'
        )
        try:
            await page.wait_for_selector(kw_sel, timeout=12000)
            await human_type(page, kw_sel, keyword)
        except PWTimeout:
            await callback({"type": "error", "portal": self.name,
                            "message": f"Search input not found for '{keyword}'"})
            return 0

        # CAPTCHA check
        if await page.locator("#captchaImage, img[src*='captcha' i], .g-recaptcha").count() > 0:
            await page.evaluate(
                f"document.title = '🔐 {self.name} — SOLVE CAPTCHA: {keyword}'"
            )
            await callback({
                "type": "captcha", "portal": self.name,
                "message": (f"[{self.name}] CAPTCHA for keyword '{keyword}'. "
                            f"Solve it in the browser window titled "
                            f"'🔐 {self.name} — SOLVE CAPTCHA: {keyword}', then click Search."),
            })
            try:
                await page.wait_for_selector("table.list_table, .no-records",
                                              timeout=180_000)
            except PWTimeout:
                return 0
        else:
            # Click Search (avoid "Advance Search")
            submitted = False
            for sel in [
                'input[type="submit"]:not([value*="Advanc" i])',
                'button[type="submit"]:not(:has-text("Advanc"))',
                'input[value="Search"]', 'input[value="Go"]',
                '#searchBtn',
            ]:
                if await page.locator(sel).count() > 0:
                    await human_click(page, sel)
                    submitted = True
                    break
            if not submitted:
                await page.keyboard.press("Enter")

            try:
                await page.wait_for_selector("table.list_table, .no-records",
                                              timeout=20000)
            except PWTimeout:
                return 0

        await callback({"type": "progress", "portal": self.name,
                        "message": f"Extracting results for '{keyword}'…"})

        # Paginate & extract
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
                    link       = await cells[1].locator("a").first.get_attribute("href")
                    url        = (f"{self._base}{link}"
                                  if link and link.startswith("/")
                                  else (link or self._base))
                    if title and len(title) > 4:
                        count += 1
                        await callback({"type": "result", "tender": {
                            "title": title, "portal": self.name, "keyword": keyword,
                            "ref_no": ref_no, "start_date": start_date,
                            "end_date": end_date, "url": url,
                        }})
                except Exception:
                    pass

            nxt = page.locator("a:has-text('Next'), a.nextpage, li.next > a")
            if await nxt.count() > 0:
                await human_click(page, "a:has-text('Next'), a.nextpage")
                await page.wait_for_load_state("domcontentloaded", timeout=15000)
                await human_delay(1, 2)
            else:
                break

        return count

    # ── Public entry point ────────────────────────────────────────────────────

    async def search(self, keywords, date_from: str, date_to: str,
                     callback: Callback) -> None:
        if isinstance(keywords, str):
            keywords = [keywords]

        async with async_playwright() as p:
            browser, page = await self._make_browser(p)
            try:
                await callback({"type": "progress", "portal": self.name,
                                "message": f"Opening {self.domain}…"})

                # Detect path once for ALL keywords
                working_path = None
                for attempt in range(3):
                    working_path = await self._detect_path(page)
                    if working_path:
                        break
                    wait = (attempt + 1) * 8
                    await callback({"type": "progress", "portal": self.name,
                                    "message": f"Session error — retry {attempt+2}/3 in {wait}s…"})
                    await asyncio.sleep(wait)

                if not working_path:
                    await callback({"type": "error", "portal": self.name,
                                    "message": f"Could not find search form on {self.domain}. "
                                               f"Browser window is open — navigate manually if needed."})
                    await asyncio.sleep(30)
                    # One last check
                    html = await page.content()
                    if not _has_search_form(html):
                        return
                    working_path = CANDIDATE_PATHS[0]

                # Search all keywords in this one session
                total = 0
                kw_total = len(keywords)
                for kw_idx, keyword in enumerate(keywords):
                    await callback({"type": "keyword_start", "keyword": keyword,
                                    "kw_index": kw_idx + 1, "kw_total": kw_total})
                    n = await self._search_one_keyword(page, keyword, working_path, callback)
                    total += n
                    await callback({"type": "keyword_done", "keyword": keyword,
                                    "kw_index": kw_idx + 1, "kw_total": kw_total})
                    await human_delay(1.5, 3)

            except Exception as e:
                logger.exception(f"[{self.name}] {e}")
                await callback({"type": "error", "portal": self.name, "message": str(e)})
            finally:
                await browser.close()

        await callback({"type": "done", "portal": self.name, "count": total})


def make_nic(portal_name: str, domain: str, search_path: str = "") -> type:
    return type(portal_name, (NICPortalScraper,), {
        "name":        portal_name,
        "domain":      domain,
        "search_path": search_path,
        "home_url":    f"https://{domain}",
    })
