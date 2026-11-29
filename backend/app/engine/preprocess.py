from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import TypedDict

from .config import MIN_WORDS


class Sentence(TypedDict):
    text: str
    student: str | int
    assignment_id: str | int
    sent_idx: int


@dataclass(frozen=True)
class CleaningOptions:
    strip_headers_footers: bool = True
    strip_references: bool = True
    strip_citations: bool = True
    strip_boilerplate: bool = True
    strip_question: bool = True
    min_words: int = MIN_WORDS
    question_overlap: float = 0.8


RAW_OPTIONS = CleaningOptions(
    strip_headers_footers=False,
    strip_references=False,
    strip_citations=False,
    strip_boilerplate=False,
    strip_question=False,
    min_words=1,
)

WORD_RE = re.compile(r"[A-Za-z0-9\u00C0-\u024F]+(?:['-][A-Za-z0-9\u00C0-\u024F]+)*")
PAGE_NUM_RE = re.compile(
    r"^\s*(?:[-\u2013\u2014]\s*)?(?:page\s*)?\d{1,3}(?:\s*(?:/|of)\s*\d{1,3})?(?:\s*[-\u2013\u2014])?\s*$",
    re.I,
)
REF_HEADING_RE = re.compile(
    r"^\s*(?:\d+[.)]?\s*)?(?:references|reference list|bibliography|works cited|references and notes)\s*:?\s*$",
    re.I,
)
REF_ENTRY_RE = re.compile(r"^\s*\[\d{1,3}\]\s+.*\b(?:19|20)\d{2}\b")
URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)
NUM_CITATION_RE = re.compile(r"\[\d{1,3}(?:\s*[,\u2013-]\s*\d{1,3})*\]")
AUTHOR_YEAR_RE = re.compile(
    r"\((?:[A-Z][A-Za-z\-']+(?: et al\.)?(?: (?:and|&) [A-Z][A-Za-z\-']+)?,? (?:19|20)\d{2}[a-z]?(?:[;,] ?)?)+\)"
)
# A label counts as metadata only when followed by a real separator. An unspaced
# hyphen is ambiguous ("Section-A" vs "Class-based"), so single-word labels need
# a code or number after it; multi-word labels such as "Roll No" do not.
BOILERPLATE_RE = re.compile(
    r"\b(?:"
    r"(?:student name|roll\s*(?:no|number|#)|reg(?:istration)?\s*(?:no|number|#)|seat\s*(?:no|number)|"
    r"submitted\s+(?:to|by)|prepared\s+by|course\s+(?:title|code|name)|assignment\s*(?:no|number|#))\s*[:\-]|"
    r"(?:name|class|section|batch|semester|department|course|instructor|teacher|date|university|assignment)"
    r"(?:\s*:|\s+-|-(?=[\s:]|(?-i:[A-Z]*\d|[A-Z]+\b)))"
    r")",
    re.I,
)
# One word, a dash, then lowercase text: prose if it also ends like a sentence
# ("Class - models work."), unlike "Class - BSCS 7A" or "name - ali khan".
# "Name" is excluded because its value is a person, even with a full stop.
DASH_PROSE_RE = re.compile(r"^(?!(?i:name)\b)\w+\s*-\s+[a-z].*[.!?]$")
BOILERPLATE_MAX_WORDS = 12
BOILERPLATE_MAX_WORDS_PUNCTUATED = 4
QUESTION_LABEL_RE = re.compile(
    r"^\s*(?:question|ques|q|task|problem|exercise|part)\s*[#.]?\s*\d+[a-z]?\s*[:.)\-]?\s*", re.I
)
BULLET_RE = re.compile(r"^\s*(?:[\u2022\u25cf\u25aa\u25e6*\-\u2013]|\d{1,2}[.)]|[a-zA-Z][.)])\s+")
END_RE = re.compile(r"[.!?:;][\"')\]]*$")
ABBREVIATIONS = [
    "e.g.", "i.e.", "fig.", "figs.", "eq.", "dr.", "mr.", "mrs.", "ms.", "prof.",
    "vs.", "et al.", "cf.", "approx.", "inc.", "ltd.", "vol.", "pp.",
]
ABBR_RE = re.compile(r"(?<![A-Za-z])(?:" + "|".join(re.escape(a) for a in ABBREVIATIONS) + ")", re.I)
INITIAL_RE = re.compile(r"\b([A-Z])\.(?=\s+[A-Z][a-z])")
SPLIT_RE = re.compile(r"([.!?][\"')\]]*)\s+(?=[\"'(\[]?[A-Z0-9])")
DOT = "\u2024"

_CHAR_MAP = str.maketrans(
    {
        "\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'",
        "\u2013": "-", "\u2014": "-", "\u00ad": "", "\u200b": "", "\u00a0": " ",
    }
)


def normalize_unicode(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(_CHAR_MAP)


def word_count(text: str) -> int:
    return len(WORD_RE.findall(text))


def _edge_key(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def strip_headers_footers(pages: list[str]) -> list[str]:
    page_lines = [page.splitlines() for page in pages]
    edge_sets: list[set[int]] = []
    counts: Counter[str] = Counter()
    for lines in page_lines:
        nonempty = [i for i, line in enumerate(lines) if line.strip()]
        edge = set(nonempty[:3] + nonempty[-3:])
        edge_sets.append(edge)
        counts.update({_edge_key(lines[i]) for i in edge if _edge_key(lines[i])})
    min_repeat = max(2, math.ceil(len(pages) * 0.5)) if len(pages) >= 2 else None
    cleaned: list[str] = []
    for lines, edge in zip(page_lines, edge_sets):
        kept: list[str] = []
        for i, line in enumerate(lines):
            if i in edge:
                stripped = line.strip()
                if PAGE_NUM_RE.match(stripped):
                    continue
                if min_repeat and len(stripped) <= 120 and counts[_edge_key(line)] >= min_repeat:
                    continue
            kept.append(line)
        cleaned.append("\n".join(kept))
    return cleaned


def strip_references(text: str) -> str:
    lines = text.splitlines()
    total = max(len(text), 1)
    position = 0
    cut: int | None = None
    for i, line in enumerate(lines):
        if position >= total * 0.4 and REF_HEADING_RE.match(line):
            cut = i
        position += len(line) + 1
    if cut is not None:
        lines = lines[:cut]
    return "\n".join(line for line in lines if not REF_ENTRY_RE.match(line))


def strip_citations(text: str) -> str:
    text = URL_RE.sub(" ", text)
    text = NUM_CITATION_RE.sub(" ", text)
    return AUTHOR_YEAR_RE.sub(" ", text)


def _is_heading(line: str, next_line: str | None) -> bool:
    words = line.split()
    if not words or len(words) > 8:
        return False
    if END_RE.search(line) or line.rstrip().endswith(","):
        return False
    if next_line is None or not next_line.strip():
        return True
    return bool(re.match(r"^[A-Z0-9\u2022\-*(\[]", next_line.strip()))


def join_lines(text: str) -> list[str]:
    raw = [line.strip() for line in text.splitlines()]
    blocks: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        if current.strip():
            blocks.append(current.strip())
        current = ""

    for i, line in enumerate(raw):
        if not line:
            flush()
            continue
        if BULLET_RE.match(line):
            flush()
            line = BULLET_RE.sub("", line, count=1)
        next_line = raw[i + 1] if i + 1 < len(raw) else None
        if current and current.endswith("-") and len(current) > 1 and current[-2].isalpha() and line[:1].islower():
            current = current[:-1] + line
        elif current:
            current = f"{current} {line}"
        else:
            current = line
        if _is_heading(line, next_line) and current == line:
            flush()
    flush()
    return blocks


def split_sentences(block: str) -> list[str]:
    protected = ABBR_RE.sub(lambda m: m.group(0).replace(".", DOT), block)
    protected = INITIAL_RE.sub(lambda m: m.group(1) + DOT, protected)
    marked = SPLIT_RE.sub(lambda m: m.group(1) + "\n", protected)
    parts = [part.replace(DOT, ".").strip() for part in marked.split("\n")]
    return [part for part in parts if part]


def _token_set(text: str) -> set[str]:
    return set(WORD_RE.findall(text.lower()))


def _normalized_flat(text: str) -> str:
    return " ".join(WORD_RE.findall(text.lower()))


class QuestionMatcher:
    def __init__(self, question_text: str | None, overlap: float) -> None:
        self.overlap = overlap
        self.flat = ""
        self.token_sets: list[set[str]] = []
        if not question_text or not question_text.strip():
            return
        cleaned = normalize_unicode(question_text)
        self.flat = _normalized_flat(cleaned)
        for block in join_lines(cleaned):
            for sentence in split_sentences(block):
                tokens = _token_set(QUESTION_LABEL_RE.sub("", sentence))
                if len(tokens) >= 3:
                    self.token_sets.append(tokens)

    def matches(self, sentence: str) -> bool:
        if not self.flat:
            return False
        tokens = _token_set(sentence)
        if len(tokens) < 3:
            return False
        flat = _normalized_flat(sentence)
        if len(flat.split()) >= 4 and flat in self.flat:
            return True
        for question_tokens in self.token_sets:
            if len(tokens & question_tokens) / len(tokens) >= self.overlap:
                return True
        return False


def _alpha_ratio(text: str) -> float:
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return 0.0
    return sum(c.isalpha() for c in chars) / len(chars)


def _is_boilerplate(sentence: str) -> bool:
    sentence = sentence.strip()
    if not BOILERPLATE_RE.match(sentence):
        return False
    # One line may hold several fields ("Name: ... Roll No: ..."); each value must be short.
    values = BOILERPLATE_RE.split(sentence)[1:]
    if any(len(value.split()) > BOILERPLATE_MAX_WORDS for value in values):
        return False
    if len(values) == 1 and DASH_PROSE_RE.match(sentence):
        return False
    # Longer text ending like a sentence is prose, e.g. "Class: a blueprint for creating objects."
    return not (
        sentence.endswith((".", "!", "?")) and len(values[-1].split()) > BOILERPLATE_MAX_WORDS_PUNCTUATED
    )


def preprocess_sentences(
    pages: list[str] | str,
    question_text: str | None = None,
    options: CleaningOptions | None = None,
) -> list[str]:
    opts = options or CleaningOptions()
    page_list = [pages] if isinstance(pages, str) else list(pages)
    page_list = [normalize_unicode(page) for page in page_list]
    if opts.strip_headers_footers:
        page_list = strip_headers_footers(page_list)
    text = "\n".join(page_list)
    if opts.strip_references:
        text = strip_references(text)
    if opts.strip_citations:
        text = strip_citations(text)
    matcher = QuestionMatcher(question_text if opts.strip_question else None, opts.question_overlap)
    sentences: list[str] = []
    for block in join_lines(text):
        for sentence in split_sentences(block):
            if opts.strip_question:
                sentence = QUESTION_LABEL_RE.sub("", sentence, count=1)
            sentence = re.sub(r"\s+", " ", sentence).strip()
            if not sentence:
                continue
            if opts.strip_boilerplate and (_is_boilerplate(sentence) or _alpha_ratio(sentence) < 0.5):
                continue
            if matcher.matches(sentence):
                continue
            if word_count(sentence) < opts.min_words:
                continue
            sentences.append(sentence)
    return sentences


def build_sentence_records(
    sentences: list[str], student: str | int, assignment_id: str | int
) -> list[Sentence]:
    return [
        {"text": text, "student": student, "assignment_id": assignment_id, "sent_idx": idx}
        for idx, text in enumerate(sentences)
    ]


def clean_and_split(
    pages: list[str] | str,
    student: str | int,
    assignment_id: str | int,
    question_text: str | None = None,
    options: CleaningOptions | None = None,
) -> list[Sentence]:
    sentences = preprocess_sentences(pages, question_text, options)
    return build_sentence_records(sentences, student, assignment_id)
