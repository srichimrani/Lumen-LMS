from __future__ import annotations

from pathlib import Path

from .extractor import extract_pages
from .preprocess import CleaningOptions, Sentence, clean_and_split


def question_text_from_assignment(description: str | None, instructions: str | None) -> str:
    return "\n\n".join(part for part in (description, instructions) if part and part.strip())


def extract_sentences(
    path: str | Path,
    student: str | int,
    assignment_id: str | int,
    question_text: str | None = None,
    content_type: str | None = None,
    options: CleaningOptions | None = None,
) -> list[Sentence]:
    pages = extract_pages(path, content_type)
    return clean_and_split(pages, student, assignment_id, question_text, options)
