"""
Seyal AI API — Document & Office AI Studio Endpoints.

REST routes for reading, OCR scanning, AI summarizing/rewriting, comparing,
creating (DOCX/XLSX/PPTX/PDF), converting, and downloading documents.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from seyal_ai.documents.engine import MAX_UPLOAD_BYTES, get_document_engine

router = APIRouter(prefix="/documents", tags=["Document & Office Studio"])


class ReadPathRequest(BaseModel):
    file_path: str
    run_ocr_if_scanned: bool = True


class AIProcessRequest(BaseModel):
    text: str
    mode: str = "summarize"
    instruction: str = ""
    language: str = "auto"


class CompareRequest(BaseModel):
    text_a: str
    name_a: str = "Document A"
    text_b: str
    name_b: str = "Document B"
    use_ai: bool = True


class CreateDocumentRequest(BaseModel):
    doc_type: str = "docx"
    title: str
    topic: str = ""
    instructions: str = ""
    subtitle: str = ""
    filename: str | None = None
    use_ai: bool = True
    sections: list[dict[str, Any]] | None = None
    sheets: list[dict[str, Any]] | None = None
    slides: list[dict[str, Any]] | None = None


def _get_permission_engine(request: Request) -> Any:
    from seyal_ai.security.permissions import get_permission_engine

    settings = getattr(request.app.state, "settings", None)
    perm_storage = settings.resolved_data_dir / "permissions.json" if settings is not None else None
    return get_permission_engine(storage_path=perm_storage)


def _enforce_file_permission(request: Request, accessor: str = "Document Studio") -> None:
    from seyal_ai.security.permissions import PermissionScope

    perm_engine = _get_permission_engine(request)
    status = perm_engine.get_scope_status(PermissionScope.FILE_ACCESS)
    if status is not None and (status.mode == "block" or not status.granted):
        raise HTTPException(
            status_code=403,
            detail="File Access permission is blocked in Settings -> Permissions.",
        )
    perm_engine.record_access(PermissionScope.FILE_ACCESS, accessor=accessor)


def _get_router(request: Request) -> Any | None:
    brain = getattr(request.app.state, "brain", None)
    return getattr(brain, "_router", None) if brain is not None else None


@router.get("/status")
async def get_document_status(request: Request) -> dict[str, Any]:
    """Return installed PDF/Office library status, recent generated files, and file permission."""
    from seyal_ai.security.permissions import PermissionScope

    engine = get_document_engine()
    info = await asyncio.to_thread(engine.get_status)
    perm_engine = _get_permission_engine(request)
    file_status = perm_engine.get_scope_status(PermissionScope.FILE_ACCESS)
    info["file_permission"] = {
        "mode": file_status.mode if file_status is not None else "allow",
        "granted": bool(file_status.granted) if file_status is not None else True,
    }
    return info


@router.post("/read")
async def read_uploaded_document(
    request: Request,
    file: UploadFile = File(...),
    run_ocr_if_scanned: bool = Form(True),
) -> dict[str, Any]:
    """Upload and extract text, tables, sheets, and OCR content from a document or image."""
    _enforce_file_permission(request, accessor="Document Studio Read")
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Uploaded file exceeds the 25 MB limit.")

    res = await get_document_engine().read_document(
        file_bytes=data,
        filename=file.filename or "upload",
        run_ocr_if_scanned=run_ocr_if_scanned,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or "Could not read document.")
    return res.to_dict()


@router.post("/read-path")
async def read_document_from_path(req: ReadPathRequest, request: Request) -> dict[str, Any]:
    """Read a local document file from disk."""
    _enforce_file_permission(request, accessor="Document Studio Read Path")
    res = await get_document_engine().read_document(
        file_path=req.file_path,
        run_ocr_if_scanned=req.run_ocr_if_scanned,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or "Could not read document.")
    return res.to_dict()


@router.post("/ai-process")
async def ai_process_document(req: AIProcessRequest, request: Request) -> dict[str, Any]:
    """Summarize, rewrite, extract key points, or answer questions about document text."""
    res = await get_document_engine().ai_process_text(
        req.text,
        mode=req.mode,
        instruction=req.instruction,
        language=req.language,
        router=_get_router(request),
    )
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error") or "AI processing failed.")
    return res


@router.post("/compare")
async def compare_documents_endpoint(req: CompareRequest, request: Request) -> dict[str, Any]:
    """Compare two document texts and return similarity percentage, diff lines, and AI summary."""
    res = await get_document_engine().compare_documents(
        req.text_a,
        req.name_a,
        req.text_b,
        req.name_b,
        use_ai=req.use_ai,
        router=_get_router(request),
    )
    return res.to_dict()


@router.post("/create")
async def create_document_endpoint(req: CreateDocumentRequest, request: Request) -> dict[str, Any]:
    """Create a real DOCX, XLSX, PPTX, or PDF document under Documents/Seyal_AI_Docs/."""
    _enforce_file_permission(request, accessor="Document Studio Create")
    res = await get_document_engine().create_document_with_ai(
        req.doc_type,
        req.title,
        topic=req.topic,
        instructions=req.instructions,
        subtitle=req.subtitle,
        sections=req.sections,
        sheets=req.sheets,
        slides=req.slides,
        filename=req.filename,
        use_ai=req.use_ai,
        router=_get_router(request),
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or "Document creation failed.")
    payload = res.to_dict()
    payload["download_url"] = f"/api/documents/download/{res.filename}"
    return payload


@router.post("/convert")
async def convert_document_endpoint(
    request: Request,
    file: UploadFile = File(...),
    target_format: str = Form("pdf"),
) -> dict[str, Any]:
    """Convert an uploaded document or scanned image to PDF, DOCX, TXT, MD, CSV, or XLSX."""
    _enforce_file_permission(request, accessor="Document Studio Convert")
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Uploaded file exceeds the 25 MB limit.")

    res = await get_document_engine().convert_document(
        file_bytes=data,
        source_filename=file.filename or "upload",
        target_format=target_format,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or "Document conversion failed.")
    payload = res.to_dict()
    payload["download_url"] = f"/api/documents/download/{res.filename}"
    return payload


@router.get("/download/{filename}")
async def download_generated_document(filename: str, request: Request) -> FileResponse:
    """Safely download a generated document strictly from Documents/Seyal_AI_Docs/."""
    _enforce_file_permission(request, accessor="Document Studio Download")
    try:
        path = get_document_engine().resolve_download_path(filename)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    return FileResponse(path=str(path), filename=path.name)
