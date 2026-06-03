"""
Extract structured requirements/criteria from a tender document using the LLM.
Parallel version — processes multiple sections concurrently via ThreadPoolExecutor.
"""

import json
import re
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import ollama

logger = logging.getLogger(__name__)

import os

# How many sections to process in parallel.
# 10 concurrent is highly optimized for RTX 5090.
EXTRACT_WORKERS = int(os.getenv("EXTRACT_WORKERS", "10"))

SYSTEM_PROMPT = """\
You are an expert procurement analyst. Your job is to extract every requirement and
eligibility criterion from tender/RFP document sections.

Extract ONLY actual requirements — things a bidding company must prove or satisfy.
Ignore background info, definitions, instructions on how to submit, or boilerplate.

For each requirement output a JSON object with exactly these keys:
  "section"    : the heading or clause number this came from
  "requirement": a clear, self-contained statement of what the company must demonstrate
  "type"       : "mandatory" | "preferred" | "conditional"
  "keywords"   : list of 3-6 key terms to search for in the company document

Output ONLY a JSON array. If no requirements are found, output [].
Do not include any explanation or markdown fences."""

USER_PROMPT = """\
/no_think
Extract all requirements from this tender section:

{text}

Output ONLY a JSON array."""


def _parse_llm_json(raw: str) -> list:
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
    raw = re.sub(r"```(?:json)?", "", raw).replace("```", "")
    m = re.search(r"\[.*\]", raw, re.DOTALL)
    if not m:
        return []
    try:
        data = json.loads(m.group())
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _extract_from_section(section_text: str, model: str) -> list:
    try:
        resp = ollama.chat(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": USER_PROMPT.format(text=section_text[:5000])},
            ],
            options={"temperature": 0.05},
        )
        return _parse_llm_json(resp["message"]["content"])
    except Exception as e:
        logger.warning(f"LLM call failed for section: {e}")
        return []


def _deduplicate(criteria: list) -> list:
    seen, out = set(), []
    for c in criteria:
        key = re.sub(r"\s+", " ", c.get("requirement", "")).strip().lower()[:120]
        if key and key not in seen:
            seen.add(key)
            out.append(c)
    return out


def extract_criteria(tender_markdown: str, model: str, progress_cb=None) -> list:
    """
    Split tender markdown by headings, then extract requirements in parallel.
    progress_cb(done, total) is called after each section completes.
    """
    raw_sections = re.split(r"(?=^#{1,4}\s)", tender_markdown, flags=re.MULTILINE)
    sections = [s.strip() for s in raw_sections if len(s.split()) >= 20]

    # Merge small fragments so each LLM call has enough context
    merged, buf = [], ""
    for sec in sections:
        buf = (buf + "\n\n" + sec).strip()
        if len(buf.split()) >= 300 or sec == sections[-1]:
            merged.append(buf)
            buf = ""
    if buf:
        merged.append(buf)

    total = len(merged)
    all_criteria = []
    lock = threading.Lock()
    completed = [0]

    logger.info(f"Extracting criteria from {total} sections using {EXTRACT_WORKERS} parallel workers")

    with ThreadPoolExecutor(max_workers=EXTRACT_WORKERS) as executor:
        future_map = {
            executor.submit(_extract_from_section, sec, model): idx
            for idx, sec in enumerate(merged)
        }

        for future in as_completed(future_map):
            idx = future_map[future]
            try:
                criteria = future.result() or []
            except Exception as e:
                logger.warning(f"Section {idx} failed: {e}")
                criteria = []

            with lock:
                all_criteria.extend(criteria)
                completed[0] += 1
                done = completed[0]
                logger.info(f"Section {done}/{total} done — {len(criteria)} criteria found")
                if progress_cb:
                    progress_cb(done, total)

    unique = _deduplicate(all_criteria)
    logger.info(f"Extracted {len(unique)} unique criteria (from {len(all_criteria)} raw)")
    return unique
