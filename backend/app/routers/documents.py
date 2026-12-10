from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from ..db import get_db
from ..models import AuditLog, Document
from ..schemas import DocumentOut
from ..services.document_scanning import scan_document
from ..services.approvals import invalidate_approvals_for_document
from ..services.storage import (
    DOC_TYPES,
    delete_stored_file,
    open_clean_document_path,
    sanitize_filename,
    save_upload,
    staged_delete,
)
from .cases import current_user, get_owned_case

router = APIRouter(prefix="/api/cases/{case_id}/documents", tags=["documents"])


@router.post("", response_model=DocumentOut, status_code=201)
async def upload_document(
    case_id: str,
    file: UploadFile = File(...),
    doc_type: str = Form(default="other"),
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    clean_type = doc_type if doc_type in DOC_TYPES else "other"
    storage_path, mime_type, size_bytes, sha256 = await save_upload(case_id, file)
    try:
        doc = Document(
            case_id=case_id,
            filename=sanitize_filename(file.filename or "document"),
            mime_type=mime_type,
            size_bytes=size_bytes,
            sha256=sha256,
            doc_type=clean_type,
            storage_path=storage_path,
            status="scan_pending",
            scan_status="pending",
        )
        db.add(doc)
        db.commit()
    except Exception:
        db.rollback()
        delete_stored_file(storage_path)
        raise

    doc = scan_document(db, case, doc)
    if doc.scan_status == "infected":
        raise HTTPException(status_code=422, detail="Uploaded file was quarantined by malware scanning.")
    if doc.scan_status == "unsupported":
        raise HTTPException(status_code=415, detail="File type is not supported by malware scanning.")
    if doc.scan_status in {"unavailable", "failed", "pending"}:
        raise HTTPException(
            status_code=503,
            detail="Malware scanning did not approve the file; it remains quarantined.",
        )
    db.refresh(doc)
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(case_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    get_owned_case(db, case_id, user)
    return db.scalars(
        select(Document).where(Document.case_id == case_id).order_by(Document.created_at)
    ).all()


@router.get("/{doc_id}/file")
def download_document(
    case_id: str,
    doc_id: str,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    get_owned_case(db, case_id, user)
    doc = db.get(Document, doc_id)
    if not doc or doc.case_id != case_id:
        raise HTTPException(status_code=404, detail="Document not found")
    path_context = open_clean_document_path(doc)
    path = path_context.__enter__()
    try:
        return FileResponse(
            path,
            media_type=doc.mime_type,
            filename=doc.filename,
            background=BackgroundTask(path_context.__exit__, None, None, None),
        )
    except Exception:
        path_context.__exit__(None, None, None)
        raise


@router.post("/{doc_id}/scan", response_model=DocumentOut)
def retry_document_scan(
    case_id: str,
    doc_id: str,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    doc = db.get(Document, doc_id)
    if not doc or doc.case_id != case_id:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.scan_status == "clean":
        return doc
    if doc.status == "processing_rejected":
        raise HTTPException(status_code=409, detail="This document exceeded safe processing limits.")
    if doc.scan_status not in {"pending", "unavailable", "failed"}:
        raise HTTPException(status_code=409, detail="This document cannot be rescanned.")
    doc = scan_document(db, case, doc)
    if doc.scan_status != "clean":
        raise HTTPException(
            status_code=503,
            detail="Malware scanning did not approve the file; it remains quarantined.",
        )
    return doc


@router.delete("/{doc_id}", status_code=204)
def remove_document(
    case_id: str,
    doc_id: str,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    doc = db.get(Document, doc_id)
    if not doc or doc.case_id != case_id:
        raise HTTPException(status_code=404, detail="Document not found")
    filename = doc.filename
    storage_path = doc.storage_path
    try:
        with staged_delete(storage_path):
            invalidate_approvals_for_document(db, case, doc_id)
            db.delete(doc)
            db.add(
                AuditLog(
                    case_id=case_id,
                    event_type="document_deleted",
                    message=f"Removed document {filename}",
                    data={"document_id": doc_id},
                )
            )
            db.commit()
    except Exception:
        db.rollback()
        raise
