from pathlib import Path

import pymupdf as fitz
import pandas as pd
import pytest
from docx import Document

from app.engine import (
    RAW_OPTIONS,
    CleaningOptions,
    ExtractionError,
    LexicalScorer,
    clean_and_split,
    extract_sentences,
)
from app.engine.data.loaders import check_split_leakage, load_clough_pairs
from app.engine.evaluation.clough_ablation import run as run_ablation
from app.engine.evaluation.tfidf_baseline import best_threshold, majority_baseline
from app.engine.preprocess import split_sentences, strip_headers_footers

BODY = [
    "Neural networks learn hierarchical representations from raw data through many layers. "
    "Each layer applies a linear transformation followed by a non-linear activation function.",
    "Backpropagation computes gradients of the loss with respect to every weight in the model. "
    "Gradient descent then updates the weights to reduce the error on the training set.",
    "Overfitting happens when a model memorises the training data instead of learning general patterns. "
    "Regularisation and dropout are common techniques that reduce this problem effectively.",
]
QUESTION = "Explain how neural networks learn and why overfitting happens in deep models."


def make_pdf(path: Path) -> None:
    doc = fitz.open()
    for number, body in enumerate(BODY, start=1):
        page = doc.new_page()
        page.insert_text((72, 40), "CS-471 Deep Learning Assignment 2", fontsize=10)
        page.insert_textbox(fitz.Rect(72, 100, 520, 400), body, fontsize=11)
        if number == len(BODY):
            page.insert_text((72, 450), "References", fontsize=12)
            page.insert_text((72, 470), "[1] Goodfellow I. Deep Learning. MIT Press, 2016.", fontsize=10)
        page.insert_text((290, 800), f"Page {number}", fontsize=9)
    doc.save(str(path))
    doc.close()


def test_pdf_cleaning(tmp_path):
    pdf = tmp_path / "a.pdf"
    make_pdf(pdf)
    records = extract_sentences(pdf, student="s1", assignment_id=7)
    texts = [r["text"] for r in records]
    joined = " ".join(texts)
    assert "Deep Learning Assignment" not in joined
    assert "Page 1" not in joined
    assert "Goodfellow" not in joined
    assert len(records) == 6
    assert [r["sent_idx"] for r in records] == list(range(6))
    assert all(r["student"] == "s1" and r["assignment_id"] == 7 for r in records)


def test_docx_extraction(tmp_path):
    path = tmp_path / "a.docx"
    document = Document()
    document.add_paragraph(BODY[0])
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Dropout randomly disables neurons during every training step."
    table.rows[0].cells[1].text = "It acts as a strong regulariser for large networks."
    document.add_paragraph(BODY[1])
    document.save(str(path))
    texts = [r["text"] for r in extract_sentences(path, "s2", 1)]
    assert any("Dropout randomly disables" in t for t in texts)
    assert any("Backpropagation" in t for t in texts)


def test_extraction_errors(tmp_path):
    bad = tmp_path / "x.txt"
    bad.write_text("hello")
    with pytest.raises(ExtractionError):
        extract_sentences(bad, "s", 1)
    blank = tmp_path / "blank.pdf"
    doc = fitz.open()
    doc.new_page()
    doc.save(str(blank))
    with pytest.raises(ExtractionError):
        extract_sentences(blank, "s", 1)


def test_question_removed_and_min_words():
    text = (
        "Question 1: " + QUESTION + "\n\n"
        "Gradient descent updates every weight in the direction that reduces the loss.\n"
        "Yes it does.\n"
    )
    records = clean_and_split(text, "s", 1, question_text=QUESTION)
    texts = [r["text"] for r in records]
    assert texts == ["Gradient descent updates every weight in the direction that reduces the loss."]
    kept = clean_and_split(text, "s", 1, question_text=QUESTION, options=CleaningOptions(min_words=2))
    assert any(r["text"].startswith("Yes it does") for r in kept)


@pytest.mark.parametrize(
    "sentence",
    [
        "Class-based models generalise better than simple rule systems on unseen data.",
        "Teacher-student distillation transfers knowledge from a large model to a small one.",
        "Teacher-Student distillation transfers knowledge to a smaller network",
        "Batch-normalised networks usually train faster than plain networks",
        "Teacher- and student-network weights are updated at different rates.",
        "Class: a blueprint that defines the shared behaviour of its objects.",
    ],
)
def test_boilerplate_keeps_normal_sentences(sentence):
    assert [r["text"] for r in clean_and_split(sentence, "s", 1)] == [sentence]


@pytest.mark.parametrize(
    "sentence",
    [
        "Class - models work.",
        "Teacher - students learn together.",
        "Class \u2014 models work.",
    ],
)
def test_boilerplate_keeps_short_dash_sentences(sentence):
    # These are under the default five-word minimum, so min_words=1 isolates the boilerplate filter.
    texts = [r["text"] for r in clean_and_split(sentence, "s", 1, options=CleaningOptions(min_words=1))]
    assert texts == [sentence.replace("\u2014", "-")]


@pytest.mark.parametrize(
    "line",
    [
        "Name: Ali Khan",
        "Roll No: 21K-1234",
        "Roll No-21K-1234",
        "Class: BSCS 7A",
        "Class - BSCS 7A",
        "Section-A",
        "name - ali khan",
        "name - ali khan.",
        "Name - ali khan.",
        "Teacher - Dr. Imran Malik.",
        "Submitted by - ali khan.",
        "Batch-2021",
        "Semester:- 7",
        "Teacher: Dr. Imran Malik",
        "Submitted by: Ali Khan.",
        "Date: 12-05-2024",
        "University: National University of Computer and Emerging Sciences, Karachi Campus",
        "Name: Ali Khan Roll No: 21K-1234 Class: BSCS Section: A Semester: 7 Date: 12 May 2024",
    ],
)
def test_boilerplate_removes_metadata(line):
    # min_words=1 and the body check ensure the boilerplate filter itself does the removal.
    body = "Gradient descent updates every weight to reduce the loss."
    options = CleaningOptions(min_words=1)
    texts = [r["text"] for r in clean_and_split(f"{line}\n\n{body}", "s", 1, options=options)]
    assert texts == [body]


def test_raw_keeps_noise():
    pages = ["Header line\nThis sentence has enough words to stay in.\n1", "Header line\nAnother sentence with plenty of words here.\n2"]
    raw = clean_and_split(pages, "s", 1, options=RAW_OPTIONS)
    cleaned = clean_and_split(pages, "s", 1)
    assert len(raw) > len(cleaned)
    assert len(cleaned) == 2


def test_sentence_splitting_abbreviations():
    parts = split_sentences("Use e.g. a CNN for images. Dr. Khan wrote a paper on it. It scored 3.5 points overall.")
    assert len(parts) == 3


def test_header_footer_removal():
    pages = ["Report Title\nBody one here.\n1", "Report Title\nBody two here.\n2", "Report Title\nBody three here.\n3"]
    cleaned = strip_headers_footers(pages)
    assert all("Report Title" not in p for p in cleaned)
    assert all(p.strip().splitlines()[-1].startswith("Body") for p in cleaned)


def test_lexical_scores():
    scorer = LexicalScorer()
    exact = scorer.score("The model overfits the training data badly.", "the model overfits the training data badly")
    para = scorer.score("The model overfits the training data badly.", "Training examples are memorised too closely by the network.")
    other = scorer.score("The model overfits the training data badly.", "Karachi is the largest city in Pakistan.")
    assert exact > 0.95
    assert exact > para > other
    fitted = LexicalScorer().fit(["alpha beta gamma delta", "epsilon zeta eta theta"])
    assert fitted.score_pairs(["alpha beta gamma delta"], ["alpha beta gamma delta"])[0] > 0.99
    assert LexicalScorer().score("", "") == 0.0


def test_top_match():
    scorer = LexicalScorer()
    idx, score = scorer.top_match(["gradient descent reduces loss"], ["unrelated text about food", "gradient descent reduces the loss"])
    assert idx[0] == 1 and score[0] > 0.8


def make_clough(root: Path) -> None:
    root.mkdir(parents=True)
    source = " ".join(BODY)
    (root / "orig_taska.txt").write_text(source)
    (root / "g0pA_taska.txt").write_text("Karachi is a large coastal city with a busy port and many diverse communities living together.")
    (root / "g1pB_taska.txt").write_text(source)
    (root / "file_information.txt").write_text("File\tTask\tCategory\ng0pA_taska.txt\ta\tnon\ng1pB_taska.txt\ta\tcut\n")


def test_clough_loader_and_ablation(tmp_path, monkeypatch):
    clough = tmp_path / "clough"
    make_clough(clough)
    pairs = load_clough_pairs(clough)
    assert set(pairs["category"]) == {"non", "cut"}
    assert pairs.loc[pairs["category"] == "cut", "is_plagiarised"].iloc[0] == 1
    monkeypatch.setattr("app.engine.evaluation.clough_ablation.RESULTS_DIR", tmp_path / "results")
    table = run_ablation(clough, 0.8)
    assert len(table) == 4
    assert table["plag_sentence_flag_rate"].max() > 0.9
    assert table["non_plag_false_positive_rate"].max() == 0.0


def test_baseline_helpers():
    import numpy as np

    scores = np.array([0.1, 0.2, 0.8, 0.9])
    labels = np.array([0, 0, 1, 1])
    assert 0.2 < best_threshold(scores, labels) <= 0.8
    assert majority_baseline(np.array([1, 1, 0]), labels)["accuracy"] == 0.5


def test_leakage_report():
    a = pd.DataFrame({"sentence1": ["x one", "y two"], "sentence2": ["p", "q"], "label": [1, 0]})
    b = pd.DataFrame({"sentence1": ["x one", "z"], "sentence2": ["p", "r"], "label": [1, 0]})
    report = check_split_leakage({"train": a, "test": b})
    assert report["train_test_pair_overlap"] == 1
