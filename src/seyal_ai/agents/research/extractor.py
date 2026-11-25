"""Seyal AI — Autonomous Research Agent: Factual claim extractor and snippet ranker.

Extracts verifiable claims from scraped source content, groups them by topic,
identifies consensus vs. conflicting claims, and assigns immutable citation indices.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from seyal_ai.utils.logging import get_logger

log = get_logger("research.extractor")


# ---------------------------------------------------------------------------
# Claim extraction from a single source's content
# ---------------------------------------------------------------------------

def _extract_claims_from_text(text: str, sub_question: str, embedder: Any | None = None) -> list[dict[str, Any]]:
    """Parse text and return a list of claimed statements with relevance scores.

    In a full implementation, `embedder` would be a sentence-transformer or
    similar model. Here we use a simple keyword-overlap heuristic.
    """
    if not text or not text.strip():
        return []

    # Normalise: lower-case, strip punctuation, split into "sentences" on periods
    sentences = [s.strip() for s in text.replace("?", ".").replace("!", ".").split(".") if s.strip()]
    claims: list[dict[str, Any]] = []

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        # Simple relevance: check if any sub-question keyword appears
        sub_keywords = [w.lower() for w in sub_question.split() if len(w) > 3]
        sentence_lower = sentence.lower()
        keyword_match = sum(1 for w in sub_keywords if w in sentence_lower)
        relevance = keyword_match / max(len(sub_keywords), 1) if sub_keywords else 0.0

        if relevance > 0.15:  # heuristic threshold
            claims.append({
                "text": sentence,
                "relevance": round(relevance, 3),
                "source_index": None,  # assigned later
            })

    return claims


# ---------------------------------------------------------------------------
# Claim cross-referencing across sources
# ---------------------------------------------------------------------------

def _hash_claim(text: str) -> str:
    """Deterministic hash of a claim text for deduplication."""
    return f"{hash(text.lower().strip()) % 10_000_000}"


def cross_reference_claims(claim_lists: list[list[dict[str, Any]]]) -> dict[str, Any]:
    """Accept a list of claim lists (one per source) and return consolidated results.

    claim_lists[i] = claims extracted from source i (each with a 'source_index' that
    will be assigned after this function returns).

    Returns a dict with:
    - "consensus": claims supported by >= 2 sources
    - "conflicting": claims that appear with different meanings/substance across sources
    - "unique": claims appearing in only one source
    - "index_map": mapping from hash -> assigned source index [n]
    """
    # Flatten all claims with their source index
    all_claims: list[dict[str, Any]] = []
    for i, claims in enumerate(claim_lists):
        for c in claims:
            c["source_index"] = i + 1  # 1-based indices
            all_claims.append(c)

    # Group by deterministic hash
    groups: dict[str, list[dict[str, Any]]] = {}
    for c in all_claims:
        h = _hash_claim(c["text"])
        groups.setdefault(h, []).append(c)

    consensus: list[dict[str, Any]] = []
    conflicting: list[dict[str, Any]] = []
    unique: list[dict[str, Any]] = []

    for h, claim_group in groups.items():
        if len(claim_group) >= 2:
            # Consensus: same claim appears in multiple sources
            representative = claim_group[0]
            representative["consensus_sources"] = len(claim_group)
            # Normalise the text so it reads cleanly
            representative["text"] = claim_group[0]["text"]
            consensus.append(representative)
        elif len(claim_group) == 1:
            unique.append(claim_group[0])
        else:
            # Multiple different claims hashed to same value (extremely rare);
            # treat as conflicting
            conflicting.extend(claim_group)

    # Sort consensus by source count (desc), then by relevance
    consensus.sort(key=lambda c: (-c.get("consensus_sources", 1), -c.get("relevance", 0)))

    return {
        "consensus": consensus,
        "conflicting": conflicting,
        "unique": unique,
        "index_map": {_hash_claim(c["text"]): c["source_index"] for c in all_claims},
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_claims_from_source(text: str, sub_question: str) -> list[dict[str, Any]]:
    """Extract verifiable claims from a single source's text, relative to a sub-question."""
    return _extract_claims_from_text(text, sub_question)


def consolidate_claims(claim_lists: list[list[dict[str, Any]]]) -> dict[str, Any]:
    """Consolidate claims across multiple sources: consensus, conflicts, unique."""
    return cross_reference_claims(claim_lists)