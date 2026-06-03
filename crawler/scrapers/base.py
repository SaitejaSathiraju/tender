"""Base scraper interface."""
from typing import Callable, Awaitable

# Every scraper must send dicts of one of these shapes via the callback:
#
#   {"type": "result",   "tender": {title, portal, start_date, end_date, url, ref_no}}
#   {"type": "progress", "portal": str, "message": str}
#   {"type": "captcha",  "portal": str, "message": str}
#   {"type": "error",    "portal": str, "message": str}
#   {"type": "done",     "portal": str, "count": int}

Callback = Callable[[dict], Awaitable[None]]


class BaseScraper:
    name: str = "Base"
    home_url: str = ""

    async def search(
        self,
        keywords: str,
        date_from: str,   # YYYY-MM-DD
        date_to: str,     # YYYY-MM-DD
        callback: Callback,
    ) -> None:
        raise NotImplementedError
