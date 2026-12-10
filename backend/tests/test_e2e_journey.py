import hashlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_support import TEST_ROOT, configure_test_database, test_artifact_directory  # noqa: E402

configure_test_database()

from fastapi.testclient import TestClient  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.malware_scanner import ScanVerdict  # noqa: E402
from app.config import settings  # noqa: E402


def _make_pdf(lines: list[str]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    y = 760
    for line in lines:
        pdf.drawString(50, y, line)
        y -= 22
    pdf.save()
    return buffer.getvalue()


def _clean_scan_verdict(path: Path, _mime_type: str) -> ScanVerdict:
    return ScanVerdict("clean", hashlib.sha256(path.read_bytes()).hexdigest())


def _mock_document_analysis(_case_context, filename, doc_type, pages):
    source_text = " ".join(page.get("text", "") for page in pages)
    facts = [
        {
            "field_name": "document_content",
            "category": doc_type,
            "value": filename,
            "text": source_text[:500],
            "confidence": 0.9,
            "page": 1,
        }
    ]
    clauses = []
    if doc_type == "warranty_policy":
        clauses.append(
            {
                "clause_ref": "Warranty coverage",
                "kind": "coverage",
                "text": "Hardware defects are covered for 12 months from purchase.",
                "page": 1,
            }
        )
    return {"mode": "test_fixture", "facts": facts, "policy_clauses": clauses}


class TestEndToEndJourney(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_root = TEST_ROOT.resolve()
        database_path = Path(engine.url.database).resolve()
        if not database_path.is_relative_to(test_root):
            raise RuntimeError("E2E tests require a database created under their temporary test root.")

        cls.original_upload_dir = settings.upload_dir
        cls.upload_dir = test_artifact_directory("e2e-uploads").resolve()
        if not cls.upload_dir.is_relative_to(test_root):
            raise RuntimeError("E2E uploads must remain under their temporary test root.")
        settings.upload_dir = str(cls.upload_dir)

        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        cls.scanner_patch = patch(
            "app.services.document_scanning.scan_file",
            side_effect=_clean_scan_verdict,
        )
        cls.scanner_patch.start()
        cls.analysis_patch = patch(
            "app.services.extraction.extract_facts_with_gemini",
            side_effect=_mock_document_analysis,
        )
        cls.analysis_patch.start()
        cls.client_context = TestClient(app)
        cls.client = cls.client_context.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client_context.__exit__(None, None, None)
        cls.analysis_patch.stop()
        cls.scanner_patch.stop()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
        settings.upload_dir = cls.original_upload_dir

    def test_complete_local_demo_journey(self):
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200, health.text)
        self.assertEqual(health.json()["status"], "ok")

        email = f"e2e-{self.id().split('.')[-1]}@example.test"
        registered = self.client.post(
            "/api/auth/register",
            json={"email": email, "password": "E2eTestPassword123!", "full_name": "E2E Test"},
        )
        self.assertEqual(registered.status_code, 202, registered.text)
        login = self.client.post(
            "/api/auth/login",
            json={"email": email, "password": "E2eTestPassword123!"},
        )
        self.assertEqual(login.status_code, 200, login.text)
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        created_case = self.client.post(
            "/api/cases",
            headers=headers,
            json={
                "complaint_type": "warranty",
                "product": "Poco M4 Pro 5G",
                "seller": "Xiaomi",
                "purchase_date": "2026-11-29",
                "amount": 12200,
                "description": "Battery is dead and the phone does not power on.",
                "desired_outcome": "Refund",
            },
        )
        self.assertEqual(created_case.status_code, 201, created_case.text)
        case_id = created_case.json()["id"]

        documents = [
            (
                "xiaomi_invoice.pdf",
                "invoice",
                [
                    "TAX INVOICE - XIAOMI INDIA",
                    "Order ID: MI-2026-99881",
                    "Product: Poco M4 Pro 5G",
                    "Purchase Date: 2026-11-29",
                    "Total Amount Paid: INR 12200.00",
                ],
            ),
            (
                "poco_warranty_policy.pdf",
                "warranty_policy",
                [
                    "POCO LIMITED WARRANTY POLICY",
                    "Hardware defects are covered for 12 months from purchase.",
                    "Inspection by an authorized service center is required.",
                ],
            ),
        ]
        for filename, doc_type, lines in documents:
            response = self.client.post(
                f"/api/cases/{case_id}/documents",
                headers=headers,
                data={"doc_type": doc_type},
                files={"file": (filename, _make_pdf(lines), "application/pdf")},
            )
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(response.json()["scan_status"], "clean")

        investigation = self.client.post(f"/api/cases/{case_id}/investigate?sync=true", headers=headers)
        self.assertEqual(investigation.status_code, 200, investigation.text)
        self.assertGreaterEqual(len(investigation.json().get("tools_executed", [])), 5)

        workspace = self.client.get(f"/api/cases/{case_id}/workspace", headers=headers)
        self.assertEqual(workspace.status_code, 200, workspace.text)
        workspace_data = workspace.json()
        self.assertTrue(workspace_data["evidence"])
        self.assertTrue(all(item["source_filename"] for item in workspace_data["evidence"]))
        self.assertTrue(workspace_data["policy_clauses"])
        self.assertTrue(workspace_data["plan_versions"])

        open_questions = [item for item in workspace_data["questions"] if item["status"] == "open"]
        if open_questions:
            answered = self.client.post(
                f"/api/cases/{case_id}/questions/{open_questions[0]['id']}/answer",
                headers=headers,
                json={"answer": "Tested with another official charger; the device still does not power on."},
            )
            self.assertEqual(answered.status_code, 200, answered.text)

        service_report = self.client.post(
            f"/api/cases/{case_id}/documents",
            headers=headers,
            data={"doc_type": "service_report"},
            files={
                "file": (
                    "service_center_report.pdf",
                    _make_pdf(
                        [
                            "AUTHORIZED SERVICE CENTER - JOB SHEET",
                            "Inspection Findings: Battery cell is not functioning.",
                            "No liquid or physical damage found.",
                        ]
                    ),
                    "application/pdf",
                )
            },
        )
        self.assertEqual(service_report.status_code, 201, service_report.text)

        reanalysis = self.client.post(f"/api/cases/{case_id}/reanalyse?sync=true", headers=headers)
        self.assertEqual(reanalysis.status_code, 200, reanalysis.text)
        updated_workspace = self.client.get(f"/api/cases/{case_id}/workspace", headers=headers).json()
        self.assertGreaterEqual(len(updated_workspace["plan_versions"]), 2)

        generated = self.client.post(f"/api/cases/{case_id}/resolution/generate", headers=headers)
        self.assertEqual(generated.status_code, 200, generated.text)
        self.assertGreaterEqual(len(generated.json()["sections"]), 9)
        verification = self.client.post(f"/api/cases/{case_id}/resolution/verify", headers=headers)
        self.assertEqual(verification.status_code, 200, verification.text)
        self.assertTrue(verification.json()["can_export"])

        downloaded = self.client.get(f"/api/cases/{case_id}/resolution/pdf", headers=headers)
        self.assertEqual(downloaded.status_code, 200, downloaded.text)
        self.assertTrue(downloaded.content.startswith(b"%PDF"))
        self.assertTrue(list(self.upload_dir.rglob("*")))


if __name__ == "__main__":
    unittest.main()
