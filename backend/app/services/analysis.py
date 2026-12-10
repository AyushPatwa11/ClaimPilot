import json
import logging
from typing import Any

from google.genai import types
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Case, CaseQuestion, Contradiction, Document, Evidence, PolicyClause
from .document_visibility import clean_evidence_filter, clean_policy_clause_filter
from .gemini_client import MODEL_NAME, get_client, is_gemini_configured

log = logging.getLogger("claimpilot.analysis")


def _case_snapshot(db: Session, case: Case) -> dict[str, Any]:
    docs = db.scalars(
        select(Document).where(Document.case_id == case.id, Document.scan_status == "clean")
    ).all()
    ev = db.scalars(
        select(Evidence).where(Evidence.case_id == case.id, clean_evidence_filter(case.id))
    ).all()
    clauses = db.scalars(
        select(PolicyClause).where(
            PolicyClause.case_id == case.id,
            clean_policy_clause_filter(case.id),
        )
    ).all()
    questions = db.scalars(select(CaseQuestion).where(CaseQuestion.case_id == case.id)).all()
    return {
        "case": {
            "code": case.code,
            "complaint_type": case.complaint_type,
            "product": case.product,
            "seller": case.seller,
            "purchase_date": case.purchase_date,
            "amount": case.amount,
            "description": case.description,
            "desired_outcome": case.desired_outcome,
            "serial_number": case.serial_number,
        },
        "documents": [
            {"id": d.id, "filename": d.filename, "doc_type": d.doc_type, "status": d.status}
            for d in docs
        ],
        "facts": [
            {
                "id": e.id,
                "field_name": e.field_name,
                "category": e.category,
                "value": e.value,
                "text": e.text,
                "source": e.source_filename or e.origin,
                "page": e.page,
                "verification": e.verification,
            }
            for e in ev
        ],
        "clauses": [
            {
                "id": c.id,
                "clause_ref": c.clause_ref,
                "kind": c.kind,
                "text": c.text,
                "source": c.source_filename,
                "page": c.page,
            }
            for c in clauses
        ],
        "answered_questions": [
            {"key": q.question_key, "question": q.question, "answer": q.answer}
            for q in questions
            if q.status == "answered" and q.answer
        ],
    }


def analyze_policy_for_case(db: Session, case: Case) -> dict[str, Any]:
    """Compare extracted case facts against actual uploaded policy clauses."""
    clauses = db.scalars(
        select(PolicyClause).where(
            PolicyClause.case_id == case.id,
            clean_policy_clause_filter(case.id),
        )
    ).all()
    if not clauses:
        return {
            "status": "no_policy_uploaded",
            "clauses_analyzed": 0,
            "eligibility_assessment": "uncertain",
            "summary": (
                "No warranty or return policy document has been uploaded or no policy clauses "
                "were extracted yet. Eligibility cannot be determined without the actual policy."
            ),
            "uncertainties": ["Actual warranty/return policy terms have not been provided."],
        }

    snap = _case_snapshot(db, case)
    if not is_gemini_configured():
        for c in clauses:
            c.relevance = "Demo fallback: policy clause extracted; Gemini API key required for deep comparison."
            c.uncertainty = "Requires live policy-vs-facts assessment."
            c.supports_claim = "uncertain"
        db.flush()
        return {
            "status": "demo_fallback",
            "clauses_analyzed": len(clauses),
            "eligibility_assessment": "uncertain",
            "summary": "Demo fallback: clauses listed, live AI comparison skipped.",
            "uncertainties": ["GEMINI_API_KEY missing."],
        }

    prompt = f"""You are a consumer-rights policy analyst.
Compare the case facts and user answers against EACH uploaded policy clause below.

STRICT RULES:
1. NEVER conclude that a claim is eligible solely because the product is within a stated warranty period.
2. Check exclusions (e.g. accidental/liquid damage, unauthorized repair, battery wear exclusions, inspection requirements, deadlines).
3. Base your analysis ONLY on the uploaded clauses and recorded facts. Explicitly state what remains uncertain.
4. For each clause ID in `clauses`, return:
   - `id`: exact clause id
   - `supports_claim`: one of "supports", "excludes", "neutral", "uncertain"
   - `relevance`: 1-2 sentences explaining how this clause relates to the case
   - `uncertainty`: what remains unverified or uncertain for this clause

Case & Evidence Snapshot:
{json.dumps(snap, indent=2)[:24000]}

Return valid JSON:
{{
  "eligibility_assessment": "potentially_eligible | needs_verification | excluded_or_risk | uncertain",
  "summary": "2-3 sentence objective assessment noting both supportive clauses and open conditions/exclusions",
  "uncertainties": ["string"],
  "clause_assessments": [
    {{
      "id": "clause-uuid",
      "supports_claim": "supports|excludes|neutral|uncertain",
      "relevance": "string",
      "uncertainty": "string"
    }}
  ]
}}"""

    client = get_client()
    resp = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1),
    )
    try:
        parsed = json.loads((resp.text or "{}").strip())
    except json.JSONDecodeError:
        parsed = {"eligibility_assessment": "uncertain", "summary": "Could not parse policy analysis.", "clause_assessments": []}

    by_id = {c.id: c for c in clauses}
    for item in parsed.get("clause_assessments", []):
        cl = by_id.get(item.get("id"))
        if cl:
            sup = item.get("supports_claim", "uncertain")
            cl.supports_claim = sup if sup in {"supports", "excludes", "neutral", "uncertain"} else "uncertain"
            cl.relevance = str(item.get("relevance") or "")[:1000]
            cl.uncertainty = str(item.get("uncertainty") or "")[:1000]
    db.flush()

    return {
        "status": "analyzed",
        "clauses_analyzed": len(clauses),
        "eligibility_assessment": parsed.get("eligibility_assessment", "uncertain"),
        "summary": parsed.get("summary", ""),
        "uncertainties": parsed.get("uncertainties", []),
    }


def detect_missing_info(db: Session, case: Case) -> dict[str, Any]:
    """Identify missing evidence or factual gaps and persist relevant questions."""
    snap = _case_snapshot(db, case)
    existing = db.scalars(select(CaseQuestion).where(CaseQuestion.case_id == case.id)).all()
    existing_by_key = {q.question_key: q for q in existing if q.question_key}

    new_questions: list[dict[str, str]] = []

    # Deterministic document checks
    doc_types = {d["doc_type"] for d in snap["documents"]}
    if "invoice" not in doc_types:
        new_questions.append({
            "key": "missing_invoice",
            "question": "Can you upload the purchase invoice or order receipt?",
            "reason": "Proves purchase date, seller, and amount paid.",
        })
    if "warranty_policy" not in doc_types and not snap["clauses"]:
        new_questions.append({
            "key": "missing_warranty_policy",
            "question": "What does the actual warranty/return policy say? Please upload the warranty policy document.",
            "reason": "Policy terms and exclusions are required before assessing eligibility.",
        })

    if is_gemini_configured():
        prompt = f"""You are a consumer case investigator identifying missing information.
Review the case, uploaded documents, extracted facts, policy clauses, and ALREADY ANSWERED questions.

Generate ONLY relevant, high-value questions that are NOT already answered by the documents, facts, or answered_questions.
For example, for a phone battery defect case, check if we still don't know:
- Whether the phone completely fails to power on
- Whether it charges with another compatible charger/cable
- Whether an authorized service centre has inspected it (and what they found)
- Whether there is any accidental or liquid damage
- Serial / IMEI number if missing

Do NOT repeat any question whose `key` or topic is already in `answered_questions` or clearly answered in `facts`.
Return at most 5 concise questions.

Snapshot:
{json.dumps(snap, indent=2)[:22000]}

Return valid JSON:
{{
  "questions": [
    {{
      "key": "short_snake_case_key",
      "question": "Clear question for the consumer",
      "reason": "Why this matters for policy/evidence verification"
    }}
  ]
}}"""
        client = get_client()
        resp = client.models.generate_content(
            model=MODEL_NAME,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1),
        )
        try:
            parsed = json.loads((resp.text or "{}").strip())
            for q in parsed.get("questions", []):
                k = str(q.get("key") or "").strip()[:60]
                qt = str(q.get("question") or "").strip()
                if k and qt:
                    new_questions.append({
                        "key": k,
                        "question": qt,
                        "reason": str(q.get("reason") or "")[:400],
                    })
        except json.JSONDecodeError:
            log.warning("Invalid JSON from Gemini in detect_missing_info")

    # Sync open questions without touching answered ones
    seen_keys: set[str] = set()
    added = 0
    for q in new_questions:
        key = q["key"]
        if key in seen_keys:
            continue
        seen_keys.add(key)
        if key in existing_by_key:
            # Keep answered questions as answered; update open question text if needed
            if existing_by_key[key].status == "open":
                existing_by_key[key].question = q["question"]
                existing_by_key[key].reason = q["reason"]
        else:
            db.add(
                CaseQuestion(
                    case_id=case.id,
                    question_key=key,
                    question=q["question"],
                    reason=q["reason"],
                    status="open",
                )
            )
            added += 1

    # If a previously open doc question is now satisfied (e.g., policy uploaded), resolve it automatically
    for q in existing:
        if q.status == "open":
            if q.question_key == "missing_invoice" and "invoice" in doc_types:
                q.status = "resolved_by_document"
                q.answer = "Invoice uploaded."
            elif q.question_key == "missing_warranty_policy" and ("warranty_policy" in doc_types or snap["clauses"]):
                q.status = "resolved_by_document"
                q.answer = "Warranty policy uploaded."
            elif q.question_key in {"service_center_inspection", "service_inspection", "authorized_service_inspection"} and "service_report" in doc_types:
                q.status = "resolved_by_document"
                q.answer = "Service report uploaded."

    db.flush()
    open_qs = db.scalars(
        select(CaseQuestion).where(CaseQuestion.case_id == case.id, CaseQuestion.status == "open")
    ).all()
    return {
        "open_count": len(open_qs),
        "newly_added": added,
        "open_questions": [{"id": q.id, "key": q.question_key, "question": q.question, "reason": q.reason} for q in open_qs],
    }


def detect_contradictions(db: Session, case: Case) -> dict[str, Any]:
    """Compare facts across uploaded documents and case details to surface conflicts."""
    snap = _case_snapshot(db, case)
    existing = db.scalars(select(Contradiction).where(Contradiction.case_id == case.id)).all()
    existing_topics = {c.topic: c for c in existing}

    found: list[dict[str, str]] = []
    if is_gemini_configured() and (snap["facts"] or snap["clauses"]):
        prompt = f"""You are a forensic consumer-claim auditor looking for CONTRADICTIONS across sources.
Compare the case details, extracted facts from different documents, and uploaded policy clauses.

Look specifically for:
- Purchase date conflicts between case form, invoice, or service report
- Different product names or model numbers across documents
- Different purchase or refund amounts
- Company / service-centre rejection reasons that conflict with the uploaded warranty policy
- Contradictory defect or damage findings across documents

STRICT RULES:
1. Only report genuine, concrete contradictions where two sources state incompatible values/claims.
2. Cite BOTH sources accurately (`source_a` and `source_b`, e.g. filename + page or "Case form").
3. Never silently choose one side.

Snapshot:
{json.dumps(snap, indent=2)[:24000]}

Return valid JSON:
{{
  "contradictions": [
    {{
      "topic": "short_unique_topic_key",
      "description": "Clear explanation of the conflict",
      "source_a": "Document A (p.X) or Case form",
      "value_a": "Value/claim from source A",
      "source_b": "Document B (p.Y)",
      "value_b": "Value/claim from source B"
    }}
  ]
}}"""
        client = get_client()
        resp = client.models.generate_content(
            model=MODEL_NAME,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1),
        )
        try:
            parsed = json.loads((resp.text or "{}").strip())
            found = parsed.get("contradictions", [])
        except json.JSONDecodeError:
            log.warning("Invalid JSON from Gemini in detect_contradictions")

    added = 0
    for item in found:
        topic = str(item.get("topic") or "").strip()[:80]
        if not topic:
            continue
        if topic in existing_topics:
            # Do not overwrite resolved contradictions
            if existing_topics[topic].status == "open":
                existing_topics[topic].description = str(item.get("description") or "")
                existing_topics[topic].source_a = str(item.get("source_a") or "")
                existing_topics[topic].value_a = str(item.get("value_a") or "")
                existing_topics[topic].source_b = str(item.get("source_b") or "")
                existing_topics[topic].value_b = str(item.get("value_b") or "")
        else:
            db.add(
                Contradiction(
                    case_id=case.id,
                    topic=topic,
                    description=str(item.get("description") or ""),
                    source_a=str(item.get("source_a") or ""),
                    value_a=str(item.get("value_a") or ""),
                    source_b=str(item.get("source_b") or ""),
                    value_b=str(item.get("value_b") or ""),
                    status="open",
                )
            )
            added += 1

    db.flush()
    all_c = db.scalars(select(Contradiction).where(Contradiction.case_id == case.id)).all()
    open_c = [c for c in all_c if c.status == "open"]
    return {
        "total": len(all_c),
        "open_count": len(open_c),
        "newly_added": added,
        "contradictions": [
            {
                "id": c.id,
                "topic": c.topic,
                "description": c.description,
                "source_a": c.source_a,
                "value_a": c.value_a,
                "source_b": c.source_b,
                "value_b": c.value_b,
                "status": c.status,
            }
            for c in all_c
        ],
    }
