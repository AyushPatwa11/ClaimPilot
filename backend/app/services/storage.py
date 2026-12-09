import hashlib
import os
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from ..config import settings

ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "text/plain",
}

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".txt"}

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


def infer_mime_type(filename: str, content_type: str | None) -> str:
    ext = Path(filename).suffix.lower()
    if content_type and content_type in ALLOWED_MIME_TYPES:
        return "image/jpeg" if content_type == "image/jpg" else content_type
    mapping = {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".txt": "text/plain",
    }
    if ext in mapping:
        return mapping[ext]
    raise HTTPException(
        status_code=400,
        detail="Unsupported file type. Allowed: PDF, PNG, JPG, WEBP, TXT.",
    )


async def save_upload(case_id: str, file: UploadFile) -> tuple[str, str, int, str]:
    """Validate and store an uploaded file. Returns (storage_path, mime_type, size_bytes, sha256)."""
    safe_name = sanitize_filename(file.filename or "upload")
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{ext}'. Allowed: PDF, PNG, JPG, WEBP, TXT.",
        )

    mime_type = infer_mime_type(safe_name, file.content_type)
    data = await file.read()
    size_bytes = len(data)

    if size_bytes == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if size_bytes > settings.max_upload_bytes:
        max_mb = settings.max_upload_bytes // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"File exceeds {max_mb} MB limit.")

    # Basic magic-byte validation for PDF and images
    if mime_type == "application/pdf" and not data.lstrip().startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Invalid PDF file header.")
    if mime_type == "image/png" and not data.startswith(b"\x89PNG"):
        raise HTTPException(status_code=400, detail="Invalid PNG file header.")
    if mime_type == "image/jpeg" and not data.startswith(b"\xff\xd8"):
        raise HTTPException(status_code=400, detail="Invalid JPEG file header.")

    sha256 = hashlib.sha256(data).hexdigest()
    root = Path(settings.upload_dir).resolve()
    case_dir = root / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    disk_name = f"{uuid.uuid4().hex}_{safe_name}"
    dest = case_dir / disk_name
    dest.write_bytes(data)
    rel_path = f"{case_id}/{disk_name}"
    return rel_path, mime_type, size_bytes, sha256


def resolve_storage_path(storage_path: str) -> Path:
    root = Path(settings.upload_dir).resolve()
    target = (root / storage_path).resolve()
    if not str(target).startswith(str(root)):
        raise HTTPException(status_code=400, detail="Invalid storage path.")
    if not target.exists():
        raise HTTPException(status_code=404, detail="Stored document file not found on disk.")
    return target


def delete_stored_file(storage_path: str) -> None:
    root = Path(settings.upload_dir).resolve()
    target = (root / storage_path).resolve()
    if str(target).startswith(str(root)) and target.exists():
        os.remove(target)
