"""
TenderCrawler — FastAPI service on port 8002.

Architecture: PORTAL-FIRST.
  For each portal, open ONE browser and search ALL keywords inside it.
  This means 49 browser sessions total, not 131 × 49 = 6,419.
  Each scraper emits keyword_start / keyword_done events internally.
"""

import logging
from pathlib import Path

from fastapi import FastAPI, WebSocket
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse

from scrapers import SCRAPERS, PORTAL_GROUPS
from keywords import KEYWORD_CATEGORIES

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(name)s  %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="TenderCrawler")

_frontend = Path(__file__).parent / "frontend"
if _frontend.exists():
    app.mount("/ui", StaticFiles(directory=str(_frontend), html=True), name="ui")


@app.get("/", response_class=HTMLResponse)
async def root():
    return HTMLResponse('<meta http-equiv="refresh" content="0;url=/ui">')


@app.get("/api/portals")
async def list_portals():
    return {
        "groups":  PORTAL_GROUPS,
        "portals": {k: {"name": k, "url": getattr(v, "home_url", "")}
                    for k, v in SCRAPERS.items()},
    }


@app.get("/api/keywords")
async def list_keywords():
    return KEYWORD_CATEGORIES


@app.websocket("/ws/search")
async def search_ws(ws: WebSocket):
    """
    Client sends:
      { "keywords": [...], "date_from": "YYYY-MM-DD",
        "date_to": "YYYY-MM-DD", "portals": [...] }

    Server streams portal-first:
      keyword_start / progress / captcha / result / error / keyword_done / done / all_done
    """
    await ws.accept()
    try:
        req = await ws.receive_json()
    except Exception:
        await ws.close()
        return

    kw_list   = req.get("keywords") or []
    date_from = req.get("date_from", "")
    date_to   = req.get("date_to",   "")
    portals   = req.get("portals")  or list(SCRAPERS.keys())

    if isinstance(kw_list, str):
        kw_list = [kw_list]
    kw_list = [k.strip() for k in kw_list if k.strip()]

    if not kw_list:
        await ws.send_json({"type": "error", "portal": "—",
                            "message": "No keywords selected."})
        await ws.close()
        return

    async def send(msg: dict):
        if msg.get("type") == "result":
            logger.info(f"WS SEND result: {msg.get('tender',{}).get('title','')[:50]}")
        try:
            await ws.send_json(msg)
        except Exception as e:
            logger.info(f"WS SEND ERROR ({msg.get('type')}): {e}")

    # ── PORTAL-FIRST: one browser per portal, all keywords inside ─────────────
    for portal_id in portals:
        scraper_cls = SCRAPERS.get(portal_id)
        if not scraper_cls:
            continue
        scraper = scraper_cls()
        logger.info(f"Starting portal: {portal_id} ({len(kw_list)} keywords)")
        try:
            await scraper.search(kw_list, date_from, date_to, send)
        except Exception as e:
            await send({"type": "error", "portal": portal_id, "message": str(e)})

    await send({"type": "all_done"})
    try:
        await ws.close()
    except Exception:
        pass


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8002, reload=False)
