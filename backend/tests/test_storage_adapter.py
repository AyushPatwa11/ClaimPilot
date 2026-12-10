import asyncio
import hashlib
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(__file__))

from test_support import configure_test_database

configure_test_database()

from fastapi import HTTPException

from app.config import settings
from app.models import Document
from app.services.storage import (
    delete_stored_file,
    materialize_storage_path,
    open_clean_document_path,
    promote_quarantined_file,
    save_upload,
    staged_delete,
)


class _MemoryUpload:
    filename = "evidence.txt"
    content_type = "text/plain"

    def __init__(self, content: bytes):
        self.content = content
        self.position = 0

    async def read(self, size: int = -1) -> bytes:
        if size < 0:
            raise AssertionError("Upload reads must be bounded.")
        chunk = self.content[self.position : self.position + size]
        self.position += len(chunk)
        return chunk


class _StorageHandler(BaseHTTPRequestHandler):
    objects: dict[str, bytes] = {}
    fail_next_upload = False
    fail_next_delete = False

    def log_message(self, _format: str, *_args) -> None:
        return

    def _send(self, status: int, content: bytes = b"") -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        if content:
            self.wfile.write(content)

    def _check_auth(self) -> bool:
        if (
            self.headers.get("apikey") == "test-service-key"
            and self.headers.get("Authorization") == "Bearer test-service-key"
        ):
            return True
        self._send(401)
        return False

    def _key(self) -> str:
        path = unquote(self.path.split("?", 1)[0])
        prefix = "/storage/v1/object/claimpilot-test/"
        return path[len(prefix) :] if path.startswith(prefix) else ""

    def do_POST(self) -> None:
        if not self._check_auth():
            return
        if self.path == "/storage/v1/object/move":
            payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
            source = payload["sourceKey"]
            destination = payload["destinationKey"]
            if source not in self.objects:
                self._send(404)
                return
            self.objects[destination] = self.objects.pop(source)
            self._send(200, b"{}")
            return
        key = self._key()
        if not key:
            self._send(404)
            return
        if self.fail_next_upload:
            type(self).fail_next_upload = False
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self._send(500)
            return
        self.objects[key] = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self._send(200, b"{}")

    def do_GET(self) -> None:
        if not self._check_auth():
            return
        content = self.objects.get(self._key())
        if content is None:
            self._send(404)
            return
        self._send(200, content)

    def do_DELETE(self) -> None:
        if not self._check_auth():
            return
        payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        if self.fail_next_delete:
            type(self).fail_next_delete = False
            self._send(503)
            return
        for prefix in payload.get("prefixes", []):
            for key in list(self.objects):
                if key == prefix or key.startswith(f"{prefix}/"):
                    del self.objects[key]
        self._send(200, b"{}")


class TestSupabaseStorageAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _StorageHandler)
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.server_thread.join(timeout=5)

    def setUp(self):
        _StorageHandler.objects = {}
        _StorageHandler.fail_next_upload = False
        _StorageHandler.fail_next_delete = False
        self.original = {
            "storage_backend": settings.storage_backend,
            "supabase_url": settings.supabase_url,
            "supabase_service_key": settings.supabase_service_key,
            "supabase_bucket": settings.supabase_bucket,
            "storage_request_timeout_seconds": settings.storage_request_timeout_seconds,
            "max_upload_bytes": settings.max_upload_bytes,
            "app_env": settings.app_env,
        }
        settings.storage_backend = "supabase"
        settings.supabase_url = f"http://127.0.0.1:{self.server.server_port}"
        settings.supabase_service_key = "test-service-key"
        settings.supabase_bucket = "claimpilot-test"
        settings.storage_request_timeout_seconds = 3
        settings.max_upload_bytes = 1024 * 1024
        settings.app_env = "development"

    def tearDown(self):
        for name, value in self.original.items():
            setattr(settings, name, value)

    def test_quarantine_promote_retrieve_and_staged_delete_recovery(self):
        content = b"private evidence"
        storage_path, mime_type, size_bytes, digest = asyncio.run(
            save_upload("test-case", _MemoryUpload(content))
        )
        self.assertTrue(storage_path.startswith("quarantine/test-case/"))
        self.assertEqual(mime_type, "text/plain")
        self.assertEqual(size_bytes, len(content))
        self.assertEqual(digest, hashlib.sha256(content).hexdigest())

        with materialize_storage_path(storage_path, size_bytes) as path:
            self.assertEqual(path.read_bytes(), content)

        clean_path = promote_quarantined_file(storage_path, "test-case")
        self.assertTrue(clean_path.startswith("clean/test-case/"))
        document = Document(
            id="doc-test",
            case_id="test-case",
            filename="evidence.txt",
            mime_type=mime_type,
            size_bytes=size_bytes,
            sha256=digest,
            storage_path=clean_path,
            status="uploaded",
            scan_status="clean",
        )
        with open_clean_document_path(document) as path:
            self.assertEqual(path.read_bytes(), content)

        with self.assertRaises(RuntimeError):
            with staged_delete(clean_path):
                raise RuntimeError("simulate database rollback")
        self.assertIn(clean_path, _StorageHandler.objects)

        with staged_delete(clean_path):
            pass
        self.assertNotIn(clean_path, _StorageHandler.objects)

    def test_remote_upload_failure_is_not_accepted_and_cleans_up_object(self):
        _StorageHandler.fail_next_upload = True
        with self.assertRaises(HTTPException) as error:
            asyncio.run(save_upload("test-case", _MemoryUpload(b"valid text")))
        self.assertEqual(error.exception.status_code, 503)
        self.assertEqual(_StorageHandler.objects, {})

    def test_remote_storage_errors_do_not_expose_credentials(self):
        _StorageHandler.fail_next_delete = True
        with self.assertRaises(HTTPException) as error:
            delete_stored_file("clean/test-case/missing.txt")
        self.assertEqual(error.exception.status_code, 503)
        self.assertNotIn("test-service-key", error.exception.detail)


if __name__ == "__main__":
    unittest.main()
