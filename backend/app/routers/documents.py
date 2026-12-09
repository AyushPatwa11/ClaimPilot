from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Document
from ..schemas import DocumentOut
from ..services.state_machine import transition_case_status
from ..services.storage import (
    DOC_TYPES,
    delete_stored_file,
    resolve_storage_path,
    sanitize_filename,
    save_upload,
)
from .cases import current_user, get_owned_case, log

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
    committed = False
    try:
        doc = Document(
            case_id=case_id,
            filename=sanitize_filename(file.filename or "document"),
            mime_type=mime_type,
            size_bytes=size_bytes,
            sha256=sha256,
            doc_type=clean_type,
            storage_path=storage_path,
            status="uploaded",
        )
        db.add(doc)
        db.flush()
        if case.status in {"CASE_CREATED", "NEEDS_USER_INPUT"}:
            transition_case_status(db, case, "EVIDENCE_COLLECTION", f"Uploaded {doc.filename}")
        log(
            db,
            case_id,
            "document_uploaded",
            f"Uploaded {doc.filename} ({clean_type}, {size_bytes} bytes)",
            {"document_id": doc.id, "doc_type": clean_type, "sha256": sha256[:12]},
        )
        db.commit()
        committed = True
    finally:
        if not committed:
            db.rollback()
            delete_stored_file(storage_path)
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
    path = resolve_storage_path(doc.storage_path)
    return FileResponse(path, media_type=doc.mime_type, filename=doc.filename)


@router.delete("/{doc_id}", status_code=204)
def remove_document(
    case_id: str,
    doc_id: str,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    get_owned_case(db, case_id, user)
    doc = db.get(Document, doc_id)
    if not doc or doc.case_id != case_id:
        raise HTTPException(status_code=404, detail="Document not found")
    filename = doc.filename
    storage_path = doc.storage_path
    db.delete(doc)
    log(db, case_id, "document_deleted", f"Removed document {filename}", {"document_id": doc_id})
    db.commit()
    delete_stored_file(storage_path)
