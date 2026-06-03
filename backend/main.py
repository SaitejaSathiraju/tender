"""
TenderCheck AI — FastAPI backend.
Handles file upload, background processing pipeline, and result/report serving.
"""

import os
import uuid
import asyncio
import logging
from pathlib import Path
from datetime import datetime

from fastapi import FastAPI, File, UploadFile, Form, HTTPException, BackgroundTasks, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
import aiofiles

from document_parser import extract_text, chunk_text
from criteria_extractor import extract_criteria
from evaluator import EvaluationEngine
from report_generator import generate_report
from tender_scraper import PORTALS, search_tenders

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(name)s  %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="TenderCheck AI", version="1.0")

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

LLM_MODEL   = os.getenv("LLM_MODEL",   "qwen3.6:latest")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")

# Mount static frontend
_frontend = Path(__file__).parent.parent / "frontend"
if _frontend.exists():
    app.mount("/ui", StaticFiles(directory=str(_frontend), html=True), name="ui")

# ── In-memory job store ───────────────────────────────────────────────────────
jobs: dict = {}


def _set(job_id: str, **kw):
    if job_id in jobs:
        jobs[job_id].update(kw)


# ── Processing pipeline (runs in thread pool) ─────────────────────────────────

async def _run_pipeline(job_id: str, company_path: str, tender_path: str,
                        llm_model: str, embed_model: str):
    loop = asyncio.get_event_loop()
    try:
        # 1 — Parse tender
        _set(job_id, status="parsing", progress=3, step="Reading tender document…")
        tender_md = await loop.run_in_executor(None, extract_text, tender_path)

        # 2 — Extract criteria
        _set(job_id, status="extracting", progress=8, step="Extracting requirements from tender…")

        def _crit_cb(done, total):
            pct = 8 + int(done / max(total, 1) * 22)
            _set(job_id, progress=pct, step=f"Analysing tender section {done}/{total}…")

        criteria = await loop.run_in_executor(
            None, lambda: extract_criteria(tender_md, llm_model, _crit_cb)
        )

        if not criteria:
            _set(job_id, status="error",
                 error="No requirements found in the tender document. "
                       "Check that the file is readable and contains eligibility criteria.")
            return

        _set(job_id, criteria_count=len(criteria), progress=30,
             step=f"Found {len(criteria)} requirements. Parsing company document…")

        # 3 — Parse company document
        company_md = await loop.run_in_executor(None, extract_text, company_path)

        # 4 — Chunk & index company document
        _set(job_id, status="indexing", progress=35, step="Indexing company document…")
        chunks = chunk_text(company_md)
        logger.info(f"[{job_id}] Company: {len(chunks)} chunks")

        engine = EvaluationEngine(llm_model=llm_model, embed_model=embed_model)

        def _idx_cb(done, total):
            pct = 35 + int(done / max(total, 1) * 15)
            _set(job_id, progress=pct, step=f"Indexing company document ({done}/{total} chunks)…")

        await loop.run_in_executor(None, lambda: engine.index_document(chunks, _idx_cb))

        # 5 — Evaluate each criterion
        _set(job_id, status="evaluating", progress=50,
             step=f"Evaluating {len(criteria)} requirements…")

        partial_results: list = []

        def _eval_cb(done, total, record):
            partial_results.append(record)
            pct = 50 + int(done / max(total, 1) * 45)
            _set(job_id, progress=pct, partial_results=partial_results.copy(),
                 step=f"Evaluating {done}/{total}: {record.get('requirement','')[:50]}…")

        results = await loop.run_in_executor(
            None, lambda: engine.evaluate_all(criteria, _eval_cb)
        )

        # 6 — Generate report
        _set(job_id, status="reporting", progress=97, step="Generating compliance report…")
        company_fn = Path(company_path).name
        tender_fn  = Path(tender_path).name
        report_html = generate_report(results, company_fn, tender_fn)

        total = len(results)
        met     = sum(1 for r in results if r.get("status") == "met")
        partial = sum(1 for r in results if r.get("status") == "partial")
        not_met = total - met - partial

        _set(job_id,
             status="complete", progress=100, step="Complete!",
             results=results, partial_results=results,
             summary={"total": total, "met": met, "partial": partial, "not_met": not_met,
                      "score": round((met + partial * 0.5) / max(total, 1) * 100, 1)},
             report_html=report_html,
             completed_at=datetime.now().isoformat())

        logger.info(f"[{job_id}] Done — met:{met} partial:{partial} not_met:{not_met}")

    except Exception as exc:
        logger.exception(f"[{job_id}] Pipeline error: {exc}")
        _set(job_id, status="error", error=str(exc))

    finally:
        for p in (company_path, tender_path):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def root():
    return HTMLResponse('<meta http-equiv="refresh" content="0;url=/ui">')


@app.post("/api/analyze")
async def analyze(
    background_tasks: BackgroundTasks,
    company_file: UploadFile = File(...),
    tender_file:  UploadFile = File(...),
    llm_model:    str = Form(default=LLM_MODEL),
    embed_model:  str = Form(default=EMBED_MODEL),
):
    allowed = {".pdf", ".docx"}
    c_ext = Path(company_file.filename or "x.pdf").suffix.lower()
    t_ext = Path(tender_file.filename  or "x.pdf").suffix.lower()
    if c_ext not in allowed or t_ext not in allowed:
        raise HTTPException(400, f"Only PDF and DOCX files are supported.")

    job_id  = str(uuid.uuid4())[:8]
    job_dir = UPLOAD_DIR / job_id
    job_dir.mkdir(exist_ok=True)

    company_path = str(job_dir / f"company{c_ext}")
    tender_path  = str(job_dir / f"tender{t_ext}")

    async with aiofiles.open(company_path, "wb") as f:
        await f.write(await company_file.read())
    async with aiofiles.open(tender_path, "wb") as f:
        await f.write(await tender_file.read())

    jobs[job_id] = {
        "status": "queued", "progress": 0, "step": "Queued…",
        "criteria_count": 0, "partial_results": [], "results": [],
        "summary": {}, "report_html": "", "error": None,
        "company_filename": company_file.filename,
        "tender_filename":  tender_file.filename,
        "created_at": datetime.now().isoformat(),
    }

    background_tasks.add_task(
        _run_pipeline, job_id, company_path, tender_path, llm_model, embed_model
    )
    return {"job_id": job_id}


@app.get("/api/status/{job_id}")
async def get_status(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return {
        "job_id":           job_id,
        "status":           job["status"],
        "progress":         job["progress"],
        "step":             job["step"],
        "criteria_count":   job["criteria_count"],
        "evaluated_count":  len(job["partial_results"]),
        "error":            job["error"],
    }


@app.get("/api/results/{job_id}")
async def get_results(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return {
        "status":           job["status"],
        "results":          job.get("results") or job.get("partial_results", []),
        "summary":          job.get("summary", {}),
        "company_filename": job.get("company_filename"),
        "tender_filename":  job.get("tender_filename"),
    }


@app.get("/api/report/{job_id}", response_class=HTMLResponse)
async def get_report(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if not job.get("report_html"):
        raise HTTPException(400, "Report not yet available")
    return HTMLResponse(
        content=job["report_html"],
        headers={"Content-Disposition": 'attachment; filename="compliance_report.html"'},
    )


@app.get("/api/debug/{job_id}")
async def debug_job(job_id: str):
    """Full job dump for debugging — criteria, chunk count, partial results, errors."""
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return {
        "job_id":            job_id,
        "status":            job["status"],
        "progress":          job["progress"],
        "step":              job["step"],
        "error":             job.get("error"),
        "company_filename":  job.get("company_filename"),
        "tender_filename":   job.get("tender_filename"),
        "model":             job.get("model", LLM_MODEL),
        "criteria_count":    job.get("criteria_count", 0),
        "criteria":          job.get("criteria", []),          # full extracted criteria list
        "evaluated_count":   len(job.get("partial_results", [])),
        "partial_results":   job.get("partial_results", []),   # results so far
        "summary":           job.get("summary", {}),
        "created_at":        job.get("created_at"),
        "completed_at":      job.get("completed_at"),
    }


@app.get("/api/jobs")
async def list_jobs():
    """List all job IDs and their current status."""
    return [
        {"job_id": jid, "status": j["status"], "progress": j["progress"],
         "company": j.get("company_filename"), "tender": j.get("tender_filename"),
         "criteria_count": j.get("criteria_count", 0),
         "evaluated": len(j.get("partial_results", [])),
         "created_at": j.get("created_at")}
        for jid, j in jobs.items()
    ]


@app.get("/api/models")
async def list_models():
    try:
        import ollama as _ol
        raw = _ol.list()
        names = [m["model"] for m in raw.get("models", [])]
        return {"models": names, "llm_default": LLM_MODEL, "embed_default": EMBED_MODEL}
    except Exception as e:
        return {"models": [], "llm_default": LLM_MODEL, "embed_default": EMBED_MODEL, "error": str(e)}


# ── Tender Discovery Routes ───────────────────────────────────────────────────

# In-memory search job store (keyed by search_id)
search_jobs: dict = {}


@app.get("/api/portals")
async def list_portals():
    """Return full portal registry grouped by category."""
    grouped: dict[str, list] = {}
    for pid, p in PORTALS.items():
        cat = p["category"]
        grouped.setdefault(cat, []).append({
            "id": pid,
            "name": p["name"],
            "url": p["url"],
            "category": cat,
            "type": p["type"],
            "live_search": p["type"] not in ("static",),
        })
    return {"categories": list(grouped.keys()), "portals": grouped}


@app.post("/api/tenders/search")
async def start_tender_search(
    background_tasks: BackgroundTasks,
    keyword: str = Query(..., min_length=2, description="Search keyword"),
    portal_ids: list[str] = Query(default=[], description="Portal IDs to search (empty = all)"),
    categories: list[str] = Query(default=[], description="Category filter (empty = all)"),
):
    """Kick off an async keyword search across all selected portals."""
    import uuid
    search_id = str(uuid.uuid4())[:8]
    search_jobs[search_id] = {
        "status": "running",
        "keyword": keyword,
        "progress": 0,
        "total": 0,
        "done": 0,
        "results": [],
        "total_found": 0,
        "portals_limited": 0,
        "error": None,
    }

    async def _run(sid: str):
        job = search_jobs[sid]
        try:
            from tender_scraper import PORTALS as _P
            targets = {
                pid: p for pid, p in _P.items()
                if (not portal_ids or pid in portal_ids)
                and (not categories or p["category"] in categories)
            }
            job["total"] = len(targets)

            async def _cb(done, total, partial):
                job["done"] = done
                job["progress"] = round(done / max(total, 1) * 100)
                job["results"].append(partial)
                job["total_found"] += partial.get("count", 0)
                if partial.get("status") in ("limited", "error", "manual"):
                    job["portals_limited"] += 1

            summary = await search_tenders(
                keyword=keyword,
                portal_ids=list(targets.keys()) or None,
                categories=categories or None,
                progress_cb=_cb,
            )
            job["status"] = "complete"
            job["total_found"] = summary["total_found"]
            job["portals_limited"] = summary["portals_limited"]
            # results already populated via callback; replace with authoritative list
            job["results"] = summary["results"]
        except Exception as exc:
            logger.exception(f"[search:{sid}] Error: {exc}")
            job["status"] = "error"
            job["error"] = str(exc)

    background_tasks.add_task(_run, search_id)
    return {"search_id": search_id, "keyword": keyword}


@app.get("/api/tenders/search/{search_id}/status")
async def tender_search_status(search_id: str):
    job = search_jobs.get(search_id)
    if not job:
        raise HTTPException(404, "Search job not found")
    return {
        "search_id": search_id,
        "status": job["status"],
        "keyword": job["keyword"],
        "progress": job["progress"],
        "done": job["done"],
        "total": job["total"],
        "total_found": job["total_found"],
        "portals_limited": job["portals_limited"],
        "error": job.get("error"),
    }


@app.get("/api/tenders/search/{search_id}/results")
async def tender_search_results(search_id: str):
    job = search_jobs.get(search_id)
    if not job:
        raise HTTPException(404, "Search job not found")
    return {
        "search_id": search_id,
        "status": job["status"],
        "keyword": job["keyword"],
        "total_found": job["total_found"],
        "portals_searched": job["total"],
        "portals_limited": job["portals_limited"],
        "results": job["results"],
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False)
