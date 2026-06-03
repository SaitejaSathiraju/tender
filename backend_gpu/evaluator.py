"""
RAG evaluation engine — GPU-accelerated version.

Embeddings : sentence-transformers on CUDA (batch-encodes entire document at once).
             Falls back to CPU if CUDA is not available.
Vector store: ChromaDB ephemeral (in-process, no HTTP overhead).
LLM         : qwen3.6 via Ollama (parallel evaluation with ThreadPoolExecutor).
"""

import json
import re
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import torch
import ollama
import chromadb
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

# ── Device detection ──────────────────────────────────────────────────────────
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
logger.info(f"Embedding device: {DEVICE}")

import os

# Parallel LLM calls for evaluation.
# 10 concurrent is highly optimized for RTX 5090; lower if you see VRAM limits.
EVAL_WORKERS = int(os.getenv("EVAL_WORKERS", "10"))

# ── Embedding model (loaded once, shared across jobs) ─────────────────────────
_embed_model = None
_embed_lock  = threading.Lock()


def get_embed_model(model_name: str = "all-MiniLM-L6-v2") -> SentenceTransformer:
    global _embed_model
    with _embed_lock:
        if _embed_model is None:
            logger.info(f"Loading embedding model '{model_name}' on {DEVICE}…")
            _embed_model = SentenceTransformer(model_name, device=DEVICE)
            logger.info("Embedding model ready")
    return _embed_model


# ── LLM prompts ───────────────────────────────────────────────────────────────

EVAL_SYSTEM = """\
You are an expert compliance analyst evaluating whether a company meets a specific
tender requirement based on excerpts from the company's documentation.

Evaluation scale:
  "met"      - company clearly satisfies the requirement with explicit evidence
  "partial"  - requirement is partially addressed or evidence is ambiguous/incomplete
  "not_met"  - no relevant evidence found, or evidence contradicts the requirement

Output ONLY this JSON (no thinking tags, no fences):
{
  "status": "met" | "partial" | "not_met",
  "confidence": <integer 0-100>,
  "reason": "<1-2 sentence explanation>",
  "evidence": "<direct quote from company docs, or null>"
}"""

EVAL_USER = """\
/no_think
Requirement ({type}): {requirement}
Section: {section}

Company document excerpts:
---
{evidence}
---

Does the company meet this requirement? Output JSON only."""


def _parse_eval_json(raw: str) -> dict:
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
    raw = re.sub(r"```(?:json)?", "", raw).replace("```", "")
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        return {"status": "partial", "confidence": 30, "reason": "Parse error", "evidence": None}
    try:
        return json.loads(m.group())
    except json.JSONDecodeError:
        return {"status": "partial", "confidence": 30, "reason": "Parse error", "evidence": None}


# ── Main engine ───────────────────────────────────────────────────────────────

class EvaluationEngine:
    def __init__(self, llm_model: str = "qwen3.6:latest",
                 embed_model_name: str = "all-MiniLM-L6-v2"):
        self.llm_model   = llm_model
        self.embed_model = get_embed_model(embed_model_name)
        self.chroma      = chromadb.EphemeralClient()
        self.collection  = None

    # ── Indexing ──────────────────────────────────────────────────────────────

    def index_document(self, chunks: list, progress_cb=None):
        """
        GPU-batch encode every chunk in ONE call, then bulk-insert into ChromaDB.
        1000-page doc (~2000 chunks): ~5 s on GPU vs ~10 min sequential HTTP calls.
        """
        if self.collection:
            try:
                self.chroma.delete_collection("company")
            except Exception:
                pass

        self.collection = self.chroma.create_collection(
            name="company",
            metadata={"hnsw:space": "cosine"},
        )

        texts     = [c["text"]     for c in chunks]
        ids       = [c["id"]       for c in chunks]
        metadatas = [c["metadata"] for c in chunks]

        logger.info(f"Batch-encoding {len(texts)} chunks on {DEVICE}…")
        if progress_cb:
            progress_cb(0, len(texts))

        # Single GPU call encodes everything at once
        embeddings = self.embed_model.encode(
            texts,
            batch_size=128 if DEVICE == "cuda" else 32,
            show_progress_bar=False,
            convert_to_numpy=True,
            device=DEVICE,
        )

        logger.info("Encoding done — inserting into ChromaDB…")

        # Bulk insert in batches (ChromaDB soft limit per add call)
        step = 500
        for i in range(0, len(chunks), step):
            self.collection.add(
                ids=ids[i : i + step],
                embeddings=embeddings[i : i + step].tolist(),
                documents=texts[i : i + step],
                metadatas=metadatas[i : i + step],
            )

        if progress_cb:
            progress_cb(len(texts), len(texts))

        logger.info(f"Indexed {len(chunks)} chunks")

    # ── Retrieval ─────────────────────────────────────────────────────────────

    def _retrieve(self, criterion: dict, n: int = 8) -> str:
        if not self.collection or self.collection.count() == 0:
            return "No company document indexed."

        query = f"{criterion.get('section', '')}: {criterion.get('requirement', '')}"
        kws   = criterion.get("keywords", [])
        if kws:
            query += " " + " ".join(kws[:6])

        q_emb = self.embed_model.encode([query], device=DEVICE)[0].tolist()

        results = self.collection.query(
            query_embeddings=[q_emb],
            n_results=min(n, self.collection.count()),
        )

        docs  = results.get("documents", [[]])[0]
        metas = results.get("metadatas",  [[]])[0]
        if not docs:
            return "No relevant passages found."

        parts = []
        for doc, meta in zip(docs, metas):
            sec = meta.get("section", "")
            parts.append(f"[Section: {sec}]\n{doc[:600]}")
        return "\n\n---\n\n".join(parts)

    # ── Single criterion evaluation ───────────────────────────────────────────

    def evaluate_criterion(self, criterion: dict) -> dict:
        evidence_text = self._retrieve(criterion)
        try:
            resp = ollama.chat(
                model=self.llm_model,
                messages=[
                    {"role": "system", "content": EVAL_SYSTEM},
                    {"role": "user",   "content": EVAL_USER.format(
                        requirement=criterion.get("requirement", ""),
                        section=criterion.get("section", ""),
                        type=criterion.get("type", "mandatory"),
                        evidence=evidence_text[:4000],
                    )},
                ],
                options={"temperature": 0.05},
            )
            result = _parse_eval_json(resp["message"]["content"])
        except Exception as e:
            logger.error(f"Evaluation LLM error: {e}")
            result = {"status": "not_met", "confidence": 0,
                      "reason": f"LLM error: {e}", "evidence": None}

        result["retrieved_evidence"] = evidence_text
        return result

    # ── Parallel evaluation of all criteria ───────────────────────────────────

    def evaluate_all(self, criteria: list, progress_cb=None) -> list:
        """
        Evaluate all criteria in parallel.
        Results list is kept in original order regardless of completion order.
        """
        total   = len(criteria)
        results = [None] * total
        lock    = threading.Lock()
        done    = [0]

        logger.info(f"Evaluating {total} criteria — {EVAL_WORKERS} parallel workers")

        with ThreadPoolExecutor(max_workers=EVAL_WORKERS) as executor:
            future_map = {
                executor.submit(self.evaluate_criterion, criterion): idx
                for idx, criterion in enumerate(criteria)
            }

            for future in as_completed(future_map):
                idx       = future_map[future]
                criterion = criteria[idx]

                try:
                    eval_result = future.result()
                except Exception as e:
                    logger.error(f"Criterion {idx} failed: {e}")
                    eval_result = {
                        "status": "not_met", "confidence": 0,
                        "reason": str(e), "evidence": None,
                    }

                record = {
                    "id":          idx,
                    "section":     criterion.get("section", "General"),
                    "requirement": criterion.get("requirement", ""),
                    "type":        criterion.get("type", "mandatory"),
                    **eval_result,
                }
                results[idx] = record

                with lock:
                    done[0] += 1
                    logger.info(
                        f"[{done[0]}/{total}] {record['status'].upper():8s} "
                        f"conf={eval_result.get('confidence', 0)}%  "
                        f"{criterion.get('requirement', '')[:55]}"
                    )
                    if progress_cb:
                        progress_cb(done[0], total, record)

        return [r for r in results if r is not None]
