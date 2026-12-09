import base64
import hashlib
import io
import os
import subprocess
import sys
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = "sqlite:///./test_security.db"
os.environ["AUTH_SECRET"] = "phase1-test-signing-secret-not-a-real-credential"
os.environ["ALLOW_DEMO_HEADER"] = "false"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import fitz
import jwt
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
from argon2 import PasswordHasher
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings, settings
from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import Document, Profile
from app.services.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    needs_password_rehash,
    verify_password,
)
from app.services.storage import CHUNK_SIZE, resolve_storage_path, save_upload
from fastapi import HTTPException


class ChunkedUpload:
    filename = "oversized.txt"
    content_type = "text/plain"

    def __init__(self, content: bytes):
        self.content = content
        self.position = 0
        self.read_sizes: list[int] = []

    async def read(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        if size < 0:
            raise AssertionError("Upload reads must always be bounded.")
        chunk = self.content[self.position : self.position + size]
        self.position += len(chunk)
        return chunk


class TestSecurityHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = Path(os.getcwd()) / f"security-test-{uuid.uuid4().hex}"
        cls.temp_dir.mkdir()
        cls.upload_dir = settings.upload_dir
        cls.max_upload_bytes = settings.max_upload_bytes
        settings.upload_dir = str(cls.temp_dir / "uploads")
        settings.max_upload_bytes = 10 * 1024 * 1024
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        cls.client_context = TestClient(app)
        cls.client = cls.client_context.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client_context.__exit__(None, None, None)
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
        settings.upload_dir = cls.upload_dir
        settings.max_upload_bytes = cls.max_upload_bytes
        test_database = Path.cwd() / "test_security.db"
        if test_database.exists():
            test_database.unlink()
        for path in sorted(cls.temp_dir.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        cls.temp_dir.rmdir()

    def _register(self, prefix: str = "security") -> tuple[dict, dict]:
        email = f"{prefix}-{uuid.uuid4().hex}@example.test"
        response = self.client.post(
            "/api/auth/register",
            json={"email": email, "password": "Password123!", "full_name": "Security Test"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        result = response.json()
        return result, {"Authorization": f"Bearer {result['access_token']}"}

    def _case(self, headers: dict) -> str:
        response = self.client.post(
            "/api/cases",
            headers=headers,
            json={
                "complaint_type": "warranty",
                "product": "Test device",
                "seller": "Test seller",
                "description": "A verified test defect.",
                "desired_outcome": "Replacement",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def test_demo_header_is_disabled_by_default(self):
        configured = os.environ.pop("ALLOW_DEMO_HEADER", None)
        try:
            self.assertFalse(Settings(_env_file=None).allow_demo_header)
        finally:
            if configured is not None:
                os.environ["ALLOW_DEMO_HEADER"] = configured

    def test_application_import_rejects_unsafe_production_auth(self):
        environment = os.environ.copy()
        environment["APP_ENV"] = "production"
        environment["ALLOW_DEMO_HEADER"] = "true"
        environment["AUTH_SECRET"] = "production-test-secret-that-is-long-enough"
        result = subprocess.run(
            [sys.executable, "-c", "import app.main"],
            cwd=Path(__file__).resolve().parents[1],
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Demo-header authentication must be disabled", result.stderr)
        self.assertNotIn(environment["AUTH_SECRET"], result.stderr)

    def test_production_settings_reject_unsafe_authentication(self):
        strong_secret = "this-is-a-test-only-secret-that-is-long-enough"
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, app_env="production", allow_demo_header=True, auth_secret=strong_secret)
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                app_env="production",
                allow_demo_header=False,
                auth_secret="dev-claimpilot-secret-change-in-production",
            )
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                app_env="production",
                allow_demo_header=False,
                auth_secret="too-short",
            )
        settings_obj = Settings(
            _env_file=None,
            app_env="production",
            allow_demo_header=False,
            auth_secret=strong_secret,
        )
        self.assertEqual(settings_obj.app_env, "production")

    def test_tokens_reject_bad_algorithm_header_expiry_and_claim_types(self):
        now = int(time.time())
        valid = {"sub": "subject", "email": "person@example.test", "iat": now, "exp": now + 300}
        self.assertEqual(decode_access_token(create_access_token("subject", "person@example.test"))["sub"], "subject")

        invalid_tokens = [
            jwt.encode(valid, settings.auth_secret, algorithm="HS384", headers={"typ": "JWT"}),
            jwt.encode(valid, settings.auth_secret, algorithm="HS256", headers={"typ": "NOT-JWT"}),
            jwt.encode(valid, settings.auth_secret, algorithm="HS256", headers={"typ": "JWT", "kid": "unknown"}),
            jwt.encode(
                {**valid, "iat": now - 600, "exp": now - 300},
                settings.auth_secret,
                algorithm="HS256",
                headers={"typ": "JWT"},
            ),
            jwt.encode(
                {"email": valid["email"], "iat": now, "exp": now + 300},
                settings.auth_secret,
                algorithm="HS256",
                headers={"typ": "JWT"},
            ),
            jwt.encode(
                {**valid, "sub": 42},
                settings.auth_secret,
                algorithm="HS256",
                headers={"typ": "JWT"},
            ),
            jwt.encode(
                {**valid, "iat": "not-an-integer"},
                settings.auth_secret,
                algorithm="HS256",
                headers={"typ": "JWT"},
            ),
            jwt.encode(
                {**valid, "email": 12},
                settings.auth_secret,
                algorithm="HS256",
                headers={"typ": "JWT"},
            ),
            jwt.encode(
                {**valid, "iat": now + 300},
                settings.auth_secret,
                algorithm="HS256",
                headers={"typ": "JWT"},
            ),
            jwt.encode(
                {**valid, "exp": now + 2 * 24 * 60 * 60},
                settings.auth_secret,
                algorithm="HS256",
                headers={"typ": "JWT"},
            ),
        ]
        for token in invalid_tokens:
            with self.subTest(token_kind="invalid"):
                with self.assertRaises(HTTPException) as raised:
                    decode_access_token(token)
                self.assertEqual(raised.exception.status_code, 401)
                self.assertEqual(raised.exception.detail, "Invalid authentication token")

    def test_password_failures_legacy_hash_and_rehash(self):
        self.assertFalse(verify_password("wrong", hash_password("correct")))
        self.assertFalse(verify_password("anything", "not-a-valid-hash"))
        self.assertFalse(verify_password("anything", "$argon2id$broken"))

        argon2_old = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash("old-argon-password")
        self.assertTrue(verify_password("old-argon-password", argon2_old))
        self.assertTrue(needs_password_rehash(argon2_old))
        salt = os.urandom(16)
        digest = hashlib.pbkdf2_hmac("sha256", b"legacy-password", salt, 100_000)
        legacy_hash = base64.b64encode(salt + digest).decode("ascii")
        self.assertTrue(verify_password("legacy-password", legacy_hash))
        self.assertTrue(needs_password_rehash(legacy_hash))

        email = f"legacy-{uuid.uuid4().hex}@example.test"
        old_argon_email = f"old-argon-{uuid.uuid4().hex}@example.test"
        with SessionLocal() as db:
            db.add(Profile(id=str(uuid.uuid4()), email=email, password_hash=legacy_hash))
            db.add(Profile(id=str(uuid.uuid4()), email=old_argon_email, password_hash=argon2_old))
            db.commit()
        response = self.client.post("/api/auth/login", json={"email": email, "password": "legacy-password"})
        self.assertEqual(response.status_code, 200, response.text)
        old_argon_response = self.client.post(
            "/api/auth/login",
            json={"email": old_argon_email, "password": "old-argon-password"},
        )
        self.assertEqual(old_argon_response.status_code, 200, old_argon_response.text)
        with SessionLocal() as db:
            migrated = db.query(Profile).filter(Profile.email == email).one()
            self.assertTrue(migrated.password_hash.startswith("$argon2id$"))
            migrated_argon = db.query(Profile).filter(Profile.email == old_argon_email).one()
            self.assertTrue(needs_password_rehash(migrated_argon.password_hash) is False)

    def test_password_login_failures_are_generic(self):
        wrong_password_email = f"wrong-{uuid.uuid4().hex}@example.test"
        malformed_hash_email = f"malformed-{uuid.uuid4().hex}@example.test"
        with SessionLocal() as db:
            db.add(Profile(id=str(uuid.uuid4()), email=wrong_password_email, password_hash=hash_password("correct")))
            db.add(Profile(id=str(uuid.uuid4()), email=malformed_hash_email, password_hash="malformed"))
            db.commit()
        wrong = self.client.post(
            "/api/auth/login",
            json={"email": wrong_password_email, "password": "incorrect"},
        )
        malformed = self.client.post(
            "/api/auth/login",
            json={"email": malformed_hash_email, "password": "anything"},
        )
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(malformed.status_code, 401)
        self.assertEqual(wrong.json()["detail"], "Invalid email or password")
        self.assertEqual(malformed.json()["detail"], "Invalid email or password")

    def test_cross_user_case_and_document_download_are_denied(self):
        _, owner_headers = self._register("owner")
        _, other_headers = self._register("other")
        case_id = self._case(owner_headers)
        uploaded = self.client.post(
            f"/api/cases/{case_id}/documents",
            headers=owner_headers,
            files={"file": ("note.txt", b"Verified UTF-8 test document.", "text/plain")},
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        doc_id = uploaded.json()["id"]

        self.assertEqual(self.client.get(f"/api/cases/{case_id}", headers=other_headers).status_code, 404)
        denied = self.client.get(f"/api/cases/{case_id}/documents/{doc_id}/file", headers=other_headers)
        self.assertEqual(denied.status_code, 404)
        downloaded = self.client.get(f"/api/cases/{case_id}/documents/{doc_id}/file", headers=owner_headers)
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(downloaded.content, b"Verified UTF-8 test document.")

    def test_unknown_token_subject_does_not_create_profile(self):
        token = create_access_token("unregistered-user", "untrusted@example.test")
        response = self.client.get("/api/cases", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)
        with SessionLocal() as db:
            self.assertIsNone(db.get(Profile, "unregistered-user"))

    def test_streaming_limit_rejects_without_partial_files(self):
        old_limit = settings.max_upload_bytes
        settings.max_upload_bytes = 100
        fake_file = ChunkedUpload(b"x" * (CHUNK_SIZE * 3))
        case_dir = Path(settings.upload_dir) / "stream-limit-test"
        try:
            with self.assertRaises(HTTPException) as raised:
                import asyncio

                asyncio.run(save_upload("stream-limit-test", fake_file))
            self.assertEqual(raised.exception.status_code, 413)
            self.assertTrue(fake_file.read_sizes)
            self.assertTrue(all(size == CHUNK_SIZE for size in fake_file.read_sizes))
            self.assertFalse(case_dir.exists())
        finally:
            settings.max_upload_bytes = old_limit

    def test_database_failure_cleans_uploaded_file_and_document_row(self):
        _, headers = self._register("db-failure")
        case_id = self._case(headers)
        case_dir = Path(settings.upload_dir) / case_id
        with self.assertLogs("claimpilot", level="ERROR"):
            with patch("sqlalchemy.orm.Session.commit", side_effect=SQLAlchemyError("test-only failure")):
                with self.assertRaises(SQLAlchemyError):
                    self.client.post(
                        f"/api/cases/{case_id}/documents",
                        headers=headers,
                        files={"file": ("safe.txt", b"valid text", "text/plain")},
                    )
        with SessionLocal() as db:
            self.assertEqual(db.query(Document).filter(Document.case_id == case_id).count(), 0)
        self.assertTrue(case_dir.exists())
        self.assertEqual(list(case_dir.iterdir()), [])

    def test_invalid_signatures_and_mime_mismatch_leave_no_records_or_files(self):
        _, headers = self._register("invalid-upload")
        case_id = self._case(headers)
        jpeg = io.BytesIO()
        Image.new("RGB", (2, 2), color=(90, 60, 30)).save(jpeg, format="JPEG")
        png = io.BytesIO()
        Image.new("RGB", (2, 2), color=(30, 60, 90)).save(png, format="PNG")
        bad_files = [
            ("wrong-signature.png", b"not a png", "image/png"),
            ("extension-content-mismatch.png", jpeg.getvalue(), "image/png"),
            ("wrong-mime.png", png.getvalue(), "image/jpeg"),
        ]
        for filename, content, mime in bad_files:
            response = self.client.post(
                f"/api/cases/{case_id}/documents",
                headers=headers,
                files={"file": (filename, content, mime)},
            )
            self.assertEqual(response.status_code, 400, response.text)
        with SessionLocal() as db:
            self.assertEqual(db.query(Document).filter(Document.case_id == case_id).count(), 0)
        case_dir = Path(settings.upload_dir) / case_id
        self.assertFalse(case_dir.exists())

    def test_traversal_is_rejected(self):
        with self.assertRaises(HTTPException) as raised:
            resolve_storage_path("../outside.txt")
        self.assertEqual(raised.exception.status_code, 400)

    def test_valid_pdf_png_jpeg_webp_and_text_uploads_still_download(self):
        _, headers = self._register("valid-upload")
        case_id = self._case(headers)
        pdf = fitz.open()
        pdf.new_page()
        pdf_bytes = pdf.tobytes()
        pdf.close()

        payloads = [("valid.pdf", pdf_bytes, "application/pdf"), ("valid.txt", b"safe text", "text/plain")]
        for extension, image_format, mime in [
            (".png", "PNG", "image/png"),
            (".jpg", "JPEG", "image/jpeg"),
            (".webp", "WEBP", "image/webp"),
        ]:
            stream = io.BytesIO()
            Image.new("RGB", (2, 2), color=(30, 60, 90)).save(stream, format=image_format)
            payloads.append((f"valid{extension}", stream.getvalue(), mime))

        for filename, content, mime in payloads:
            response = self.client.post(
                f"/api/cases/{case_id}/documents",
                headers=headers,
                files={"file": (filename, content, mime)},
            )
            self.assertEqual(response.status_code, 201, f"{filename}: {response.text}")
            doc_id = response.json()["id"]
            downloaded = self.client.get(
                f"/api/cases/{case_id}/documents/{doc_id}/file",
                headers=headers,
            )
            self.assertEqual(downloaded.status_code, 200)
            self.assertEqual(downloaded.content, content)


if __name__ == "__main__":
    unittest.main(verbosity=2)
