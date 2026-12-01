"""Tests of the Module C evaluation scripts. They use made-up data and a fake model.

They check how the scripts work. They don't measure how accurate the methods are.
"""
import hashlib
import json
import statistics
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from app.engine.config import EMBEDDING_MODEL, EMBEDDING_REVISION
from app.engine.data import loaders
from app.engine.evaluation import clough_end_to_end as clough
from app.engine.evaluation import compare_methods as compare
from app.engine.evaluation import compare_seeds as seeds
from app.engine.evaluation.metrics import best_fbeta_threshold, best_threshold
from app.engine.extractor import extract_pages
from app.engine.lexical import LexicalScorer
from app.engine.similarity import Thresholds
from tests.conftest import WordCountEmbedder

WORDS = "model data layer weight loss train batch image text graph node score value rate step".split()


# ---------- best_fbeta_threshold ----------

def test_beta_1_matches_best_threshold():
    rng = np.random.default_rng(0)
    for _ in range(20):
        scores, labels = np.round(rng.random(30), 2), rng.integers(0, 2, 30)
        assert best_fbeta_threshold(scores, labels, beta=1.0) == best_threshold(scores, labels)


def test_f0_5_threshold_gives_more_weight_to_precision():
    scores, labels = np.array([0.9, 0.8, 0.7, 0.6]), np.array([1, 1, 0, 1])
    # At 0.6, precision is 0.75 and recall is 1. At 0.8, precision is 1 and recall is 0.67.
    assert best_fbeta_threshold(scores, labels, beta=1.0) == 0.6
    assert best_fbeta_threshold(scores, labels, beta=0.5) == 0.8


def test_f0_5_threshold_tie_chooses_the_higher_threshold():
    assert best_fbeta_threshold(np.array([0.2, 0.8]), np.array([0, 1]), beta=0.5) == 0.8


# ---------- Choosing settings on MRPC ----------

def made_up_pairs(count, seed):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(count):
        label = int(rng.random() < 0.6)
        first = list(rng.choice(WORDS, 8))
        second = [word if rng.random() < (0.7 if label else 0.4) else rng.choice(WORDS) for word in first]
        rows.append({"idx": 1000 + i, "sentence1": " ".join(first), "sentence2": " ".join(second), "label": label})
    return pd.DataFrame(rows)


@pytest.fixture
def mrpc(tmp_path):
    """A folder with train and validation, but no test split."""
    folder = tmp_path / "mrpc"
    folder.mkdir()
    made_up_pairs(30, 1).to_csv(folder / "train.csv", index=False)
    made_up_pairs(60, 2).to_csv(folder / "validation.csv", index=False)
    return folder


def test_minilm_score_is_the_cosine():
    embedder = WordCountEmbedder()
    scores = compare.minilm_scores(["a b", "a b", "a b"], ["a b", "a c", "c d"], embedder)
    assert scores.tolist() == [1.0, 0.5, 0.0]
    assert scores.dtype == np.float64  # not float32


def test_scores_are_cleaned_like_the_apps():
    assert compare._clean(np.array([0.7, 0.9999996, -0.1, 1.1], dtype=np.float32)).tolist() == [0.7, 1.0, 0.0, 1.0]


def test_hybrid_weight_has_the_best_roc_auc_and_ties_use_the_lowest():
    labels = np.array([0, 0, 1, 1])
    good, bad = np.array([0.1, 0.2, 0.8, 0.9]), np.array([0.9, 0.8, 0.2, 0.1])
    weights = compare.METHODS["hybrid"]
    assert weights == [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
    # TF-IDF ranks every pair correctly and MiniLM does the opposite, so TF-IDF needs over half.
    assert compare.choose_settings(good, bad, labels, weights, 0.5)[0] == 0.6
    assert compare.choose_settings(bad, good, labels, weights, 0.5)[0] == 0.1  # 0.1 to 0.4 tie


def test_cross_validation_never_predicts_a_pair_using_settings_chosen_with_it(monkeypatch):
    labels = np.array([0, 1] * 20)
    rows = np.arange(40) / 100  # each score identifies its row
    used = {}

    def record(tfidf, minilm, chosen_labels, weights, beta):
        assert np.array_equal(tfidf, minilm) and len(tfidf) == len(chosen_labels) == 32
        threshold = (len(used) + 1) / 10  # identifies the fold
        used[threshold] = set(tfidf)
        return 1.0, threshold

    monkeypatch.setattr(compare, "choose_settings", record)
    predictions, thresholds, settings = compare.cross_validate(rows, rows, labels, [1.0], 0.5)

    assert len(settings) == len(used) == 5
    for row, threshold, prediction in zip(rows, thresholds, predictions, strict=True):
        assert row not in used[threshold]
        assert prediction == (row >= threshold)
    for threshold in used:  # each fold has the same share of paraphrases
        assert labels[thresholds == threshold].tolist().count(1) == 4


# ---------- App rule and errors ----------

def test_app_labels_use_module_cs_real_rule():
    same, other = "Dropout disables neurons during training.", "Karachi is a large coastal city."
    frame = pd.DataFrame({"sentence1": [same] * 4, "sentence2": [same, other, other, other]})
    minilm, thresholds = np.array([0.0, 0.7, 0.69, 0.7]), np.array([0.7, 0.7, 0.7, 0.8])
    app = compare.app_labels(frame, minilm, thresholds)
    assert app == ["Exact", "Paraphrase", "Original", "Original"]

    result = compare.app_rule_results(np.array([1, 0, 1, 0]), app)
    assert result["metrics"]["confusion_matrix"] == {"tn": 1, "fp": 1, "fn": 1, "tp": 1}
    assert result["label_counts"] == {
        "Exact": {"mrpc_paraphrase": 1, "mrpc_not_paraphrase": 0},
        "Paraphrase": {"mrpc_paraphrase": 0, "mrpc_not_paraphrase": 1},
        "Original": {"mrpc_paraphrase": 1, "mrpc_not_paraphrase": 1},
    }


def test_errors_are_real_random_and_repeatable():
    labels = np.array([0, 1] * 20)
    predictions = 1 - labels
    predictions[:10] = labels[:10]  # the first 10 are correct
    chosen = compare.choose_errors(labels, predictions)
    assert chosen == compare.choose_errors(labels, predictions)
    assert [int(labels[i]) for i in chosen] == [0] * 7 + [1] * 7  # false positives, then false negatives
    assert len(set(chosen)) == 14 and min(chosen) >= 10
    assert chosen[:7] != [i for i in range(10, 40) if labels[i] == 0][:7]  # not just the first seven


def test_errors_are_never_made_up():
    labels, predictions = np.array([0, 0, 1, 1]), np.array([0, 1, 1, 1])
    assert compare.choose_errors(labels, predictions) == [1]
    assert compare.choose_errors(labels, labels) == []


# ---------- The full MRPC comparison ----------

def test_comparison_uses_only_train_and_validation(mrpc, tmp_path, monkeypatch):
    loaded = []
    real_load = compare.load_mrpc

    def load(split, *args, **options):
        loaded.append((split, options))
        return real_load(split, *args, **options)

    monkeypatch.setattr(compare, "load_mrpc", load)
    output = tmp_path / "results" / "out.json"
    result = compare.run(output, mrpc, WordCountEmbedder())

    assert loaded == [("train", {"auto_download": False}), ("validation", {"auto_download": False})]
    assert not (mrpc / "test.csv").exists()
    assert json.loads(output.read_text(encoding="utf-8")) == result
    assert result["dataset"]["splits_used"] == ["train", "validation"]
    assert result["dataset"]["validation_pairs"] == 60
    assert list(result["methods"]) == ["tfidf", "minilm", "hybrid"]
    for name, method in result["methods"].items():
        for target in ("f1", "f0_5"):
            assert method[target]["tfidf_weight"] in compare.METHODS[name]
            assert len(method[target]["folds"]) == 5
            for section in ("same_pairs", "cross_validation"):
                assert sum(method[target][section]["confusion_matrix"].values()) == 60
    assert result["app_rule"]["paraphrase_threshold"] == result["methods"]["minilm"]["f0_5"]["threshold"]
    assert result["app_rule"]["exact_threshold_status"] == "provisional, not validated"

    # The same data gives the same results.
    assert compare.run(tmp_path / "again.json", mrpc, WordCountEmbedder()) == result


def test_tfidf_is_fitted_on_train_sentences_only(mrpc, tmp_path, monkeypatch):
    fitted = []
    real_fit = compare.LexicalScorer.fit
    monkeypatch.setattr(
        compare.LexicalScorer, "fit", lambda self, texts: fitted.append(list(texts)) or real_fit(self, texts)
    )
    compare.run(tmp_path / "out.json", mrpc, WordCountEmbedder())
    train = pd.read_csv(mrpc / "train.csv")
    assert fitted == [list(train["sentence1"]) + list(train["sentence2"])]


def test_saved_errors_match_the_predictions_and_have_no_sentences(mrpc, tmp_path):
    output = tmp_path / "out.json"
    result = compare.run(output, mrpc, WordCountEmbedder())
    validation = pd.read_csv(mrpc / "validation.csv")

    # They must come from MiniLM's F0.5 cross-validation, and not from another method.
    labels = validation["label"].to_numpy()
    minilm = compare.minilm_scores(list(validation["sentence1"]), list(validation["sentence2"]), WordCountEmbedder())
    predictions, thresholds, _ = compare.cross_validate(minilm, minilm, labels, [0.0], 0.5)
    expected = compare.choose_errors(labels, predictions)
    assert [(e["mrpc_idx"], e["threshold"]) for e in result["errors"]] == [
        (validation["idx"][i], thresholds[i]) for i in expected
    ]

    validation = validation.set_index("idx")
    assert result["errors"]
    for error in result["errors"]:
        assert error["actual"] == validation.loc[error["mrpc_idx"], "label"] != error["predicted"]
        assert error["predicted"] == (error["minilm_score"] >= error["threshold"])
        assert error["error"] == ("false positive" if error["predicted"] else "false negative")
    saved = output.read_text(encoding="utf-8")
    assert not any(text in saved for column in ("sentence1", "sentence2") for text in validation[column])


def test_existing_results_are_never_overwritten(mrpc, tmp_path, monkeypatch, capsys):
    output = tmp_path / compare.OUTPUT_NAME
    output.write_text("earlier results")
    monkeypatch.setattr(compare, "load_mrpc", lambda *a, **k: pytest.fail("checked too late"))
    with pytest.raises(FileExistsError):
        compare.run(output, mrpc, WordCountEmbedder())

    monkeypatch.setattr(compare, "RESULTS_DIR", tmp_path)
    assert compare.main() == 1
    assert "already exists" in capsys.readouterr().err
    assert output.read_text() == "earlier results"


def test_missing_data_is_reported_and_never_downloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(loaders, "download_mrpc", lambda *a, **k: pytest.fail("started a download"))
    with pytest.raises(FileNotFoundError):
        compare.run(tmp_path / "out.json", tmp_path / "missing", WordCountEmbedder())
    assert not (tmp_path / "out.json").exists()


# ---------- Clough ----------

SOURCES = {
    "a": "Overfitting happens when a model memorises the training data.\nDropout disables random neurons at each step.",
    "b": "Binary search halves a sorted list at every step.\nIt stops when the target value has been found.",
    "c": "Inheritance lets a class reuse code from its parent.\nA child class can also replace inherited methods.",
}
DIFFERENT = "Karachi is a large coastal city with many old markets.\nCricket fans filled the stadium before the match."


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    """One answer in each category for tasks A, B and C. Only "non" answers differ from the source."""
    monkeypatch.setattr(clough, "ALL_TASKS", tuple(SOURCES))  # the real dataset has five tasks
    folder = tmp_path / "clough"
    folder.mkdir()
    info = ["File\tTask\tCategory"]
    for task, text in SOURCES.items():
        (folder / f"orig_task{task}.txt").write_text(text, encoding="utf-8")
        for number, category in enumerate(loaders.CLOUGH_CATEGORIES):
            name = f"g{number}pA_task{task}.txt"
            (folder / name).write_text(DIFFERENT if category == "non" else text, encoding="utf-8")
            info.append(f"{name}\t{task}\t{category}")
    (folder / "file_information.txt").write_text("\n".join(info), encoding="utf-8")
    return folder


THRESHOLDS = Thresholds(exact=0.8, paraphrase=0.9)  # only examples


def test_word_files_keep_every_line(tmp_path):
    text = "First line of the answer.\n\nSecond line,\nwrapped onto another line of text."
    assert extract_pages(clough.save_docx(text, tmp_path / "a.docx")) == [text]
    unusual = "Control\x0bcharacters and\xa0spaces must not join words together."
    assert extract_pages(clough.save_docx(unusual, tmp_path / "b.docx")) == [
        "Control\ncharacters and spaces must not join words together."
    ]


def test_clough_uses_the_real_pipeline_but_only_tasks_a_and_b(corpus, tmp_path, store, monkeypatch):
    searched = []
    real_check = clough.run_check
    monkeypatch.setattr(clough, "run_check", lambda *args: searched.append(sorted(args[5])) or real_check(*args))
    output = tmp_path / "out.json"
    embedder = WordCountEmbedder()
    result = clough.run(output, corpus, THRESHOLDS, embedder, store)
    assert searched == [["a", "b", "c"]] * 8

    # Answers are compared with every source text, and aren't saved as sources themselves.
    assert set(store.indexed(["a", "b", "c"])) == {("source", "a"), ("source", "b"), ("source", "c")}
    assert len(embedder.calls) == 3 + 8  # three sources and eight answers, so task C isn't checked
    assert json.loads(output.read_text(encoding="utf-8")) == result
    assert result["tasks"] == ["a", "b"]
    assert (result["exact_threshold"], result["paraphrase_threshold"]) == (0.8, 0.9)
    for category, summary in result["by_category"].items():
        copied = category != "non"
        assert summary == {
            "answers": 2,
            "mean_similar_pct": 100.0 if copied else 0.0,
            "sentences": 4,
            "exact": 4 if copied else 0,
            "paraphrase": 0,
            "flagged_share": 1.0 if copied else 0.0,
        }
    assert result["document_metrics"]["confusion_matrix"] == {"tn": 2, "fp": 0, "fn": 0, "tp": 6}
    assert result["document_roc_auc"] == 1.0
    assert result["document_threshold_pct"] == 100.0  # any threshold from 1 to 100 works, so the highest is used


def test_clough_needs_a_category_for_every_answer(corpus):
    info = corpus / "file_information.txt"
    original = info.read_text(encoding="utf-8")
    info.write_text(original.replace("g0pA_taska.txt\ta\tnon\n", ""), encoding="utf-8")
    with pytest.raises(ValueError, match="no category: g0pA_taska.txt"):
        clough.development_answers(corpus)

    info.write_text(original, encoding="utf-8")
    (corpus / "g1pA_taskb.txt").unlink()
    with pytest.raises(ValueError, match="no answers: b/heavy"):
        clough.development_answers(corpus)


def test_clough_results_are_never_overwritten(corpus, tmp_path, store):
    output = tmp_path / "out.json"
    output.write_text("earlier results")
    embedder = WordCountEmbedder()
    with pytest.raises(FileExistsError):
        clough.run(output, corpus, THRESHOLDS, embedder, store)
    assert output.read_text() == "earlier results" and embedder.calls == []


def test_clough_uses_and_deletes_a_temporary_database(corpus, tmp_path, monkeypatch):
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setattr(clough.tempfile, "tempdir", str(temporary))
    clough.run_with_temporary_store(tmp_path / "out.json", corpus, THRESHOLDS, WordCountEmbedder())
    assert list(temporary.iterdir()) == []


def test_clough_reports_a_missing_folder(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(clough, "RESULTS_DIR", tmp_path)
    missing = str(tmp_path / "missing")
    arguments = ["clough", "--dir", missing, "--exact", "0.8", "--paraphrase", "0.9"]
    monkeypatch.setattr("sys.argv", arguments)
    assert clough.main() == 1
    assert "not found" in capsys.readouterr().err
    assert not (tmp_path / clough.OUTPUT_NAME).exists()


def test_clough_question_files_are_questions_and_not_answers(corpus, tmp_path, store, monkeypatch):
    assert clough.QUESTION_RE.fullmatch("Question_TaskA.TXT")
    assert not clough.QUESTION_RE.fullmatch("g0pA_taska.txt")
    question = "Explain why overfitting happens in deep models and describe two ways to reduce it."
    (corpus / "question_taska.txt").write_text(question, encoding="utf-8")
    # This answer repeats the question, so Module A should remove that sentence.
    answer = corpus / "g0pA_taska.txt"
    answer.write_text(f"{question}\n\n{answer.read_text(encoding='utf-8')}", encoding="utf-8")
    checked = {}
    real_check = clough.run_check

    def run_check(*args):
        checked[args[1]] = (args[3], real_check(*args))
        return checked[args[1]][1]

    monkeypatch.setattr(clough, "run_check", run_check)
    result = clough.run(tmp_path / "out.json", corpus, THRESHOLDS, WordCountEmbedder(), store)

    assert len(checked) == 8 and not any("question" in name.lower() for name in checked)
    for name, (used, _) in checked.items():
        assert used == (question if name.endswith("taska") else None)
    assert [m["sentence"]["text"] for m in checked["g0pA_taska"][1]] == DIFFERENT.split("\n")
    assert result["tasks_with_a_question"] == ["a"]


def test_clough_needs_every_source_text(corpus, monkeypatch):
    (corpus / "orig_taskc.txt").unlink()  # task C isn't checked, but its source text is still needed
    with pytest.raises(ValueError, match="missing: orig_taskc.txt$"):
        clough.development_answers(corpus)
    monkeypatch.undo()  # the real script needs all five tasks
    assert clough.ALL_TASKS == ("a", "b", "c", "d", "e")
    with pytest.raises(ValueError, match="missing: orig_taskc.txt, orig_taskd.txt, orig_taske.txt$"):
        clough.development_answers(corpus)


def test_clough_source_text_needs_sentences(corpus, tmp_path, store):
    (corpus / "orig_taskc.txt").write_text("Too short. " * 10, encoding="utf-8")  # every sentence is removed
    with pytest.raises(ValueError, match="orig_taskc.txt has no sentences"):
        clough.run(tmp_path / "out.json", corpus, THRESHOLDS, WordCountEmbedder(), store)
    assert not (tmp_path / "out.json").exists()


@pytest.mark.parametrize("name", ["g1pA_taska.txt", "g1pA_taskc.txt", "orig_taskb.txt", "question_taska.txt"])
def test_clough_duplicate_files_are_rejected(corpus, name):
    (corpus / "copy").mkdir()
    for folder in (corpus, corpus / "copy"):
        (folder / name).write_text("The same file name in two folders.", encoding="utf-8")
    with pytest.raises(ValueError, match=f"more than once: {name.lower()}$"):
        clough.development_answers(corpus)


def clough_rows(similar):
    """One row for each (is_plagiarised, similar_pct). It's only for testing summarise()."""
    return pd.DataFrame(
        {
            "task": "a",
            "category": "cut" if copied else "non",
            "is_plagiarised": copied,
            "has_question": False,
            "similar_pct": percent,
            "sentences": 5,
            "exact": 0,
            "paraphrase": 0,
        }
        for copied, percent in similar
    )


def test_clough_warns_if_the_document_threshold_is_zero():
    result = clough.summarise(clough_rows([(0, 0.0), (1, 0.0), (1, 0.0)]), THRESHOLDS)
    assert result["document_threshold_pct"] == 0.0
    assert result["document_metrics"]["false_positives"] == 1  # an answer with 0% similarity is flagged
    assert result["warnings"] == [clough.ZERO_THRESHOLD_WARNING]
    assert "every answer is flagged" in clough.ZERO_THRESHOLD_WARNING

    result = clough.summarise(clough_rows([(0, 0.0), (1, 50.0)]), THRESHOLDS)
    assert (result["document_threshold_pct"], result["warnings"]) == (50.0, [])


def test_clough_prints_its_warnings(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(clough, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(clough, "run_with_temporary_store", lambda *args: {"warnings": ["Check this."]})
    monkeypatch.setattr("sys.argv", ["clough", "--exact", "0.8", "--paraphrase", "0.9"])
    assert clough.main() == 0
    assert "Warning: Check this." in capsys.readouterr().err


def test_clough_results_explain_what_they_can_and_cannot_show(corpus, tmp_path, store):
    output = tmp_path / "out.json"
    clough.run(output, corpus, THRESHOLDS, WordCountEmbedder(), store)
    saved = json.loads(output.read_text(encoding="utf-8"))

    explanation = " ".join(saved["notes"])
    for phrase in (
        "aren't test results",
        "whole answers, not sentences",
        "don't show whether the labels were correct",
        "chosen and measured using the same answers",
        "isn't fully unseen",
        "not with other students' answers",
    ):
        assert phrase in explanation
    assert saved["warnings"] == []
    assert saved["sources_compared"] == ["a", "b", "c"]
    assert saved["tasks_with_a_question"] == []
    assert saved["model"] == {"name": EMBEDDING_MODEL, "revision": EMBEDDING_REVISION, "trained_by_us": False}


def test_clough_document_threshold_uses_f0_5():
    rows = clough_rows([(1, 90.0), (1, 80.0), (0, 70.0), (1, 60.0)])
    scores, labels = rows["similar_pct"].to_numpy() / 100, rows["is_plagiarised"].to_numpy()
    assert best_fbeta_threshold(scores, labels, beta=1.0) == 0.6  # F1 would give a different answer
    assert clough.summarise(rows, THRESHOLDS)["document_threshold_pct"] == 80.0


# ---------- Regression tests for bugs the earlier tests missed ----------
# These use made-up scores and work out the answers without using the script's metric functions.
# Each test also checks that its data would reveal the bug.

@pytest.fixture(scope="module")
def made_up_run():
    rng = np.random.default_rng(7)
    validation = made_up_pairs(60, 3)
    labels = validation["label"].to_numpy()
    train = made_up_pairs(30, 1).assign(label=[0] * 20 + [1] * 10)  # mostly 0, but validation is mostly 1

    def scores(middle):  # two decimal places, so some scores equal a threshold
        return np.round(np.clip(rng.normal(middle + 0.12 * labels, 0.15), 0, 1), 2)

    tfidf, minilm, app_lexical = scores(0.5), scores(0.6), scores(0.75)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(compare, "score_validation", lambda *args: (tfidf, minilm, app_lexical))
        result = compare.evaluate(train, validation, None)
    return SimpleNamespace(
        train=train, validation=validation, labels=labels,
        tfidf=tfidf, minilm=minilm, app_lexical=app_lexical, result=result,
    )


def by_hand(labels, predictions):
    """The expected result, worked out from the four counts."""
    pairs = [(int(label), int(prediction)) for label, prediction in zip(labels, predictions, strict=True)]
    tp, fp, fn, tn = (pairs.count(pair) for pair in ((1, 1), (0, 1), (1, 0), (0, 0)))
    return {
        "accuracy": pytest.approx((tp + tn) / len(pairs)),
        "precision": pytest.approx(tp / (tp + fp)),
        "recall": pytest.approx(tp / (tp + fn)),
        "f1": pytest.approx(2 * tp / (2 * tp + fp + fn)),
        "f0_5": pytest.approx(1.25 * tp / (1.25 * tp + 0.25 * fn + fp)),
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "false_positives": fp,
        "false_negatives": fn,
    }


def test_same_pair_and_cross_validation_results_are_not_mixed_up(made_up_run):
    r = made_up_run
    different = uneven = 0
    for name, weights in compare.METHODS.items():
        for target, beta in compare.BETAS.items():
            saved = r.result["methods"][name][target]
            weight = saved["tfidf_weight"]
            same_pairs = np.round(weight * r.tfidf + (1 - weight) * r.minilm, 6) >= saved["threshold"]
            held_out, _, _ = compare.cross_validate(r.tfidf, r.minilm, r.labels, weights, beta)
            assert saved["same_pairs"] == by_hand(r.labels, same_pairs)
            assert saved["cross_validation"] == by_hand(r.labels, held_out)
            different += saved["same_pairs"] != saved["cross_validation"]
            uneven += saved["same_pairs"]["precision"] != saved["same_pairs"]["recall"]
    assert different and uneven  # otherwise swapped results, or swapped labels, would look the same


def test_hybrid_weight_never_uses_the_pairs_being_predicted(made_up_run, monkeypatch):
    r, weights = made_up_run, compare.METHODS["hybrid"]
    folds = compare.StratifiedKFold(5, shuffle=True, random_state=42)
    splits = list(folds.split(r.tfidf, r.labels))
    # Changing labels would also change the folds, so keep the same folds.
    monkeypatch.setattr(compare, "StratifiedKFold", lambda *a, **k: SimpleNamespace(split=lambda *_: iter(splits)))
    predictions, _, settings = compare.cross_validate(r.tfidf, r.minilm, r.labels, weights, 0.5)
    all_pairs_weight = compare.choose_settings(r.tfidf, r.minilm, r.labels, weights, 0.5)[0]

    would_reveal_a_leak = False
    for fold, (_, predict) in enumerate(splits):
        flipped = r.labels.copy()
        flipped[predict] = 1 - flipped[predict]
        new_predictions, _, new_settings = compare.cross_validate(r.tfidf, r.minilm, flipped, weights, 0.5)
        assert new_settings[fold] == settings[fold]
        assert np.array_equal(new_predictions[predict], predictions[predict])
        leaked_weight = compare.choose_settings(r.tfidf, r.minilm, flipped, weights, 0.5)[0]
        would_reveal_a_leak |= leaked_weight != all_pairs_weight
    assert would_reveal_a_leak


def test_app_rule_cross_validation_uses_each_folds_threshold(made_up_run):
    r = made_up_run
    _, thresholds, _ = compare.cross_validate(r.minilm, r.minilm, r.labels, [0.0], 0.5)
    overall = r.result["app_rule"]["paraphrase_threshold"]
    wording = np.array(
        [LexicalScorer().score(a, b) for a, b in zip(r.validation["sentence1"], r.validation["sentence2"])]
    )
    expected = {
        "same_pairs": (wording >= 0.8) | (r.minilm >= overall),
        "cross_validation": (wording >= 0.8) | (r.minilm >= thresholds),
    }
    assert not np.array_equal(expected["same_pairs"], expected["cross_validation"])
    for section, predictions in expected.items():
        assert r.result["app_rule"][section]["metrics"] == by_hand(r.labels, predictions)


def test_majority_baseline_uses_the_train_labels(made_up_run):
    r = made_up_run
    assert r.train["label"].mean() < 0.5 < r.labels.mean()  # the two majorities are different
    counts = r.result["majority_baseline"]["confusion_matrix"]
    assert counts == {"tn": int((r.labels == 0).sum()), "fp": 0, "fn": int(r.labels.sum()), "tp": 0}


def test_minilm_tradeoff_includes_scores_equal_to_the_threshold(made_up_run):
    r = made_up_run
    rows = r.result["minilm_tradeoff"]
    assert [row["threshold"] for row in rows] == [0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95]
    assert np.isin(r.minilm, [row["threshold"] for row in rows]).any()
    for row in rows:
        flagged = r.minilm >= row["threshold"]
        for label, hit, miss in ((1, "tp", "fn"), (0, "fp", "tn")):
            assert row["confusion_matrix"][hit] == (flagged & (r.labels == label)).sum()
            assert row["confusion_matrix"][miss] == (~flagged & (r.labels == label)).sum()


def test_wording_check_counts_are_not_swapped(made_up_run):
    r = made_up_run
    expected = [
        {
            "lexical_score_at_least": t,
            "mrpc_paraphrase": sum(1 for s, y in zip(r.app_lexical, r.labels) if s >= t and y == 1),
            "mrpc_not_paraphrase": sum(1 for s, y in zip(r.app_lexical, r.labels) if s >= t and y == 0),
        }
        for t in (0.8, 0.85, 0.9, 0.95, 1.0)
    ]
    assert expected[0]["mrpc_paraphrase"] != expected[0]["mrpc_not_paraphrase"]
    assert r.result["app_lexical_check"] == expected


def test_error_rows_show_the_right_scores(made_up_run):
    r = made_up_run
    rows = {int(idx): i for i, idx in enumerate(r.validation["idx"])}
    errors = [(rows[error["mrpc_idx"]], error) for error in r.result["errors"]]
    assert any(r.app_lexical[i] != r.tfidf[i] for i, _ in errors)
    for i, error in errors:
        assert (error["minilm_score"], error["app_lexical_score"]) == (r.minilm[i], r.app_lexical[i])


def test_each_method_has_its_own_roc_auc(made_up_run):
    r = made_up_run

    def roc_auc(scores):  # how often a paraphrase scores higher than a non-paraphrase (ties count as half)
        pairs = [(a > b) + 0.5 * (a == b) for a in scores[r.labels == 1] for b in scores[r.labels == 0]]
        return float(np.mean(pairs))

    weight = r.result["methods"]["hybrid"]["f1"]["tfidf_weight"]
    hybrid = np.round(weight * r.tfidf + (1 - weight) * r.minilm, 6)
    expected = {"tfidf": roc_auc(r.tfidf), "minilm": roc_auc(r.minilm), "hybrid": roc_auc(hybrid)}
    assert len({round(value, 6) for value in expected.values()}) == 3
    assert {name: method["roc_auc"] for name, method in r.result["methods"].items()} == pytest.approx(expected)


# ---------- Repeating cross-validation with other seeds ----------

def test_seeds_and_provisional_thresholds_have_not_changed():
    assert (compare.SEED, seeds.SEEDS) == (42, tuple(range(30)))  # fixed, so nobody can pick the best seed
    assert compare.PROVISIONAL_EXACT == 0.80


def test_seed_changes_the_folds_and_the_default_is_42(made_up_run, monkeypatch):
    r, used = made_up_run, []
    real_folds = compare.StratifiedKFold
    monkeypatch.setattr(
        compare, "StratifiedKFold", lambda *a, **k: used.append(k["random_state"]) or real_folds(*a, **k)
    )
    monkeypatch.setattr(compare, "choose_settings", lambda *args: (0.0, 0.5))
    compare.cross_validate(r.tfidf, r.minilm, r.labels, [0.0], 0.5)
    compare.cross_validate(r.tfidf, r.minilm, r.labels, [0.0], 0.5, 3)
    assert used == [42, 3]


def test_spread_is_the_lowest_middle_and_highest():
    assert seeds.spread([4, 1, 3]) == {"min": 1.0, "median": 3.0, "max": 4.0}
    assert seeds.spread([1, 2, 4, 10]) == {"min": 1.0, "median": 3.0, "max": 10.0}


def test_seed_comparison_counts_each_kind_of_win():
    f0_5 = {  # one score for each of four seeds
        "tfidf_f0_5": [0.5, 0.8, 0.6, 0.7],
        "minilm_f0_5": [0.7, 0.6, 0.9, 0.7],  # beats TF-IDF twice, loses once and ties once
        "hybrid_f0_5": [0.8, 0.7, 0.8, 0.7],  # beats TF-IDF twice, but only beats both once
        "minilm_f1": [0.6, 0.7, 0.8, 0.6],
    }
    per_seed = {run: [{"metrics": {"f0_5": score}} for score in scores] for run, scores in f0_5.items()}
    assert seeds.compare_f0_5(per_seed) == {
        "minilm_beats_tfidf": 2,
        "tfidf_beats_minilm": 1,
        "hybrid_beats_both": 1,
        "minilm_f0_5_threshold_beats_f1_threshold": 3,
        "minilm_f1_threshold_beats_f0_5_threshold": 1,
    }


def test_original_error_counts_use_minilms_predictions():
    table = pd.DataFrame(
        {
            "mrpc_idx": [10, 20, 30],
            "minilm_f1_wrong_seeds": [1, 2, 3],
            "minilm_f0_5_wrong_seeds": [4, 5, 6],
            "app_rule_wrong_seeds": [7, 8, 9],
        }
    )
    original = {"errors": [{"mrpc_idx": 30}, {"mrpc_idx": 10}]}
    assert seeds.count_original_errors(original, table) == [
        {"mrpc_idx": 30, "wrong_seeds": 6}, {"mrpc_idx": 10, "wrong_seeds": 4},
    ]


@pytest.fixture(scope="module")
def seed_run(tmp_path_factory):
    """The original results, then three more seeds, all from made-up data."""
    data, results = tmp_path_factory.mktemp("data"), tmp_path_factory.mktemp("results")
    made_up_pairs(30, 1).to_csv(data / "train.csv", index=False)
    made_up_pairs(60, 2).to_csv(data / "validation.csv", index=False)
    original = results / compare.OUTPUT_NAME
    compare.run(original, data, WordCountEmbedder())
    before, loaded, real_load = original.read_bytes(), [], seeds.load_mrpc
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(seeds, "SEEDS", (0, 1, 2))
        patch.setattr(seeds, "load_mrpc", lambda s, *a, **k: loaded.append((s, k)) or real_load(s, *a, **k))
        result = seeds.run(results, data, WordCountEmbedder())
    return SimpleNamespace(data=data, results=results, original=before, loaded=loaded, result=result)


def check_saved_results(results, original, table):
    """Recalculate the saved results using only the saved predictions and labels."""
    labels = table["label"].tolist()
    used_seeds = results["method"]["seeds"]
    expected_f0_5 = {}
    for run, saved in results["per_seed"].items():
        name, _, target = run.partition("_")
        source = original["app_rule"] if run == "app_rule" else original["methods"][name][target]
        for section, column in (("same_pairs", f"{run}_same_pairs"), ("cross_validation", f"{run}_seed_42")):
            metrics = source[section]["metrics"] if run == "app_rule" else source[section]
            assert metrics == by_hand(labels, table[column])
        assert results["original_seed_results"][run] == by_hand(labels, table[f"{run}_seed_42"])

        assert [seed_result["seed"] for seed_result in saved] == used_seeds
        wrong = np.zeros(len(labels), dtype=int)
        for seed_result in saved:
            predictions = [int(digit) for digit in seed_result["predictions"]]
            assert seed_result["metrics"] == by_hand(labels, predictions)
            assert len(seed_result["folds"]) == 5
            wrong += np.array(predictions) != np.array(labels)
        assert table[f"{run}_wrong_seeds"].tolist() == wrong.tolist()

        summary = results["summary"][run]
        metrics = {"precision", "recall", "f1", "f0_5", "accuracy", "false_positives", "false_negatives"}
        assert set(summary) == metrics | {"false_positive_rate", "fold_thresholds"}
        values = {metric: [s["metrics"][metric] for s in saved] for metric in metrics}
        values["false_positive_rate"] = [n / labels.count(0) for n in values["false_positives"]]
        values["fold_thresholds"] = [fold["threshold"] for s in saved for fold in s["folds"]]
        for metric, numbers in values.items():
            middle = pytest.approx(statistics.median(numbers))
            assert summary[metric] == {"min": min(numbers), "median": middle, "max": max(numbers)}
        expected_f0_5[run] = values["f0_5"]

    def wins(first, *others):
        rows = zip(expected_f0_5[first], *(expected_f0_5[other] for other in others))
        return sum(row[0] > max(row[1:]) for row in rows)

    assert results["f0_5_comparison_seed_counts"] == {
        "minilm_beats_tfidf": wins("minilm_f0_5", "tfidf_f0_5"),
        "tfidf_beats_minilm": wins("tfidf_f0_5", "minilm_f0_5"),
        "hybrid_beats_both": wins("hybrid_f0_5", "tfidf_f0_5", "minilm_f0_5"),
        "minilm_f0_5_threshold_beats_f1_threshold": wins("minilm_f0_5", "minilm_f1"),
        "minilm_f1_threshold_beats_f0_5_threshold": wins("minilm_f1", "minilm_f0_5"),
    }
    wrong_seeds = dict(zip(table["mrpc_idx"], table["minilm_f0_5_wrong_seeds"]))
    assert results["original_errors"] == [
        {"mrpc_idx": e["mrpc_idx"], "wrong_seeds": wrong_seeds[e["mrpc_idx"]]} for e in original["errors"]
    ]


def test_seed_results_match_their_saved_predictions(seed_run):
    saved = json.loads((seed_run.results / seeds.SEEDS_NAME).read_text(encoding="utf-8"))
    assert saved == seed_run.result
    table = pd.read_csv(seed_run.results / seeds.PREDICTIONS_NAME)
    check_saved_results(saved, json.loads(seed_run.original), table)

    validation = pd.read_csv(seed_run.data / "validation.csv")
    assert table[["mrpc_idx", "label"]].to_numpy().tolist() == validation[["idx", "label"]].to_numpy().tolist()
    first, second = list(validation["sentence1"]), list(validation["sentence2"])
    assert table["minilm_score"].tolist() == compare.minilm_scores(first, second, WordCountEmbedder()).tolist()
    assert table["app_lexical_score"].tolist() == pytest.approx(
        [LexicalScorer().score(a, b) for a, b in zip(first, second)], abs=1e-6
    )
    assert table["tfidf_score"].tolist() != table["app_lexical_score"].tolist()


def test_saved_mrpc_results_agree_with_each_other():
    """Checks the real result files. It doesn't need MRPC or the model."""
    folder = Path(__file__).resolve().parents[1] / "results"
    results = json.loads((folder / seeds.SEEDS_NAME).read_text(encoding="utf-8"))
    original = json.loads((folder / compare.OUTPUT_NAME).read_text(encoding="utf-8"))
    table = pd.read_csv(folder / seeds.PREDICTIONS_NAME)
    assert results["method"]["seeds"] == list(range(30))
    assert len(table) == results["dataset"]["validation_pairs"] == 408
    assert results["dataset"]["revision"] == seeds.DATASET_REVISION
    assert results["provisional_thresholds"] == {"exact": 0.8, "paraphrase": 0.74, "changed_by_this_script": False}
    check_saved_results(results, original, table)
    # Pair 2446 was the only one of the 14 original errors that some other seeds got right.
    assert {error["mrpc_idx"]: error["wrong_seeds"] for error in results["original_errors"]} == {
        error["mrpc_idx"]: 4 if error["mrpc_idx"] == 2446 else 30 for error in original["errors"]
    }


def test_seed_results_use_the_chosen_seeds(seed_run):
    validation = pd.read_csv(seed_run.data / "validation.csv")
    table = pd.read_csv(seed_run.results / seeds.PREDICTIONS_NAME)
    labels, minilm = validation["label"].to_numpy(), table["minilm_score"].to_numpy()
    saved = seed_run.result["per_seed"]["minilm_f0_5"]
    for seed_result in saved:
        predictions, _, folds = compare.cross_validate(minilm, minilm, labels, [0.0], 0.5, seed_result["seed"])
        assert seed_result["predictions"] == "".join(map(str, predictions))
        assert seed_result["folds"] == folds
    assert len({str(seed_result["folds"]) for seed_result in saved}) > 1  # the seed makes a difference


def test_seed_run_only_adds_new_files_and_never_uses_test_data(seed_run):
    assert (seed_run.results / compare.OUTPUT_NAME).read_bytes() == seed_run.original
    assert {path.name for path in seed_run.results.iterdir()} == {
        compare.OUTPUT_NAME, seeds.SEEDS_NAME, seeds.PREDICTIONS_NAME,
    }
    assert seed_run.loaded == [("train", {"auto_download": False}), ("validation", {"auto_download": False})]
    assert not (seed_run.data / "test.csv").exists()


def test_seed_results_explain_their_limits_and_how_to_reproduce_them(seed_run):
    result = seed_run.result
    explanation = " ".join(result["notes"])
    for phrase in (
        "same 60 validation pairs",
        "aren't independent tests",
        "don't report only the best one",
        "No MRPC test data was used",
        "not untouched for TF-IDF",
        "Same-pair results look better than they should",
        "can't validate the Exact threshold",
    ):
        assert phrase in explanation
    assert result["original_results"] == {
        "file": compare.OUTPUT_NAME, "sha256": hashlib.sha256(seed_run.original).hexdigest(),
    }
    original = json.loads(seed_run.original)
    assert result["provisional_thresholds"] == {
        "exact": 0.8,
        "paraphrase": original["app_rule"]["paraphrase_threshold"],
        "changed_by_this_script": False,
    }
    assert result["dataset"]["splits_used"] == ["train", "validation"]
    assert result["dataset"]["revision"] == "unknown"  # made-up data isn't the real dataset
    assert set(result["environment"]) == {"python", *seeds.PACKAGES}
    assert result["model"]["trained_by_us"] is False

    validation = pd.read_csv(seed_run.data / "validation.csv")
    for name in (seeds.SEEDS_NAME, seeds.PREDICTIONS_NAME):  # neither file contains any sentences
        saved = (seed_run.results / name).read_text(encoding="utf-8")
        assert not any(text in saved for column in ("sentence1", "sentence2") for text in validation[column])


def test_dataset_revision_is_only_given_for_the_right_data(seed_run, monkeypatch):
    frames = [pd.read_csv(seed_run.data / f"{split}.csv") for split in ("train", "validation")]
    hashes = {split: seeds.data_sha256(frame) for split, frame in zip(("train", "validation"), frames)}
    assert seed_run.result["dataset"]["data_sha256"] == hashes
    monkeypatch.setattr(seeds, "SEEDS", (0,))
    monkeypatch.setattr(seeds, "DATASET_SHA256", hashes)
    result, _ = seeds.evaluate(*frames, json.loads(seed_run.original), WordCountEmbedder())
    assert result["dataset"]["revision"] == seeds.DATASET_REVISION


@pytest.mark.parametrize("existing", [seeds.SEEDS_NAME, seeds.PREDICTIONS_NAME])
def test_seed_results_are_never_overwritten(tmp_path, monkeypatch, capsys, existing):
    (tmp_path / existing).write_text("earlier results")
    monkeypatch.setattr(seeds, "load_mrpc", lambda *a, **k: pytest.fail("checked too late"))
    monkeypatch.setattr(seeds, "RESULTS_DIR", tmp_path)
    assert seeds.main() == 1
    assert "already exists" in capsys.readouterr().err
    assert [(path.name, path.read_text()) for path in tmp_path.iterdir()] == [(existing, "earlier results")]


@pytest.mark.parametrize("section", ["same_pairs", "cross_validation"])
def test_seed_run_stops_if_it_cannot_reproduce_the_original(seed_run, tmp_path, monkeypatch, section):
    original = json.loads(seed_run.original)
    original["methods"]["hybrid"]["f1"][section]["false_positives"] += 1
    (tmp_path / compare.OUTPUT_NAME).write_text(json.dumps(original), encoding="utf-8")
    monkeypatch.setattr(seeds, "SEEDS", ())
    with pytest.raises(ValueError, match=f"The {section} results for hybrid_f1 don't match"):
        seeds.run(tmp_path, seed_run.data, WordCountEmbedder())
    assert [path.name for path in tmp_path.iterdir()] == [compare.OUTPUT_NAME]


def test_seed_run_needs_the_original_results(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(seeds, "RESULTS_DIR", tmp_path)
    assert seeds.main() == 1
    assert compare.OUTPUT_NAME in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []
