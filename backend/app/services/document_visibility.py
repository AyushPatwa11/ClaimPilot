from sqlalchemy import and_, or_, select

from ..models import Document, Evidence, PolicyClause


def clean_evidence_filter(case_id: str):
    clean_ids = select(Document.id).where(
        Document.case_id == case_id,
        Document.scan_status == "clean",
    )
    return or_(
        Evidence.document_id.in_(clean_ids),
        and_(Evidence.document_id.is_(None), Evidence.origin != "extracted"),
    )


def clean_policy_clause_filter(case_id: str):
    clean_ids = select(Document.id).where(
        Document.case_id == case_id,
        Document.scan_status == "clean",
    )
    return PolicyClause.document_id.in_(clean_ids)
