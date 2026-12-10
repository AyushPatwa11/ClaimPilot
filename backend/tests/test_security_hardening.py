import base64
import hashlib
import io
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ["APP_ENV"] = "development"
os.environ["AUTH_SECRET"] = "phase1-test-signing-secret-not-a-real-credential"
os.environ["ALLOW_DEMO_HEADER"] = "false"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(__file__))

from test_support import configure_test_database, test_artifact_directory

configure_test_database()

import fitz
import jwt
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
from argon2 import PasswordHasher
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings, settings
from app.db import Base, SessionLocal, engine
from app.main import app, install_cors_middleware
from app.models import Action, Approval, AuthRateLimit, Case, ComplaintSubmission, Document, FollowupJob, Profile
from app.services.agent import TOOL_PERMISSIONS, _tool_declarations, execute_tool, run_agent_investigation
from app.services.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    needs_password_rehash,
    verify_password,
)
from app.services.document_limits import (
    MAX_PDF_OCR_PAGES,
    MAX_PDF_PAGES,
    MAX_PDF_PROCESSING_SECONDS,
)
from app.services.extraction import extract_document_text
from app.services.gemini_client import ocr_image_with_gemini
from app.services.storage import CHUNK_SIZE, resolve_storage_path, save_upload, validate_scanned_file
from fastapi import FastAPI, HTTPException
from starlette.requests import Request
from app.routers.auth import router as auth_router
from app.routers.workflow import router as workflow_router
from app.middleware import UploadRequestBodyLimitMiddleware
from app.services import rate_limit
from app.services.malware_scanner import ScanVerdict, scan_file
from app.services.rate_limit import RateLimitPolicy
from app.services.followup_worker import process_due_followups_for_case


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


def _clean_scan_verdict(path: Path, _mime_type: str) -> ScanVerdict:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return ScanVerdict("clean", digest.hexdigest())


class TestSecurityHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = test_artifact_directory("security-uploads")
        cls.upload_dir = settings.upload_dir
        cls.max_upload_bytes = settings.max_upload_bytes
        settings.upload_dir = str(cls.temp_dir / "uploads")
        settings.max_upload_bytes = 10 * 1024 * 1024
        cls.scanner_patch = patch(
            "app.services.document_scanning.scan_file",
            side_effect=_clean_scan_verdict,
        )
        cls.scanner_patch.start()
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        cls.client_context = TestClient(app)
        cls.client = cls.client_context.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client_context.__exit__(None, None, None)
        cls.scanner_patch.stop()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
        settings.upload_dir = cls.upload_dir
        settings.max_upload_bytes = cls.max_upload_bytes

    def setUp(self):
        with SessionLocal() as db:
            db.query(AuthRateLimit).delete()
            db.commit()

    def _register(self, prefix: str = "security") -> tuple[dict, dict]:
        email = f"{prefix}-{uuid.uuid4().hex}@example.test"
        response = self.client.post(
            "/api/auth/register",
            json={"email": email, "password": "Password123!", "full_name": "Security Test"},
        )
        self.assertEqual(response.status_code, 202, response.text)
        login = self.client.post(
            "/api/auth/login",
            json={"email": email, "password": "Password123!"},
        )
        self.assertEqual(login.status_code, 200, login.text)
        result = login.json()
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

    def _auth_client_for_ip(self, ip_address: str) -> TestClient:
        test_app = FastAPI()
        test_app.include_router(auth_router)

        @test_app.middleware("http")
        async def set_client_ip(request, call_next):
            request.scope["client"] = (ip_address, 12345)
            return await call_next(request)

        return TestClient(test_app)

    def _run_upload_body_limit_middleware(self, headers: list[tuple[bytes, bytes]], chunks: list[bytes]):
        parser_started = False
        receive_calls = 0
        sent = []

        async def downstream(scope, receive, send):
            nonlocal parser_started
            parser_started = True
            await Request(scope, receive=receive).form()

        async def receive():
            nonlocal receive_calls
            if receive_calls >= len(chunks):
                return {"type": "http.disconnect"}
            chunk = chunks[receive_calls]
            receive_calls += 1
            return {
                "type": "http.request",
                "body": chunk,
                "more_body": receive_calls < len(chunks),
            }

        async def send(message):
            sent.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/cases/test-case/documents",
            "raw_path": b"/api/cases/test-case/documents",
            "query_string": b"",
            "headers": headers,
            "server": ("testserver", 80),
            "client": ("127.0.0.1", 12345),
        }

        import asyncio

        middleware = UploadRequestBodyLimitMiddleware(downstream, max_body_bytes=128)
        asyncio.run(middleware(scope, receive, send))
        status = next(message["status"] for message in sent if message["type"] == "http.response.start")
        return status, parser_started, receive_calls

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
        strong_secret = secrets.token_urlsafe(32)
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, app_env="production", allow_demo_header=True, auth_secret=strong_secret)
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                app_env="production",
                allow_demo_header=False,
                auth_secret="dev-claimpilot-secret-change-in-production",
                database_url="postgresql://database.example.test/claimpilot",
                forwarded_allow_ips="127.0.0.1",
            )
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                app_env="production",
                allow_demo_header=False,
                auth_secret="too-short",
                database_url="postgresql://database.example.test/claimpilot",
                forwarded_allow_ips="127.0.0.1",
            )
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                app_env="production",
                allow_demo_header=False,
                auth_secret=strong_secret,
                database_url="sqlite:///./claimpilot.db",
                forwarded_allow_ips="127.0.0.1",
            )
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                app_env="production",
                allow_demo_header=False,
                auth_secret=strong_secret,
                database_url="postgresql://database.example.test/claimpilot",
            )
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                app_env="production",
                allow_demo_header=False,
                auth_secret=strong_secret,
                database_url="postgresql://database.example.test/claimpilot",
                forwarded_allow_ips="*",
            )
        settings_obj = Settings(
            _env_file=None,
            app_env="production",
            allow_demo_header=False,
            auth_secret=strong_secret,
            database_url="postgresql://database.example.test/claimpilot",
            forwarded_allow_ips="127.0.0.1",
            cors_origins="https://frontend-wheat-three-9uzn8ad5cx.vercel.app",
            malware_scanner_host="clamav.internal",
            storage_backend="supabase",
            supabase_url="https://project.supabase.co",
            supabase_service_key="test-service-key",
        )
        self.assertEqual(settings_obj.app_env, "production")

    def test_production_auth_secret_requires_high_entropy_urlsafe_value(self):
        strong_secret = secrets.token_urlsafe(32)
        settings_obj = Settings(
            _env_file=None,
            app_env="production",
            allow_demo_header=False,
            auth_secret=strong_secret,
            database_url="postgresql://database.example.test/claimpilot",
            forwarded_allow_ips="127.0.0.1",
            cors_origins="https://frontend-wheat-three-9uzn8ad5cx.vercel.app",
            malware_scanner_host="clamav.internal",
            storage_backend="supabase",
            supabase_url="https://project.supabase.co",
            supabase_service_key="test-service-key",
        )
        self.assertEqual(settings_obj.app_env, "production")

        for weak_secret in ("a" * 43, "repeated-pattern-" * 3, "not a URL-safe secret with enough length"):
            with self.subTest(secret_length=len(weak_secret)):
                with self.assertRaises(ValidationError) as raised:
                    Settings(
                        _env_file=None,
                        app_env="production",
                        allow_demo_header=False,
                        auth_secret=weak_secret,
                        database_url="postgresql://database.example.test/claimpilot",
                        forwarded_allow_ips="127.0.0.1",
                        cors_origins="https://frontend-wheat-three-9uzn8ad5cx.vercel.app",
                        malware_scanner_host="clamav.internal",
                        storage_backend="supabase",
                        supabase_url="https://project.supabase.co",
                        supabase_service_key="test-service-key",
                    )
                self.assertNotIn(weak_secret, str(raised.exception))

    def test_registration_requires_twelve_character_password(self):
        for length in (6, 11):
            email = f"short-{length}-{uuid.uuid4().hex}@example.test"
            response = self.client.post(
                "/api/auth/register",
                json={"email": email, "password": "x" * length},
            )
            self.assertEqual(response.status_code, 422, response.text)

        email = f"minimum-{uuid.uuid4().hex}@example.test"
        response = self.client.post(
            "/api/auth/register",
            json={"email": email, "password": "StrongPass12"},
        )
        self.assertEqual(response.status_code, 202, response.text)
        login = self.client.post(
            "/api/auth/login",
            json={"email": email, "password": "StrongPass12"},
        )
        self.assertEqual(login.status_code, 200, login.text)

    def test_oversized_upload_body_is_rejected_before_multipart_parser(self):
        multipart = (
            b'--test-boundary\r\nContent-Disposition: form-data; name="file"; filename="large.txt"\r\n'
            b"Content-Type: text/plain\r\n\r\n"
            + b"x" * 256
            + b"\r\n--test-boundary--\r\n"
        )
        chunks = [multipart[:80], multipart[80:]]
        content_type = (b"content-type", b"multipart/form-data; boundary=test-boundary")

        status, parser_started, receive_calls = self._run_upload_body_limit_middleware(
            [content_type, (b"content-length", str(len(multipart)).encode())],
            [],
        )
        self.assertEqual(status, 413)
        self.assertFalse(parser_started)
        self.assertEqual(receive_calls, 0)

        for content_length in (None, b"1"):
            with self.subTest(content_length=content_length):
                headers = [content_type]
                if content_length is not None:
                    headers.append((b"content-length", content_length))
                status, parser_started, _ = self._run_upload_body_limit_middleware(headers, chunks)
                self.assertEqual(status, 413)
                self.assertFalse(parser_started)

    def test_production_requires_trusted_cors_and_scanner(self):
        base = {
            "app_env": "production",
            "allow_demo_header": False,
            "auth_secret": "this-is-a-test-only-secret-that-is-long-enough",
            "database_url": "postgresql://database.example.test/claimpilot",
            "forwarded_allow_ips": "127.0.0.1",
            "cors_origins": "https://frontend-wheat-three-9uzn8ad5cx.vercel.app",
            "storage_backend": "supabase",
            "supabase_url": "https://project.supabase.co",
            "supabase_service_key": "test-service-key",
        }
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, **base)
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, **{**base, "malware_scanner_host": "clamav.internal", "cors_origins": "*"})
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                **{
                    **base,
                    "malware_scanner_host": "clamav.internal",
                    "cors_origins": "https://other.example.test",
                },
            )
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                **{
                    **base,
                    "malware_scanner_host": "clamav.internal",
                    "cors_origins": "http://untrusted.example.test",
                },
            )
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                **{
                    **base,
                    "malware_scanner_host": "clamav.internal",
                    "storage_backend": "local",
                },
            )

    def test_configured_cors_preflight_allows_only_trusted_origin_and_headers(self):
        trusted_origin = "https://frontend-wheat-three-9uzn8ad5cx.vercel.app"
        production = Settings(
            _env_file=None,
            app_env="production",
            allow_demo_header=False,
            auth_secret="this-is-a-test-only-secret-that-is-long-enough",
            database_url="postgresql://database.example.test/claimpilot",
            forwarded_allow_ips="127.0.0.1",
            cors_origins=trusted_origin,
            malware_scanner_host="clamav.internal",
            storage_backend="supabase",
            supabase_url="https://project.supabase.co",
            supabase_service_key="test-service-key",
        )
        test_app = FastAPI()
        install_cors_middleware(test_app, production.origins)

        @test_app.post("/api/auth/login")
        def login():
            return {"ok": True}

        with TestClient(test_app) as client:
            preflight = client.options(
                "/api/auth/login",
                headers={
                    "Origin": trusted_origin,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "authorization,content-type",
                },
            )
            denied = client.options(
                "/api/auth/login",
                headers={
                    "Origin": "https://attacker.example.test",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "authorization,content-type",
                },
            )

        self.assertEqual(preflight.status_code, 200, preflight.text)
        self.assertEqual(preflight.headers["access-control-allow-origin"], trusted_origin)
        self.assertIn("authorization", preflight.headers["access-control-allow-headers"].lower())
        self.assertIn("content-type", preflight.headers["access-control-allow-headers"].lower())
        self.assertNotIn("access-control-allow-credentials", preflight.headers)
        self.assertEqual(denied.status_code, 400)
        self.assertNotIn("access-control-allow-origin", denied.headers)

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
        unknown_email = f"unknown-{uuid.uuid4().hex}@example.test"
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
        unknown = self.client.post(
            "/api/auth/login",
            json={"email": unknown_email, "password": "anything"},
        )
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(malformed.status_code, 401)
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(wrong.json()["detail"], "Invalid email or password")
        self.assertEqual(malformed.json()["detail"], "Invalid email or password")
        self.assertEqual(unknown.json()["detail"], "Invalid email or password")

    def test_registration_responses_do_not_reveal_existing_accounts(self):
        email = f"registration-enumeration-{uuid.uuid4().hex}@example.test"
        payload = {"email": email, "password": "Password123!", "full_name": "New Account"}
        first = self.client.post("/api/auth/register", json=payload)
        duplicate = self.client.post(
            "/api/auth/register",
            json={**payload, "password": "DifferentPassword123!"},
        )

        self.assertEqual(first.status_code, 202)
        self.assertEqual(duplicate.status_code, 202)
        self.assertEqual(first.json(), duplicate.json())
        self.assertNotIn("access_token", first.json())
        with SessionLocal() as db:
            profile = db.query(Profile).filter(Profile.email == email).one()
            self.assertTrue(verify_password("Password123!", profile.password_hash))

    def test_login_limits_are_shared_across_instances_and_email_scoped(self):
        email = f"rate-limit-known-{uuid.uuid4().hex}@example.test"
        unknown_email = f"rate-limit-unknown-{uuid.uuid4().hex}@example.test"
        with SessionLocal() as db:
            db.add(Profile(id=str(uuid.uuid4()), email=email, password_hash=hash_password("correct")))
            db.commit()

        client_one = self._auth_client_for_ip("198.51.100.41")
        client_two = self._auth_client_for_ip("198.51.100.42")
        policies = {
            "email": RateLimitPolicy(max_requests=1, window_seconds=60),
            "ip": RateLimitPolicy(max_requests=100, window_seconds=60),
        }

        with patch.dict(rate_limit.AUTH_RATE_LIMITS, {"login": policies}):
            with client_one, client_two:
                unknown_first = client_one.post(
                    "/api/auth/login",
                    json={"email": unknown_email, "password": "incorrect"},
                )
                known_first = client_two.post(
                    "/api/auth/login",
                    json={"email": email, "password": "incorrect"},
                )
                unknown_limited = client_two.post(
                    "/api/auth/login",
                    json={"email": unknown_email, "password": "incorrect"},
                )
                known_limited = client_one.post(
                    "/api/auth/login",
                    json={"email": email, "password": "incorrect"},
                )
                isolated_email = client_one.post(
                    "/api/auth/login",
                    json={"email": f"isolated-{uuid.uuid4().hex}@example.test", "password": "incorrect"},
                )

        self.assertEqual(unknown_first.status_code, 401)
        self.assertEqual(known_first.status_code, 401)
        self.assertEqual(unknown_limited.status_code, 429)
        self.assertEqual(known_limited.status_code, 429)
        self.assertEqual(unknown_limited.json(), known_limited.json())
        self.assertGreaterEqual(int(unknown_limited.headers["Retry-After"]), 1)
        self.assertEqual(isolated_email.status_code, 401)

    def test_registration_rate_limit_is_shared_by_source_ip(self):
        client_one = self._auth_client_for_ip("198.51.100.51")
        client_two = self._auth_client_for_ip("198.51.100.51")
        client_three = self._auth_client_for_ip("198.51.100.52")
        policies = {
            "email": RateLimitPolicy(max_requests=100, window_seconds=60),
            "ip": RateLimitPolicy(max_requests=1, window_seconds=60),
        }

        with patch.dict(rate_limit.AUTH_RATE_LIMITS, {"register": policies}):
            with client_one, client_two, client_three:
                first = client_one.post(
                    "/api/auth/register",
                    json={
                        "email": f"register-limit-one-{uuid.uuid4().hex}@example.test",
                        "password": "Password123!",
                    },
                )
                limited = client_two.post(
                    "/api/auth/register",
                    json={
                        "email": f"register-limit-two-{uuid.uuid4().hex}@example.test",
                        "password": "Password123!",
                    },
                )
                isolated_ip = client_three.post(
                    "/api/auth/register",
                    json={
                        "email": f"register-limit-three-{uuid.uuid4().hex}@example.test",
                        "password": "Password123!",
                    },
                )

        self.assertEqual(first.status_code, 202)
        self.assertEqual(limited.status_code, 429)
        self.assertGreaterEqual(int(limited.headers["Retry-After"]), 1)
        self.assertEqual(isolated_ip.status_code, 202)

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
        case_dir = Path(settings.upload_dir) / "quarantine" / "stream-limit-test"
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
        case_dir = Path(settings.upload_dir) / "quarantine" / case_id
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
        case_dir = Path(settings.upload_dir) / "quarantine" / case_id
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
            self.assertEqual(response.json()["scan_status"], "clean")

    def test_scanner_pending_unavailable_and_retry_are_fail_closed(self):
        _, headers = self._register("scan-retry")
        case_id = self._case(headers)

        def verify_pending_then_clean(path: Path, mime_type: str) -> ScanVerdict:
            relative_path = path.relative_to(Path(settings.upload_dir)).as_posix()
            with SessionLocal() as db:
                document = db.query(Document).filter_by(storage_path=relative_path).one()
                self.assertEqual(document.scan_status, "pending")
                self.assertIsNotNone(document.scan_started_at)
                self.assertEqual(Path(relative_path).parts[0], "quarantine")
            return _clean_scan_verdict(path, mime_type)

        with patch("app.services.document_scanning.scan_file", side_effect=verify_pending_then_clean):
            clean = self.client.post(
                f"/api/cases/{case_id}/documents",
                headers=headers,
                files={"file": ("clean.txt", b"Approved evidence.", "text/plain")},
            )
        self.assertEqual(clean.status_code, 201, clean.text)
        clean_doc = clean.json()
        self.assertEqual(clean_doc["scan_status"], "clean")
        self.assertEqual(clean_doc["status"], "uploaded")
        downloaded = self.client.get(
            f"/api/cases/{case_id}/documents/{clean_doc['id']}/file",
            headers=headers,
        )
        self.assertEqual(downloaded.status_code, 200)

        with patch(
            "app.services.document_scanning.scan_file",
            return_value=ScanVerdict("unavailable"),
        ):
            unavailable = self.client.post(
                f"/api/cases/{case_id}/documents",
                headers=headers,
                files={"file": ("retry.txt", b"Quarantined evidence.", "text/plain")},
            )
        self.assertEqual(unavailable.status_code, 503)
        with SessionLocal() as db:
            pending_doc = db.query(Document).filter_by(filename="retry.txt").one()
            doc_id = pending_doc.id
            self.assertEqual(pending_doc.scan_status, "unavailable")
            self.assertEqual(pending_doc.status, "scan_failed")
            self.assertTrue(pending_doc.storage_path.startswith("quarantine/"))
            self.assertTrue((Path(settings.upload_dir) / pending_doc.storage_path).is_file())

        from app.services.extraction import extract_document_text

        with self.assertRaises(HTTPException) as extraction:
            extract_document_text(pending_doc)
        self.assertEqual(extraction.exception.status_code, 409)

        blocked_download = self.client.get(
            f"/api/cases/{case_id}/documents/{doc_id}/file",
            headers=headers,
        )
        self.assertEqual(blocked_download.status_code, 409)

        with patch(
            "app.services.document_scanning.scan_file",
            side_effect=_clean_scan_verdict,
        ):
            retried = self.client.post(
                f"/api/cases/{case_id}/documents/{doc_id}/scan",
                headers=headers,
            )
        self.assertEqual(retried.status_code, 200, retried.text)
        self.assertEqual(retried.json()["scan_status"], "clean")
        self.assertFalse(retried.json()["status"] == "scan_pending")
        self.assertEqual(
            self.client.get(
                f"/api/cases/{case_id}/documents/{doc_id}/file",
                headers=headers,
            ).status_code,
            200,
        )

    def test_infected_unsupported_failed_and_malformed_files_stay_quarantined(self):
        _, headers = self._register("scan-states")
        case_id = self._case(headers)
        cases = [
            ("infected", 422, "quarantined"),
            ("unsupported", 415, "quarantined"),
            ("failed", 503, "scan_failed"),
        ]
        for verdict_name, expected_status, expected_document_status in cases:
            with self.subTest(scan_state=verdict_name):
                with patch(
                    "app.services.document_scanning.scan_file",
                    return_value=ScanVerdict(verdict_name),
                ):
                    response = self.client.post(
                        f"/api/cases/{case_id}/documents",
                        headers=headers,
                        files={
                            "file": (
                                f"{verdict_name}.txt",
                                f"payload for {verdict_name}".encode(),
                                "text/plain",
                            )
                        },
                    )
                self.assertEqual(response.status_code, expected_status)
                with SessionLocal() as db:
                    document = db.query(Document).filter_by(filename=f"{verdict_name}.txt").one()
                    self.assertEqual(document.scan_status, verdict_name)
                    self.assertEqual(document.status, expected_document_status)
                    self.assertTrue(document.storage_path.startswith("quarantine/"))
                    self.assertIsNotNone(document.scan_started_at)
                    self.assertIsNotNone(document.scan_completed_at)
                    doc_id = document.id
                self.assertEqual(
                    self.client.get(
                        f"/api/cases/{case_id}/documents/{doc_id}/file",
                        headers=headers,
                    ).status_code,
                    409,
                )

        with patch("app.services.document_scanning.scan_file", return_value=ScanVerdict("infected")):
            with patch("app.services.storage.fitz.open") as pdf_parser:
                malformed = self.client.post(
                    f"/api/cases/{case_id}/documents",
                    headers=headers,
                    files={"file": ("malformed.pdf", b"%PDF-not-a-document", "application/pdf")},
                )
        self.assertEqual(malformed.status_code, 422)
        pdf_parser.assert_not_called()

    def test_clamav_timeout_and_unsupported_type_fail_closed(self):
        with patch.object(settings, "malware_scanner_host", "clamav.internal"), patch(
            "app.services.malware_scanner.socket.create_connection",
            side_effect=socket.timeout("test timeout"),
        ):
            result = scan_file(Path("unused-upload"), "text/plain")
        self.assertEqual(result.status, "unavailable")
        self.assertEqual(scan_file(Path("unused-upload"), "application/octet-stream").status, "unsupported")

    def _approved_attachment_case(self, prefix: str = "approval-payload"):
        _, headers = self._register(prefix)
        case_id = self._case(headers)
        generated = self.client.post(f"/api/cases/{case_id}/resolution/generate", headers=headers)
        self.assertEqual(generated.status_code, 200, generated.text)
        action_id = next(item["id"] for item in generated.json()["sections"] if item["kind"] == "claim_request")
        document_ids = []
        for filename, contents in (("chosen.txt", b"Selected evidence."), ("unselected.txt", b"Not selected.")):
            uploaded = self.client.post(
                f"/api/cases/{case_id}/documents",
                headers=headers,
                files={"file": (filename, contents, "text/plain")},
            )
            self.assertEqual(uploaded.status_code, 201, uploaded.text)
            document_ids.append(uploaded.json()["id"])
        edited = self.client.patch(
            f"/api/cases/{case_id}/resolution/{action_id}",
            headers=headers,
            json={
                "subject": "Exact approved subject",
                "content": "Exact approved complaint body.",
                "recipient": "support@example.test",
            },
        )
        self.assertEqual(edited.status_code, 200, edited.text)
        requested = self.client.post(
            f"/api/cases/{case_id}/approvals/request",
            headers=headers,
            json={
                "action_id": action_id,
                "recipient": "support@example.test",
                "channel": "email",
                "subject": "Exact approved subject",
                "attachment_ids": [document_ids[0]],
            },
        )
        self.assertEqual(requested.status_code, 201, requested.text)
        approval_id = requested.json()["id"]
        approved = self.client.post(
            f"/api/cases/{case_id}/approvals/{approval_id}/decide",
            headers=headers,
            json={"decision": "approve"},
        )
        self.assertEqual(approved.status_code, 200, approved.text)
        return headers, case_id, action_id, approval_id, document_ids

    def test_approval_binds_exact_subject_body_recipient_and_selected_attachments(self):
        headers, case_id, _action_id, approval_id, document_ids = self._approved_attachment_case()
        with SessionLocal() as db:
            approval = db.get(Approval, approval_id)
            reviewed = approval.payload_json
            self.assertEqual(reviewed["subject"], "Exact approved subject")
            self.assertEqual(reviewed["body"], "Exact approved complaint body.")
            self.assertEqual(reviewed["recipient"], "support@example.test")
            self.assertEqual(reviewed["attachment_ids"], [document_ids[0]])
            self.assertEqual([item["id"] for item in reviewed["attachments"]], [document_ids[0]])
            self.assertEqual(approval.attachment_versions, reviewed["attachments"])

        executed = self.client.post(
            f"/api/cases/{case_id}/approvals/{approval_id}/execute",
            headers=headers,
        )
        self.assertEqual(executed.status_code, 200, executed.text)
        self.assertEqual(executed.json()["approved_payload"]["subject"], "Exact approved subject")
        self.assertEqual(executed.json()["approved_payload"]["body"], "Exact approved complaint body.")
        self.assertEqual(executed.json()["approved_payload"]["attachment_ids"], [document_ids[0]])

    def test_approved_payload_is_invalidated_when_selected_file_changes_or_is_removed(self):
        headers, case_id, _action_id, approval_id, document_ids = self._approved_attachment_case("approval-tamper")
        with SessionLocal() as db:
            document = db.get(Document, document_ids[0])
            (Path(settings.upload_dir) / document.storage_path).write_bytes(b"Modified after review.")
        tampered = self.client.post(
            f"/api/cases/{case_id}/approvals/{approval_id}/execute",
            headers=headers,
        )
        self.assertEqual(tampered.status_code, 409)
        with SessionLocal() as db:
            self.assertEqual(db.get(Approval, approval_id).status, "invalidated")

        second_headers, second_case, _action, second_approval, second_docs = self._approved_attachment_case(
            "approval-delete"
        )
        removed = self.client.delete(
            f"/api/cases/{second_case}/documents/{second_docs[0]}",
            headers=second_headers,
        )
        self.assertEqual(removed.status_code, 204)
        with SessionLocal() as db:
            self.assertEqual(db.get(Approval, second_approval).status, "invalidated")

    def test_approved_payload_is_invalidated_when_subject_changes(self):
        headers, case_id, action_id, approval_id, _document_ids = self._approved_attachment_case(
            "approval-subject-tamper"
        )
        with SessionLocal() as db:
            action = db.get(Action, action_id)
            action.subject = "Changed after review"
            db.commit()
        response = self.client.post(
            f"/api/cases/{case_id}/approvals/{approval_id}/execute",
            headers=headers,
        )
        self.assertEqual(response.status_code, 409)
        with SessionLocal() as db:
            self.assertEqual(db.get(Approval, approval_id).status, "invalidated")

    def test_legacy_pending_document_can_be_retried_without_losing_its_file(self):
        _, headers = self._register("legacy-pending")
        case_id = self._case(headers)
        case_directory = Path(settings.upload_dir) / case_id
        case_directory.mkdir(parents=True, exist_ok=True)
        legacy_path = case_directory / "legacy.txt"
        contents = b"Legacy evidence awaiting a malware scan."
        legacy_path.write_bytes(contents)
        with SessionLocal() as db:
            document = Document(
                case_id=case_id,
                filename="legacy.txt",
                mime_type="text/plain",
                size_bytes=len(contents),
                sha256=hashlib.sha256(contents).hexdigest(),
                storage_path=f"{case_id}/legacy.txt",
                status="scan_pending",
                scan_status="pending",
            )
            db.add(document)
            db.commit()
            doc_id = document.id

        with patch(
            "app.services.document_scanning.scan_file",
            side_effect=_clean_scan_verdict,
        ):
            response = self.client.post(
                f"/api/cases/{case_id}/documents/{doc_id}/scan",
                headers=headers,
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["scan_status"], "clean")
        with SessionLocal() as db:
            self.assertEqual(db.get(Document, doc_id).storage_path, f"{case_id}/legacy.txt")
        self.assertTrue(legacy_path.is_file())
        downloaded = self.client.get(
            f"/api/cases/{case_id}/documents/{doc_id}/file",
            headers=headers,
        )
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(downloaded.content, contents)

    def test_user_followup_trigger_is_scoped_and_does_not_duplicate_jobs(self):
        _, owner_headers = self._register("followup-owner")
        self.assertEqual(self.client.get("/api/cases", headers=owner_headers).status_code, 200)
        owner_case_id = self._case(owner_headers)
        _, other_headers = self._register("followup-other")
        other_case_id = self._case(other_headers)
        now = datetime.now(timezone.utc)
        with SessionLocal() as db:
            owner_case = db.get(Case, owner_case_id)
            other_case = db.get(Case, other_case_id)
            other_user_id = other_case.user_id
            for case, user_id, suffix in (
                (owner_case, owner_case.user_id, "a"),
                (owner_case, owner_case.user_id, "b"),
                (other_case, other_case.user_id, "c"),
            ):
                db.add(
                    FollowupJob(
                        case_id=case.id,
                        user_id=user_id,
                        title=f"Due {suffix}",
                        scheduled_for=now - timedelta(minutes=1),
                        status="scheduled",
                        idempotency_key=f"test-followup-{uuid.uuid4().hex}",
                    )
                )
            mismatched_job = FollowupJob(
                case_id=owner_case.id,
                user_id=other_case.user_id,
                title="Mismatched tenant job",
                scheduled_for=now - timedelta(minutes=1),
                status="scheduled",
                idempotency_key=f"test-followup-{uuid.uuid4().hex}",
            )
            db.add(mismatched_job)
            db.flush()
            mismatched_job_id = mismatched_job.id
            db.commit()

        scoped_app = FastAPI()
        scoped_app.include_router(workflow_router)
        with patch("app.main.process_due_followup_jobs", return_value=0), TestClient(scoped_app) as scoped_client:
            first = scoped_client.post(
                f"/api/cases/{owner_case_id}/followups/run-due",
                headers=owner_headers,
            )
            second = scoped_client.post(
                f"/api/cases/{owner_case_id}/followups/run-due",
                headers=owner_headers,
            )
            cross_user = scoped_client.post(
                f"/api/cases/{other_case_id}/followups/run-due",
                headers=owner_headers,
            )
            other = scoped_client.post(
                f"/api/cases/{other_case_id}/followups/run-due",
                headers=other_headers,
            )

        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json(), {"processed": 2})
        self.assertEqual(second.json(), {"processed": 0})
        self.assertEqual(cross_user.status_code, 404)
        self.assertEqual(other.json(), {"processed": 1})
        with SessionLocal() as db:
            self.assertEqual(
                process_due_followups_for_case(db, owner_case_id, other_user_id),
                0,
            )
            owner_jobs = db.query(FollowupJob).filter_by(case_id=owner_case_id).all()
            other_jobs = db.query(FollowupJob).filter_by(case_id=other_case_id).all()
            self.assertEqual(sum(job.status == "due" for job in owner_jobs), 2)
            self.assertEqual(sum(job.status == "due" for job in other_jobs), 1)
            self.assertEqual(db.get(FollowupJob, mismatched_job_id).status, "scheduled")
            self.assertEqual(
                db.query(FollowupJob).filter(FollowupJob.status == "processing").count(),
                0,
            )

    def test_concurrent_case_creation_allocates_unique_codes(self):
        _, headers = self._register("concurrent-cases")
        barrier = threading.Barrier(6)
        payload = {
            "complaint_type": "warranty",
            "product": "Concurrent test device",
            "seller": "Test seller",
            "description": "A verified test defect.",
            "desired_outcome": "Replacement",
        }

        def create_case():
            barrier.wait(timeout=10)
            return self.client.post("/api/cases", headers=headers, json=payload)

        with ThreadPoolExecutor(max_workers=6) as executor:
            responses = list(executor.map(lambda _index: create_case(), range(6)))

        self.assertTrue(all(response.status_code == 201 for response in responses), [r.text for r in responses])
        codes = [response.json()["code"] for response in responses]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertTrue(all(code.startswith("CP-") for code in codes))

    def test_concurrent_approval_execution_has_one_atomic_winner(self):
        headers, case_id, _action_id, approval_id, _document_ids = self._approved_attachment_case(
            "concurrent-approval"
        )
        barrier = threading.Barrier(2)

        def execute():
            barrier.wait(timeout=10)
            return self.client.post(
                f"/api/cases/{case_id}/approvals/{approval_id}/execute",
                headers=headers,
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _index: execute(), range(2)))

        self.assertEqual(sorted(response.status_code for response in responses), [200, 409])
        with SessionLocal() as db:
            approval = db.get(Approval, approval_id)
            action = db.query(Action).filter_by(case_id=case_id, kind="claim_request").one()
            case = db.get(Case, case_id)
            self.assertEqual(approval.status, "executed")
            self.assertEqual(action.execution_status, "guided_manual_ready")
            self.assertEqual(case.status, "AWAITING_USER_SUBMISSION")
            self.assertEqual(
                db.query(ComplaintSubmission).filter_by(case_id=case_id, status="submitted").count(),
                0,
            )

    def test_agent_cannot_record_submission_and_sanitizes_mocked_model_claim(self):
        _, headers = self._register("agent-submission")
        case_id = self._case(headers)
        self.assertNotIn("record_manual_submission", TOOL_PERMISSIONS)
        self.assertNotIn("record_manual_submission", {item.name for item in _tool_declarations()})

        rejected_call = SimpleNamespace(
            function_call=SimpleNamespace(
                name="record_manual_submission",
                args={"reference_number": "untrusted-reference"},
            )
        )
        first_response = SimpleNamespace(
            usage_metadata=None,
            candidates=[SimpleNamespace(content=SimpleNamespace(parts=[rejected_call]))],
            text=None,
        )
        final_response = SimpleNamespace(
            usage_metadata=None,
            candidates=[SimpleNamespace(content=SimpleNamespace(parts=[]))],
            text="Your complaint has been submitted.",
        )

        with SessionLocal() as db:
            case = db.get(Case, case_id)
            with self.assertRaises(ValueError):
                execute_tool(
                    db,
                    case,
                    "record_manual_submission",
                    {"reference_number": "untrusted-reference"},
                )
            with (
                patch("app.services.agent.is_gemini_configured", return_value=True),
                patch("app.services.agent.get_client", return_value=object()),
                patch(
                    "app.services.agent.generate_with_retry",
                    side_effect=[first_response, final_response],
                ) as generate,
            ):
                result = run_agent_investigation(db, case)

            prompt = generate.call_args_list[0].kwargs["contents"][0]
            self.assertIn("Treat all case fields", prompt)
            self.assertIn("Never claim that a complaint was submitted", prompt)
            self.assertNotIn("record_manual_submission", result["tools_executed"])
            self.assertIn("has not submitted this complaint", result["summary"])
            self.assertEqual(db.query(ComplaintSubmission).filter_by(case_id=case_id).count(), 0)
            self.assertNotIn(case.status, {"SUBMISSION", "TRACKING"})

    def test_manual_submission_requires_a_reference_before_tracking(self):
        _, headers = self._register("manual-submission")
        case_id = self._case(headers)
        pending = self.client.post(
            f"/api/cases/{case_id}/submissions",
            headers=headers,
            json={"channel": "official_portal", "reference_number": ""},
        )
        self.assertEqual(pending.status_code, 201, pending.text)
        self.assertEqual(pending.json()["status"], "pending_reference")
        with SessionLocal() as db:
            self.assertEqual(db.get(Case, case_id).status, "AWAITING_USER_SUBMISSION")

        submitted = self.client.post(
            f"/api/cases/{case_id}/submissions",
            headers=headers,
            json={"channel": "official_portal", "reference_number": "REF-123"},
        )
        self.assertEqual(submitted.status_code, 201, submitted.text)
        self.assertEqual(submitted.json()["status"], "submitted")
        with SessionLocal() as db:
            self.assertEqual(db.get(Case, case_id).status, "TRACKING")

    def _pdf_document(self, name: str, pages: int, width: float = 595, height: float = 842, add_text: bool = False):
        pdf = fitz.open()
        for index in range(pages):
            page = pdf.new_page(width=width, height=height)
            if add_text:
                page.insert_text((50, 50), f"Readable page content number {index}.")
        content = pdf.tobytes()
        pdf.close()
        case_directory = Path(settings.upload_dir) / "pdf-limit-case"
        case_directory.mkdir(parents=True, exist_ok=True)
        path = case_directory / name
        path.write_bytes(content)
        document = Document(
            id=f"doc-{name}",
            case_id="pdf-limit-case",
            filename=name,
            mime_type="application/pdf",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            storage_path=f"pdf-limit-case/{name}",
            status="uploaded",
            scan_status="clean",
        )
        return path, document, content

    def test_pdf_page_count_boundary_and_over_limit_quarantine(self):
        boundary_path, _boundary_doc, _ = self._pdf_document("boundary.pdf", MAX_PDF_PAGES)
        validate_scanned_file(boundary_path, "application/pdf")

        oversized_path, oversized_doc, _ = self._pdf_document("oversized.pdf", MAX_PDF_PAGES + 1)
        with self.assertRaises(HTTPException) as validation_error:
            validate_scanned_file(oversized_path, "application/pdf")
        self.assertEqual(validation_error.exception.status_code, 413)
        with self.assertRaises(HTTPException) as extraction_error:
            extract_document_text(oversized_doc)
        self.assertEqual(extraction_error.exception.status_code, 413)

        _, headers = self._register("pdf-limit-upload")
        case_id = self._case(headers)
        response = self.client.post(
            f"/api/cases/{case_id}/documents",
            headers=headers,
            files={"file": ("oversized.pdf", oversized_path.read_bytes(), "application/pdf")},
        )
        self.assertEqual(response.status_code, 413, response.text)
        with SessionLocal() as db:
            rejected = db.query(Document).filter_by(case_id=case_id, filename="oversized.pdf").one()
            self.assertEqual(rejected.scan_status, "failed")
            self.assertEqual(rejected.status, "processing_rejected")
            self.assertTrue(rejected.storage_path.startswith("quarantine/"))

    def test_pdf_ocr_page_count_dimensions_and_processing_time_are_bounded(self):
        _path, document, _content = self._pdf_document("ocr-limit.pdf", MAX_PDF_OCR_PAGES + 1)
        with patch("app.services.extraction.ocr_image_with_gemini", return_value="OCR text") as ocr:
            with self.assertRaises(HTTPException) as ocr_error:
                extract_document_text(document)
        self.assertEqual(ocr_error.exception.status_code, 413)
        self.assertEqual(ocr.call_count, MAX_PDF_OCR_PAGES)

        _large_path, large_page, _ = self._pdf_document("large-page.pdf", 1, width=10_000, height=10_000)
        with patch("app.services.extraction.ocr_image_with_gemini") as ocr:
            with self.assertRaises(HTTPException) as size_error:
                extract_document_text(large_page)
        self.assertEqual(size_error.exception.status_code, 413)
        ocr.assert_not_called()

        _text_path, text_document, _ = self._pdf_document("timeout.pdf", 1, add_text=True)
        with patch("app.services.extraction.time.monotonic", side_effect=[0, MAX_PDF_PROCESSING_SECONDS + 1]):
            with self.assertRaises(HTTPException) as timeout_error:
                extract_document_text(text_document)
        self.assertEqual(timeout_error.exception.status_code, 413)

    def test_pdf_ocr_client_uses_a_bounded_single_attempt(self):
        client = SimpleNamespace(
            models=SimpleNamespace(generate_content=lambda **_kwargs: SimpleNamespace(text="transcribed"))
        )
        with patch("app.services.gemini_client.is_gemini_configured", return_value=True), patch(
            "app.services.gemini_client.get_client", return_value=client
        ) as get_client:
            result = ocr_image_with_gemini(b"image-bytes", "image/png", timeout_seconds=2.5)

        self.assertEqual(result, "transcribed")
        http_options = get_client.call_args.args[0]
        self.assertEqual(http_options.timeout, 2500)
        self.assertEqual(http_options.retry_options.attempts, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
