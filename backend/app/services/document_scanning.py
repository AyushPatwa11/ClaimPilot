import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import AuditLog, Case, Document
from .malware_scanner import ScanVerdict, scan_file
from .state_machine import transition_case_status
from .storage import (
    move_to_quarantine,
    materialize_storage_path,
    promote_quarantined_file,
    validate_scanned_file,
)

log = logging.getLogger("claimpilot.document_scanning")


def scan_document(db: Session, case: Case, document: Document) -> Document:
    document.scan_status = "pending"
    document.status = "scan_pending"
    document.scan_started_at = datetime.now(timezone.utc)
    document.scan_completed_at = None
    db.commit()

    try:
        with materialize_storage_path(document.storage_path, document.size_bytes) as path:
            verdict = scan_file(path, document.mime_type)
    except Exception:
        log.exception("Unexpected malware scanner failure for document %s", document.id)
        verdict = ScanVerdict("failed")

    document.scan_completed_at = datetime.now(timezone.utc)
    document.scan_status = verdict.status
    if verdict.status == "clean":
        if verdict.sha256 != document.sha256:
            document.scan_status = "failed"
            document.status = "scan_failed"
            db.add(
                AuditLog(
                    case_id=case.id,
                    event_type="document_scan_failed",
                    message=f"Integrity check failed while scanning {document.filename}",
                    data={"document_id": document.id},
                )
            )
            db.commit()
            return document

        old_path = document.storage_path
        try:
            with materialize_storage_path(old_path, document.size_bytes) as path:
                validate_scanned_file(path, document.mime_type)
        except HTTPException as exc:
            if exc.status_code == 413:
                document.scan_status = "failed"
                document.status = "processing_rejected"
                db.add(
                    AuditLog(
                        case_id=case.id,
                        event_type="document_processing_rejected",
                        message=f"Document exceeded safe processing limits: {document.filename}",
                        data={"document_id": document.id},
                    )
                )
                db.commit()
                raise
            document.scan_status = "failed"
            document.status = "scan_failed"
            db.add(
                AuditLog(
                    case_id=case.id,
                    event_type="document_scan_failed",
                    message=f"Post-scan format validation failed for {document.filename}",
                    data={"document_id": document.id},
                )
            )
            db.commit()
            return document

        promoted_path = promote_quarantined_file(old_path, case.id)
        try:
            document.storage_path = promoted_path
            document.status = "uploaded"
            if case.status in {"CASE_CREATED", "NEEDS_USER_INPUT"}:
                transition_case_status(db, case, "EVIDENCE_COLLECTION", f"Uploaded {document.filename}")
            db.add(
                AuditLog(
                    case_id=case.id,
                    event_type="document_scan_clean",
                    message=f"Malware scan approved {document.filename}",
                    data={"document_id": document.id, "sha256": document.sha256[:12]},
                )
            )
            db.commit()
        except Exception:
            db.rollback()
            try:
                move_to_quarantine(promoted_path, old_path, case.id)
            except Exception:
                log.exception("Could not restore quarantined file after scan commit failure: %s", document.id)
            raise
        return document

    document.status = (
        "quarantined" if verdict.status in {"infected", "unsupported"} else "scan_failed"
    )
    db.add(
        AuditLog(
            case_id=case.id,
            event_type=f"document_scan_{verdict.status}",
            message=f"Document scan result for {document.filename}: {verdict.status}",
            data={"document_id": document.id},
        )
    )
    db.commit()
    return document


def require_clean_scan(document: Document) -> None:
    if document.scan_status != "clean":
        raise HTTPException(
            status_code=409,
            detail="Document is unavailable until malware scanning approves it.",
        )
