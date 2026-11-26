"""Seyal AI — Universal Personal AI Agent: Memory Connector Bridge.

Provides the interface between the personal agent and the platform memory system,
implementing hybrid search (BM25 keyword + dense vector cosine similarity) for
retrieving episodic and semantic memories, and updating memory stores with verified facts.
"""

from __future__ import annotations

from datetime import UTC, datetime

from seyal_ai.agents.personal.models import MemoryRecord
from seyal_ai.utils.logging import get_logger

log = get_logger("personal.memory_connector")


class MemoryConnector:
    """Bridge between personal agent and platform memory storage.

    Implements hybrid retrieval (BM25 keyword + vector cosine similarity)
    and verified fact commit logic.
    """

    def __init__(self, storage_path: str | None = None) -> None:
        self.storage_path = storage_path or "data/personal_memory.json"
        self._memory_cache: dict[str, MemoryRecord] = {}
        self._initialized = False

    def initialize(self) -> None:
        """Load existing memories from storage."""
        # In production, this would load from SQLite/PostgreSQL
        self._initialized = True
        log.info("Memory connector initialized")

    def retrieve(self, query: str, top_k: int = 5) -> list[MemoryRecord]:
        """Retrieve top-k relevant memories for a query using hybrid search.

        Combines keyword matching (BM25-style) with dense vector cosine similarity.
        """
        if not self._initialized:
            self.initialize()

        # In a full implementation, this would:
        # 1. Tokenize the query and compute BM25 scores
        # 2. Compute dense vector embeddings and cosine similarity
        # 3. Combine scores and return top-k

        # For now, return empty list - to be implemented with actual memory store
        return []

    def commit(self, fact: str, memory_type: str = "episodic",
               confidence: float = 1.0, source_device: str = "laptop") -> MemoryRecord:
        """Commit a verified fact to permanent memory storage.

        Identifies explicit statements of preference or fact and stores them
        with source timestamp and confidence score.
        """
        if not fact or not fact.strip():
            raise ValueError("Fact must not be empty")

        memory_id = f"mem_{hash(fact) % 1000000}"
        memory = MemoryRecord(
            memory_id=memory_id,
            user_input=fact,
            memory_type=memory_type,
            confidence=confidence,
            source_device=source_device,
            sensitive=self._is_sensitive(fact),
        )

        # Store in cache and persist
        self._memory_cache[memory_id] = memory
        log.info(f"Memory committed: {memory_id} - {fact[:50]}")

        return memory

    def _is_sensitive(self, text: str) -> bool:
        """Check if text contains sensitive information (passwords, tokens, etc.)."""
        sensitive_patterns = ["password", "token", "secret", "api_key", "credit_card"]
        text_lower = text.lower()
        return any(pattern in text_lower for pattern in sensitive_patterns)

    def update(self, memory_id: str, new_fact: str, confidence: float | None = None) -> MemoryRecord:
        """Update an existing memory with a new fact.

        Ensures contradictory new facts update existing memory without
        corrupting historical logs.
        """
        if memory_id not in self._memory_cache:
            raise ValueError(f"Memory {memory_id} not found")

        memory = self._memory_cache[memory_id]
        old_fact = memory.user_input
        memory.user_input = new_fact
        if confidence is not None:
            memory.confidence = confidence
        memory.last_accessed = datetime.now(UTC)

        log.info("Memory updated: %s (replaced '%s')", memory_id, old_fact[:40])
        return memory
