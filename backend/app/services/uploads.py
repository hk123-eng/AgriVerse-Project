"""Local file storage for uploads (backend/uploads/, gitignored). Files are only served
through authenticated, ownership-checked endpoints - never as public static files."""
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.config import MAX_UPLOAD_MB, UPLOAD_DIR

EXTENSIONS = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png", "image/webp": ".webp", "application/pdf": ".pdf",
}


async def read_upload(file: UploadFile, allowed: set[str]) -> bytes:
    if file.content_type not in allowed:
        raise HTTPException(status_code=400, detail="Unsupported file type.")
    data = await file.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File is larger than {MAX_UPLOAD_MB} MB.")
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    return data


def save_bytes(data: bytes, content_type: str, subdir: str) -> str:
    """Returns the path relative to UPLOAD_DIR (stored in the database)."""
    folder = UPLOAD_DIR / subdir
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}{EXTENSIONS.get(content_type, '.bin')}"
    (folder / name).write_bytes(data)
    return f"{subdir}/{name}"


def is_owned(relative: str | None, subdir: str) -> bool:
    """True only if `relative` points inside UPLOAD_DIR/<subdir>/ after resolving '..' (no prefix tricks)."""
    if not relative:
        return False
    base = (UPLOAD_DIR / subdir).resolve()
    return base in (UPLOAD_DIR / relative).resolve().parents


def resolve(relative: str) -> Path:
    path = (UPLOAD_DIR / relative).resolve()
    if UPLOAD_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return path
