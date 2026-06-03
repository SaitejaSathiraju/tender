"""
Extract structured requirements/criteria from a tender document using the LLM.
Processes section-by-section so tables and context are preserved.
"""

import json
import re
import logging
import ollama

logger = logging.getLogger(__name__)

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
Extract all requirements from this tender section:

{text}

Output ONLY a JSON array."""


def _parse_llm_json(raw: str) -> list:
    """Robustly parse JSON from LLM output (handles think tags, code fences)."""
    # Strip <think>...</think> blocks (qwen3 chain-of-thought)
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
    # Strip markdown code fences
    raw = re.sub(r"```(?:json)?", "", raw).replace("```", "")
    # Find first JSON array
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
    Split tender markdown by headings and extract requirements section-by-section.
    progress_cb(done, total) is called after each section.
    """
    # Split at headings — each heading starts a new section
    raw_sections = re.split(r"(?=^#{1,4}\s)", tender_markdown, flags=re.MULTILINE)
    sections = [s.strip() for s in raw_sections if len(s.split()) >= 20]

    # Merge very small sections with the next one (avoids over-fragmenting)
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

    for i, section in enumerate(merged):
        logger.info(f"Extracting criteria from section {i+1}/{total}")
        criteria = _extract_from_section(section, model)
        all_criteria.extend(criteria)
        if progress_cb:
            progress_cb(i + 1, total)

    unique = _deduplicate(all_criteria)
    logger.info(f"Extracted {len(unique)} unique criteria (from {len(all_criteria)} raw)")
    return unique
