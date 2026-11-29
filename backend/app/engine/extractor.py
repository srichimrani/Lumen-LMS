from __future__ import annotations

from pathlib import Path

MIN_TEXT_CHARS = 50


class ExtractionError(Exception):
    pass


def _detect_kind(path: Path, content_type: str | None) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf" or (content_type and "pdf" in content_type.lower()):
        return "pdf"
    if suffix == ".docx" or (content_type and "wordprocessingml" in content_type.lower()):
        return "docx"
    with open(path, "rb") as handle:
        head = handle.read(5)
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"PK"):
        return "docx"
    raise ExtractionError("Unsupported file type. Only PDF and DOCX are supported.")


def extract_pdf_pages(path: str | Path) -> list[str]:
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf

    try:
        with pymupdf.open(str(path)) as doc:
            return [page.get_text("text") for page in doc]
    except Exception as exc:
        raise ExtractionError(f"Could not read PDF: {exc}") from exc


def extract_docx_pages(path: str | Path) -> list[str]:
    from docx import Document
    from docx.table import Table

    try:
        document = Document(str(path))
        parts: list[str] = []
        for item in document.iter_inner_content():
            if isinstance(item, Table):
                for row in item.rows:
                    seen: list[str] = []
                    for cell in row.cells:
                        text = cell.text.strip()
                        if text and (not seen or seen[-1] != text):
                            seen.append(text)
                    if seen:
                        parts.append(" ".join(seen))
            else:
                parts.append(item.text)
    except Exception as exc:
        raise ExtractionError(f"Could not read DOCX: {exc}") from exc
    return ["\n".join(parts)]


def extract_pages(path: str | Path, content_type: str | None = None) -> list[str]:
    file_path = Path(path)
    if not file_path.is_file():
        raise ExtractionError("File not found.")
    kind = _detect_kind(file_path, content_type)
    pages = extract_pdf_pages(file_path) if kind == "pdf" else extract_docx_pages(file_path)
    total = sum(len(page.strip()) for page in pages)
    if total < MIN_TEXT_CHARS:
        raise ExtractionError("No readable text found. Scanned or image-only files are not supported.")
    return pages


def extract_text(path: str | Path, content_type: str | None = None) -> str:
    return "\n\n".join(extract_pages(path, content_type))
