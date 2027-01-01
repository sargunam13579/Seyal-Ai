"""
Seyal AI Document & Office AI Studio Engine.

Supports:
- Reading: PDF (PyMuPDF + pdfplumber tables + WinRT OCR fallback for scanned pages),
  Word (.docx), Excel (.xlsx), CSV (.csv), PowerPoint (.pptx), Images (WinRT OCR),
  and plain text/Markdown/JSON files.
- AI Processing: Summarize, rewrite, extract key points, and Q&A via ModelRouter
  with deterministic offline fallbacks.
- Comparing: Unified diff, similarity score, added/removed lines, and optional AI summary.
- Creating: Styled Word (.docx), Excel (.xlsx), PowerPoint (.pptx 16:9 dark cyan),
  and PDF (ReportLab) documents saved under Documents/Seyal_AI_Docs/.
- Converting: Cross-format document conversion (PDF/DOCX/TXT/MD/CSV/XLSX).
"""

from __future__ import annotations

import asyncio
import csv
import datetime
import difflib
import importlib.util
import io
import json
import platform
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from PIL import Image

from seyal_ai.utils.logging import get_logger
from seyal_ai.vision.ocr import ScreenOCR

log = get_logger("documents.engine")

MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB safety cap
MAX_AI_INPUT_CHARS = 24_000
MAX_PREVIEW_ROWS = 500
_INVALID_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_INVALID_SHEET_RE = re.compile(r'[\\/?*\[\]:]+')


def _safe_filename(name: str | None, default_stem: str, ext: str) -> str:
    """Build a Windows-safe filename with the required extension."""
    clean_ext = ext if ext.startswith(".") else f".{ext}"
    raw = (name or "").strip()
    if raw:
        # Strip any directory components first
        raw = Path(raw).name
        stem = Path(raw).stem if raw.lower().endswith(clean_ext.lower()) else Path(raw).stem or raw
    else:
        stem = default_stem
    stem = _INVALID_FILENAME_RE.sub("_", stem).strip(" ._")
    if not stem:
        stem = default_stem
    return f"{stem[:100]}{clean_ext}"


def _safe_sheet_name(name: str, fallback: str = "Sheet1") -> str:
    """Sanitize Excel sheet names (<= 31 chars, no illegal characters)."""
    clean = _INVALID_SHEET_RE.sub("_", (name or "").strip()).strip("'")
    return (clean or fallback)[:31]


def _strip_json_fences(raw: str) -> str:
    """Extract raw JSON body from optional markdown code fences."""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _parse_paragraphs(value: Any) -> list[str]:
    if isinstance(value, str):
        return [p.strip() for p in value.split("\n\n") if p.strip()]
    if isinstance(value, list):
        return [str(p).strip() for p in value if str(p).strip()]
    return []


def _parse_bullets(value: Any) -> list[str]:
    if isinstance(value, str):
        return [line.lstrip("-*• ").strip() for line in value.splitlines() if line.strip()]
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def _default_sections(title: str, topic: str, instructions: str) -> list[dict[str, Any]]:
    body = topic.strip() or f"Overview and structured notes for {title}."
    bullets = _parse_bullets(instructions) if instructions.strip() else []
    if not bullets:
        bullets = [
            "Key objectives and context",
            "Actionable recommendations and next steps",
            "Verification and review checklist",
        ]
    return [
        {
            "heading": "Overview",
            "paragraphs": [body],
            "bullets": [],
        },
        {
            "heading": "Key Points",
            "paragraphs": [],
            "bullets": bullets[:10],
        },
    ]


@dataclass
class DocumentReadResult:
    """Structured extraction result from reading any supported document."""

    success: bool
    filename: str
    doc_type: str
    page_count: int = 0
    word_count: int = 0
    char_count: int = 0
    text: str = ""
    tables: list[dict[str, Any]] = field(default_factory=list)
    sheets: list[dict[str, Any]] = field(default_factory=list)
    used_ocr: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)
    duration_ms: float = 0.0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "filename": self.filename,
            "doc_type": self.doc_type,
            "page_count": self.page_count,
            "word_count": self.word_count,
            "char_count": self.char_count,
            "text": self.text,
            "tables": self.tables,
            "sheets": self.sheets,
            "used_ocr": self.used_ocr,
            "metadata": self.metadata,
            "duration_ms": round(float(self.duration_ms), 2),
            "error": self.error,
        }


@dataclass
class DocumentCreateResult:
    """Result from generating or converting a document on disk."""

    success: bool
    filename: str = ""
    file_path: str = ""
    doc_type: str = ""
    size_bytes: int = 0
    summary: str = ""
    used_ai: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "filename": self.filename,
            "file_path": self.file_path,
            "doc_type": self.doc_type,
            "size_bytes": self.size_bytes,
            "summary": self.summary,
            "used_ai": self.used_ai,
            "error": self.error,
        }


@dataclass
class DocumentCompareResult:
    """Result from comparing two document texts."""

    success: bool
    name_a: str
    name_b: str
    similarity_percent: float = 0.0
    added_lines: list[str] = field(default_factory=list)
    removed_lines: list[str] = field(default_factory=list)
    diff_preview: str = ""
    ai_summary: str = ""
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "name_a": self.name_a,
            "name_b": self.name_b,
            "similarity_percent": round(float(self.similarity_percent), 2),
            "added_lines": self.added_lines,
            "removed_lines": self.removed_lines,
            "diff_preview": self.diff_preview,
            "ai_summary": self.ai_summary,
            "error": self.error,
        }


class DocumentOfficeEngine:
    """Unified local engine for PDF, Word, Excel, PowerPoint, OCR, and AI document workflows."""

    def __init__(
        self,
        output_dir: str | Path | None = None,
        ocr_engine: ScreenOCR | None = None,
    ) -> None:
        self.output_dir = (
            Path(output_dir)
            if output_dir is not None
            else Path.home() / "Documents" / "Seyal_AI_Docs"
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._ocr = ocr_engine or ScreenOCR()

    def _has_pkg(self, name: str) -> bool:
        try:
            return importlib.util.find_spec(name) is not None
        except Exception:
            return False

    def get_status(self) -> dict[str, Any]:
        """Report installed office/PDF libraries, OCR availability, and recent generated files."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        recent_files: list[dict[str, Any]] = []
        try:
            entries = [p for p in self.output_dir.iterdir() if p.is_file()]
            entries.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            for p in entries[:25]:
                st = p.stat()
                recent_files.append(
                    {
                        "filename": p.name,
                        "ext": p.suffix.lower().lstrip("."),
                        "size_bytes": st.st_size,
                        "modified_ts": st.st_mtime,
                    }
                )
        except Exception as exc:
            log.debug("Could not list output_dir %s: %s", self.output_dir, exc)

        return {
            "libraries": {
                "pymupdf": self._has_pkg("fitz"),
                "pdfplumber": self._has_pkg("pdfplumber"),
                "reportlab": self._has_pkg("reportlab"),
                "python_docx": self._has_pkg("docx"),
                "openpyxl": self._has_pkg("openpyxl"),
                "python_pptx": self._has_pkg("pptx"),
            },
            "ocr_available": platform.system() == "Windows",
            "output_dir": str(self.output_dir),
            "recent_files": recent_files,
        }

    def resolve_download_path(self, filename: str) -> Path:
        """Strictly resolve a generated file inside self.output_dir (blocks traversal)."""
        raw = (filename or "").strip()
        if not raw or "/" in raw or "\\" in raw or ".." in raw or Path(raw).name != raw:
            raise ValueError("Invalid filename.")

        base = self.output_dir.resolve()
        candidate = (base / raw).resolve()
        if candidate.parent != base:
            raise ValueError("Access outside document output directory is denied.")
        if not candidate.is_file():
            raise FileNotFoundError(f"Document '{raw}' not found.")
        return candidate

    def _timestamp_stem(self, title: str, prefix: str) -> str:
        slug = re.sub(r"[^a-zA-Z0-9]+", "_", (title or "").strip()).strip("_").lower()[:40]
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"{slug or prefix}_{stamp}"

    # ------------------------------------------------------------------
    # Reading & OCR
    # ------------------------------------------------------------------

    def _read_pdf_sync(
        self, data: bytes, max_pages: int
    ) -> tuple[list[str], list[dict[str, Any]], list[bytes], dict[str, Any], int]:
        import fitz

        doc = fitz.open(stream=data, filetype="pdf")
        try:
            total_pages = len(doc)
            limit = min(total_pages, max(1, max_pages))
            page_texts: list[str] = []
            scanned_images: list[tuple[int, bytes]] = []
            meta = dict(doc.metadata or {})
            for idx in range(limit):
                page = doc[idx]
                txt = (page.get_text("text") or "").strip()
                page_texts.append(txt)
                if len(txt) < 15:
                    pix = page.get_pixmap(dpi=200)
                    scanned_images.append((idx, pix.tobytes("png")))
        finally:
            doc.close()

        tables: list[dict[str, Any]] = []
        if self._has_pkg("pdfplumber"):
            try:
                import pdfplumber

                with pdfplumber.open(io.BytesIO(data)) as pdf:
                    for p_idx, page in enumerate(pdf.pages[: min(limit, 15)]):
                        extracted = page.extract_tables() or []
                        for t_idx, tbl in enumerate(extracted[:5]):
                            cleaned_rows = [
                                [str(cell or "").strip() for cell in row]
                                for row in tbl[:100]
                                if row
                            ]
                            if cleaned_rows:
                                tables.append(
                                    {
                                        "page": p_idx + 1,
                                        "table_index": t_idx + 1,
                                        "rows": cleaned_rows,
                                    }
                                )
            except Exception as exc:
                log.debug("pdfplumber table extraction notice: %s", exc)

        # Return raw (page_idx, png_bytes) pairs inside metadata slot? No, dedicated list:
        return page_texts, tables, scanned_images, meta, total_pages  # type: ignore[return-value]

    def _read_docx_sync(
        self, data: bytes
    ) -> tuple[str, list[dict[str, Any]], dict[str, Any], int]:
        from docx import Document

        doc = Document(io.BytesIO(data))
        lines: list[str] = []
        for para in doc.paragraphs:
            txt = para.text.strip()
            if txt:
                lines.append(txt)

        tables: list[dict[str, Any]] = []
        for idx, tbl in enumerate(doc.tables):
            rows: list[list[str]] = []
            for row in tbl.rows[:150]:
                rows.append([cell.text.strip() for cell in row.cells])
            if rows:
                tables.append({"table_index": idx + 1, "rows": rows})
                for r in rows[:20]:
                    joined = " | ".join(c for c in r if c)
                    if joined:
                        lines.append(joined)

        props = doc.core_properties
        meta = {
            "title": props.title or "",
            "author": props.author or "",
        }
        return "\n\n".join(lines), tables, meta, max(1, len(doc.sections))

    def _read_xlsx_sync(
        self, data: bytes
    ) -> tuple[str, list[dict[str, Any]], int]:
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        sheets: list[dict[str, Any]] = []
        text_parts: list[str] = []
        try:
            for name in wb.sheetnames:
                ws = wb[name]
                rows_all: list[list[str]] = []
                for row_idx, row in enumerate(ws.iter_rows(values_only=True)):
                    if row_idx >= MAX_PREVIEW_ROWS:
                        break
                    vals = ["" if v is None else str(v) for v in row]
                    if any(v.strip() for v in vals):
                        rows_all.append(vals)
                headers = rows_all[0] if rows_all else []
                data_rows = rows_all[1:] if len(rows_all) > 1 else []
                sheets.append(
                    {
                        "name": name,
                        "headers": headers,
                        "rows": data_rows,
                        "row_count": len(data_rows),
                    }
                )
                text_parts.append(f"=== Sheet: {name} ===")
                for r in rows_all[:60]:
                    text_parts.append(" | ".join(r))
        finally:
            wb.close()

        return "\n".join(text_parts), sheets, len(sheets)

    def _read_csv_sync(self, data: bytes) -> tuple[str, list[dict[str, Any]]]:
        decoded = data.decode("utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(decoded))
        rows_all: list[list[str]] = []
        for idx, row in enumerate(reader):
            if idx >= MAX_PREVIEW_ROWS:
                break
            rows_all.append(row)
        headers = rows_all[0] if rows_all else []
        data_rows = rows_all[1:] if len(rows_all) > 1 else []
        sheets = [{"name": "CSV", "headers": headers, "rows": data_rows, "row_count": len(data_rows)}]
        preview = "\n".join(" | ".join(r) for r in rows_all[:80])
        return preview, sheets

    def _read_pptx_sync(
        self, data: bytes
    ) -> tuple[str, list[dict[str, Any]], int]:
        from pptx import Presentation

        prs = Presentation(io.BytesIO(data))
        parts: list[str] = []
        tables: list[dict[str, Any]] = []
        for s_idx, slide in enumerate(prs.slides, start=1):
            slide_lines: list[str] = [f"--- Slide {s_idx} ---"]
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    txt = shape.text_frame.text.strip()
                    if txt:
                        slide_lines.append(txt)
                if getattr(shape, "has_table", False):
                    rows = [
                        [cell.text.strip() for cell in row.cells]
                        for row in shape.table.rows[:80]
                    ]
                    if rows:
                        tables.append({"slide": s_idx, "rows": rows})
                        for r in rows[:20]:
                            slide_lines.append(" | ".join(r))
            if getattr(slide, "has_notes_slide", False):
                notes_tf = slide.notes_slide.notes_text_frame
                notes_txt = notes_tf.text.strip() if notes_tf else ""
                if notes_txt:
                    slide_lines.append(f"[Speaker Notes]: {notes_txt}")
            parts.append("\n".join(slide_lines))

        return "\n\n".join(parts), tables, len(prs.slides)

    async def read_document(
        self,
        *,
        file_path: str | Path | None = None,
        file_bytes: bytes | None = None,
        filename: str = "",
        run_ocr_if_scanned: bool = True,
        max_pages: int = 30,
    ) -> DocumentReadResult:
        """Read and extract text, tables, sheets, and OCR content from a document or image."""
        start_time = time.perf_counter()

        try:
            if file_bytes is None:
                if not file_path:
                    return DocumentReadResult(
                        success=False,
                        filename=filename or "unknown",
                        doc_type="unknown",
                        error="Provide either a file upload or a valid local file_path.",
                    )
                p = Path(file_path).expanduser()
                if not p.is_file():
                    return DocumentReadResult(
                        success=False,
                        filename=p.name,
                        doc_type="unknown",
                        error=f"File not found: {p}",
                    )
                if p.stat().st_size > MAX_UPLOAD_BYTES:
                    return DocumentReadResult(
                        success=False,
                        filename=p.name,
                        doc_type="unknown",
                        error="File exceeds the 25 MB safety limit.",
                    )
                data = await asyncio.to_thread(p.read_bytes)
                display_name = filename or p.name
            else:
                if len(file_bytes) > MAX_UPLOAD_BYTES:
                    return DocumentReadResult(
                        success=False,
                        filename=filename or "upload",
                        doc_type="unknown",
                        error="Uploaded file exceeds the 25 MB safety limit.",
                    )
                data = file_bytes
                display_name = filename or "upload"

            ext = Path(display_name).suffix.lower()
            text = ""
            tables: list[dict[str, Any]] = []
            sheets: list[dict[str, Any]] = []
            used_ocr = False
            meta: dict[str, Any] = {}
            page_count = 0
            doc_type = ext.lstrip(".") or "text"

            if ext == ".pdf":
                doc_type = "pdf"
                page_texts, tables, scanned_pages, meta, page_count = await asyncio.to_thread(
                    self._read_pdf_sync, data, max_pages
                )
                if run_ocr_if_scanned and scanned_pages:
                    for page_idx, png_bytes in scanned_pages:
                        try:
                            pil_img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
                            ocr_res = await self._ocr.recognize(pil_img, allow_uia_fallback=False)
                            if ocr_res.full_text.strip():
                                page_texts[page_idx] = ocr_res.full_text.strip()
                                used_ocr = True
                        except Exception as exc:
                            log.debug("Scanned PDF page %d OCR error: %s", page_idx + 1, exc)
                text = "\n\n".join(
                    f"--- Page {i + 1} ---\n{t}" for i, t in enumerate(page_texts) if t.strip()
                )

            elif ext == ".docx":
                doc_type = "docx"
                text, tables, meta, page_count = await asyncio.to_thread(self._read_docx_sync, data)

            elif ext == ".xlsx":
                doc_type = "xlsx"
                text, sheets, page_count = await asyncio.to_thread(self._read_xlsx_sync, data)

            elif ext == ".csv":
                doc_type = "csv"
                text, sheets = await asyncio.to_thread(self._read_csv_sync, data)
                page_count = 1

            elif ext == ".pptx":
                doc_type = "pptx"
                text, tables, page_count = await asyncio.to_thread(self._read_pptx_sync, data)

            elif ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                doc_type = "image_ocr"
                pil_img = Image.open(io.BytesIO(data)).convert("RGB")
                ocr_res = await self._ocr.recognize(pil_img, allow_uia_fallback=False)
                text = ocr_res.full_text.strip()
                used_ocr = True
                page_count = 1
                meta = {"width": pil_img.width, "height": pil_img.height}

            elif ext in (".txt", ".md", ".json", ".log", ".py", ".js", ".ts", ""):
                doc_type = ext.lstrip(".") or "txt"
                text = data.decode("utf-8-sig", errors="replace")
                page_count = 1

            else:
                return DocumentReadResult(
                    success=False,
                    filename=display_name,
                    doc_type=doc_type,
                    error=f"Unsupported file type '{ext}'. Supported: PDF, DOCX, XLSX, CSV, PPTX, TXT, MD, JSON, PNG/JPG/WEBP.",
                )

            words = len(text.split()) if text.strip() else 0
            return DocumentReadResult(
                success=True,
                filename=display_name,
                doc_type=doc_type,
                page_count=page_count,
                word_count=words,
                char_count=len(text),
                text=text,
                tables=tables,
                sheets=sheets,
                used_ocr=used_ocr,
                metadata=meta,
                duration_ms=(time.perf_counter() - start_time) * 1000.0,
            )
        except Exception as exc:
            log.warning("Document read error for '%s': %s", filename or file_path, exc)
            return DocumentReadResult(
                success=False,
                filename=filename or (Path(file_path).name if file_path else "unknown"),
                doc_type="unknown",
                duration_ms=(time.perf_counter() - start_time) * 1000.0,
                error=str(exc),
            )

    # ------------------------------------------------------------------
    # AI Processing & Comparison
    # ------------------------------------------------------------------

    async def ai_process_text(
        self,
        text: str,
        *,
        mode: str = "summarize",
        instruction: str = "",
        language: str = "auto",
        router: Any | None = None,
    ) -> dict[str, Any]:
        """Summarize, rewrite, extract key points, or answer questions over document text."""
        clean_text = (text or "").strip()
        if not clean_text:
            return {"success": False, "result": "", "used_ai": False, "error": "Document text is empty."}

        clipped = clean_text[:MAX_AI_INPUT_CHARS]
        mode_norm = (mode or "summarize").strip().lower()
        mode_prompts = {
            "summarize": "Provide a clear, concise summary of this document in 3-6 natural sentences.",
            "key_points": "Extract the 5-8 most important key points and action items from this document.",
            "rewrite": "Rewrite this text cleanly with better structure, clarity, and grammar while keeping all key facts.",
            "qa": f"Answer the user's question strictly based on the document.\nQuestion: {instruction.strip() or 'What is this document about?'}",
        }
        task_prompt = mode_prompts.get(mode_norm, mode_prompts["summarize"])
        if mode_norm != "qa" and instruction.strip():
            task_prompt += f"\nExtra instruction: {instruction.strip()}"

        lang_hint = (
            "Respond matching the user's language (Tamil, Tanglish, or English)."
            if language == "auto"
            else f"Respond in language: {language}."
        )

        used_ai = False
        model_used = "offline_fallback"
        output = ""

        if router is not None:
            try:
                from seyal_ai.platform.llm.providers.base import LLMMessage, ModelTier

                messages = [
                    LLMMessage(
                        role="system",
                        content=(
                            "You are Seyal AI's Document & Office AI assistant. "
                            f"Be accurate, concise, and helpful. {lang_hint}"
                        ),
                    ),
                    LLMMessage(
                        role="user",
                        content=f"{task_prompt}\n\nDocument content:\n{clipped}",
                    ),
                ]
                resp = await router.generate(
                    messages=messages,
                    tier=ModelTier.FAST,
                    temperature=0.3,
                    max_tokens=900,
                )
                if resp and resp.content and resp.finish_reason != "error":
                    output = resp.content.strip()
                    used_ai = True
                    model_used = resp.model or "gemini"
            except Exception as exc:
                log.warning("AI document processing failed (%s); using offline fallback", exc)

        if not output:
            lines = [ln.strip() for ln in clean_text.splitlines() if ln.strip()]
            if mode_norm == "key_points":
                output = "\n".join(f"- {ln[:160]}" for ln in lines[:8])
            elif mode_norm == "rewrite":
                output = "\n\n".join(lines[:15])
            else:
                preview = " ".join(clean_text.split())
                output = preview[:500] + ("..." if len(preview) > 500 else "")

        return {
            "success": True,
            "mode": mode_norm,
            "result": output,
            "used_ai": used_ai,
            "model_used": model_used,
            "truncated": len(clean_text) > MAX_AI_INPUT_CHARS,
        }

    async def compare_documents(
        self,
        text_a: str,
        name_a: str,
        text_b: str,
        name_b: str,
        *,
        use_ai: bool = True,
        router: Any | None = None,
    ) -> DocumentCompareResult:
        """Compute similarity percentage, unified diff, added/removed lines, and optional AI summary."""
        a_norm = text_a or ""
        b_norm = text_b or ""
        ratio = difflib.SequenceMatcher(None, a_norm, b_norm).ratio() * 100.0

        a_lines = a_norm.splitlines()
        b_lines = b_norm.splitlines()
        diff_lines = list(
            difflib.unified_diff(a_lines, b_lines, fromfile=name_a, tofile=name_b, lineterm="")
        )

        added: list[str] = []
        removed: list[str] = []
        for ln in diff_lines:
            if ln.startswith("+") and not ln.startswith("+++") and len(added) < 100:
                added.append(ln[1:])
            elif ln.startswith("-") and not ln.startswith("---") and len(removed) < 100:
                removed.append(ln[1:])

        diff_preview = "\n".join(diff_lines)[:6000]
        ai_summary = ""

        if use_ai and router is not None and (added or removed):
            try:
                from seyal_ai.platform.llm.providers.base import LLMMessage, ModelTier

                prompt = (
                    f"Summarize the key differences between '{name_a}' and '{name_b}' "
                    f"(similarity: {ratio:.1f}%) in 2-4 crisp bullet points.\n\n"
                    f"Diff excerpt:\n{diff_preview[:3500]}"
                )
                resp = await router.generate(
                    messages=[
                        LLMMessage(role="system", content="You are Seyal AI's document diff analyst."),
                        LLMMessage(role="user", content=prompt),
                    ],
                    tier=ModelTier.FAST,
                    temperature=0.2,
                    max_tokens=350,
                )
                if resp and resp.content and resp.finish_reason != "error":
                    ai_summary = resp.content.strip()
            except Exception as exc:
                log.debug("Compare AI summary failed: %s", exc)

        return DocumentCompareResult(
            success=True,
            name_a=name_a,
            name_b=name_b,
            similarity_percent=ratio,
            added_lines=added,
            removed_lines=removed,
            diff_preview=diff_preview,
            ai_summary=ai_summary,
        )

    # ------------------------------------------------------------------
    # Real Office & PDF Creators
    # ------------------------------------------------------------------

    def create_word_docx(
        self,
        title: str,
        sections: list[dict[str, Any]],
        *,
        subtitle: str = "",
        filename: str | None = None,
    ) -> DocumentCreateResult:
        """Create a styled Microsoft Word (.docx) document."""
        from docx import Document
        from docx.shared import Pt, RGBColor

        doc = Document()
        heading = doc.add_heading(title.strip() or "Seyal AI Document", level=0)
        for run in heading.runs:
            run.font.color.rgb = RGBColor(0x0E, 0x74, 0x90)

        if subtitle.strip():
            sub_p = doc.add_paragraph(subtitle.strip())
            for run in sub_p.runs:
                run.italic = True
                run.font.size = Pt(11)
                run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

        for sec in sections:
            sec_heading = str(sec.get("heading") or "").strip()
            if sec_heading:
                doc.add_heading(sec_heading, level=1)

            for para_txt in _parse_paragraphs(sec.get("paragraphs")):
                doc.add_paragraph(para_txt)

            for bullet_txt in _parse_bullets(sec.get("bullets")):
                doc.add_paragraph(bullet_txt, style="List Bullet")

            tbl_data = sec.get("table")
            if isinstance(tbl_data, dict):
                headers = [str(h) for h in (tbl_data.get("headers") or [])]
                rows = tbl_data.get("rows") or []
                col_count = len(headers) or (len(rows[0]) if rows else 0)
                if col_count > 0:
                    table = doc.add_table(rows=(1 if headers else 0) + len(rows), cols=col_count)
                    table.style = "Light Grid Accent 1"
                    r_offset = 0
                    if headers:
                        for c_idx, h_val in enumerate(headers):
                            cell = table.cell(0, c_idx)
                            cell.text = h_val
                            for p in cell.paragraphs:
                                for run in p.runs:
                                    run.bold = True
                        r_offset = 1
                    for r_idx, row_vals in enumerate(rows):
                        for c_idx in range(min(col_count, len(row_vals))):
                            table.cell(r_offset + r_idx, c_idx).text = str(row_vals[c_idx])

        out_name = _safe_filename(filename, self._timestamp_stem(title, "document"), ".docx")
        out_path = self.output_dir / out_name
        doc.save(str(out_path))
        size_bytes = out_path.stat().st_size
        return DocumentCreateResult(
            success=True,
            filename=out_name,
            file_path=str(out_path),
            doc_type="docx",
            size_bytes=size_bytes,
            summary=f"Created Word document '{out_name}' ({len(sections)} sections).",
        )

    def create_excel_xlsx(
        self,
        title: str,
        sheets: list[dict[str, Any]],
        *,
        filename: str | None = None,
    ) -> DocumentCreateResult:
        """Create a styled Microsoft Excel (.xlsx) workbook."""
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        wb = Workbook()
        header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        header_font = Font(bold=True, color="22D3EE", size=11)
        stripe_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

        if not sheets:
            sheets = [{"name": "Summary", "headers": ["Item", "Details"], "rows": [[title, "Generated by Seyal AI"]]}]

        used_names: set[str] = set()
        for idx, sh in enumerate(sheets):
            raw_name = _safe_sheet_name(str(sh.get("name") or f"Sheet{idx + 1}"), f"Sheet{idx + 1}")
            sheet_name = raw_name
            suffix = 1
            while sheet_name in used_names:
                suffix += 1
                sheet_name = f"{raw_name[:27]}_{suffix}"
            used_names.add(sheet_name)

            ws = wb.active if idx == 0 else wb.create_sheet(title=sheet_name)
            ws.title = sheet_name

            headers = [str(h) for h in (sh.get("headers") or [])]
            rows = sh.get("rows") or []

            row_cursor = 1
            if headers:
                for c_idx, h_val in enumerate(headers, start=1):
                    cell = ws.cell(row=1, column=c_idx, value=h_val)
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="left", vertical="center")
                ws.freeze_panes = "A2"
                row_cursor = 2

            for r_offset, row_vals in enumerate(rows):
                r_num = row_cursor + r_offset
                for c_idx, val in enumerate(row_vals, start=1):
                    cell = ws.cell(row=r_num, column=c_idx, value=val)
                    if r_offset % 2 == 1:
                        cell.fill = stripe_fill

            # Auto-fit column widths conservatively
            max_cols = max([len(headers)] + [len(r) for r in rows] + [1])
            for c_idx in range(1, max_cols + 1):
                max_len = 10
                if c_idx <= len(headers):
                    max_len = max(max_len, len(headers[c_idx - 1]))
                for r in rows[:200]:
                    if c_idx <= len(r) and r[c_idx - 1] is not None:
                        max_len = max(max_len, len(str(r[c_idx - 1])))
                ws.column_dimensions[get_column_letter(c_idx)].width = min(50, max_len + 4)

        out_name = _safe_filename(filename, self._timestamp_stem(title, "workbook"), ".xlsx")
        out_path = self.output_dir / out_name
        wb.save(str(out_path))
        size_bytes = out_path.stat().st_size
        return DocumentCreateResult(
            success=True,
            filename=out_name,
            file_path=str(out_path),
            doc_type="xlsx",
            size_bytes=size_bytes,
            summary=f"Created Excel workbook '{out_name}' ({len(sheets)} sheets).",
        )

    def create_powerpoint_pptx(
        self,
        title: str,
        slides: list[dict[str, Any]],
        *,
        subtitle: str = "",
        filename: str | None = None,
    ) -> DocumentCreateResult:
        """Create a widescreen 16:9 dark-cyan Seyal AI themed PowerPoint (.pptx) deck."""
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.util import Inches, Pt

        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        blank_layout = prs.slide_layouts[6]

        bg_color = RGBColor(0x0B, 0x12, 0x20)
        accent_cyan = RGBColor(0x22, 0xD3, 0xEE)
        text_light = RGBColor(0xE2, 0xE8, 0xF0)
        text_muted = RGBColor(0x94, 0xA3, 0xB8)

        def _paint_bg(slide: Any) -> None:
            fill = slide.background.fill
            fill.solid()
            fill.fore_color.rgb = bg_color

        # Slide 1: Cover Slide
        cover = prs.slides.add_slide(blank_layout)
        _paint_bg(cover)
        title_box = cover.shapes.add_textbox(Inches(1.0), Inches(2.2), Inches(11.3), Inches(2.0))
        tf = title_box.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = title.strip() or "Seyal AI Presentation"
        p.font.size = Pt(44)
        p.font.bold = True
        p.font.color.rgb = accent_cyan

        sub_box = cover.shapes.add_textbox(Inches(1.0), Inches(4.2), Inches(11.3), Inches(1.2))
        stf = sub_box.text_frame
        stf.word_wrap = True
        sp = stf.paragraphs[0]
        sp.text = subtitle.strip() or "Generated by Seyal AI Document & Office Studio"
        sp.font.size = Pt(20)
        sp.font.color.rgb = text_muted

        # Content slides
        for s_data in slides:
            slide = prs.slides.add_slide(blank_layout)
            _paint_bg(slide)

            # Heading bar
            hbox = slide.shapes.add_textbox(Inches(0.9), Inches(0.6), Inches(11.5), Inches(1.0))
            htf = hbox.text_frame
            htf.word_wrap = True
            hp = htf.paragraphs[0]
            hp.text = str(s_data.get("title") or s_data.get("heading") or "Slide")
            hp.font.size = Pt(30)
            hp.font.bold = True
            hp.font.color.rgb = accent_cyan

            # Bullets
            bullets = _parse_bullets(s_data.get("bullets"))
            if bullets:
                bbox = slide.shapes.add_textbox(Inches(1.0), Inches(1.9), Inches(11.3), Inches(4.8))
                btf = bbox.text_frame
                btf.word_wrap = True
                for b_idx, b_txt in enumerate(bullets[:10]):
                    bp = btf.paragraphs[0] if b_idx == 0 else btf.add_paragraph()
                    bp.text = f"•  {b_txt}"
                    bp.font.size = Pt(20)
                    bp.font.color.rgb = text_light
                    bp.space_after = Pt(14)

            notes = str(s_data.get("notes") or "").strip()
            if notes:
                slide.notes_slide.notes_text_frame.text = notes

        out_name = _safe_filename(filename, self._timestamp_stem(title, "presentation"), ".pptx")
        out_path = self.output_dir / out_name
        prs.save(str(out_path))
        size_bytes = out_path.stat().st_size
        return DocumentCreateResult(
            success=True,
            filename=out_name,
            file_path=str(out_path),
            doc_type="pptx",
            size_bytes=size_bytes,
            summary=f"Created PowerPoint deck '{out_name}' ({len(slides) + 1} slides).",
        )

    def create_pdf(
        self,
        title: str,
        sections: list[dict[str, Any]],
        *,
        subtitle: str = "",
        filename: str | None = None,
    ) -> DocumentCreateResult:
        """Create a clean PDF document using ReportLab with XML-safe text escaping."""
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import cm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        out_name = _safe_filename(filename, self._timestamp_stem(title, "document"), ".pdf")
        out_path = self.output_dir / out_name

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "SeyalTitle",
            parent=styles["Title"],
            textColor=colors.HexColor("#0e7490"),
            spaceAfter=8,
        )
        subtitle_style = ParagraphStyle(
            "SeyalSubtitle",
            parent=styles["Normal"],
            textColor=colors.HexColor("#475569"),
            fontSize=11,
            spaceAfter=16,
        )
        heading_style = ParagraphStyle(
            "SeyalHeading",
            parent=styles["Heading2"],
            textColor=colors.HexColor("#0f172a"),
            spaceBefore=12,
            spaceAfter=6,
        )
        body_style = ParagraphStyle(
            "SeyalBody",
            parent=styles["BodyText"],
            fontSize=10.5,
            leading=14,
            spaceAfter=6,
        )

        story: list[Any] = [Paragraph(xml_escape(title.strip() or "Seyal AI Document"), title_style)]
        if subtitle.strip():
            story.append(Paragraph(xml_escape(subtitle.strip()), subtitle_style))
        else:
            story.append(Spacer(1, 0.3 * cm))

        for sec in sections:
            sec_heading = str(sec.get("heading") or "").strip()
            if sec_heading:
                story.append(Paragraph(xml_escape(sec_heading), heading_style))

            for para_txt in _parse_paragraphs(sec.get("paragraphs")):
                story.append(Paragraph(xml_escape(para_txt).replace("\n", "<br/>"), body_style))

            for bullet_txt in _parse_bullets(sec.get("bullets")):
                story.append(Paragraph(f"&bull; {xml_escape(bullet_txt)}", body_style))

            tbl_data = sec.get("table")
            if isinstance(tbl_data, dict):
                headers = [str(h) for h in (tbl_data.get("headers") or [])]
                rows = tbl_data.get("rows") or []
                data_matrix = ([headers] if headers else []) + [
                    [str(c) for c in r] for r in rows
                ]
                if data_matrix:
                    tbl = Table(data_matrix, repeatRows=1 if headers else 0)
                    tbl.setStyle(
                        TableStyle(
                            [
                                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#22d3ee")),
                                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")]),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("PADDING", (0, 0), (-1, -1), 5),
                            ]
                        )
                    )
                    story.append(Spacer(1, 0.2 * cm))
                    story.append(tbl)
                    story.append(Spacer(1, 0.3 * cm))

        doc = SimpleDocTemplate(
            str(out_path),
            pagesize=A4,
            leftMargin=1.8 * cm,
            rightMargin=1.8 * cm,
            topMargin=1.8 * cm,
            bottomMargin=1.8 * cm,
            title=title.strip() or "Seyal AI Document",
        )
        doc.build(story)
        size_bytes = out_path.stat().st_size
        return DocumentCreateResult(
            success=True,
            filename=out_name,
            file_path=str(out_path),
            doc_type="pdf",
            size_bytes=size_bytes,
            summary=f"Created PDF document '{out_name}' ({len(sections)} sections).",
        )

    async def create_document_with_ai(
        self,
        doc_type: str,
        title: str,
        *,
        topic: str = "",
        instructions: str = "",
        subtitle: str = "",
        sections: list[dict[str, Any]] | None = None,
        sheets: list[dict[str, Any]] | None = None,
        slides: list[dict[str, Any]] | None = None,
        filename: str | None = None,
        use_ai: bool = True,
        router: Any | None = None,
    ) -> DocumentCreateResult:
        """Create a real DOCX/XLSX/PPTX/PDF document, optionally drafting content via ModelRouter."""
        kind = (doc_type or "docx").strip().lower().lstrip(".")
        if kind not in ("docx", "xlsx", "pptx", "pdf"):
            return DocumentCreateResult(
                success=False,
                doc_type=kind,
                error=f"Unsupported document type '{kind}'. Use: docx, xlsx, pptx, or pdf.",
            )

        used_ai = False
        gen_sections = sections
        gen_sheets = sheets
        gen_slides = slides

        needs_ai = use_ai and router is not None and not (
            (kind in ("docx", "pdf") and gen_sections)
            or (kind == "xlsx" and gen_sheets)
            or (kind == "pptx" and gen_slides)
        )

        if needs_ai:
            try:
                from seyal_ai.platform.llm.providers.base import LLMMessage, ModelTier

                schema_hint = {
                    "docx": '{"sections": [{"heading": "...", "paragraphs": ["..."], "bullets": ["..."]}]}',
                    "pdf": '{"sections": [{"heading": "...", "paragraphs": ["..."], "bullets": ["..."]}]}',
                    "xlsx": '{"sheets": [{"name": "Sheet1", "headers": ["Col1", "Col2"], "rows": [["v1", "v2"]]}]}',
                    "pptx": '{"slides": [{"title": "...", "bullets": ["..."], "notes": "..."}]}',
                }[kind]

                prompt = (
                    f"Generate structured content for a {kind.upper()} file.\n"
                    f"Title: {title}\n"
                    f"Topic/Content: {topic}\n"
                    f"Instructions: {instructions}\n\n"
                    f"Return ONLY valid JSON matching this schema (no markdown explanation):\n{schema_hint}"
                )
                resp = await router.generate(
                    messages=[
                        LLMMessage(
                            role="system",
                            content="You are Seyal AI's Office Document Generator. Output strict JSON only.",
                        ),
                        LLMMessage(role="user", content=prompt),
                    ],
                    tier=ModelTier.FAST,
                    temperature=0.35,
                    max_tokens=1600,
                )
                if resp and resp.content and resp.finish_reason != "error":
                    parsed = json.loads(_strip_json_fences(resp.content))
                    if isinstance(parsed, dict):
                        if kind in ("docx", "pdf") and isinstance(parsed.get("sections"), list):
                            gen_sections = parsed["sections"]
                            used_ai = True
                        elif kind == "xlsx" and isinstance(parsed.get("sheets"), list):
                            gen_sheets = parsed["sheets"]
                            used_ai = True
                        elif kind == "pptx" and isinstance(parsed.get("slides"), list):
                            gen_slides = parsed["slides"]
                            used_ai = True
            except Exception as exc:
                log.warning("AI document drafting fallback (%s); using structured template", exc)

        try:
            if kind == "docx":
                final_sections = gen_sections or _default_sections(title, topic, instructions)
                res = await asyncio.to_thread(
                    self.create_word_docx,
                    title,
                    final_sections,
                    subtitle=subtitle,
                    filename=filename,
                )
            elif kind == "xlsx":
                if not gen_sheets:
                    rows = []
                    for ln in (topic or instructions).splitlines():
                        clean = ln.strip()
                        if not clean:
                            continue
                        if "," in clean:
                            rows.append([c.strip() for c in clean.split(",")])
                        else:
                            rows.append([clean])
                    if rows:
                        headers = rows[0] if len(rows[0]) > 1 else ["Item"]
                        data_rows = rows[1:] if len(rows) > 1 and len(rows[0]) > 1 else rows
                    else:
                        headers = ["Title", "Notes"]
                        data_rows = [[title, topic or "Created by Seyal AI"]]
                    gen_sheets = [{"name": "Sheet1", "headers": headers, "rows": data_rows}]
                res = await asyncio.to_thread(
                    self.create_excel_xlsx, title, gen_sheets, filename=filename
                )
            elif kind == "pptx":
                if not gen_slides:
                    bullets = _parse_bullets(topic) or _parse_bullets(instructions) or [
                        f"Key highlights for {title}",
                        "Structured insights and roadmap",
                        "Recommended next steps",
                    ]
                    gen_slides = [
                        {
                            "title": "Overview",
                            "bullets": bullets[:6],
                            "notes": instructions.strip() or f"Overview slide for {title}.",
                        },
                        {
                            "title": "Next Steps",
                            "bullets": [
                                "Review generated insights",
                                "Refine details with stakeholders",
                                "Execute action plan",
                            ],
                            "notes": "Action items slide.",
                        },
                    ]
                res = await asyncio.to_thread(
                    self.create_powerpoint_pptx,
                    title,
                    gen_slides,
                    subtitle=subtitle,
                    filename=filename,
                )
            else:
                final_sections = gen_sections or _default_sections(title, topic, instructions)
                res = await asyncio.to_thread(
                    self.create_pdf,
                    title,
                    final_sections,
                    subtitle=subtitle,
                    filename=filename,
                )
            res.used_ai = used_ai
            return res
        except Exception as exc:
            log.warning("Document creation failed (%s): %s", kind, exc)
            return DocumentCreateResult(success=False, doc_type=kind, error=str(exc))

    # ------------------------------------------------------------------
    # Converter
    # ------------------------------------------------------------------

    async def convert_document(
        self,
        *,
        file_bytes: bytes | None = None,
        file_path: str | Path | None = None,
        source_filename: str,
        target_format: str,
    ) -> DocumentCreateResult:
        """Convert an input document or scanned image into PDF, DOCX, TXT, MD, CSV, or XLSX."""
        target = (target_format or "pdf").strip().lower().lstrip(".")
        if target not in ("pdf", "docx", "txt", "md", "csv", "xlsx"):
            return DocumentCreateResult(
                success=False,
                doc_type=target,
                error=f"Unsupported target format '{target}'. Use: pdf, docx, txt, md, csv, or xlsx.",
            )

        read_res = await self.read_document(
            file_path=file_path,
            file_bytes=file_bytes,
            filename=source_filename,
            run_ocr_if_scanned=True,
        )
        if not read_res.success:
            return DocumentCreateResult(success=False, doc_type=target, error=read_res.error)

        stem = Path(source_filename).stem or "converted"
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_name = _safe_filename(f"{stem}_{stamp}", "converted", f".{target}")
        out_path = self.output_dir / out_name

        try:
            if target == "pdf":
                sections = [
                    {
                        "heading": f"Converted from {read_res.filename}",
                        "paragraphs": _parse_paragraphs(read_res.text) or [read_res.text or "(Empty document)"],
                        "bullets": [],
                    }
                ]
                res = await asyncio.to_thread(
                    self.create_pdf, stem, sections, filename=out_name
                )
                res.summary = f"Converted '{read_res.filename}' -> '{out_name}'."
                return res

            if target == "docx":
                sections = [
                    {
                        "heading": f"Converted from {read_res.filename}",
                        "paragraphs": _parse_paragraphs(read_res.text) or [read_res.text or "(Empty document)"],
                        "bullets": [],
                    }
                ]
                res = await asyncio.to_thread(
                    self.create_word_docx, stem, sections, filename=out_name
                )
                res.summary = f"Converted '{read_res.filename}' -> '{out_name}'."
                return res

            if target in ("txt", "md"):
                content = f"# {stem}\n\n{read_res.text}" if target == "md" else read_res.text
                await asyncio.to_thread(out_path.write_text, content, encoding="utf-8")
                return DocumentCreateResult(
                    success=True,
                    filename=out_name,
                    file_path=str(out_path),
                    doc_type=target,
                    size_bytes=out_path.stat().st_size,
                    summary=f"Converted '{read_res.filename}' -> '{out_name}'.",
                )

            if target == "csv":
                def _write_csv() -> None:
                    with open(out_path, "w", newline="", encoding="utf-8") as fh:
                        writer = csv.writer(fh)
                        if read_res.sheets:
                            sh = read_res.sheets[0]
                            if sh.get("headers"):
                                writer.writerow(sh["headers"])
                            for row in sh.get("rows", []):
                                writer.writerow(row)
                        elif read_res.tables:
                            for row in read_res.tables[0].get("rows", []):
                                writer.writerow(row)
                        else:
                            writer.writerow(["Line", "Text"])
                            for idx, ln in enumerate(read_res.text.splitlines(), start=1):
                                if ln.strip():
                                    writer.writerow([idx, ln.strip()])

                await asyncio.to_thread(_write_csv)
                return DocumentCreateResult(
                    success=True,
                    filename=out_name,
                    file_path=str(out_path),
                    doc_type="csv",
                    size_bytes=out_path.stat().st_size,
                    summary=f"Converted '{read_res.filename}' -> '{out_name}'.",
                )

            # target == "xlsx"
            if read_res.sheets:
                sheets_data = [
                    {
                        "name": sh.get("name", "Sheet1"),
                        "headers": sh.get("headers", []),
                        "rows": sh.get("rows", []),
                    }
                    for sh in read_res.sheets
                ]
            elif read_res.tables:
                sheets_data = []
                for idx, tbl in enumerate(read_res.tables[:10], start=1):
                    rows = tbl.get("rows", [])
                    sheets_data.append(
                        {
                            "name": f"Table_{idx}",
                            "headers": rows[0] if rows else ["Value"],
                            "rows": rows[1:] if len(rows) > 1 else [],
                        }
                    )
            else:
                sheets_data = [
                    {
                        "name": "Text",
                        "headers": ["Line", "Content"],
                        "rows": [
                            [idx, ln.strip()]
                            for idx, ln in enumerate(read_res.text.splitlines(), start=1)
                            if ln.strip()
                        ],
                    }
                ]
            res = await asyncio.to_thread(
                self.create_excel_xlsx, stem, sheets_data, filename=out_name
            )
            res.summary = f"Converted '{read_res.filename}' -> '{out_name}'."
            return res
        except Exception as exc:
            log.warning("Document conversion failed: %s", exc)
            return DocumentCreateResult(success=False, doc_type=target, error=str(exc))


_document_engine: DocumentOfficeEngine | None = None
_document_engine_lock = threading.Lock()


def get_document_engine() -> DocumentOfficeEngine:
    """Return the process-wide shared DocumentOfficeEngine instance."""
    global _document_engine
    if _document_engine is None:
        with _document_engine_lock:
            if _document_engine is None:
                _document_engine = DocumentOfficeEngine()
    return _document_engine
