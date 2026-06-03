"""
Document parsing using Docling — handles PDF, scanned PDF, DOCX, and tables.
Exports to markdown so table structure is preserved for the LLM.
"""

import re
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_converter = None


def get_converter():
    global _converter
    if _converter is None:
        from docling.document_converter import DocumentConverter
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.datamodel.base_models import InputFormat
        from docling.document_converter import PdfFormatOption

        pipeline_opts = PdfPipelineOptions()
        pipeline_opts.do_ocr = True          # auto-OCR scanned pages
        pipeline_opts.do_table_structure = True  # extract tables

        _converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_opts)
            }
        )
        logger.info("Docling converter initialised")
    return _converter


def extract_text(file_path: str) -> str:
    """Parse any supported document to markdown, preserving tables and headings."""
    path = Path(file_path)
    ext = path.suffix.lower()

    if ext not in {".pdf", ".docx"}:
        raise ValueError(f"Unsupported file type: {ext}. Supported: PDF, DOCX")

    logger.info(f"Parsing document: {path.name}")
    conv = get_converter()
    result = conv.convert(str(path))
    markdown = result.document.export_to_markdown()
    logger.info(f"Parsed {path.name}: ~{len(markdown.split())} words")
    return markdown


# ---------------------------------------------------------------------------
# Chunking — section-aware, table-safe
# ---------------------------------------------------------------------------

def _heading_of(text: str) -> str:
    """Return first heading line from a text block, or 'General'."""
    for line in text.splitlines():
        if line.startswith("#"):
            return line.lstrip("#").strip()
    return "General"


def _split_large_block(text: str, max_words: int) -> list:
    """Split a block that's too large, never breaking inside a markdown table."""
    chunks, current_lines, current_words, in_table = [], [], 0, False
    for line in text.splitlines():
        is_table = line.strip().startswith("|")
        if is_table:
            in_table = True
        elif in_table and not is_table:
            in_table = False

        lw = len(line.split())
        if current_words + lw > max_words and not in_table and current_lines:
            chunks.append("\n".join(current_lines).strip())
            current_lines, current_words = [], 0

        current_lines.append(line)
        current_words += lw

    if current_lines:
        chunks.append("\n".join(current_lines).strip())
    return [c for c in chunks if c]


def chunk_text(markdown: str, max_words: int = 500, overlap_words: int = 80) -> list:
    """
    Split markdown into overlapping chunks at heading boundaries.
    Tables are never split mid-row.
    Returns list of dicts: {id, text, metadata: {section, chunk_index}}.
    """
    # Split at top-level headings (## or ###) keeping heading with its content
    raw_sections = re.split(r"(?=^#{1,4}\s)", markdown, flags=re.MULTILINE)

    flat_blocks = []
    for sec in raw_sections:
        sec = sec.strip()
        if not sec:
            continue
        words = len(sec.split())
        heading = _heading_of(sec)
        if words <= max_words:
            flat_blocks.append({"text": sec, "section": heading})
        else:
            for sub in _split_large_block(sec, max_words):
                flat_blocks.append({"text": sub, "section": heading})

    # Add overlap between consecutive blocks
    chunks = []
    overlap_text = ""
    for i, block in enumerate(flat_blocks):
        text = (overlap_text + "\n\n" + block["text"]).strip() if overlap_text else block["text"]
        chunks.append({
            "id": f"chunk_{i}",
            "text": text,
            "metadata": {
                "section": block["section"],
                "chunk_index": i
            }
        })
        # Carry last N words as overlap into next chunk
        tail_words = block["text"].split()[-overlap_words:]
        overlap_text = " ".join(tail_words)

    return chunks
