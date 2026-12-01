"""Tests of the final MRPC test script. They use made-up data, a fake model and temporary folders.

They never use the real MRPC data or run the real test, and don't measure how accurate the methods are.
"""
import copy
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import roc_auc_score

from app.core.config import Settings
from app.engine.data import loaders
from app.engine.embedder import EmbeddingError
from app.engine.evaluation import compare_methods as compare
from app.engine.evaluation import compare_seeds as seeds
from app.engine.evaluation import final_mrpc_test as final
from app.engine.evaluation import metrics
from app.engine.lexical import LexicalScorer
from tests.conftest import WordCountEmbedder

# Unusual words, so a test can check that none of them are saved or printed.
WORDS = "zebra quartz violin harbor lantern pepper walrus cactus tundra saffron glacier pebble falcon orchid".split()
# These look alike but share no whole words. The wording score is high, but the fake model's score is 0.
LOOK_ALIKE = ("incomprehensibility uncharacteristically", "incomprehensibilitys uncharacteristicallys")
ALL_RUNS = [
    "tfidf_f1", "tfidf_f0_5", "minilm_f1", "minilm_f0_5", "hybrid_f1", "hybrid_f0_5", "app_rule", "majority",
]


def make_pairs(count, seed, first_id=0, paraphrases=0.6):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(count):
        label = int(rng.random() < paraphrases)
        first = list(rng.choice(WORDS, 8))
        second = [word if rng.random() < (0.8 if label else 0.6) else rng.choice(WORDS) for word in first]
        rows.append([first_id + i, " ".join(first), " ".join(second), label])
    return pd.DataFrame(rows, columns=loaders.MRPC_COLUMNS)


def frame_of(*rows):
    """Each row is (sentence1, sentence2) or (sentence1, sentence2, label)."""
    return pd.DataFrame(
        [[i, row[0], row[1], row[2] if len(row) == 3 else 1] for i, row in enumerate(rows)],
        columns=loaders.MRPC_COLUMNS,
    )


def by_hand(labels, predictions):
    """The expected metrics, worked out from the four counts."""
    pairs = [(int(label), int(prediction)) for label, prediction in zip(labels, predictions, strict=True)]
    tp, fp, fn, tn = (pairs.count(pair) for pair in ((1, 1), (0, 1), (1, 0), (0, 0)))

    def divide(top, bottom):
        return pytest.approx(top / bottom if bottom else 0.0)

    return {
        "accuracy": divide(tp + tn, len(pairs)),
        "precision": divide(tp, tp + fp),
        "recall": divide(tp, tp + fn),
        "f1": divide(2 * tp, 2 * tp + fp + fn),
        "f0_5": divide(1.25 * tp, 1.25 * tp + 0.25 * fn + fp),
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "false_positives": fp,
        "false_negatives": fn,
        "false_positive_rate": divide(fp, fp + tn) if fp + tn else None,
    }


def expected(train, frame):
    """Work out the scores, predictions and app labels without using the final script."""
    first, second = list(frame["sentence1"]), list(frame["sentence2"])
    embedder = WordCountEmbedder()

    def clean(scores):
        return np.array([round(min(max(float(score), 0.0), 1.0), 6) for score in scores])

    tfidf = clean(LexicalScorer().fit([*train["sentence1"], *train["sentence2"]]).score_pairs(first, second))
    minilm = clean((embedder.encode(first) * embedder.encode(second)).sum(axis=1))
    wording = clean(LexicalScorer().score_pairs(first, second))
    hybrid = np.round(0.7 * tfidf + 0.3 * minilm, 6)
    app = [
        "Exact" if w >= 0.80 else "Paraphrase" if m >= 0.74 else "Original"
        for w, m in zip(wording, minilm, strict=True)
    ]
    majority = int(train["label"].sum() > len(train) / 2)
    predictions = {
        "tfidf_f1": tfidf >= 0.41,
        "tfidf_f0_5": tfidf >= 0.64,
        "minilm_f1": minilm >= 0.57,
        "minilm_f0_5": minilm >= 0.74,
        "hybrid_f1": hybrid >= 0.52,
        "hybrid_f0_5": hybrid >= 0.68,
        "app_rule": np.array([label != "Original" for label in app]),
        "majority": np.full(len(frame), majority),
    }
    return SimpleNamespace(
        scores={"tfidf": tfidf, "minilm": minilm, "hybrid": hybrid},
        wording=wording,
        app=app,
        predictions={run: values.astype(int) for run, values in predictions.items()},
    )


# ---------- A made-up project ----------

def write_json(path, content):
    path.write_text(json.dumps(content, indent=2), encoding="utf-8")


def make_saved_validation(train, validation):
    """Make the saved validation files, using the existing scripts and not the final one."""
    labels = validation["label"].to_numpy()
    tfidf, minilm, wording = compare.score_validation(train, validation, WordCountEmbedder())
    saved = {
        "model": {
            "name": "sentence-transformers/all-MiniLM-L6-v2",
            "revision": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
            "trained_by_us": False,
        },
        "methods": {
            "tfidf": {
                "f1": {"tfidf_weight": 1.0, "threshold": 0.41}, "f0_5": {"tfidf_weight": 1.0, "threshold": 0.64},
            },
            "minilm": {
                "f1": {"tfidf_weight": 0.0, "threshold": 0.57}, "f0_5": {"tfidf_weight": 0.0, "threshold": 0.74},
            },
            "hybrid": {
                "f1": {"tfidf_weight": 0.7, "threshold": 0.52}, "f0_5": {"tfidf_weight": 0.7, "threshold": 0.68},
            },
        },
        "app_rule": {"exact_threshold": 0.80, "paraphrase_threshold": 0.74},
    }
    predictions = seeds.same_pair_predictions(saved, validation, tfidf, minilm)
    for run, predicted in predictions.items():
        result = metrics.classification_metrics(labels, predicted)
        if run == "app_rule":
            app = compare.app_labels(validation, minilm, np.full(len(labels), 0.74))
            saved["app_rule"]["same_pairs"] = compare.app_rule_results(labels, app)
        else:
            method, target = run.split("_", 1)
            saved["methods"][method][target]["same_pairs"] = result
    for method, weight in (("tfidf", 1.0), ("minilm", 0.0), ("hybrid", 0.7)):
        scores = compare.combine(tfidf, minilm, weight)
        saved["methods"][method]["roc_auc"] = float(roc_auc_score(labels, scores))
    majority = metrics.majority_baseline(train["label"].to_numpy(), labels)["majority_label"]
    saved["majority_baseline"] = {
        **metrics.classification_metrics(labels, np.full(len(labels), majority)), "roc_auc": 0.5,
    }
    table = pd.DataFrame({
        "mrpc_idx": validation["idx"],
        "label": labels,
        "tfidf_score": tfidf,
        "minilm_score": minilm,
        "app_lexical_score": wording,
        **{f"{run}_same_pairs": predicted for run, predicted in predictions.items()},
    })
    return saved, table


def make_baseline(frames):
    """Make the earlier TF-IDF results in the same way as tfidf_baseline.py."""
    train = frames["train"]
    scorer = LexicalScorer().fit([*train["sentence1"], *train["sentence2"]])

    def tfidf(frame):
        scores = scorer.score_pairs(list(frame["sentence1"]), list(frame["sentence2"]))
        return metrics.metrics_at(scores, frame["label"].to_numpy(), 0.41)

    return {
        "sizes": {name: len(frame) for name, frame in frames.items()},
        "leakage": loaders.check_split_leakage(frames),
        "majority_baseline_test": metrics.majority_baseline(
            train["label"].to_numpy(), frames["test"]["label"].to_numpy()
        ),
        "tfidf_validation": tfidf(frames["validation"]),
        "tfidf_test": tfidf(frames["test"]),
    }


@lru_cache
def starting_data():
    """Made once because it's slow. Each test changes its own copy."""
    train, validation, test = make_pairs(60, 1), make_pairs(80, 2, first_id=500), make_pairs(90, 3)
    extra = [
        [train["sentence1"][0].upper() + " !", "violin walrus", 0],  # shares a sentence with train (loose)
        ["falcon orchid", validation["sentence2"][0], 1],  # shares a sentence with validation
        ["zebra quartz pepper", "zebra quartz cactus", 1],
        ["Zebra quartz CACTUS", "zebra, quartz pepper", 0],  # the same pair, swapped, with another label
        [*LOOK_ALIKE, 0],
    ]
    extra_rows = pd.DataFrame([[90 + i, *row] for i, row in enumerate(extra)], columns=loaders.MRPC_COLUMNS)
    test = pd.concat([test, extra_rows], ignore_index=True)
    # Validation also needs a pair where the app rule and MiniLM give different answers.
    validation.loc[1, ["sentence1", "sentence2"]] = [f"{text} tundra" for text in LOOK_ALIKE]
    frames = {"train": train, "validation": validation, "test": test}
    return frames, *make_saved_validation(train, validation), make_baseline(frames)


class Project:
    """A made-up project in a temporary folder. `opened` lists every CSV file that pandas opened."""

    def __init__(self, folder, monkeypatch):
        self.monkeypatch = monkeypatch
        self.folder = folder
        self.results, self.data, self.test_dir = folder / "results", folder / "mrpc", folder / "mrpc_final"
        for path in (self.results, self.data, self.test_dir):
            path.mkdir()
        self.opened = []
        self.embedder = WordCountEmbedder()

        self.frames, self.saved, self.table, self.baseline = copy.deepcopy(starting_data())
        train, validation, test = (self.frames[name] for name in ("train", "validation", "test"))

        train.to_csv(self.data / "train.csv", index=False)
        validation.to_csv(self.data / "validation.csv", index=False)
        test.to_csv(self.data / "test.csv", index=False)  # must never be opened
        test.to_csv(self.test_dir / "test.csv", index=False)
        (self.results / "mrpc_test_protocol.md").write_text("made-up protocol\n", encoding="utf-8")
        self.save()

        real_load, real_read = loaders.load_mrpc, pd.read_csv

        def load(split, directory, auto_download=True):
            assert auto_download is False
            return real_load(split, directory, auto_download=False)

        def read_csv(path, *args, **kwargs):
            assert Path(path).is_relative_to(folder), "a test tried to open a file outside its folder"
            self.opened.append(str(Path(path).relative_to(folder).as_posix()))
            return real_read(path, *args, **kwargs)

        def no_download(*args, **kwargs):
            raise AssertionError("a test tried to download data")

        for target, name, value in (
            (final, "load_mrpc", load),
            (pd, "read_csv", read_csv),
            (loaders, "download_mrpc", no_download),
            (final, "RESULTS_DIR", self.results),
            (final, "MRPC_DIR", self.data),
            (final, "TEST_DIR", self.test_dir),
            (final, "get_embedder", lambda: self.embedder),
            (final, "get_settings", Settings),  # reads the settings again each time
            (final, "DATASET_SHA256", {name: final.data_sha256(self.frames[name]) for name in ("train", "validation")}),
            (final, "TEST_SHA256", hashlib.sha256((self.test_dir / "test.csv").read_bytes()).hexdigest()),
            (final, "TEST_DATA_SHA256", final.data_sha256(test)),
            (final, "TEST_PAIRS", len(test)),
            (final, "BOOTSTRAP_SAMPLES", 200),
        ):
            monkeypatch.setattr(target, name, value)
        # These replace any values in the real .env file.
        monkeypatch.setenv("SIMILARITY_EXACT_THRESHOLD", "0.80")
        monkeypatch.setenv("SIMILARITY_PARAPHRASE_THRESHOLD", "0.74")

    def save(self):
        """Save the made-up results, and make their fingerprints match."""
        write_json(self.results / "mrpc_validation.json", self.saved)
        write_json(self.results / "tfidf_baseline.json", self.baseline)
        csv = self.results / "mrpc_validation_predictions.csv"
        self.table.to_csv(csv, index=False, lineterminator="\n")

        def fingerprint(content):
            return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

        self.monkeypatch.setattr(final, "VALIDATION_JSON_SHA256", fingerprint(self.saved))
        self.monkeypatch.setattr(final, "BASELINE_SHA256", fingerprint(self.baseline))
        self.monkeypatch.setattr(final, "VALIDATION_CSV_SHA256", hashlib.sha256(csv.read_bytes()).hexdigest())

    def practise(self):
        return final.practise(self.results, self.data, self.embedder)

    def run(self):
        return final.run_final_test(self.results, self.data, self.test_dir, self.embedder)

    def files(self):
        return {str(path): path.read_bytes() for path in self.folder.rglob("*") if path.is_file()}

    @property
    def record(self):
        return self.results / "mrpc_test_started.json"

    @property
    def output(self):
        return self.results / "mrpc_test.json"

    @property
    def predictions(self):
        return self.results / "mrpc_test_predictions.csv"

    def assert_not_started(self):
        assert not any(name.endswith("test.csv") for name in self.opened)
        self.assert_no_run_record()

    def assert_no_run_record(self):
        assert not self.record.exists() and not self.output.exists() and not self.predictions.exists()


@pytest.fixture
def project(tmp_path, monkeypatch):
    return Project(tmp_path, monkeypatch)


# ---------- Fixed settings ----------

def test_settings_are_the_ones_in_the_protocol():
    assert final.SETTINGS == {
        "tfidf_f1": (1.0, 0.41), "tfidf_f0_5": (1.0, 0.64),
        "minilm_f1": (0.0, 0.57), "minilm_f0_5": (0.0, 0.74),
        "hybrid_f1": (0.7, 0.52), "hybrid_f0_5": (0.7, 0.68),
    }
    assert (final.EXACT_THRESHOLD, final.PARAPHRASE_THRESHOLD) == (0.80, 0.74)
    assert final.MAIN_RUNS == ("tfidf_f0_5", "minilm_f0_5", "hybrid_f0_5", "app_rule", "majority")
    assert final.COMPARISONS == (
        ("hybrid_f0_5", "tfidf_f0_5"), ("hybrid_f0_5", "minilm_f0_5"),
        ("minilm_f0_5", "tfidf_f0_5"), ("app_rule", "minilm_f0_5"),
    )
    assert (final.BOOTSTRAP_SAMPLES, final.BOOTSTRAP_SEED, final.TEST_PAIRS) == (10_000, 42, 1725)
    assert final.TEST_DIR.name == "mrpc_final" and final.TEST_DIR != final.MRPC_DIR


def test_nothing_chooses_a_weight_or_threshold(project, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("tried to choose a setting")

    for module in (compare, seeds, metrics):
        for name in ("choose_settings", "cross_validate", "best_threshold", "best_fbeta_threshold"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, fail)
            assert not hasattr(final, name)
    project.run()


@pytest.mark.parametrize("run", ["tfidf_f1", "tfidf_f0_5", "minilm_f1", "minilm_f0_5", "hybrid_f1", "hybrid_f0_5"])
def test_a_score_equal_to_the_threshold_counts_as_a_paraphrase(monkeypatch, run):
    threshold = final.SETTINGS[run][1]
    scores = np.array([threshold, threshold - 0.000001, 0.0])
    monkeypatch.setattr(final, "score_validation", lambda *args: (scores, scores, np.zeros(3)))
    frame = frame_of(("zebra", "quartz", 1), ("violin", "harbor", 0), ("pepper", "walrus", 0))
    _, table = final.analyse(frame, {"train": frame}, "test", frame, WordCountEmbedder())
    assert table[run].tolist() == [1, 0, 0]


def test_the_app_rule_uses_the_paraphrase_threshold_and_checks_exact_first(monkeypatch):
    minilm = np.array([0.74, 0.739999, 0.0, 1.0])
    monkeypatch.setattr(final, "score_validation", lambda *args: (minilm, minilm, np.zeros(4)))
    frame = frame_of(
        ("zebra", "quartz", 1), ("violin", "harbor", 0), ("pepper", "pepper", 0), ("walrus", "walrus", 1)
    )
    result, table = final.analyse(frame, {"train": frame}, "test", frame, WordCountEmbedder())
    assert table["app_label"].tolist() == ["Paraphrase", "Original", "Exact", "Exact"]
    assert table["app_rule"].tolist() == [1, 0, 1, 1]
    assert result["app_label_counts"] == {
        "Exact": {"mrpc_paraphrase": 1, "mrpc_not_paraphrase": 1},
        "Paraphrase": {"mrpc_paraphrase": 1, "mrpc_not_paraphrase": 0},
        "Original": {"mrpc_paraphrase": 0, "mrpc_not_paraphrase": 1},
    }


def test_the_majority_answer_comes_from_train_labels():
    train = frame_of(("zebra", "quartz", 0), ("violin", "harbor", 0), ("pepper", "walrus", 1))
    test = frame_of(("cactus", "tundra", 1), ("saffron", "glacier", 1), ("pebble", "falcon", 0))
    result, _ = final.analyse(train, {"train": train}, "test", test, WordCountEmbedder())
    assert result["majority_label"] == 0
    assert result["all_pairs"]["metrics"]["majority"] == by_hand([1, 1, 0], [0, 0, 0])


def test_tfidf_is_only_fitted_on_train(project, monkeypatch):
    fitted, real_fit = [], LexicalScorer.fit

    def fit(self, texts):
        fitted.append(list(texts))
        return real_fit(self, texts)

    monkeypatch.setattr(LexicalScorer, "fit", fit)
    project.run()
    train = project.frames["train"]
    assert len(fitted) == 4  # both calculations, for practice and the test
    assert all(texts == [*train["sentence1"], *train["sentence2"]] for texts in fitted)


# ---------- Duplicates and overlap ----------

@pytest.mark.parametrize(
    ("text", "result"),
    [
        ("  Zebra,  QUARTZ!\n", "zebra quartz"),
        ("Ｚｅｂｒａ ①", "zebra 1"),  # NFKC
        ("Straße", "strasse"),  # case folding, not just lowercase
        ("snake_case 42", "snake_case 42"),
        (" ?! ", "?!"),  # nothing would be left, so it uses the exact text
    ],
)
def test_loose_matching(text, result):
    assert final.loose(text) == result


def test_duplicates_are_counted_by_hand():
    frame = frame_of(
        ("zebra", "quartz", 1),
        (" quartz ", "zebra", 0),  # exact: swapped, with another label
        ("ZEBRA!", "quartz", 1),  # loose only
        ("violin", "harbor", 0),
        ("Violin", "harbor", 0),  # loose only, with the same label
        ("pepper", "pepper ", 1),  # the same sentence twice
        ("walrus", "Walrus.", 1),  # the same sentence twice, loose only
    )
    assert final.check_duplicates(frame) == {
        "exact": {
            "repeated_pairs": 1,
            "repeated_pairs_with_conflicting_labels": 1,
            "pairs_with_the_same_sentence_twice": 1,
        },
        "loose": {
            "repeated_pairs": 3,
            "repeated_pairs_with_conflicting_labels": 1,
            "pairs_with_the_same_sentence_twice": 2,
        },
    }


def test_overlap_is_counted_for_every_two_splits():
    splits = {
        "train": frame_of(("zebra", "quartz"), ("violin", "harbor")),
        "validation": frame_of(("Quartz", "zebra"), ("pepper", "walrus")),
        "test": frame_of(("harbor", "violin"), ("cactus", "pepper!")),
    }

    def counts(pairs, sentences):
        return {"shared_pairs": pairs, "shared_sentences": sentences}

    assert final.check_overlap(splits) == {
        "train_validation": {"exact": counts(0, 1), "loose": counts(1, 2)},
        "train_test": {"exact": counts(1, 2), "loose": counts(1, 2)},
        "validation_test": {"exact": counts(0, 0), "loose": counts(0, 1)},
    }


def test_pairs_that_share_either_sentence_with_any_earlier_split_are_found():
    # Both sides need different capital letters and punctuation, so this also checks the earlier splits.
    earlier = {"train": frame_of(("zebra", "Quartz.")), "validation": frame_of(("violin", "HARBOR"))}
    frame = frame_of(
        ("ZEBRA!", "pepper"), ("pepper", "quartz"), ("pepper", "Violin"), ("harbor", "walrus"), ("walrus", "pepper"),
    )
    assert final.shares_a_sentence(frame, earlier).tolist() == [True, True, True, True, False]


def test_results_without_shared_sentences_use_the_same_predictions():
    train, other = make_pairs(40, 1), make_pairs(30, 4)
    test = make_pairs(60, 3)
    test.loc[:9, "sentence1"] = train["sentence2"][:10].str.upper()
    test.loc[10:14, "sentence2"] = other["sentence1"][:5].to_numpy()
    result, table = final.analyse(train, {"train": train, "validation": other}, "test", test, WordCountEmbedder())

    kept = np.arange(60) >= 15
    want = expected(train, test)
    labels = test["label"].to_numpy()
    part = result["without_shared_sentences"]
    assert part["earlier_splits"] == ["train", "validation"]
    assert (part["pairs_removed"], part["pairs_left"]) == (15, 45)
    assert part["paraphrases_left"] == labels[kept].sum() != labels.sum()
    assert part["results"]["metrics"] == {
        run: by_hand(labels[kept], predicted[kept]) for run, predicted in want.predictions.items()
    }
    for method, scores in want.scores.items():
        assert part["results"]["roc_auc"][method] == pytest.approx(roc_auc_score(labels[kept], scores[kept]))
    assert table["shares_sentence_with_earlier_split"].tolist() == [1] * 15 + [0] * 45
    assert result["pairs"] == 60  # the main results keep every pair
    assert result["all_pairs"]["metrics"] == {
        run: by_hand(labels, predicted) for run, predicted in want.predictions.items()
    }


def test_no_pairs_left_or_only_one_class_does_not_stop_the_test():
    train = make_pairs(20, 1)
    # Every pair shares a sentence, so none are left.
    result, _ = final.analyse(train, {"train": train}, "test", train, WordCountEmbedder())
    assert result["without_shared_sentences"]["results"] is None
    assert result["without_shared_sentences"]["pairs_left"] == 0
    final.print_results(result)

    # Only paraphrases are left.
    test = pd.concat([train[train["label"] == 0], frame_of(("falcon", "orchid", 1))], ignore_index=True)
    result, _ = final.analyse(train, {"train": train}, "test", test, WordCountEmbedder())
    left = result["without_shared_sentences"]["results"]
    assert left["roc_auc"] == {"tfidf": None, "minilm": None, "hybrid": None, "majority": 0.5}
    assert all(row["false_positive_rate"] is None for row in left["metrics"].values())
    json.dumps(result, allow_nan=False)
    final.print_results(result)


# ---------- Bootstrap ----------

def test_pairs_are_grouped_through_other_pairs():
    frame = frame_of(
        ("zebra", "quartz"),
        ("violin", "harbor"),
        ("pepper", "QUARTZ!"),  # same group as the first pair
        ("cactus", "tundra"),
        ("harbor", "pepper"),  # joins the first two groups
        ("saffron", "saffron"),
    )
    a, b, c, d, e, f = final.sentence_groups(frame)
    assert a == b == c == e
    assert len({a, d, f}) == 3
    assert sorted({a, d, f}) == [0, 1, 2]


def bootstrap_by_hand(labels, predictions, groups, samples):
    """Redraw each sample one pair at a time, using the same random numbers."""
    count = max(groups) + 1
    drawn = np.random.default_rng(42).multinomial(count, [1 / count] * count, size=samples)
    differences = {}
    for times in drawn:
        rows = [i for i, group in enumerate(groups) for _ in range(times[group])]
        measured = {}
        for run, predicted in predictions.items():
            result = by_hand([labels[i] for i in rows], [predicted[i] for i in rows])
            measured[run] = (result["f0_5"].expected, getattr(result["false_positive_rate"], "expected", 0.0))
        for first, second in final.COMPARISONS:
            for name, x, y in zip(("f0_5", "false_positive_rate"), measured[first], measured[second], strict=True):
                differences.setdefault((first, second, name), []).append(x - y)
    return differences


def test_bootstrap_matches_a_calculation_by_hand(monkeypatch):
    monkeypatch.setattr(final, "BOOTSTRAP_SAMPLES", 700)  # more than one batch
    rng = np.random.default_rng(5)
    # With only a few non-paraphrases and groups, some samples have no non-paraphrases.
    labels = np.array([0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 0, 1])
    groups = np.array([0, 0, 1, 1, 2, 3, 3, 3, 4, 5, 6, 6])
    runs = ("tfidf_f0_5", "minilm_f0_5", "hybrid_f0_5", "app_rule")
    predictions = {run: rng.integers(0, 2, 12) for run in runs}
    differences = bootstrap_by_hand(labels, predictions, groups, 700)

    rows = final.compare_with_bootstrap(labels, predictions, groups)
    assert [(row["first"], row["second"]) for row in rows] == list(final.COMPARISONS)
    for row in rows:
        first, second = (by_hand(labels, predictions[row[side]]) for side in ("first", "second"))
        for name in ("f0_5", "false_positive_rate"):
            low, high = np.percentile(differences[row["first"], row["second"], name], [2.5, 97.5])
            assert row[name]["difference"] == pytest.approx(first[name].expected - second[name].expected)
            assert (row[name]["low"], row[name]["high"]) == (pytest.approx(low), pytest.approx(high))
            assert row[name]["includes_0"] == (low <= 0 <= high)


def test_bootstrap_ranges_show_the_direction_and_use_the_same_samples():
    labels = np.array([1, 0] * 20)
    right, wrong = labels.copy(), 1 - labels
    predictions = {"hybrid_f0_5": right, "tfidf_f0_5": wrong, "minilm_f0_5": wrong, "app_rule": wrong}
    rows = final.compare_with_bootstrap(labels, predictions, np.arange(40))

    hybrid, _, minilm, app = rows
    assert hybrid["f0_5"] == {"difference": 1.0, "low": 1.0, "high": 1.0, "includes_0": False}
    assert hybrid["false_positive_rate"] == {"difference": -1.0, "low": -1.0, "high": -1.0, "includes_0": False}
    # The same predictions must give exactly 0 in every sample.
    for row in (minilm, app):
        for name in ("f0_5", "false_positive_rate"):
            assert row[name] == {"difference": 0.0, "low": 0.0, "high": 0.0, "includes_0": True}


def test_bootstrap_f0_5_counts_as_0_when_it_cannot_be_calculated():
    # Only the first pair is a paraphrase, so some samples have none. In those samples, Hybrid flags
    # nothing, so its F0.5 can't be calculated. TF-IDF's F0.5 is always 0.
    labels = np.array([1, 0, 0])
    right, wrong = np.array([1, 0, 0]), np.array([0, 1, 1])
    predictions = {"hybrid_f0_5": right, "tfidf_f0_5": wrong, "minilm_f0_5": wrong, "app_rule": wrong}
    [row, *_] = final.compare_with_bootstrap(labels, predictions, np.arange(3))
    assert row["f0_5"] == {"difference": 1.0, "low": 0.0, "high": 1.0, "includes_0": True}


def test_analysis_uses_the_groups_seed_and_number_of_samples(monkeypatch):
    monkeypatch.setattr(final, "BOOTSTRAP_SAMPLES", 150)
    train, test = make_pairs(30, 1), make_pairs(40, 3)
    test.loc[:15, "sentence1"] = "zebra quartz violin"  # 16 pairs in one group
    result, table = final.analyse(train, {"train": train}, "test", test, WordCountEmbedder())

    groups = final.sentence_groups(test)
    assert groups.max() + 1 == result["bootstrap"]["groups"] == 25
    assert (result["bootstrap"]["samples"], result["bootstrap"]["seed"]) == (150, 42)
    predictions = {run: table[run].to_numpy() for run in ALL_RUNS[:-1]}
    differences = bootstrap_by_hand(test["label"].to_numpy(), predictions, groups, 150)
    for row in result["bootstrap"]["comparisons"]:
        low, high = np.percentile(differences[row["first"], row["second"], "f0_5"], [2.5, 97.5])
        assert (row["f0_5"]["low"], row["f0_5"]["high"]) == (pytest.approx(low), pytest.approx(high))


# ---------- Practice ----------

PRACTICE_CHECKS = [
    *(f"metrics: {run}" for run in ALL_RUNS),
    *(f"ROC-AUC: {method}" for method in ("tfidf", "minilm", "hybrid")),
    "app label counts",
    *(f"each pair: {c}" for c in ("mrpc_idx", "label", "tfidf_score", "minilm_score", "app_lexical_score")),
    *(f"each pair: {run}" for run in ALL_RUNS[:-1]),
    "earlier TF-IDF validation results",
]


def test_practice_matches_uses_only_train_and_validation_and_saves_nothing(project, capsys):
    before = project.files()
    assert final.main([]) == 0
    assert project.opened == ["mrpc/train.csv", "mrpc/validation.csv", "results/mrpc_validation_predictions.csv"]
    assert project.files() == before
    printed = capsys.readouterr()
    assert "PRACTICE ONLY" in printed.out and "25 of 25 match exactly" in printed.out
    assert "DIFFERENT" not in printed.out and printed.err == ""
    assert not any(word in printed.out.lower() for word in WORDS)

    result, checks, _, _ = project.practise()
    assert list(checks) == PRACTICE_CHECKS and all(checks.values())
    assert result["split"] == "validation" and result["pairs"] == 80
    assert list(result["duplicates"]) == ["train", "validation"] and list(result["overlap"]) == ["train_validation"]
    assert result["without_shared_sentences"]["earlier_splits"] == ["train"]


def test_practice_still_works_without_any_test_file_or_fingerprint(project, monkeypatch):
    (project.data / "test.csv").unlink()
    (project.test_dir / "test.csv").unlink()
    monkeypatch.setattr(final, "TEST_SHA256", None)
    assert final.main([]) == 0


def make_one_difference(project, check):
    """Make one saved value very slightly different."""
    kind, _, name = check.partition(": ")
    if kind == "metrics":
        if name == "majority":
            row = project.saved["majority_baseline"]
        else:
            row = seeds.original_metrics(project.saved, name, "same_pairs")
        row["f0_5"] += 1e-12
    elif kind == "ROC-AUC":
        project.saved["methods"][name]["roc_auc"] += 1e-12
    elif kind == "app label counts":
        project.saved["app_rule"]["same_pairs"]["label_counts"]["Exact"]["mrpc_paraphrase"] += 1
    elif kind == "earlier TF-IDF validation results":
        project.baseline["tfidf_validation"]["roc_auc"] += 1e-12
    elif name.endswith("_score"):
        project.table.loc[7, name] += 0.000001
    elif name == "mrpc_idx":
        project.table.loc[7, name] += 1
    else:
        column = "label" if name == "label" else f"{name}_same_pairs"
        project.table.loc[7, column] = 1 - project.table.loc[7, column]
    project.save()


@pytest.mark.parametrize("check", PRACTICE_CHECKS)
def test_one_small_difference_is_reported_and_stops_the_final_test(project, capsys, check):
    make_one_difference(project, check)
    before = project.files()
    assert final.main([]) == 1
    printed = capsys.readouterr()
    assert [line for line in printed.out.splitlines() if "DIFFERENT" in line] == [f"  DIFFERENT: {check}"]
    assert "24 of 25 match exactly" in printed.out
    assert "Don't change the settings" in printed.err

    with pytest.raises(final.CheckFailed) as refused:
        project.run()
    assert str(refused.value) == f"Practice doesn't match the saved validation results: {check}"
    assert project.files() == before
    project.assert_not_started()


def test_different_majority_roc_auc_is_also_reported(project):
    project.saved["majority_baseline"]["roc_auc"] = 0.6
    project.save()
    assert not project.practise()[1]["metrics: majority"]


def test_earlier_tfidf_results_use_unrounded_scores(monkeypatch):
    # These scores would be equal after rounding to six decimals, which would change ROC-AUC to 0.5.
    scores = np.array([0.5000001, 0.5000002])
    monkeypatch.setattr(LexicalScorer, "score_pairs", lambda *args: scores)
    frame = frame_of(("zebra", "quartz", 0), ("violin", "harbor", 1))
    result = final.earlier_tfidf_results(frame, frame)
    assert result == {"threshold": 0.41, "accuracy": 0.5, "f1": pytest.approx(2 / 3), "roc_auc": 1.0}


# ---------- Checks before the test data is loaded ----------

def change_file(path):
    path.write_text(path.read_text(encoding="utf-8").replace("0.41", "0.42"), encoding="utf-8")


def change_data(path):
    frame = pd.read_csv(path)
    frame.loc[3, "label"] = 1 - frame.loc[3, "label"]
    frame.to_csv(path, index=False)


REFUSALS = {
    "no fingerprint": (
        lambda p: p.monkeypatch.setattr(final, "TEST_SHA256", None),
        "haven't both been prepared",
    ),
    "no loaded-table fingerprint": (
        lambda p: p.monkeypatch.setattr(final, "TEST_DATA_SHA256", None),
        "haven't both been prepared",
    ),
    "run record exists": (lambda p: p.record.write_text("{}"), "mrpc_test_started.json already exists"),
    "results exist": (lambda p: p.output.write_text("{}"), "mrpc_test.json already exists"),
    "predictions exist": (lambda p: p.predictions.write_text(""), "mrpc_test_predictions.csv already exists"),
    "no protocol": (lambda p: (p.results / "mrpc_test_protocol.md").unlink(), "protocol.md is missing"),
    "no test file": (lambda p: (p.test_dir / "test.csv").unlink(), "test file is missing"),
    "changed results": (lambda p: change_file(p.results / "mrpc_validation.json"), "mrpc_validation.json has changed"),
    "changed baseline": (lambda p: change_file(p.results / "tfidf_baseline.json"), "baseline.json has changed"),
    "changed predictions": (
        lambda p: (p.results / "mrpc_validation_predictions.csv").write_text("mrpc_idx\n1\n"),
        "predictions.csv has changed",
    ),
    "changed train data": (lambda p: change_data(p.data / "train.csv"), "train data doesn't match"),
    "changed validation data": (lambda p: change_data(p.data / "validation.csv"), "validation data doesn't match"),
    ".env Exact": (lambda p: p.monkeypatch.setenv("SIMILARITY_EXACT_THRESHOLD", "0.81"), "current thresholds"),
    ".env Paraphrase": (
        lambda p: p.monkeypatch.setenv("SIMILARITY_PARAPHRASE_THRESHOLD", "0.73"), "current thresholds",
    ),
    "other Exact threshold in compare_methods": (
        lambda p: p.monkeypatch.setattr(final, "PROVISIONAL_EXACT", 0.9), "fixed app thresholds",
    ),
    "other MiniLM version": (lambda p: p.monkeypatch.setattr(final, "EMBEDDING_REVISION", "other"), "MiniLM version"),
}


@pytest.mark.parametrize("name", REFUSALS)
def test_final_test_refuses_before_loading_the_test_data(project, name):
    change, message = REFUSALS[name]
    change(project)
    project.opened.clear()
    before = project.files()
    with pytest.raises(final.CheckFailed, match=message):
        project.run()
    assert project.files() == before
    assert not any(opened.endswith("test.csv") for opened in project.opened)


def test_existing_run_record_refuses_before_loading_test_data(project):
    project.record.write_text("{}")

    with pytest.raises(final.CheckFailed, match="mrpc_test_started.json already exists"):
        project.run()

    assert project.opened == []
    assert project.record.exists() and not project.output.exists() and not project.predictions.exists()


def test_raw_test_csv_fingerprint_mismatch_does_not_load_or_start(project):
    path = project.test_dir / "test.csv"
    path.write_bytes(path.read_bytes() + b" ")

    with pytest.raises(final.CheckFailed, match="raw test CSV"):
        project.run()

    project.assert_not_started()


def test_loaded_table_fingerprint_mismatch_does_not_create_run_record(project, monkeypatch):
    monkeypatch.setattr(
        final,
        "practise",
        lambda *args: ({}, {"practice": True}, project.frames["train"], project.frames["validation"]),
    )
    monkeypatch.setattr(final, "TEST_DATA_SHA256", "0" * 64)

    with pytest.raises(final.CheckFailed, match="loaded-table fingerprint"):
        project.run()

    assert any(name.endswith("mrpc_final/test.csv") for name in project.opened)
    project.assert_no_run_record()


@pytest.mark.parametrize("run", list(final.SETTINGS))
@pytest.mark.parametrize("setting", ["tfidf_weight", "threshold"])
def test_any_different_saved_setting_is_refused(project, run, setting):
    method, target = run.split("_", 1)
    project.saved["methods"][method][target][setting] += 0.01
    project.save()
    with pytest.raises(final.CheckFailed, match=f"settings for {run} don't match"):
        project.run()
    project.assert_not_started()


@pytest.mark.parametrize("setting", ["exact_threshold", "paraphrase_threshold"])
def test_different_saved_app_thresholds_are_refused(project, setting):
    project.saved["app_rule"][setting] += 0.01
    project.save()
    with pytest.raises(final.CheckFailed, match="fixed app thresholds"):
        project.run()
    project.assert_not_started()


def test_a_wrong_model_is_refused(project, capsys):
    class WrongModel:
        def encode(self, texts):
            raise EmbeddingError("wrong model version")

    project.embedder = WrongModel()
    assert final.main(["--final-test"]) == 1
    assert "Stopped: wrong model version" in capsys.readouterr().err
    project.assert_not_started()


def test_windows_line_endings_do_not_change_fingerprints(project):
    for path in project.results.iterdir():
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    for path in (project.data / "train.csv", project.data / "validation.csv"):
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert all(project.practise()[1].values())


def test_the_final_test_needs_its_flag(project):
    assert final.main([]) == 0
    with pytest.raises(SystemExit):
        final.main(["final-test"])
    project.assert_not_started()


# ---------- The final test ----------

def test_test_table_is_validated_before_record_and_reused_for_analysis(project, monkeypatch):
    loaded, real_load = [], final.load_mrpc
    monkeypatch.setattr(final, "version", lambda name: "synthetic")
    monkeypatch.setattr(
        final,
        "practise",
        lambda *args: ({}, {"practice": True}, project.frames["train"], project.frames["validation"]),
    )

    def load(split, *args, **kwargs):
        frame = real_load(split, *args, **kwargs)
        if split == "test":
            assert not project.record.exists()
            loaded.append(frame)
        return frame

    monkeypatch.setattr(final, "load_mrpc", load)
    def finish(record, baseline, splits, test, embedder, results_path, predictions_path):
        assert project.record.exists()
        assert test is loaded[0]
        return {"run_record": record}

    monkeypatch.setattr(final, "_test_once", finish)
    output = project.run()

    record = json.loads(project.record.read_text(encoding="utf-8"))
    assert record == output["run_record"] == json.loads(project.record.read_text(encoding="utf-8"))
    assert record["started_at"].endswith("+00:00")
    assert record["test_csv_sha256"] == final.TEST_SHA256
    assert record["test_data_sha256"] == final.TEST_DATA_SHA256
    assert record["protocol_sha256"] == hashlib.sha256(b"made-up protocol\n").hexdigest()
    assert record["settings"] == {
        "weights_and_thresholds": {run: list(setting) for run, setting in final.SETTINGS.items()},
        "app_exact": 0.80,
        "app_paraphrase": 0.74,
    }
    assert {"evaluation/final_mrpc_test.py", "evaluation/metrics.py", "similarity.py"} <= set(record["code_sha256"])
    script = Path(final.__file__).read_bytes().replace(b"\r\n", b"\n")
    assert record["code_sha256"]["evaluation/final_mrpc_test.py"] == hashlib.sha256(script).hexdigest()
    assert {"python", "numpy", "scikit-learn", "torch"} <= set(record["environment"])
    assert project.opened == ["mrpc_final/test.csv"]


@pytest.mark.parametrize("error", [RuntimeError("crash"), KeyboardInterrupt(), MemoryError()])
def test_after_a_crash_the_record_stays_and_the_test_cannot_run_again(project, monkeypatch, capsys, error):
    monkeypatch.setattr(final, "version", lambda name: "synthetic")
    monkeypatch.setattr(
        final,
        "practise",
        lambda *args: ({}, {"practice": True}, project.frames["train"], project.frames["validation"]),
    )

    def crash(*args, **kwargs):
        assert args[2] == "test"
        assert project.record.exists()
        raise error

    monkeypatch.setattr(final, "analyse", crash)
    with pytest.raises(type(error)):
        project.run()
    assert "counts as started" in capsys.readouterr().err
    assert project.record.exists() and not project.output.exists() and not project.predictions.exists()

    project.opened.clear()
    with pytest.raises(final.CheckFailed, match="mrpc_test_started.json already exists"):
        project.run()
    assert project.opened == []


def drop_last(frame):
    return frame.iloc[:-1]


def blank_sentence(frame):
    return frame.assign(sentence2=["   ", *frame["sentence2"][1:]])


def missing_sentence(frame):
    return frame.assign(sentence1=[None, *frame["sentence1"][1:]])


def repeated_id(frame):
    return frame.assign(idx=[frame["idx"][1], *frame["idx"][1:]])


def other_label(frame):
    return frame.assign(label=[2, *frame["label"][1:]])


def one_class(frame):
    return frame.assign(label=1)


def other_columns(frame):
    return frame[["sentence1", "idx", "sentence2", "label"]]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (drop_last, "94 pairs, not 95"),
        (blank_sentence, "missing values"),
        (missing_sentence, "missing values"),
        (repeated_id, "repeated IDs"),
        (other_label, "must be 0 and 1"),
        (one_class, "must be 0 and 1"),
        (other_columns, "columns"),
    ],
)
def test_bad_test_data_stops_before_anything_is_analysed(project, monkeypatch, change, message):
    path = project.test_dir / "test.csv"
    change(project.frames["test"]).to_csv(path, index=False)
    # Match both fingerprints so the structural checks find the problem.
    loaded = pd.read_csv(path)
    monkeypatch.setattr(final, "TEST_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    monkeypatch.setattr(final, "TEST_DATA_SHA256", final.data_sha256(loaded))
    monkeypatch.setattr(
        final,
        "practise",
        lambda *args: ({}, {"practice": True}, project.frames["train"], project.frames["validation"]),
    )
    analysed, real = [], final.analyse
    monkeypatch.setattr(final, "analyse", lambda *args: (analysed.append(args[2]), real(*args))[1])

    with pytest.raises(final.CheckFailed, match=message):
        project.run()
    assert analysed == []
    assert any(name.endswith("mrpc_final/test.csv") for name in project.opened)
    project.assert_no_run_record()


def test_test_data_with_another_fingerprint_is_refused(project):
    change_data(project.test_dir / "test.csv")
    with pytest.raises(final.CheckFailed, match="raw test CSV"):
        project.run()
    project.assert_not_started()


def test_a_complete_final_test_gives_the_expected_results(project, capsys):
    before = project.files()
    assert final.main(["--final-test"]) == 0
    train, validation, test = (project.frames[name] for name in ("train", "validation", "test"))
    labels = test["label"].to_numpy()
    want = expected(train, test)
    # If two methods gave the same answers, mixing them up wouldn't be noticed.
    assert len({tuple(predicted) for predicted in want.predictions.values()}) == len(ALL_RUNS)
    assert set(want.app) == {"Exact", "Paraphrase", "Original"}

    output = json.loads(project.output.read_text(encoding="utf-8"))
    result = output["results"]
    assert (result["split"], result["pairs"]) == ("test", 95)
    assert (result["paraphrases"], result["not_paraphrases"]) == (labels.sum(), 95 - labels.sum())
    assert list(result["all_pairs"]["metrics"]) == ALL_RUNS
    assert result["all_pairs"]["metrics"] == {
        run: by_hand(labels, predicted) for run, predicted in want.predictions.items()
    }
    assert result["all_pairs"]["roc_auc"] == {
        **{method: pytest.approx(roc_auc_score(labels, scores)) for method, scores in want.scores.items()},
        "majority": 0.5,
    }
    assert result["app_label_counts"] == {
        name: {
            "mrpc_paraphrase": sum(a == name and y == 1 for a, y in zip(want.app, labels, strict=True)),
            "mrpc_not_paraphrase": sum(a == name and y == 0 for a, y in zip(want.app, labels, strict=True)),
        }
        for name in ("Exact", "Paraphrase", "Original")
    }
    assert output["main_results"] == ["tfidf_f0_5", "minilm_f0_5", "hybrid_f0_5", "app_rule", "majority"]
    assert output["earlier_tfidf_results"]["all_match"] is True

    # Duplicates and overlap
    assert list(result["duplicates"]) == ["train", "validation", "test"]
    assert result["duplicates"]["test"]["exact"]["repeated_pairs"] == 0
    assert result["duplicates"]["test"]["loose"]["repeated_pairs"] == 1
    assert result["duplicates"]["test"]["loose"]["repeated_pairs_with_conflicting_labels"] == 1
    assert list(result["overlap"]) == ["train_validation", "train_test", "validation_test"]
    assert result["overlap"]["train_test"]["exact"]["shared_sentences"] == 0
    assert result["overlap"]["train_test"]["loose"]["shared_sentences"] == 1
    assert result["overlap"]["validation_test"]["exact"]["shared_sentences"] == 1
    without = result["without_shared_sentences"]
    assert (without["earlier_splits"], without["pairs_removed"]) == (["train", "validation"], 2)

    # Each pair's results
    table = pd.read_csv(project.predictions)
    assert list(table) == [
        "mrpc_idx", "label", "tfidf_score", "minilm_score", "app_lexical_score", *ALL_RUNS[:-1],
        "app_label", "shares_sentence_with_earlier_split",
    ]
    assert table["mrpc_idx"].tolist() == test["idx"].tolist() and table["label"].tolist() == labels.tolist()
    assert table["tfidf_score"].tolist() == pytest.approx(want.scores["tfidf"].tolist())
    assert table["minilm_score"].tolist() == pytest.approx(want.scores["minilm"].tolist())
    assert table["app_lexical_score"].tolist() == pytest.approx(want.wording.tolist())
    for run in ALL_RUNS[:-1]:
        assert table[run].tolist() == want.predictions[run].tolist()
    assert table["app_label"].tolist() == want.app
    assert table["shares_sentence_with_earlier_split"].tolist() == [0] * 90 + [1, 1, 0, 0, 0]

    # Only three new files, with no words from the sentences
    after = project.files()
    new = {str(project.record), str(project.output), str(project.predictions)}
    assert set(after) - set(before) == new
    assert {path: after[path] for path in before} == before
    printed = capsys.readouterr()
    saved = " ".join([*(after[path].decode() for path in new), printed.out, printed.err]).lower()
    assert not any(word in saved for word in [*WORDS, "incomprehensib", "uncharacteristic"])
    assert printed.err == ""


def test_saved_results_explain_their_limits(project):
    notes = " ".join(project.run()["notes"])
    for text in (
        "This is a binary test", "doesn't validate Exact", "don't show how well the app detects plagiarism",
        "run on this test set twice before", "we don't claim that all our planning was blind",
        "more than one split", "includes 0", "unrounded scores",
    ):
        assert text in notes


def test_the_final_test_only_runs_once(project):
    project.run()
    before = project.files()
    project.opened.clear()
    with pytest.raises(final.CheckFailed, match="already exists"):
        project.run()
    assert project.files() == before and project.opened == []


@pytest.mark.parametrize("name", ["output", "predictions"])
def test_results_saved_during_the_test_are_not_overwritten(project, monkeypatch, name):
    path, real = getattr(project, name), final.compare_baseline

    def save_first(*args):
        path.write_text("someone else's results")
        return real(*args)

    monkeypatch.setattr(final, "compare_baseline", save_first)
    with pytest.raises(FileExistsError):
        project.run()
    assert path.read_text() == "someone else's results"


def test_a_run_record_saved_during_practice_is_not_overwritten(project, monkeypatch):
    real = final.practise

    def save_first(*args):
        result = real(*args)
        project.record.write_text("another run")
        return result

    monkeypatch.setattr(final, "practise", save_first)
    with pytest.raises(FileExistsError):
        project.run()
    assert project.record.read_text() == "another run"
    assert not any(opened.endswith("test.csv") for opened in project.opened)


@pytest.mark.parametrize(
    ("section", "key"),
    [
        ("sizes", "test"),
        ("leakage", "train_test_sentence_overlap"),
        ("majority_baseline_test", "majority_label"),
        ("majority_baseline_test", "accuracy"),
        ("majority_baseline_test", "f1"),
        ("majority_baseline_test", "roc_auc"),
        ("tfidf_test", "threshold"),
        ("tfidf_test", "accuracy"),
        ("tfidf_test", "f1"),
        ("tfidf_test", "roc_auc"),
    ],
)
def test_differences_from_the_earlier_tfidf_results_are_reported_but_nothing_is_changed(project, capsys, section, key):
    saved = project.baseline[section][key]
    project.baseline[section][key] = saved + (1 if isinstance(saved, int) else 1e-12)
    project.save()
    before = project.files()

    assert final.main(["--final-test"]) == 0
    assert "WARNING: these results don't match" in capsys.readouterr().err
    output = json.loads(project.output.read_text(encoding="utf-8"))
    earlier = output["earlier_tfidf_results"]
    assert earlier["all_match"] is False
    assert [name for name, check in earlier["checks"].items() if not check["matches"]] == [section]
    assert earlier["checks"][section]["saved"] == project.baseline[section]
    assert earlier["checks"][section]["found"][key] == saved

    want = expected(project.frames["train"], project.frames["test"])
    labels = project.frames["test"]["label"]
    assert output["results"]["all_pairs"]["metrics"] == {
        run: by_hand(labels, predicted) for run, predicted in want.predictions.items()
    }
    after = project.files()
    assert {path: after[path] for path in before} == before
