"""Seyal AI — Universal Personal AI Agent: Memory Connector Bridge.

Provides persistent storage and hybrid keyword/relevance retrieval
between the personal agent and local disk/database storage.
"""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime
from pathlib import Path

from seyal_ai.agents.personal.models import MemoryRecord
from seyal_ai.utils.logging import get_logger

log = get_logger("personal.memory_connector")


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


class MemoryConnector:
    """Bridge between personal agent and persistent local memory storage."""

    def __init__(self, storage_path: str | Path | None = None) -> None:
        default_path = Path.home() / ".seyal_ai" / "personal_memory.json"
        self.storage_path = Path(storage_path) if storage_path else default_path
        self._memory_cache: dict[str, MemoryRecord] = {}
        self._initialized = False

    def initialize(self) -> None:
        """Load existing memories from JSON storage on disk."""
        if self._initialized:
            return
        if self.storage_path.exists():
            try:
                raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for item in raw.get("records", []):
                    record = MemoryRecord.model_validate(item)
                    self._memory_cache[record.memory_id] = record
            except Exception as err:
                log.warning("Failed to load personal memories from %s: %s", self.storage_path, err)
        self._initialized = True
        log.info("Memory connector initialized (%d records)", len(self._memory_cache))

    def _save(self) -> None:
        try:
            self.storage_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": "1.0",
                "records": [r.model_dump(mode="json") for r in self._memory_cache.values()],
            }
            self.storage_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except Exception as err:
            log.warning("Failed to persist personal memories to %s: %s", self.storage_path, err)

    def retrieve(self, query: str, top_k: int = 5) -> list[MemoryRecord]:
        """Retrieve top-k relevant memories using BM25-style keyword overlap and confidence."""
        if not self._initialized:
            self.initialize()

        if not self._memory_cache:
            return []

        query_tokens = set(_tokenize(query))
        if not query_tokens:
            records = sorted(
                self._memory_cache.values(),
                key=lambda r: r.last_accessed,
                reverse=True,
            )
            return records[:top_k]

        total_docs = len(self._memory_cache)
        doc_tokens: list[tuple[MemoryRecord, list[str]]] = [
            (rec, _tokenize(rec.user_input)) for rec in self._memory_cache.values()
        ]
        avg_dl = sum(len(toks) for _, toks in doc_tokens) / max(total_docs, 1)

        scored: list[tuple[float, MemoryRecord]] = []
        k1 = 1.5
        b = 0.75
        for rec, toks in doc_tokens:
            if not toks:
                continue
            tf_counts: dict[str, int] = {}
            for tok in toks:
                tf_counts[tok] = tf_counts.get(tok, 0) + 1

            score = 0.0
            for q_tok in query_tokens:
                tf = tf_counts.get(q_tok, 0)
                if tf == 0:
                    continue
                df = sum(1 for _, other_toks in doc_tokens if q_tok in other_toks)
                idf = math.log(1.0 + (total_docs - df + 0.5) / (df + 0.5))
                denom = tf + k1 * (1.0 - b + b * (len(toks) / max(avg_dl, 1.0)))
                score += idf * ((tf * (k1 + 1.0)) / max(denom, 1e-6))

            if score > 0.0:
                scored.append((score * (0.5 + 0.5 * rec.confidence), rec))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [rec for _, rec in scored[:top_k]]

    def list_all(self, limit: int = 50) -> list[MemoryRecord]:
        """Return persisted memories ordered most-recently accessed first."""
        if not self._initialized:
            self.initialize()
        ordered = sorted(self._memory_cache.values(), key=lambda r: r.last_accessed, reverse=True)
        return ordered[:limit]

    def commit(
        self,
        fact: str,
        memory_type: str = "episodic",
        confidence: float = 1.0,
        source_device: str = "laptop",
    ) -> MemoryRecord:
        """Commit a verified fact to persistent memory storage."""
        if not self._initialized:
            self.initialize()
        if not fact or not fact.strip():
            raise ValueError("Fact must not be empty")

        import hashlib

        digest = hashlib.sha256(fact.strip().encode("utf-8")).hexdigest()[:10]
        memory_id = f"mem_{digest}"
        memory = MemoryRecord(
            memory_id=memory_id,
            user_input=fact.strip(),
            memory_type=memory_type,
            confidence=confidence,
            source_device=source_device,
            sensitive=self._is_sensitive(fact),
        )

        self._memory_cache[memory_id] = memory
        self._save()
        log.info("Memory committed: %s - %s", memory_id, fact[:50])
        return memory

    def _is_sensitive(self, text: str) -> bool:
        """Check if text contains sensitive information (passwords, tokens, etc.)."""
        sensitive_patterns = ["password", "token", "secret", "api_key", "credit_card"]
        text_lower = text.lower()
        return any(pattern in text_lower for pattern in sensitive_patterns)

    def update(self, memory_id: str, new_fact: str, confidence: float | None = None) -> MemoryRecord:
        """Update an existing memory with a new fact."""
        if not self._initialized:
            self.initialize()
        if memory_id not in self._memory_cache:
            raise ValueError(f"Memory {memory_id} not found")

        old = self._memory_cache[memory_id]
        updated = old.model_copy(
            update={
                "user_input": new_fact,
                "confidence": confidence if confidence is not None else old.confidence,
                "last_accessed": datetime.now(UTC),
                "sensitive": self._is_sensitive(new_fact),
            }
        )
        self._memory_cache[memory_id] = updated
        self._save()
        log.info("Memory updated: %s (replaced '%s')", memory_id, old.user_input[:40])
        return updated
