"""Comprehensive Level 2 unit & integration tests for ClaimPilot."""
import os
import sys
import unittest
import hashlib
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

os.environ["ALLOW_DEMO_HEADER"] = "false"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(__file__))

from test_support import configure_test_database, test_artifact_directory  # noqa: E402

configure_test_database()

from fastapi.testclient import TestClient  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Approval, Case, FollowupJob  # noqa: E402
from app.services.followup_worker import process_due_followup_jobs  # noqa: E402
from app.services.malware_scanner import ScanVerdict  # noqa: E402
from app.services.state_machine import transition_case_status  # noqa: E402


class TestClaimPilotLevel2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.upload_dir = settings.upload_dir
        settings.upload_dir = str(test_artifact_directory("level2-uploads"))
        cls.scanner_patch = patch(
            "app.services.document_scanning.scan_file",
            side_effect=lambda path, _mime: ScanVerdict("clean", hashlib.sha256(path.read_bytes()).hexdigest()),
        )
        cls.scanner_patch.start()
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
        cls.scanner_patch.stop()
        settings.upload_dir = cls.upload_dir

    def _register(self, email: str) -> dict:
        r = self.client.post("/api/auth/register", json={"email": email, "password": "Password123!", "full_name": email})
        self.assertEqual(r.status_code, 202)
        login = self.client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
        self.assertEqual(login.status_code, 200)
        return login.json()

    def test_01_auth_and_cross_user_isolation(self):
        # Unauthenticated request rejected when ALLOW_DEMO_HEADER=false
        r_unauth = self.client.get("/api/cases")
        self.assertEqual(r_unauth.status_code, 401)

        u1 = self._register("user1@example.com")
        u2 = self._register("user2@example.com")
        h1 = {"Authorization": f"Bearer {u1['access_token']}"}
        h2 = {"Authorization": f"Bearer {u2['access_token']}"}

        c = self.client.post(
            "/api/cases",
            headers=h1,
            json={
                "complaint_type": "warranty",
                "product": "POCO M4 Pro 5G",
                "seller": "Xiaomi",
                "purchase_date": "2026-11-29",
                "amount": 12200,
                "description": "Battery drains rapidly and shuts down.",
                "desired_outcome": "New same-model replacement",
            },
        )
        self.assertEqual(c.status_code, 201)
        case_id = c.json()["id"]

        # User 2 cannot access User 1's case
        self.assertEqual(self.client.get(f"/api/cases/{case_id}", headers=h2).status_code, 404)
        self.assertEqual(self.client.get(f"/api/cases/{case_id}/workspace", headers=h2).status_code, 404)

    def test_02_upload_validation_and_checksum(self):
        u = self._register("upload@example.com")
        h = {"Authorization": f"Bearer {u['access_token']}"}
        case_id = self.client.post(
            "/api/cases",
            headers=h,
            json={
                "complaint_type": "warranty",
                "product": "POCO M4 Pro 5G",
                "seller": "Xiaomi",
                "description": "Battery malfunction.",
                "desired_outcome": "New same-model replacement",
            },
        ).json()["id"]

        # Invalid extension
        r_bad_ext = self.client.post(
            f"/api/cases/{case_id}/documents",
            headers=h,
            files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
            data={"doc_type": "other"},
        )
        self.assertEqual(r_bad_ext.status_code, 400)

        # Invalid PDF header
        r_bad_pdf = self.client.post(
            f"/api/cases/{case_id}/documents",
            headers=h,
            files={"file": ("fake.pdf", b"not a pdf", "application/pdf")},
            data={"doc_type": "invoice"},
        )
        self.assertEqual(r_bad_pdf.status_code, 400)

        # Valid TXT upload
        r_ok = self.client.post(
            f"/api/cases/{case_id}/documents",
            headers=h,
            files={"file": ("chat.txt", b"Support: Please visit service center.", "text/plain")},
            data={"doc_type": "chat_log"},
        )
        self.assertEqual(r_ok.status_code, 201)
        self.assertTrue(len(r_ok.json()["sha256"]) == 64)

    def test_03_approval_security_hash_invalidation_expiry_and_idempotency(self):
        u = self._register("approver@example.com")
        h = {"Authorization": f"Bearer {u['access_token']}"}
        case_id = self.client.post(
            "/api/cases",
            headers=h,
            json={
                "complaint_type": "warranty",
                "product": "POCO M4 Pro 5G",
                "seller": "Xiaomi",
                "description": "Battery dead after 1 month.",
                "desired_outcome": "New same-model replacement",
            },
        ).json()["id"]

        # Generate resolution drafts
        gen = self.client.post(f"/api/cases/{case_id}/resolution/generate", headers=h)
        self.assertEqual(gen.status_code, 200)
        claim_act = next(s for s in gen.json()["sections"] if s["kind"] == "claim_request")
        act_id = claim_act["id"]

        # 1. Request approval -> approve -> edit content -> verify invalidated
        ap1 = self.client.post(
            f"/api/cases/{case_id}/approvals/request",
            headers=h,
            json={"action_id": act_id, "recipient": "support@xiaomi.com", "channel": "guided_manual"},
        ).json()
        self.assertEqual(self.client.post(f"/api/cases/{case_id}/approvals/{ap1['id']}/decide", headers=h, json={"decision": "approve"}).status_code, 200)

        # Edit content after approval -> must invalidate approval
        edit_res = self.client.patch(
            f"/api/cases/{case_id}/resolution/{act_id}",
            headers=h,
            json={"content": "Updated replacement request text.", "approval_status": "edited"},
        )
        self.assertEqual(edit_res.status_code, 200)
        self.assertEqual(edit_res.json()["invalidated_approvals"], 1)

        # Trying to execute invalidated approval must fail (400)
        self.assertEqual(self.client.post(f"/api/cases/{case_id}/approvals/{ap1['id']}/execute", headers=h).status_code, 400)

        # 2. Request new approval -> reject
        ap2 = self.client.post(
            f"/api/cases/{case_id}/approvals/request",
            headers=h,
            json={"action_id": act_id, "recipient": "support@xiaomi.com", "channel": "guided_manual"},
        ).json()
        self.assertEqual(self.client.post(f"/api/cases/{case_id}/approvals/{ap2['id']}/decide", headers=h, json={"decision": "reject", "note": "Need changes"}).status_code, 200)
        self.assertEqual(self.client.post(f"/api/cases/{case_id}/approvals/{ap2['id']}/execute", headers=h).status_code, 400)

        # 3. Request new approval -> expire it in DB -> decide must fail
        ap3 = self.client.post(
            f"/api/cases/{case_id}/approvals/request",
            headers=h,
            json={"action_id": act_id, "recipient": "support@xiaomi.com", "channel": "guided_manual"},
        ).json()
        with SessionLocal() as db:
            row = db.get(Approval, ap3["id"])
            row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            db.commit()
        self.assertEqual(self.client.post(f"/api/cases/{case_id}/approvals/{ap3['id']}/decide", headers=h, json={"decision": "approve"}).status_code, 400)

        # 4. Request new approval -> approve -> execute (guided_manual) -> duplicate execute prevented (409)
        ap4 = self.client.post(
            f"/api/cases/{case_id}/approvals/request",
            headers=h,
            json={"action_id": act_id, "recipient": "support@xiaomi.com", "channel": "guided_manual"},
        ).json()
        self.assertEqual(self.client.post(f"/api/cases/{case_id}/approvals/{ap4['id']}/decide", headers=h, json={"decision": "approve"}).status_code, 200)
        ex1 = self.client.post(f"/api/cases/{case_id}/approvals/{ap4['id']}/execute", headers=h)
        self.assertEqual(ex1.status_code, 200)
        self.assertEqual(ex1.json()["mode"], "guided_manual")
        self.assertFalse(ex1.json()["executed"])

        # Duplicate execution blocked
        ex2 = self.client.post(f"/api/cases/{case_id}/approvals/{ap4['id']}/execute", headers=h)
        self.assertEqual(ex2.status_code, 409)

    def test_04_followup_worker_and_response_analysis(self):
        u = self._register("worker@example.com")
        h = {"Authorization": f"Bearer {u['access_token']}"}
        case_id = self.client.post(
            "/api/cases",
            headers=h,
            json={
                "complaint_type": "warranty",
                "product": "POCO M4 Pro 5G",
                "seller": "Xiaomi",
                "description": "Battery dead.",
                "desired_outcome": "New same-model replacement",
            },
        ).json()["id"]

        # Schedule a due follow-up job
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        fj = self.client.post(
            f"/api/cases/{case_id}/followups",
            headers=h,
            json={"title": "Check Xiaomi reply", "scheduled_for": past, "timezone": "Asia/Kolkata", "deadline_kind": "user_configured_reminder"},
        )
        self.assertEqual(fj.status_code, 201)

        with SessionLocal() as db:
            processed = process_due_followup_jobs(db)
            db.commit()
            self.assertGreaterEqual(processed, 1)
            job = db.get(FollowupJob, fj.json()["id"])
            self.assertEqual(job.status, "due")

        # Record manual submission & company response
        sub = self.client.post(
            f"/api/cases/{case_id}/submissions",
            headers=h,
            json={"channel": "Xiaomi Support", "recipient": "support@xiaomi.com", "reference_number": "MI-999", "notes": "Sent"},
        )
        self.assertEqual(sub.status_code, 201)

        resp = self.client.post(
            f"/api/cases/{case_id}/responses",
            headers=h,
            json={"sender": "Xiaomi Support", "channel": "email", "raw_text": "We cannot replace the device without an authorized service center inspection report."},
        )
        self.assertEqual(resp.status_code, 201)
        self.assertIn(resp.json()["outcome_detected"], {"rejected", "more_info_requested", "unclear"})

    def test_05_state_machine_enforces_transitions(self):
        with SessionLocal() as db:
            c = Case(code="CP-SM-1", user_id="u", title="t", complaint_type="warranty", product="p", description="desc1234567", status="CASE_CREATED")
            db.add(c)
            db.flush()
            with self.assertRaises(ValueError):
                transition_case_status(db, c, "CLOSED")
            transition_case_status(db, c, "EVIDENCE_COLLECTION")
            self.assertEqual(c.status, "EVIDENCE_COLLECTION")


if __name__ == "__main__":
    unittest.main(verbosity=2)
