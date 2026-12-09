import codecs
import hashlib
import os
import re
import uuid
from pathlib import Path

import fitz
from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

from ..config import settings

CHUNK_SIZE = 64 * 1024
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


def _case_directory(case_id: str) -> tuple[Path, Path, bool]:
    root = Path(settings.upload_dir).resolve()
    case_dir = (root / case_id).resolve()
    if not _is_within(case_dir, root):
        raise HTTPException(status_code=400, detail="Invalid storage path.")
    created = not case_dir.exists()
    case_dir.mkdir(parents=True, exist_ok=True)
    return root, case_dir, created


def _validate_file(path: Path, extension: str, prefix: bytes) -> None:
    if extension == ".pdf":
        if not prefix.startswith(b"%PDF-"):
            raise HTTPException(status_code=400, detail="Invalid PDF file.")
        try:
            with fitz.open(str(path)) as document:
                if not document.is_pdf or document.needs_pass or document.page_count < 1:
                    raise HTTPException(status_code=400, detail="Invalid PDF file.")
        except (fitz.FileDataError, RuntimeError, ValueError, OSError) as exc:
            raise HTTPException(status_code=400, detail="Invalid PDF file.") from exc
        return

    image_info = IMAGE_FORMAT_BY_EXTENSION.get(extension)
    if image_info:
        expected_mime, expected_format = image_info
        if expected_mime == "image/png" and not prefix.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(status_code=400, detail="Invalid PNG file.")
        if expected_mime == "image/jpeg" and not prefix.startswith(b"\xff\xd8\xff"):
            raise HTTPException(status_code=400, detail="Invalid JPEG file.")
        if expected_mime == "image/webp" and not (
            prefix.startswith(b"RIFF") and prefix[8:12] == b"WEBP"
        ):
            raise HTTPException(status_code=400, detail="Invalid WebP file.")
        try:
            with Image.open(path) as image:
                if image.format != expected_format or image.width * image.height > 40_000_000:
                    raise HTTPException(status_code=400, detail=f"Invalid {expected_format} file.")
                image.verify()
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"Invalid {expected_format} file.") from exc
        return

    if extension == ".txt":
        return

    raise HTTPException(status_code=400, detail="Unsupported file type.")


async def save_upload(case_id: str, file: UploadFile) -> tuple[str, str, int, str]:
    """Validate and atomically store an upload without buffering it in memory."""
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

    root, case_dir, created_case_dir = _case_directory(case_id)
    temporary_path = case_dir / f".{uuid.uuid4().hex}.upload"
    disk_name = f"{uuid.uuid4().hex}_{safe_name}"
    destination = case_dir / disk_name
    relative_path = destination.relative_to(root).as_posix()
    sha256 = hashlib.sha256()
    size_bytes = 0
    prefix = bytearray()
    decoder = codecs.getincrementaldecoder("utf-8")("strict") if extension == ".txt" else None

    try:
        with temporary_path.open("xb") as output:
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
        _validate_file(temporary_path, extension, bytes(prefix))
        os.replace(temporary_path, destination)
        return relative_path, expected_mime, size_bytes, sha256.hexdigest()
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
        if created_case_dir and case_dir.exists() and not any(case_dir.iterdir()):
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
    _, target = _resolve_contained_path(storage_path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Stored document file not found on disk.")
    return target


def delete_stored_file(storage_path: str) -> None:
    _, target = _resolve_contained_path(storage_path)
    if target.exists() and target.is_file():
        target.unlink()
