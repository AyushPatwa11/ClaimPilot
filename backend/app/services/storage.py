import codecs
import hashlib
import http.client
import json
import logging
import os
import re
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Iterator
from urllib.parse import quote, urlsplit

import fitz
from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

from ..config import settings
from ..models import Document
from .document_limits import MAX_PDF_PAGES

CHUNK_SIZE = 64 * 1024
MAX_RESPONSE_BYTES = 4096
MIME_BY_EXTENSION = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".txt": "text/plain",
}

IMAGE_FORMAT_BY_EXTENSION = {
    ".png": ("image/png", "PNG"),
    ".jpg": ("image/jpeg", "JPEG"),
    ".jpeg": ("image/jpeg", "JPEG"),
    ".webp": ("image/webp", "WEBP"),
}

DOC_TYPES = {
    "invoice",
    "warranty_policy",
    "service_report",
    "chat_log",
    "photo",
    "other",
}

log = logging.getLogger("claimpilot.storage")


class StorageBackendError(RuntimeError):
    pass


def sanitize_filename(name: str) -> str:
    base = Path(name or "document").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned[:120] or "document"


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return path != root
    except ValueError:
        return False


def _safe_case_id(case_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", case_id):
        raise HTTPException(status_code=400, detail="Invalid storage path.")
    return case_id


def _case_directory(case_id: str, quarantined: bool = False) -> tuple[Path, Path, bool]:
    root = Path(settings.upload_dir).resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if quarantined:
        base = root / "quarantine"
        base.mkdir(mode=0o700, exist_ok=True)
    else:
        base = root
    case_dir = (base / _safe_case_id(case_id)).resolve()
    if not _is_within(case_dir, root):
        raise HTTPException(status_code=400, detail="Invalid storage path.")
    created = not case_dir.exists()
    case_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    return root, case_dir, created


def _validate_signature(extension: str, prefix: bytes) -> None:
    if extension == ".pdf":
        if not prefix.startswith(b"%PDF-"):
            raise HTTPException(status_code=400, detail="Invalid PDF file.")
        return

    image_info = IMAGE_FORMAT_BY_EXTENSION.get(extension)
    if image_info:
        expected_mime, _ = image_info
        if expected_mime == "image/png" and not prefix.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(status_code=400, detail="Invalid PNG file.")
        if expected_mime == "image/jpeg" and not prefix.startswith(b"\xff\xd8\xff"):
            raise HTTPException(status_code=400, detail="Invalid JPEG file.")
        if expected_mime == "image/webp" and not (
            prefix.startswith(b"RIFF") and prefix[8:12] == b"WEBP"
        ):
            raise HTTPException(status_code=400, detail="Invalid WebP file.")
        return

    if extension == ".txt":
        return

    raise HTTPException(status_code=400, detail="Unsupported file type.")


def validate_scanned_file(path: Path, mime_type: str) -> None:
    """Run format parsers only after an antivirus clean verdict."""
    if mime_type == "application/pdf":
        try:
            with fitz.open(str(path)) as document:
                if not document.is_pdf or document.needs_pass or document.page_count < 1:
                    raise HTTPException(status_code=400, detail="Invalid PDF file.")
                if document.page_count > MAX_PDF_PAGES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"PDF exceeds the {MAX_PDF_PAGES}-page processing limit.",
                    )
        except (fitz.FileDataError, RuntimeError, ValueError, OSError) as exc:
            raise HTTPException(status_code=400, detail="Invalid PDF file.") from exc
        return

    expected_format = next(
        (image_format for mime, image_format in IMAGE_FORMAT_BY_EXTENSION.values() if mime == mime_type),
        None,
    )
    if expected_format:
        try:
            with Image.open(path) as image:
                if image.format != expected_format or image.width * image.height > 40_000_000:
                    raise HTTPException(status_code=400, detail=f"Invalid {expected_format} file.")
                image.verify()
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"Invalid {expected_format} file.") from exc


def _storage_key(storage_path: str) -> str:
    if (
        not storage_path
        or "\\" in storage_path
        or "\x00" in storage_path
        or storage_path.startswith("/")
        or re.match(r"^[A-Za-z]:", storage_path)
    ):
        raise HTTPException(status_code=400, detail="Invalid storage path.")
    parts = storage_path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise HTTPException(status_code=400, detail="Invalid storage path.")
    if parts[0] not in {"quarantine", "clean"} or len(parts) < 3:
        raise HTTPException(
            status_code=409,
            detail="Legacy filesystem documents require a separately verified storage migration.",
        )
    return PurePosixPath(*parts).as_posix()


def _supabase_connection() -> tuple[http.client.HTTPConnection, str]:
    parsed = urlsplit(settings.supabase_url.strip())
    if (
        parsed.scheme not in {"https", "http"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise StorageBackendError("Supabase object storage is not configured correctly.")
    if parsed.scheme != "https" and settings.app_env.strip().lower() == "production":
        raise StorageBackendError("Production object storage requires HTTPS.")
    connection_type = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    try:
        connection = connection_type(
            parsed.hostname,
            parsed.port,
            timeout=settings.storage_request_timeout_seconds,
        )
    except (OSError, ValueError) as exc:
        raise StorageBackendError("Could not connect to object storage.") from exc
    base_path = parsed.path.rstrip("/")
    return connection, f"{base_path}/storage/v1/"


def _storage_request(
    method: str,
    endpoint: str,
    *,
    source_path: Path | None = None,
    body: bytes | None = None,
    content_type: str | None = None,
    extra_headers: dict[str, str] | None = None,
    download_path: Path | None = None,
    expected_size: int | None = None,
) -> None:
    connection, base_path = _supabase_connection()
    request_path = base_path + endpoint.lstrip("/")
    headers = {
        "apikey": settings.supabase_service_key,
        "Authorization": f"Bearer {settings.supabase_service_key}",
    }
    if content_type:
        headers["Content-Type"] = content_type
    if extra_headers:
        headers.update(extra_headers)
    if source_path is not None:
        headers["Content-Length"] = str(source_path.stat().st_size)
    elif body is not None:
        headers["Content-Length"] = str(len(body))

    try:
        connection.putrequest(method, request_path, skip_accept_encoding=True)
        for name, value in headers.items():
            connection.putheader(name, value)
        connection.endheaders()

        if body is not None:
            connection.send(body)
        if source_path is not None:
            with source_path.open("rb") as source:
                while chunk := source.read(CHUNK_SIZE):
                    connection.send(chunk)

        response = connection.getresponse()
        if not 200 <= response.status < 300:
            response.read(MAX_RESPONSE_BYTES)
            raise StorageBackendError(
                f"Object storage request failed with HTTP {response.status}."
            )

        if download_path is not None:
            maximum_size = settings.max_upload_bytes
            if expected_size is not None:
                if expected_size < 0 or expected_size > maximum_size:
                    raise StorageBackendError("Stored document size is outside the configured limit.")
                maximum_size = expected_size
            downloaded = 0
            with download_path.open("wb") as target:
                while chunk := response.read(CHUNK_SIZE):
                    downloaded += len(chunk)
                    if downloaded > maximum_size:
                        raise StorageBackendError("Stored document exceeds the configured size limit.")
                    target.write(chunk)
            if expected_size is not None and downloaded != expected_size:
                raise StorageBackendError("Stored document size does not match its database record.")
        else:
            response.read(MAX_RESPONSE_BYTES)
    except StorageBackendError:
        raise
    except (http.client.HTTPException, OSError, TimeoutError) as exc:
        raise StorageBackendError("Object storage request failed.") from exc
    finally:
        connection.close()


def _quoted_object_path(storage_path: str) -> str:
    return quote(_storage_key(storage_path), safe="/")


def _bucket_path() -> str:
    bucket = settings.supabase_bucket.strip()
    if not bucket or "/" in bucket or "\\" in bucket:
        raise StorageBackendError("Supabase storage bucket is not configured correctly.")
    return quote(bucket, safe="")


def _supabase_upload(source: Path, storage_path: str, mime_type: str) -> None:
    endpoint = f"object/{_bucket_path()}/{_quoted_object_path(storage_path)}"
    _storage_request(
        "POST",
        endpoint,
        source_path=source,
        content_type=mime_type,
        extra_headers={"x-upsert": "false", "cache-control": "no-store"},
    )


def _supabase_download(storage_path: str, target: Path, expected_size: int | None) -> None:
    endpoint = f"object/{_bucket_path()}/{_quoted_object_path(storage_path)}"
    _storage_request(
        "GET",
        endpoint,
        download_path=target,
        expected_size=expected_size,
    )


def _supabase_move(source_path: str, destination_path: str) -> None:
    body = json.dumps(
        {
            "bucketId": settings.supabase_bucket,
            "sourceKey": _storage_key(source_path),
            "destinationKey": _storage_key(destination_path),
        },
        separators=(",", ":"),
    ).encode("utf-8")
    _storage_request(
        "POST",
        "object/move",
        body=body,
        content_type="application/json",
    )


def _supabase_delete(storage_path: str) -> None:
    body = json.dumps(
        {"prefixes": [_storage_key(storage_path)]},
        separators=(",", ":"),
    ).encode("utf-8")
    _storage_request(
        "DELETE",
        f"object/{_bucket_path()}",
        body=body,
        content_type="application/json",
    )


async def save_upload(case_id: str, file: UploadFile) -> tuple[str, str, int, str]:
    """Validate and atomically store an upload without buffering it in memory."""
    safe_case_id = _safe_case_id(case_id)
    safe_name = sanitize_filename(file.filename or "upload")
    extension = Path(safe_name).suffix.lower()
    expected_mime = MIME_BY_EXTENSION.get(extension)
    if expected_mime is None:
        raise HTTPException(status_code=400, detail="Unsupported file extension.")

    declared_mime = (file.content_type or "").split(";", 1)[0].strip().lower()
    if declared_mime == "image/jpg":
        declared_mime = "image/jpeg"
    if declared_mime != expected_mime:
        raise HTTPException(status_code=400, detail="File extension and MIME type do not match.")

    remote = settings.storage_backend == "supabase"
    remote_temp = tempfile.TemporaryDirectory(prefix="claimpilot-upload-") if remote else None
    created_case_dir = False
    case_dir: Path
    if remote:
        case_dir = Path(remote_temp.name)
        root = case_dir
    else:
        root, case_dir, created_case_dir = _case_directory(safe_case_id, quarantined=True)

    temporary_path = case_dir / f".{uuid.uuid4().hex}.upload"
    disk_name = f"{uuid.uuid4().hex}_{safe_name}"
    if remote:
        storage_path = f"quarantine/{safe_case_id}/{disk_name}"
    else:
        storage_path = (case_dir / disk_name).relative_to(root).as_posix()

    sha256 = hashlib.sha256()
    size_bytes = 0
    prefix = bytearray()
    decoder = codecs.getincrementaldecoder("utf-8")("strict") if extension == ".txt" else None

    try:
        descriptor = os.open(
            temporary_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        with os.fdopen(descriptor, "wb") as output:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                size_bytes += len(chunk)
                if size_bytes > settings.max_upload_bytes:
                    max_mb = max(1, settings.max_upload_bytes // (1024 * 1024))
                    raise HTTPException(status_code=413, detail=f"File exceeds {max_mb} MB limit.")
                if len(prefix) < 12:
                    prefix.extend(chunk[: 12 - len(prefix)])
                if decoder:
                    if b"\x00" in chunk:
                        raise HTTPException(status_code=400, detail="Text files must contain UTF-8 text.")
                    try:
                        decoder.decode(chunk)
                    except UnicodeDecodeError as exc:
                        raise HTTPException(status_code=400, detail="Text files must contain UTF-8 text.") from exc
                sha256.update(chunk)
                output.write(chunk)
        if size_bytes == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        if decoder:
            try:
                decoder.decode(b"", final=True)
            except UnicodeDecodeError as exc:
                raise HTTPException(status_code=400, detail="Text files must contain UTF-8 text.") from exc
        _validate_signature(extension, bytes(prefix))

        if remote:
            try:
                _supabase_upload(temporary_path, storage_path, expected_mime)
            except StorageBackendError as exc:
                try:
                    _supabase_delete(storage_path)
                except StorageBackendError:
                    log.exception("Could not clean up an incomplete object-storage upload.")
                raise HTTPException(
                    status_code=503,
                    detail="Durable document storage is unavailable; the upload was not accepted.",
                ) from exc
        else:
            os.replace(temporary_path, case_dir / disk_name)

        return storage_path, expected_mime, size_bytes, sha256.hexdigest()
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
        if remote_temp is not None:
            remote_temp.cleanup()
        elif created_case_dir and case_dir.exists() and not any(case_dir.iterdir()):
            case_dir.rmdir()


def _resolve_contained_path(storage_path: str) -> tuple[Path, Path]:
    root = Path(settings.upload_dir).resolve()
    relative = Path(storage_path)
    if not storage_path or relative.is_absolute() or relative.drive or ".." in relative.parts:
        raise HTTPException(status_code=400, detail="Invalid storage path.")
    target = (root / relative).resolve()
    if not _is_within(target, root):
        raise HTTPException(status_code=400, detail="Invalid storage path.")
    return root, target


def resolve_storage_path(storage_path: str) -> Path:
    """Resolve a local filesystem object; remote callers must use the context manager."""
    if settings.storage_backend != "local":
        raise RuntimeError("Remote storage objects must be materialized with materialize_storage_path.")
    _, target = _resolve_contained_path(storage_path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Stored document file not found.")
    return target


@contextmanager
def materialize_storage_path(storage_path: str, expected_size: int | None = None) -> Iterator[Path]:
    if settings.storage_backend == "local":
        path = resolve_storage_path(storage_path)
        if expected_size is not None and path.stat().st_size != expected_size:
            raise HTTPException(status_code=409, detail="Stored document size does not match its database record.")
        yield path
        return

    key = _storage_key(storage_path)
    with tempfile.TemporaryDirectory(prefix="claimpilot-object-") as directory:
        path = Path(directory) / "document"
        try:
            _supabase_download(key, path, expected_size)
        except StorageBackendError as exc:
            raise HTTPException(
                status_code=503,
                detail="Durable document storage is unavailable.",
            ) from exc
        yield path


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def open_clean_document_path(document: Document) -> Iterator[Path]:
    parts = _storage_key(document.storage_path).split("/") if settings.storage_backend == "supabase" else Path(document.storage_path).parts
    if document.scan_status != "clean" or not parts or parts[0] == "quarantine":
        raise HTTPException(
            status_code=409,
            detail="Document is unavailable until malware scanning approves it.",
        )
    with materialize_storage_path(document.storage_path, document.size_bytes) as path:
        if _sha256_file(path) != document.sha256:
            raise HTTPException(status_code=409, detail="Stored document integrity verification failed.")
        yield path


def promote_quarantined_file(storage_path: str, case_id: str) -> str:
    safe_case_id = _safe_case_id(case_id)
    if settings.storage_backend == "supabase":
        parts = _storage_key(storage_path).split("/")
        if len(parts) < 3 or parts[0] != "quarantine" or parts[1] != safe_case_id:
            raise HTTPException(status_code=400, detail="Invalid quarantine path.")
        destination = f"clean/{safe_case_id}/{'/'.join(parts[2:])}"
        try:
            _supabase_move(storage_path, destination)
        except StorageBackendError as exc:
            raise HTTPException(status_code=503, detail="Could not promote the scanned document.") from exc
        return destination

    root, source = _resolve_contained_path(storage_path)
    relative = Path(storage_path)
    if relative.parts and relative.parts[0] == safe_case_id:
        return relative.as_posix()
    if len(relative.parts) < 3 or relative.parts[0] != "quarantine" or relative.parts[1] != safe_case_id:
        raise HTTPException(status_code=400, detail="Invalid quarantine path.")
    case_dir = (root / safe_case_id).resolve()
    if not _is_within(case_dir, root):
        raise HTTPException(status_code=400, detail="Invalid storage path.")
    case_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination = (case_dir / source.name).resolve()
    if not _is_within(destination, root) or destination.exists():
        raise HTTPException(status_code=400, detail="Invalid storage destination.")
    os.replace(source, destination)
    return destination.relative_to(root).as_posix()


def move_to_quarantine(storage_path: str, quarantine_path: str, case_id: str) -> None:
    safe_case_id = _safe_case_id(case_id)
    if settings.storage_backend == "supabase":
        destination_parts = _storage_key(quarantine_path).split("/")
        if len(destination_parts) < 3 or destination_parts[0] != "quarantine" or destination_parts[1] != safe_case_id:
            raise HTTPException(status_code=400, detail="Invalid quarantine path.")
        try:
            _supabase_move(storage_path, quarantine_path)
        except StorageBackendError as exc:
            raise HTTPException(status_code=503, detail="Could not restore the quarantined document.") from exc
        return

    root, source = _resolve_contained_path(storage_path)
    relative = Path(quarantine_path)
    if len(relative.parts) < 3 or relative.parts[0] != "quarantine" or relative.parts[1] != safe_case_id:
        raise HTTPException(status_code=400, detail="Invalid quarantine path.")
    _, destination = _resolve_contained_path(quarantine_path)
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not _is_within(source, root) or destination.exists():
        raise HTTPException(status_code=400, detail="Invalid storage destination.")
    os.replace(source, destination)


def delete_stored_file(storage_path: str) -> None:
    if settings.storage_backend == "supabase":
        try:
            _supabase_delete(storage_path)
        except StorageBackendError as exc:
            raise HTTPException(
                status_code=503,
                detail="Durable document storage could not remove the object.",
            ) from exc
        return

    _, target = _resolve_contained_path(storage_path)
    if target.exists() and target.is_file():
        target.unlink()


@contextmanager
def staged_delete(storage_path: str) -> Iterator[None]:
    """Keep the object recoverable until its database row has been deleted."""
    if settings.storage_backend == "supabase":
        key = _storage_key(storage_path)
        parts = key.split("/")
        tombstone = f"quarantine/{parts[1]}/.deleting-{uuid.uuid4().hex}"
        try:
            _supabase_move(key, tombstone)
        except StorageBackendError as exc:
            raise HTTPException(
                status_code=503,
                detail="Durable document storage could not stage deletion.",
            ) from exc
        try:
            yield
        except Exception:
            try:
                _supabase_move(tombstone, key)
            except StorageBackendError:
                log.exception("Could not restore a document after its database deletion failed.")
            raise
        else:
            try:
                _supabase_delete(tombstone)
            except StorageBackendError:
                log.exception("A staged object could not be removed after its database row was deleted.")
        return

    root, target = _resolve_contained_path(storage_path)
    if not target.exists():
        yield
        return
    if not target.is_file():
        raise HTTPException(status_code=400, detail="Invalid storage destination.")
    tombstone = target.with_name(f".{target.name}.{uuid.uuid4().hex}.deleting")
    if not _is_within(tombstone.resolve(), root):
        raise HTTPException(status_code=400, detail="Invalid storage destination.")
    os.replace(target, tombstone)
    try:
        yield
    except Exception:
        try:
            os.replace(tombstone, target)
        except OSError:
            log.exception("Could not restore a document after its database deletion failed.")
        raise
    else:
        try:
            tombstone.unlink()
        except OSError:
            log.exception("A staged document could not be removed after its database row was deleted.")
