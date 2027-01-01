"""
Seyal AI Document & Office Tools for Voice & Autonomous Agent Execution.

Enables voice commands like:
- "Indha PDF-la enna irukku nu read pannu"
- "AI roadmap pathi oru PowerPoint deck create pannu"
- "Intha rendu documents compare pannu"
"""

from __future__ import annotations

from typing import Any

from seyal_ai.documents.engine import DocumentOfficeEngine, get_document_engine
from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult


def _check_file_permission(accessor: str) -> str | None:
    from seyal_ai.core.config import get_settings
    from seyal_ai.security.permissions import PermissionScope, get_permission_engine

    perm_storage = get_settings().resolved_data_dir / "permissions.json"
    perm_engine = get_permission_engine(storage_path=perm_storage)
    status = perm_engine.get_scope_status(PermissionScope.FILE_ACCESS)
    if status is not None and (status.mode == "block" or not status.granted):
        return "File Access permission is blocked in Settings -> Permissions."
    perm_engine.record_access(PermissionScope.FILE_ACCESS, accessor=accessor)
    return None


class ReadDocumentTool(BaseTool):
    """Read text, tables, sheets, and OCR content from a local PDF/Word/Excel/PPT/image."""

    def __init__(self, engine: DocumentOfficeEngine | None = None) -> None:
        self._engine = engine

    def _get_engine(self) -> DocumentOfficeEngine:
        return self._engine or get_document_engine()

    @property
    def name(self) -> str:
        return "read_document"

    @property
    def description(self) -> str:
        return (
            "Read and extract text, tables, spreadsheet data, or OCR text from a local "
            "PDF, Word (.docx), Excel (.xlsx), CSV, PowerPoint (.pptx), or image file."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Full local path to the document or image file.",
                },
                "run_ocr_if_scanned": {
                    "type": "boolean",
                    "description": "Run WinRT OCR if PDF pages are scanned images (default: true).",
                },
            },
            "required": ["file_path"],
        }

    @property
    def category(self) -> str:
        return "documents"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(
        self,
        file_path: str = "",
        run_ocr_if_scanned: bool = True,
        **kwargs: Any,
    ) -> ToolResult:
        denied = _check_file_permission("ReadDocumentTool")
        if denied:
            return ToolResult.fail(denied)
        if not file_path.strip():
            return ToolResult.fail("Parameter 'file_path' is required.")

        res = await self._get_engine().read_document(
            file_path=file_path.strip(),
            run_ocr_if_scanned=run_ocr_if_scanned,
        )
        if not res.success:
            return ToolResult.fail(res.error or "Failed to read document.")

        preview = res.text[:2500]
        summary = (
            f"Read '{res.filename}' ({res.doc_type.upper()}, {res.page_count} page(s)/sheet(s), "
            f"{res.word_count} words, OCR={'yes' if res.used_ocr else 'no'}):\n\n{preview}"
        )
        return ToolResult.ok(
            summary,
            filename=res.filename,
            doc_type=res.doc_type,
            word_count=res.word_count,
            used_ocr=res.used_ocr,
            tables_count=len(res.tables),
            sheets_count=len(res.sheets),
        )


class CreateOfficeDocumentTool(BaseTool):
    """Create a real Word (.docx), Excel (.xlsx), PowerPoint (.pptx), or PDF document."""

    def __init__(self, engine: DocumentOfficeEngine | None = None) -> None:
        self._engine = engine

    def _get_engine(self) -> DocumentOfficeEngine:
        return self._engine or get_document_engine()

    @property
    def name(self) -> str:
        return "create_office_document"

    @property
    def description(self) -> str:
        return (
            "Create a real styled Word (.docx), Excel (.xlsx), PowerPoint (.pptx), or PDF (.pdf) "
            "file saved inside Documents/Seyal_AI_Docs/."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "doc_type": {
                    "type": "string",
                    "enum": ["docx", "xlsx", "pptx", "pdf"],
                    "description": "Output format: docx, xlsx, pptx, or pdf.",
                },
                "title": {
                    "type": "string",
                    "description": "Title of the document, workbook, or presentation.",
                },
                "topic": {
                    "type": "string",
                    "description": "Content, outline, or CSV-style rows to include.",
                },
                "instructions": {
                    "type": "string",
                    "description": "Optional formatting or bullet instructions.",
                },
                "filename": {
                    "type": "string",
                    "description": "Optional output filename.",
                },
            },
            "required": ["doc_type", "title"],
        }

    @property
    def category(self) -> str:
        return "documents"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.MEDIUM

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(
        self,
        doc_type: str = "docx",
        title: str = "",
        topic: str = "",
        instructions: str = "",
        filename: str | None = None,
        **kwargs: Any,
    ) -> ToolResult:
        denied = _check_file_permission("CreateOfficeDocumentTool")
        if denied:
            return ToolResult.fail(denied)
        if not title.strip():
            return ToolResult.fail("Parameter 'title' is required.")

        res = await self._get_engine().create_document_with_ai(
            doc_type=doc_type,
            title=title.strip(),
            topic=topic,
            instructions=instructions,
            filename=filename,
            use_ai=False,
        )
        if not res.success:
            return ToolResult.fail(res.error or "Failed to create document.")
        return ToolResult.ok(
            f"{res.summary} Saved to {res.file_path}",
            filename=res.filename,
            file_path=res.file_path,
            doc_type=res.doc_type,
            size_bytes=res.size_bytes,
        )


class CompareDocumentsTool(BaseTool):
    """Compare two local documents and report similarity percentage and differences."""

    def __init__(self, engine: DocumentOfficeEngine | None = None) -> None:
        self._engine = engine

    def _get_engine(self) -> DocumentOfficeEngine:
        return self._engine or get_document_engine()

    @property
    def name(self) -> str:
        return "compare_documents"

    @property
    def description(self) -> str:
        return "Compare two local document files and report similarity percentage and key differences."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path_a": {"type": "string", "description": "Full path to first document."},
                "path_b": {"type": "string", "description": "Full path to second document."},
            },
            "required": ["path_a", "path_b"],
        }

    @property
    def category(self) -> str:
        return "documents"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(self, path_a: str = "", path_b: str = "", **kwargs: Any) -> ToolResult:
        denied = _check_file_permission("CompareDocumentsTool")
        if denied:
            return ToolResult.fail(denied)
        if not path_a.strip() or not path_b.strip():
            return ToolResult.fail("Both 'path_a' and 'path_b' are required.")

        engine = self._get_engine()
        res_a = await engine.read_document(file_path=path_a.strip())
        if not res_a.success:
            return ToolResult.fail(f"Could not read first document: {res_a.error}")
        res_b = await engine.read_document(file_path=path_b.strip())
        if not res_b.success:
            return ToolResult.fail(f"Could not read second document: {res_b.error}")

        cmp_res = await engine.compare_documents(
            res_a.text, res_a.filename, res_b.text, res_b.filename, use_ai=False
        )
        msg = (
            f"Similarity between '{cmp_res.name_a}' and '{cmp_res.name_b}': "
            f"{cmp_res.similarity_percent:.1f}% "
            f"(+{len(cmp_res.added_lines)} added, -{len(cmp_res.removed_lines)} removed lines)."
        )
        return ToolResult.ok(
            msg,
            similarity_percent=cmp_res.similarity_percent,
            added_count=len(cmp_res.added_lines),
            removed_count=len(cmp_res.removed_lines),
            diff_preview=cmp_res.diff_preview[:2000],
        )


def get_document_tools() -> list[BaseTool]:
    """Return all Document & Office Studio tools."""
    return [
        ReadDocumentTool(),
        CreateOfficeDocumentTool(),
        CompareDocumentsTool(),
    ]
