"""
RAG-based evaluation engine.
Embeddings: nomic-embed-text via Ollama (already pulled).
Vector store: ChromaDB (ephemeral, per-job).
LLM: qwen3.6 (or configured model) for final evaluation.
"""

import json
import re
import logging
import ollama
import chromadb
from chromadb import Documents, EmbeddingFunction, Embeddings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Ollama embedding function for ChromaDB
# ---------------------------------------------------------------------------

class OllamaEmbeddings(EmbeddingFunction):
    def __init__(self, model: str = "nomic-embed-text"):
        self.model = model

    def __call__(self, input: Documents) -> Embeddings:
        result = []
        for text in input:
            resp = ollama.embeddings(model=self.model, prompt=text[:8000])
            result.append(resp["embedding"])
        return result


# ---------------------------------------------------------------------------
# LLM evaluation prompts
# ---------------------------------------------------------------------------

EVAL_SYSTEM = """\
You are an expert compliance analyst evaluating whether a company meets a specific
tender requirement based on excerpts from the company's documentation.

Evaluation scale:
  "met"      – company clearly satisfies the requirement with explicit evidence
  "partial"  – requirement is partially addressed or evidence is ambiguous/incomplete
  "not_met"  – no relevant evidence found, or evidence contradicts the requirement

Output ONLY this JSON (no thinking tags, no fences):
{
  "status": "met" | "partial" | "not_met",
  "confidence": <integer 0-100>,
  "reason": "<1-2 sentence explanation>",
  "evidence": "<direct quote from company docs, or null>"
}"""

EVAL_USER = """\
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


# ---------------------------------------------------------------------------
# Main engine
# ---------------------------------------------------------------------------

class EvaluationEngine:
    def __init__(self, llm_model: str = "qwen3.6:latest",
                 embed_model: str = "nomic-embed-text"):
        self.llm_model = llm_model
        self.embed_fn = OllamaEmbeddings(model=embed_model)
        self.chroma = chromadb.EphemeralClient()
        self.collection = None

    def index_document(self, chunks: list, progress_cb=None):
        """Embed and store all company document chunks in ChromaDB."""
        if self.collection:
            try:
                self.chroma.delete_collection("company")
            except Exception:
                pass

        self.collection = self.chroma.create_collection(
            name="company",
            embedding_function=self.embed_fn,
            metadata={"hnsw:space": "cosine"},
        )

        batch_size = 32
        total = len(chunks)
        for i in range(0, total, batch_size):
            batch = chunks[i : i + batch_size]
            self.collection.add(
                ids=[c["id"] for c in batch],
                documents=[c["text"] for c in batch],
                metadatas=[c["metadata"] for c in batch],
            )
            if progress_cb:
                progress_cb(min(i + batch_size, total), total)

        logger.info(f"Indexed {total} chunks")

    def _retrieve(self, criterion: dict, n: int = 8) -> str:
        """Semantic retrieval of relevant company document passages."""
        if not self.collection or self.collection.count() == 0:
            return "No company document indexed."

        query = f"{criterion.get('section','')}: {criterion.get('requirement','')}"
        kws = criterion.get("keywords", [])
        if kws:
            query += " " + " ".join(kws[:6])

        results = self.collection.query(
            query_texts=[query],
            n_results=min(n, self.collection.count()),
        )

        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        if not docs:
            return "No relevant passages found."

        parts = []
        for doc, meta in zip(docs, metas):
            sec = meta.get("section", "")
            parts.append(f"[Section: {sec}]\n{doc[:600]}")
        return "\n\n---\n\n".join(parts)

    def evaluate_criterion(self, criterion: dict) -> dict:
        evidence_text = self._retrieve(criterion)
        try:
            resp = ollama.chat(
                model=self.llm_model,
                messages=[
                    {"role": "system", "content": EVAL_SYSTEM},
                    {"role": "user", "content": EVAL_USER.format(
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

    def evaluate_all(self, criteria: list, progress_cb=None) -> list:
        results = []
        total = len(criteria)
        for i, criterion in enumerate(criteria):
            logger.info(f"Evaluating {i+1}/{total}: {criterion.get('requirement','')[:60]}")
            eval_result = self.evaluate_criterion(criterion)
            record = {
                "id": i,
                "section": criterion.get("section", "General"),
                "requirement": criterion.get("requirement", ""),
                "type": criterion.get("type", "mandatory"),
                **eval_result,
            }
            results.append(record)
            if progress_cb:
                progress_cb(i + 1, total, record)
        return results
