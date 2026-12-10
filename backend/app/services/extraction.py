import logging
import math
import time
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
from fastapi import HTTPException
from sqlalchemy import delete
from sqlalchemy.orm import Session

from ..models import Case, Document, Evidence, PolicyClause
from .document_limits import (
    MAX_PDF_OCR_PAGES,
    MAX_PDF_PAGE_PIXELS,
    MAX_PDF_PAGES,
    MAX_PDF_PROCESSING_SECONDS,
    MAX_PDF_TEXT_CHARS,
    PDF_OCR_TIMEOUT_SECONDS,
)
from .document_scanning import require_clean_scan
from .gemini_client import extract_facts_with_gemini, is_gemini_configured, ocr_image_with_gemini
from .storage import open_clean_document_path

log = logging.getLogger("claimpilot.extraction")


def extract_document_text(doc: Document) -> dict[str, Any]:
    """Extract text page-by-page from PDF, image, or TXT document."""
    require_clean_scan(doc)
    with open_clean_document_path(doc) as path:
        return _extract_document_text_from_path(doc, path)


def _extract_document_text_from_path(doc: Document, path: Path) -> dict[str, Any]:
    pages: list[dict[str, Any]] = []
    method = "text"

    if doc.mime_type == "text/plain":
        text = path.read_text(encoding="utf-8", errors="replace")
        pages = [{"page": 1, "text": text.strip()}]
        method = "text"
        quality = 0.95 if len(text.strip()) > 30 else 0.45

    elif doc.mime_type == "application/pdf":
        pdf = fitz.open(str(path))
        if pdf.page_count > MAX_PDF_PAGES:
            pdf.close()
            raise HTTPException(
                status_code=413,
                detail=f"PDF exceeds the {MAX_PDF_PAGES}-page processing limit.",
            )
        used_ocr = False
        used_pymupdf = False
        ocr_pages = 0
        text_characters = 0
        processing_started = time.monotonic()
        try:
            for idx, page in enumerate(pdf, start=1):
                if time.monotonic() - processing_started > MAX_PDF_PROCESSING_SECONDS:
                    raise HTTPException(status_code=413, detail="PDF processing exceeded its time limit.")
                txt = (page.get_text("text") or "").strip()
                text_characters += len(txt)
                if text_characters > MAX_PDF_TEXT_CHARS:
                    raise HTTPException(status_code=413, detail="PDF extracted text exceeds the processing limit.")
                if len(txt) >= 30:
                    used_pymupdf = True
                    pages.append({"page": idx, "text": txt})
                else:
                    if ocr_pages >= MAX_PDF_OCR_PAGES:
                        raise HTTPException(
                            status_code=413,
                            detail=f"PDF exceeds the {MAX_PDF_OCR_PAGES}-page OCR limit.",
                        )
                    page_width = page.rect.width
                    page_height = page.rect.height
                    if (
                        not math.isfinite(page_width)
                        or not math.isfinite(page_height)
                        or page_width <= 0
                        or page_height <= 0
                    ):
                        raise HTTPException(status_code=413, detail="PDF page dimensions exceed the processing limit.")
                    scale = 150 / 72
                    pixel_width = math.ceil(page_width * scale)
                    pixel_height = math.ceil(page_height * scale)
                    if (
                        pixel_width <= 0
                        or pixel_height <= 0
                        or pixel_width * pixel_height > MAX_PDF_PAGE_PIXELS
                    ):
                        raise HTTPException(status_code=413, detail="PDF page dimensions exceed the processing limit.")
                    pix = page.get_pixmap(dpi=150, alpha=False)
                    ocr_txt = ocr_image_with_gemini(
                        pix.tobytes("png"),
                        "image/png",
                        f"{doc.filename} (p.{idx})",
                        timeout_seconds=PDF_OCR_TIMEOUT_SECONDS,
                    )
                    ocr_pages += 1
                    if time.monotonic() - processing_started > MAX_PDF_PROCESSING_SECONDS:
                        raise HTTPException(status_code=413, detail="PDF processing exceeded its time limit.")
                    text_characters += len(ocr_txt)
                    if text_characters > MAX_PDF_TEXT_CHARS:
                        raise HTTPException(status_code=413, detail="PDF extracted text exceeds the processing limit.")
                    used_ocr = True
                    pages.append({"page": idx, "text": ocr_txt})
        finally:
            pdf.close()

        if used_pymupdf and used_ocr:
            method = "pymupdf+gemini_ocr"
        elif used_ocr:
            method = "gemini_ocr"
        else:
            method = "pymupdf"

        total_chars = sum(len(p["text"]) for p in pages)
        if total_chars > 200:
            quality = 0.92 if method == "pymupdf" else 0.82
        elif total_chars > 30:
            quality = 0.65
        else:
            quality = 0.30

    elif doc.mime_type.startswith("image/"):
        img_bytes = path.read_bytes()
        ocr_txt = ocr_image_with_gemini(img_bytes, doc.mime_type, doc.filename)
        pages = [{"page": 1, "text": ocr_txt}]
        method = "gemini_ocr" if is_gemini_configured() else "demo_fallback"
        quality = 0.80 if len(ocr_txt) > 50 and not ocr_txt.startswith("[Demo fallback") else 0.35

    else:
        pages = []
        method = "unsupported"
        quality = 0.1

    full_text = "\n\n".join(f"[Page {p['page']}]\n{p['text']}" for p in pages if p.get("text"))
    doc.pages_json = pages
    doc.page_count = len(pages)
    doc.extracted_text = full_text
    doc.extraction_method = method
    doc.quality = round(quality, 2)
    doc.status = "extracted"
    return {
        "document_id": doc.id,
        "filename": doc.filename,
        "page_count": doc.page_count,
        "extraction_method": method,
        "quality": doc.quality,
        "char_count": len(full_text),
    }


def extract_facts_and_clauses(db: Session, case: Case, doc: Document) -> dict[str, Any]:
    """Run structured fact & clause extraction on an already-extracted document."""
    require_clean_scan(doc)
    if not doc.pages_json:
        extract_document_text(doc)

    case_ctx = {
        "product": case.product,
        "seller": case.seller,
        "purchase_date": case.purchase_date,
        "amount": case.amount,
        "description": case.description,
    }
    res = extract_facts_with_gemini(
        case_ctx, doc.filename, doc.doc_type, doc.pages_json or []
    )

    # Clear previous extracted facts/clauses for this document to avoid duplicates on re-run
    db.execute(
        delete(Evidence).where(
            Evidence.case_id == case.id,
            Evidence.document_id == doc.id,
            Evidence.origin == "extracted",
        )
    )
    db.execute(
        delete(PolicyClause).where(
            PolicyClause.case_id == case.id,
            PolicyClause.document_id == doc.id,
        )
    )

    facts_added = 0
    for f in res.get("facts", []):
        val = str(f.get("value") or "").strip()
        txt = str(f.get("text") or val).strip()
        if not val and not txt:
            continue
        conf = float(f.get("confidence", 0.8))
        conf = max(0.0, min(1.0, conf))
        page = f.get("page")
        page_num = int(page) if isinstance(page, (int, float)) and int(page) > 0 else None
        db.add(
            Evidence(
                case_id=case.id,
                document_id=doc.id,
                field_name=str(f.get("field_name") or "other")[:60],
                source_filename=doc.filename,
                category=str(f.get("category") or "general")[:40],
                value=val[:500] if val else None,
                text=txt,
                origin="extracted",
                page=page_num,
                confidence=round(conf, 2),
                verification="unverified",
            )
        )
        facts_added += 1

    clauses_added = 0
    for c in res.get("policy_clauses", []):
        txt = str(c.get("text") or "").strip()
        if not txt:
            continue
        page = c.get("page")
        page_num = int(page) if isinstance(page, (int, float)) and int(page) > 0 else None
        db.add(
            PolicyClause(
                case_id=case.id,
                document_id=doc.id,
                source_filename=doc.filename,
                clause_ref=str(c.get("clause_ref") or "")[:80],
                kind=str(c.get("kind") or "coverage")[:40],
                text=txt,
                page=page_num,
            )
        )
        clauses_added += 1

    doc.status = "analyzed"
    db.flush()
    return {
        "document_id": doc.id,
        "filename": doc.filename,
        "mode": res.get("mode", "live"),
        "facts_extracted": facts_added,
        "clauses_extracted": clauses_added,
    }
