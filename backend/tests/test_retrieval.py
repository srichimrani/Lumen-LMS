"""Tests of the full path from file to matches: real PDF/DOCX files, Module A and ChromaDB.
Only the model is fake, so no download is needed."""
import pymupdf
import pytest
from docx import Document

from app.engine.embedder import Embedder, ModelUnavailableError
from app.engine.extractor import ExtractionError
from app.engine.retrieval import index_submission, run_check
from app.engine.vectorstore import IndexedSubmission, VectorStore, VectorStoreUnavailableError
from tests.conftest import WordCountEmbedder

QUESTION = "Explain why overfitting happens in deep models and describe two ways to reduce it."
OVERFIT = "Overfitting happens when a model memorises the training data instead of learning general patterns."
DROPOUT = "Dropout randomly disables neurons during every training step."
BACKPROP = "Backpropagation computes gradients of the loss with respect to every weight."
KARACHI = "Karachi is a large coastal city with a busy port."
CRICKET = "Cricket fans filled the stadium before the final match started."


def make_pdf(path, pages):
    """Each page also has a repeated header and a page number, and the last has references."""
    with pymupdf.open() as doc:
        for number, text in enumerate(pages, start=1):
            page = doc.new_page()
            page.insert_text((72, 40), "CS-471 Deep Learning Assignment 2", fontsize=10)
            page.insert_textbox(pymupdf.Rect(72, 100, 520, 400), text, fontsize=11)
            if number == len(pages):
                page.insert_text((72, 450), "References", fontsize=12)
                page.insert_text((72, 470), "[1] Goodfellow I. Deep Learning. MIT Press, 2016.", fontsize=10)
            page.insert_text((290, 800), f"Page {number}", fontsize=9)
        doc.save(str(path))
    return path


def make_docx(path, paragraphs):
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    document.save(str(path))
    return path


class Setup:
    """Creates, saves and checks submissions, so each test shows only what matters to it."""

    def __init__(self, folder, store):
        self.folder, self.store, self.embedder = folder, store, WordCountEmbedder()
        self.files = 0

    def file(self, *paragraphs):
        self.files += 1
        return make_docx(self.folder / f"{self.files}.docx", paragraphs)

    def index(self, student, assignment, *paragraphs, question=None, submission_id=1, fingerprint="v1"):
        return index_submission(
            self.file(*paragraphs), student, assignment, question, None, submission_id, fingerprint,
            self.embedder, self.store,
        )

    def check(self, student, assignment, *paragraphs, allowed=(10,), question=None):
        return run_check(
            self.file(*paragraphs), student, assignment, question, None, allowed, self.embedder, self.store
        )


@pytest.fixture
def lab(tmp_path, store):
    return Setup(tmp_path, store)


def sources(result):
    return [[(c["source_student"], c["source_assignment"]) for c in r["candidates"]] for r in result]


# ---------- File to matches ----------

@pytest.mark.parametrize("source_type", ["pdf", "docx"])
@pytest.mark.parametrize("checked_type", ["pdf", "docx"])
def test_copied_sentences_are_found_in_real_files(tmp_path, store, source_type, checked_type):
    def make(name, kind, first, second):
        if kind == "pdf":
            return make_pdf(tmp_path / f"{name}.pdf", [f"{QUESTION}\n\n{first}", second])
        return make_docx(
            tmp_path / f"{name}.docx", ["Name: Ali Khan", QUESTION, first, second, "References", "[1] A. Book, 2016."]
        )

    embedder = WordCountEmbedder()
    source = make("source", source_type, f"{OVERFIT} {KARACHI}", DROPOUT)
    checked = make("checked", checked_type, f"{BACKPROP} {OVERFIT}", DROPOUT)
    assert index_submission(source, 2, 10, QUESTION, None, 7, "abc", embedder, store) == 3
    assert store.indexed([10]) == {("2", "10"): IndexedSubmission("7", "abc")}

    result = run_check(checked, 1, 10, QUESTION, None, [10], embedder, store)

    # Module A removed the question, name, header, page numbers and references from both files.
    assert [r["sentence"] for r in result] == [
        {"text": text, "student": "1", "assignment_id": "10", "sent_idx": i}
        for i, text in enumerate([BACKPROP, OVERFIT, DROPOUT])
    ]
    for r in result:
        assert set(r) == {"sentence", "candidates"}
        assert {c["sentence"] for c in r["candidates"]} == {OVERFIT, KARACHI, DROPOUT}
        scores = [c["cosine"] for c in r["candidates"]]
        assert scores == sorted(scores, reverse=True)
    for r in result[1:]:
        best = r["candidates"][0]
        assert best["cosine"] == pytest.approx(1.0, abs=1e-4)
        assert best == {
            "sentence": r["sentence"]["text"], "source_student": "2", "source_assignment": "10",
            "cosine": best["cosine"],
        }
    assert result[0]["candidates"][0]["cosine"] < 0.9  # BACKPROP wasn't copied


def test_content_type_is_passed_to_module_a(tmp_path, store):
    """Neither the file name nor the first bytes show the type, so it must come from content_type."""
    path = make_pdf(tmp_path / "source.pdf", [OVERFIT, DROPOUT])
    unnamed = tmp_path / "upload"
    unnamed.write_bytes(b"\n\n\n\n\n" + path.read_bytes())
    embedder = WordCountEmbedder()
    with pytest.raises(ExtractionError):
        run_check(unnamed, 1, 10, None, None, [10], embedder, store)
    assert index_submission(unnamed, 2, 10, None, "application/pdf", 1, "v1", embedder, store) == 2
    assert len(run_check(unnamed, 1, 10, None, "application/pdf", [10], embedder, store)) == 2


def test_at_most_five_matches_are_returned(lab):
    for student in range(2, 9):
        lab.index(student, 10, OVERFIT)
    [result] = lab.check(1, 10, OVERFIT)
    assert len(result["candidates"]) == 5


# ---------- Who is compared ----------

@pytest.mark.parametrize("student", [1, "1"])
def test_own_work_is_never_matched(lab, student):
    lab.index(1, 10, OVERFIT)
    lab.index("1", 11, OVERFIT)  # the student's other assignment
    lab.index(2, 10, OVERFIT)
    assert sources(lab.check(student, 10, OVERFIT, allowed=[10, 11])) == [[("2", "10")]]


def test_only_allowed_assignments_are_matched(lab):
    lab.index(2, 10, OVERFIT)
    lab.index(3, 11, OVERFIT)
    lab.index(4, 99, OVERFIT)  # for example, another teacher's assignment
    [found] = sources(lab.check(1, 10, OVERFIT, allowed=["10", 11]))
    assert sorted(found) == [("2", "10"), ("3", "11")]


@pytest.mark.parametrize("allowed", [[], [11]])
def test_sentences_without_matches_are_kept(lab, allowed):
    lab.index(2, 10, OVERFIT)
    result = lab.check(1, 10, f"{OVERFIT} {DROPOUT}", allowed=allowed)
    assert [r["sentence"]["text"] for r in result] == [OVERFIT, DROPOUT]
    assert [r["candidates"] for r in result] == [[], []]


def test_repeated_sentences_are_each_kept(lab):
    lab.index(2, 10, OVERFIT)
    result = lab.check(1, 10, f"{OVERFIT} {DROPOUT} {OVERFIT}")
    assert [r["sentence"]["sent_idx"] for r in result] == [0, 1, 2]
    assert result[0]["candidates"] == result[2]["candidates"]


# ---------- Efficiency and side effects ----------

def test_check_is_batched_and_does_not_change_the_store(lab, monkeypatch):
    lab.index(1, 10, KARACHI, CRICKET, submission_id=5)  # an earlier attempt by the same student
    lab.index(2, 10, OVERFIT)
    before = (lab.store.count(), lab.store.indexed([10]))
    lab.embedder.calls.clear()
    searches = []
    real_query = lab.store.query
    monkeypatch.setattr(
        lab.store, "query", lambda vectors, **options: searches.append(len(vectors)) or real_query(vectors, **options)
    )

    lab.check(1, 10, f"{BACKPROP} {OVERFIT} {DROPOUT}")
    assert lab.embedder.calls == [[BACKPROP, OVERFIT, DROPOUT]]
    assert searches == [3]
    assert (lab.store.count(), lab.store.indexed([10])) == before


# ---------- Saving submissions ----------

def test_each_source_is_cleaned_with_its_own_question(lab):
    """The question is removed from the source it belongs to, but not from other assignments."""
    question = OVERFIT
    assert lab.index(2, 10, f"{OVERFIT} {DROPOUT}", question=question) == 1
    assert lab.index(3, 11, f"{OVERFIT} {DROPOUT}", question=QUESTION) == 2
    [result] = lab.check(1, 11, OVERFIT, allowed=[10, 11], question=QUESTION)
    copied = [c for c in result["candidates"] if c["cosine"] > 0.99]
    assert [c["source_student"] for c in copied] == ["3"]


def test_resubmission_replaces_the_earlier_one(lab):
    assert lab.index(2, 10, f"{OVERFIT} {DROPOUT} {BACKPROP}") == 3
    assert lab.index("2", "10", f"{KARACHI} {CRICKET}", submission_id=2, fingerprint="v2") == 2
    assert lab.store.indexed([10]) == {("2", "10"): IndexedSubmission("2", "v2")}
    [result] = lab.check(1, 10, OVERFIT)
    assert {c["sentence"] for c in result["candidates"]} == {KARACHI, CRICKET}


def test_submission_with_nothing_left_after_cleaning(lab):
    lab.index(2, 10, OVERFIT)
    lab.index(2, 11, DROPOUT)
    lab.index(3, 10, BACKPROP)
    lab.embedder.calls.clear()

    # The whole document is the question, so there are no sentences left.
    assert lab.index(2, 10, QUESTION, question=QUESTION, submission_id=2) == 0
    assert set(lab.store.indexed([10, 11])) == {("2", "11"), ("3", "10")}
    assert lab.check(1, 10, QUESTION, question=QUESTION) == []


# ---------- Errors ----------

def test_unreadable_file_is_reported_and_keeps_the_saved_copy(lab, tmp_path):
    lab.index(2, 10, OVERFIT)
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.4 not really a PDF")
    with pytest.raises(ExtractionError):
        index_submission(broken, 2, 10, None, None, 2, "v2", lab.embedder, lab.store)
    with pytest.raises(ExtractionError):
        run_check(broken, 1, 10, None, None, [10], lab.embedder, lab.store)
    assert lab.store.indexed([10]) == {("2", "10"): IndexedSubmission("1", "v1")}


def test_missing_model_is_reported(lab, tmp_path):
    lab.index(2, 10, OVERFIT)
    lab.embedder = Embedder(tmp_path / "no-model")
    with pytest.raises(ModelUnavailableError):
        lab.check(1, 10, OVERFIT)
    with pytest.raises(ModelUnavailableError):
        lab.index(2, 10, DROPOUT, submission_id=2, fingerprint="v2")
    assert lab.store.indexed([10]) == {("2", "10"): IndexedSubmission("1", "v1")}


def test_unavailable_vector_store_is_reported(lab, tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    lab.store = VectorStore(blocked)
    with pytest.raises(VectorStoreUnavailableError):
        lab.check(1, 10, OVERFIT)


@pytest.mark.parametrize(("student", "assignment"), [("", 10), (1, " "), ("1:2", 10)])
def test_invalid_ids_are_rejected_before_reading_the_file(tmp_path, store, student, assignment):
    missing = tmp_path / "missing.pdf"  # reading it would raise ExtractionError instead
    embedder = WordCountEmbedder()
    with pytest.raises(ValueError):
        run_check(missing, student, assignment, None, None, [10], embedder, store)
    with pytest.raises(ValueError):
        index_submission(missing, student, assignment, None, None, 1, "v1", embedder, store)
    assert embedder.calls == []
