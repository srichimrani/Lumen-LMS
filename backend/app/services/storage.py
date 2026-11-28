"""File storage for submissions. Files live on disk under UPLOAD_DIR; the database keeps
only metadata and a relative path. Kept separate from submission logic so storage can be
swapped (or a processing pipeline attached) without touching the API layer."""

import hashlib
import os
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from app.core.config import get_settings

# Types students can submit. Each assignment picks a subset of these.
ALLOWED_TYPES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
# Types teachers can attach as reference material.
ATTACHMENT_TYPES: dict[str, str] = {
    **ALLOWED_TYPES,
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".zip": "application/zip",
}
_ZIP_MARKERS = {".docx": "word/document.xml", ".pptx": "ppt/presentation.xml", ".xlsx": "xl/workbook.xml"}
CHUNK = 1024 * 1024


@dataclass
class StoredFile:
    relative_path: str
    original_name: str
    size: int
    content_type: str
    sha256: str


def _bad(msg: str, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(code, msg)


def _safe_display_name(name: str) -> str:
    name = Path(name.replace("\\", "/")).name.strip()
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"/\\|?*')
    return name[:200] or "submission"


def _looks_like(path: Path, ext: str) -> bool:
    with path.open("rb") as fh:
        head = fh.read(8)
    if ext == ".pdf":
        return head.startswith(b"%PDF-")
    if ext in _ZIP_MARKERS or ext == ".zip":
        if not head.startswith(b"PK\x03\x04"):
            return False
        try:
            with zipfile.ZipFile(path) as zf:
                names = set(zf.namelist())
        except zipfile.BadZipFile:
            return False
        if ext == ".zip":
            return True
        return "[Content_Types].xml" in names and _ZIP_MARKERS[ext] in names
    return False


def abs_path(relative_path: str) -> Path:
    root = get_settings().upload_dir.resolve()
    full = (root / relative_path).resolve()
    if root not in full.parents:
        raise _bad("Invalid file path.", status.HTTP_404_NOT_FOUND)
    return full


def _types_label(exts: list[str]) -> str:
    names = [e.lstrip(".").upper() for e in exts]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


async def save_submission_file(upload: UploadFile, assignment_id: int, allowed: list[str] | None = None) -> StoredFile:
    exts = [f".{t}" for t in allowed] if allowed else list(ALLOWED_TYPES)
    return await _save(upload, f"assignment_{assignment_id}", {e: ALLOWED_TYPES[e] for e in exts if e in ALLOWED_TYPES})


async def save_attachment_file(upload: UploadFile, assignment_id: int) -> StoredFile:
    return await _save(upload, f"assignment_{assignment_id}/reference", ATTACHMENT_TYPES)


async def _save(upload: UploadFile, subdir: str, types: dict[str, str]) -> StoredFile:
    settings = get_settings()
    original = _safe_display_name(upload.filename or "")
    ext = Path(original).suffix.lower()
    if ext not in types:
        raise _bad(f"This file type isn't accepted here. Upload a {_types_label(list(types))} file.")

    folder = settings.upload_dir / subdir
    folder.mkdir(parents=True, exist_ok=True)
    relative = f"{subdir}/{uuid.uuid4().hex}{ext}"
    target = settings.upload_dir / relative
    tmp = target.with_suffix(ext + ".part")

    size = 0
    digest = hashlib.sha256()
    try:
        with tmp.open("wb") as out:
            while chunk := await upload.read(CHUNK):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise _bad(
                        f"File is too large. The maximum size is {settings.max_upload_mb} MB.",
                        status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    )
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise _bad("The file is empty.")
        if not _looks_like(tmp, ext):
            raise _bad(f"The file content does not look like a valid {ext[1:].upper()} document.")
        os.replace(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise

    return StoredFile(relative, original, size, types[ext], digest.hexdigest())


def delete_file(relative_path: str) -> None:
    try:
        abs_path(relative_path).unlink(missing_ok=True)
    except HTTPException:
        pass
