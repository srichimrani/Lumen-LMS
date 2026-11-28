from fastapi import HTTPException, status
from fastapi.responses import FileResponse

from app.services import storage


def serve(relative_path: str, content_type: str, file_name: str, inline: bool = False) -> FileResponse:
    path = storage.abs_path(relative_path)
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The file is missing from storage.")
    # Only PDFs are shown inline (browser preview); everything else downloads.
    disposition = "inline" if inline and content_type == "application/pdf" else "attachment"
    return FileResponse(path, media_type=content_type, filename=file_name, content_disposition_type=disposition)
