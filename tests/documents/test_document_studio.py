"""
End-to-end tests for Module 3 — Document & Office AI Studio.

Verifies:
- Real Word (.docx) create & read-back (headings, paragraphs, tables)
- Real Excel (.xlsx) create & read-back (sheets, headers, rows)
- Real PowerPoint (.pptx) create & read-back (slides, bullets, notes)
- Real PDF (ReportLab) create & read-back (PyMuPDF), including XML-special chars (& < >)
- Real Scanned Image-Only PDF -> WinRT OCR fallback extraction
- Real cross-format conversion (PDF -> DOCX, DOCX -> PDF)
- Real compare_documents similarity & diff lines
- FastAPI /api/documents/* routes, path traversal protection, and FILE_ACCESS 403 block
- Office tools registration in get_laptop_tools()
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from seyal_ai.api.routes import documents as doc_routes
from seyal_ai.documents.engine import DocumentOfficeEngine
from seyal_ai.security.permissions import PermissionScope, get_permission_engine
from seyal_ai.tools.system import get_laptop_tools


def _make_scanned_pdf_bytes(text: str) -> bytes:
    """Render high-contrast text into a pure raster image PDF (no text layer)."""
    import fitz

    img = Image.new("RGB", (1000, 260), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font: Any
    try:
        font = ImageFont.truetype("arial.ttf", 68)
    except Exception:
        font = ImageFont.load_default()
    draw.text((40, 80), text, fill=(0, 0, 0), font=font)
    png_buf = io.BytesIO()
    img.save(png_buf, format="PNG")

    pdf = fitz.open()
    page = pdf.new_page(width=595, height=200)
    page.insert_image(fitz.Rect(20, 20, 575, 180), stream=png_buf.getvalue())
    raw = pdf.tobytes()
    pdf.close()
    return raw


@pytest.mark.asyncio
async def test_word_excel_pptx_pdf_real_roundtrips(tmp_path: Path) -> None:
    engine = DocumentOfficeEngine(output_dir=tmp_path)

    # 1. Word (.docx)
    docx_res = engine.create_word_docx(
        "Seyal Report & Summary",
        sections=[
            {
                "heading": "Overview",
                "paragraphs": ["Voice-first OS plan <2027>."],
                "bullets": ["Module 1 Voice", "Module 2 Camera"],
                "table": {"headers": ["Module", "Status"], "rows": [["Voice", "Done"], ["Camera", "Done"]]},
            }
        ],
        subtitle="Internal Brief",
        filename="report.docx",
    )
    assert docx_res.success is True
    assert Path(docx_res.file_path).is_file()
    read_docx = await engine.read_document(file_path=docx_res.file_path)
    assert read_docx.success is True
    assert "Seyal Report" in read_docx.text
    assert "Module 2 Camera" in read_docx.text
    assert len(read_docx.tables) == 1

    # 2. Excel (.xlsx)
    xlsx_res = engine.create_excel_xlsx(
        "Roadmap",
        sheets=[
            {
                "name": "Modules/2027:Plan",
                "headers": ["No", "Module", "State"],
                "rows": [[1, "Voice", "Done"], [2, "Camera", "Done"], [3, "Office", "Active"]],
            }
        ],
        filename="roadmap.xlsx",
    )
    assert xlsx_res.success is True
    read_xlsx = await engine.read_document(file_path=xlsx_res.file_path)
    assert read_xlsx.success is True
    assert len(read_xlsx.sheets) == 1
    assert "Office" in read_xlsx.text
    assert read_xlsx.sheets[0]["headers"] == ["No", "Module", "State"]

    # 3. PowerPoint (.pptx)
    pptx_res = engine.create_powerpoint_pptx(
        "Seyal AI Deck",
        slides=[{"title": "Architecture", "bullets": ["FastAPI", "React HUD"], "notes": "Demo speaker note"}],
        subtitle="Seyal AI",
        filename="deck.pptx",
    )
    assert pptx_res.success is True
    read_pptx = await engine.read_document(file_path=pptx_res.file_path)
    assert read_pptx.success is True
    assert "Seyal AI Deck" in read_pptx.text
    assert "React HUD" in read_pptx.text
    assert "Demo speaker note" in read_pptx.text

    # 4. PDF (ReportLab XML-safe) -> read via PyMuPDF
    pdf_res = engine.create_pdf(
        "Q&A Spec <v3>",
        sections=[
            {
                "heading": "Summary & Metrics",
                "paragraphs": ["Latency < 100ms & high accuracy."],
                "bullets": ["PDF Reader", "Word & Excel Creator"],
            }
        ],
        filename="spec.pdf",
    )
    assert pdf_res.success is True
    read_pdf = await engine.read_document(file_path=pdf_res.file_path)
    assert read_pdf.success is True
    assert "Latency < 100ms & high accuracy." in read_pdf.text

    # 5. Conversions: PDF -> DOCX & DOCX -> PDF
    conv_docx = await engine.convert_document(
        file_path=pdf_res.file_path, source_filename="spec.pdf", target_format="docx"
    )
    assert conv_docx.success is True and conv_docx.doc_type == "docx"
    assert Path(conv_docx.file_path).is_file()

    conv_pdf = await engine.convert_document(
        file_path=docx_res.file_path, source_filename="report.docx", target_format="pdf"
    )
    assert conv_pdf.success is True and conv_pdf.doc_type == "pdf"
    assert Path(conv_pdf.file_path).is_file()


@pytest.mark.asyncio
async def test_scanned_pdf_winrt_ocr_and_compare(tmp_path: Path) -> None:
    engine = DocumentOfficeEngine(output_dir=tmp_path)

    scanned_bytes = _make_scanned_pdf_bytes("SEYAL OFFICE 2027")
    res = await engine.read_document(
        file_bytes=scanned_bytes,
        filename="scanned_invoice.pdf",
        run_ocr_if_scanned=True,
    )
    assert res.success is True
    assert res.used_ocr is True
    upper = res.text.upper()
    assert "SEYAL" in upper or "OFFICE" in upper

    cmp_res = await engine.compare_documents(
        "Line 1\nLine 2\nOld line",
        "v1.txt",
        "Line 1\nLine 2\nNew line",
        "v2.txt",
        use_ai=False,
    )
    assert cmp_res.success is True
    assert 0 < cmp_res.similarity_percent < 100
    assert "New line" in cmp_res.added_lines
    assert "Old line" in cmp_res.removed_lines


def test_documents_api_routes_traversal_and_permissions(tmp_path: Path) -> None:
    engine = DocumentOfficeEngine(output_dir=tmp_path / "out")
    app = FastAPI()
    settings = MagicMock()
    settings.resolved_data_dir = tmp_path
    app.state.settings = settings
    app.include_router(doc_routes.router, prefix="/api")

    perm_engine = get_permission_engine(storage_path=tmp_path / "permissions.json")
    perm_engine.set_mode(PermissionScope.FILE_ACCESS, "allow")

    with patch.object(doc_routes, "get_document_engine", return_value=engine), TestClient(app) as client:
        st = client.get("/api/documents/status")
        assert st.status_code == 200
        libs = st.json()["libraries"]
        assert all(libs.values()), f"Missing office libs: {libs}"

        created = client.post(
            "/api/documents/create",
            json={
                "doc_type": "docx",
                "title": "API Test Doc",
                "topic": "Created through FastAPI route.",
                "use_ai": False,
            },
        )
        assert created.status_code == 200
        fname = created.json()["filename"]

        dl = client.get(f"/api/documents/download/{fname}")
        assert dl.status_code == 200
        assert len(dl.content) > 1000

        # Traversal rejected
        bad = client.get("/api/documents/download/..%5Cpermissions.json")
        assert bad.status_code in (400, 404)

        # Upload & read back via multipart
        up = client.post(
            "/api/documents/read",
            files={"file": (fname, dl.content, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"run_ocr_if_scanned": "false"},
        )
        assert up.status_code == 200
        assert "API Test Doc" in up.json()["text"]

        # Convert DOCX -> PDF via multipart
        conv = client.post(
            "/api/documents/convert",
            files={"file": (fname, dl.content, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"target_format": "pdf"},
        )
        assert conv.status_code == 200
        assert conv.json()["doc_type"] == "pdf"

        # Block FILE_ACCESS -> 403
        perm_engine.set_mode(PermissionScope.FILE_ACCESS, "block")
        blocked = client.post(
            "/api/documents/create",
            json={"doc_type": "pdf", "title": "Blocked", "use_ai": False},
        )
        assert blocked.status_code == 403


def test_document_tools_registered_in_laptop_tools() -> None:
    names = {t.name for t in get_laptop_tools()}
    assert {"read_document", "create_office_document", "compare_documents"}.issubset(names)
