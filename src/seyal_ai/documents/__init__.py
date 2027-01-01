"""Seyal AI Document & Office AI Studio Package."""

from seyal_ai.documents.engine import (
    DocumentCompareResult,
    DocumentCreateResult,
    DocumentOfficeEngine,
    DocumentReadResult,
    get_document_engine,
)

__all__ = [
    "DocumentOfficeEngine",
    "DocumentReadResult",
    "DocumentCreateResult",
    "DocumentCompareResult",
    "get_document_engine",
]
