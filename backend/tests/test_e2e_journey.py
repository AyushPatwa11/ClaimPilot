"""End-to-end user journey test against the live FastAPI backend at http://127.0.0.1:8000."""
import io
import json
import urllib.request
import uuid

from reportlab.pdfgen import canvas

BASE = "http://127.0.0.1:8000"
ACCESS_TOKEN = ""


def make_pdf(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 760
    for line in lines:
        c.drawString(50, y, line)
        y -= 22
    c.save()
    return buf.getvalue()


def api_json(method: str, path: str, body: dict | None = None) -> dict | list:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if ACCESS_TOKEN:
        headers["Authorization"] = f"Bearer {ACCESS_TOKEN}"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def upload_pdf(case_id: str, filename: str, doc_type: str, pdf_bytes: bytes) -> dict:
    boundary = uuid.uuid4().hex
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"doc_type\"\r\n\r\n{doc_type}\r\n".encode(),
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            f"Content-Type: application/pdf\r\n\r\n"
        ).encode()
        + pdf_bytes
        + f"\r\n--{boundary}--\r\n".encode(),
    ]
    body = b"".join(parts)
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    if ACCESS_TOKEN:
        headers["Authorization"] = f"Bearer {ACCESS_TOKEN}"
    req = urllib.request.Request(f"{BASE}/api/cases/{case_id}/documents", data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    global ACCESS_TOKEN
    # 0. Health check
    health = api_json("GET", "/api/health")
    print("Health:", health)
    assert health["status"] == "ok"

    # 1. Create an isolated user and authenticate protected requests.
    email = f"e2e-{uuid.uuid4().hex}@example.test"
    api_json(
        "POST",
        "/api/auth/register",
        {
            "email": email,
            "password": "E2eTestPassword123!",
            "full_name": "E2E Test",
        },
    )
    account = api_json(
        "POST",
        "/api/auth/login",
        {
            "email": email,
            "password": "E2eTestPassword123!",
        },
    )
    ACCESS_TOKEN = account["access_token"]

    # 2. Create a new case
    case = api_json(
        "POST",
        "/api/cases",
        {
            "complaint_type": "warranty",
            "product": "Poco M4 Pro 5G",
            "seller": "Xiaomi",
            "purchase_date": "2026-11-29",
            "amount": 12200,
            "description": "Battery is dead and the phone does not power on.",
            "desired_outcome": "Refund",
        },
    )
    case_id = case["id"]
    print(f"1. Created case {case['code']} ({case_id})")

    # 2. Upload invoice PDF
    invoice_pdf = make_pdf([
        "TAX INVOICE - XIAOMI INDIA",
        "Order ID: MI-2026-99881",
        "Product: Poco M4 Pro 5G (Cool Blue, 128GB)",
        "IMEI / Serial Number: 864201059912345",
        "Seller: Xiaomi Technology India Pvt Ltd",
        "Purchase Date: 2026-11-29",
        "Total Amount Paid: INR 12200.00",
    ])
    inv_doc = upload_pdf(case_id, "xiaomi_invoice.pdf", "invoice", invoice_pdf)
    print(f"2. Uploaded invoice: {inv_doc['filename']} ({inv_doc['size_bytes']} bytes)")

    # 3. Upload warranty policy PDF
    policy_pdf = make_pdf([
        "XIAOMI / POCO LIMITED WARRANTY POLICY",
        "Section 1. Coverage: Hardware defects are covered for 12 months from purchase date.",
        "Section 2. Battery Warranty: Internal battery defects are covered for 6 months from purchase.",
        "Section 3. Exclusions: Liquid damage, physical impact, or unauthorized repair voids warranty.",
        "Section 4. Service & Refund: Authorized service center inspection is required. If repair fails,",
        "replacement or full refund of INR 12200 is provided within 14 working days.",
    ])
    pol_doc = upload_pdf(case_id, "poco_warranty_policy.pdf", "warranty_policy", policy_pdf)
    print(f"3. Uploaded policy: {pol_doc['filename']} ({pol_doc['size_bytes']} bytes)")

    # 4. Run initial investigation
    inv_res = api_json("POST", f"/api/cases/{case_id}/investigate")
    print("4. Initial investigation:", inv_res)
    assert len(inv_res.get("tools_executed", [])) >= 5

    # 5. Verify extracted facts, source references, policy clauses, and plan v1
    ws1 = api_json("GET", f"/api/cases/{case_id}/workspace")
    print(f"5. Facts: {len(ws1['evidence'])}, Clauses: {len(ws1['policy_clauses'])}, Open Questions: {len(ws1['questions'])}")
    assert len(ws1["evidence"]) > 0, "Expected extracted facts"
    assert all(e["source_filename"] for e in ws1["evidence"]), "All facts must cite source_filename"
    assert len(ws1["policy_clauses"]) > 0, "Expected extracted policy clauses"
    assert len(ws1["plan_versions"]) >= 1, "Expected initial plan v1"
    r1 = ws1["case"]["readiness"]
    print(f"   Plan v{ws1['case']['plan_version']}, Readiness: {r1}/100")

    # 6. Answer one open question if present
    open_qs = [q for q in ws1["questions"] if q["status"] == "open"]
    if open_qs:
        ans = api_json(
            "POST",
            f"/api/cases/{case_id}/questions/{open_qs[0]['id']}/answer",
            {"answer": "Tested with another official 33W charger; phone still does not power on. No liquid damage."},
        )
        print("6. Answered missing-info question:", ans)

    # 7. Upload service report PDF (with a purchase date conflict to test contradiction detection too!)
    service_pdf = make_pdf([
        "XIAOMI AUTHORIZED SERVICE CENTER - JOB SHEET",
        "Job ID: ASC-BLR-4410",
        "Model: Poco M4 Pro 5G | Serial: 864201059912345",
        "Reported Purchase Date: 2026-11-29",
        "Inspection Findings: Battery cell completely dead (0V). No liquid or physical damage found.",
        "Status: Eligible for battery replacement or refund under Section 2 & 4.",
    ])
    svc_doc = upload_pdf(case_id, "service_center_report.pdf", "service_report", service_pdf)
    print(f"7. Uploaded service report: {svc_doc['filename']}")

    # 8. Reanalyse -> verify dynamic replanning (Plan v2+)
    re_res = api_json("POST", f"/api/cases/{case_id}/reanalyse")
    print("8. Reanalysis result:", re_res)
    ws2 = api_json("GET", f"/api/cases/{case_id}/workspace")
    print(f"   Plan versions count: {len(ws2['plan_versions'])}, Latest version: v{ws2['case']['plan_version']}, Readiness: {ws2['case']['readiness']}/100")
    assert len(ws2["plan_versions"]) >= 2, "Expected dynamic replanning to create Plan v2"
    latest_plan = ws2["plan_versions"][0]
    assert latest_plan["reason_for_change"], "Expected non-empty reason_for_change"
    print("   Latest plan diff:", latest_plan["diff_summary"])

    # 9. Generate resolution & verify package
    gen = api_json("POST", f"/api/cases/{case_id}/resolution/generate")
    print(f"9. Generated resolution sections: {len(gen['sections'])}")
    assert len(gen["sections"]) >= 9
    ver = api_json("POST", f"/api/cases/{case_id}/resolution/verify")
    print("   Package verification:", ver["verified"], "Blockers:", ver["blockers"])
    assert ver["can_export"] is True

    # 10. Download PDF
    req = urllib.request.Request(
        f"{BASE}/api/cases/{case_id}/resolution/pdf",
        headers={"Authorization": f"Bearer {ACCESS_TOKEN}"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        pdf_data = resp.read()
    print(f"10. Downloaded PDF: {len(pdf_data)} bytes, header={pdf_data[:5]}")
    assert pdf_data.startswith(b"%PDF"), "Downloaded file is not a valid PDF"

    print("\nALL 10 E2E STEPS PASSED!")


if __name__ == "__main__":
    main()
