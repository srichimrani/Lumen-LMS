"""Tests of Module C's labels and reports. They need no model, ChromaDB or datasets.

The thresholds here are only examples. They aren't recommended settings for the app.
"""
import copy
import json

import numpy as np
import pytest

from app.engine.aggregate import create_report
from app.engine.similarity import LabelledSentence, LexicalScorer, Thresholds, label_sentences
from app.schemas.similarity import ReportOut

THRESHOLDS = Thresholds(exact=0.75, paraphrase=0.5)
DROPOUT = "Dropout randomly disables neurons during every training step."


def candidate(text, cosine, student="2", assignment="10"):
    return {"sentence": text, "source_student": student, "source_assignment": assignment, "cosine": cosine}


def matches_for(*candidate_lists):
    """One sentence for each list of matches."""
    return [
        {
            "sentence": {"text": f"Sentence {i}", "student": "1", "assignment_id": "10", "sent_idx": i},
            "candidates": candidates,
        }
        for i, candidates in enumerate(candidate_lists)
    ]


@pytest.fixture
def lexical(monkeypatch):
    """Set lexical scores by the matching sentence's text. Returns the scores and the size of each batch."""
    scores, batches = {}, []

    def score_pairs(self, a, b):
        assert len(a) == len(b)
        batches.append(len(a))
        return np.array([scores[text] for text in b], dtype=np.float32)

    monkeypatch.setattr(LexicalScorer, "score_pairs", score_pairs)
    return scores, batches


# ---------- Labels ----------

def test_labels_use_the_real_lexical_scorer():
    matches = matches_for(
        [candidate(DROPOUT.upper(), 0.2)],
        [candidate("At each step of training, some units are switched off by chance.", 0.8)],
        [candidate("Karachi is a large coastal city.", 0.1)],
    )
    for m in matches:
        m["sentence"]["text"] = DROPOUT

    results = label_sentences(matches, THRESHOLDS)

    assert [r.label for r in results] == ["Exact", "Paraphrase", "Original"]
    # Exact uses the lexical score, and the others use cosine. Capital letters don't matter.
    assert [r.score for r in results] == [1.0, 0.8, 0.1]


@pytest.mark.parametrize(
    ("lexical_score", "cosine", "label", "score"),
    [
        (0.75, 0.0, "Exact", 0.75),  # equal to the Exact threshold
        (0.75, 1.0, "Exact", 0.75),  # Exact is checked first
        (0.74, 0.5, "Paraphrase", 0.5),  # equal to the Paraphrase threshold
        (0.74, 0.49, "Original", 0.49),
    ],
)
def test_scores_at_and_below_each_threshold(lexical, lexical_score, cosine, label, score):
    lexical[0]["match"] = lexical_score
    [result] = label_sentences(matches_for([candidate("match", cosine)]), THRESHOLDS)
    assert (result.label, result.score) == (label, score)
    assert (result.source is None) == (label == "Original")


def test_tiny_calculation_errors_do_not_change_the_label(lexical):
    # LexicalScorer uses float32, which stores 0.7 as 0.69999999.
    lexical[0].update({"almost 0.7": 0.7, "almost 1": 0.9999996})
    for text, score in (("almost 0.7", 0.7), ("almost 1", 1.0)):
        [result] = label_sentences(matches_for([candidate(text, 0.0)]), Thresholds(exact=score, paraphrase=1.0))
        assert (result.label, result.score) == ("Exact", score)


def test_every_match_is_checked_not_only_the_first(lexical):
    lexical[0].update({"a": 0.1, "b": 0.2, "c": 0.3, "d": 0.4, "e": 0.9})
    exact = [candidate("a", 0.9), candidate("b", 0.8), candidate("c", 0.7), candidate("d", 0.6), candidate("e", 0.5)]
    paraphrase = [candidate("a", 0.1), candidate("b", 0.2), candidate("c", 0.6)]  # in case they aren't sorted

    results = label_sentences(matches_for(exact, paraphrase), THRESHOLDS)

    assert results == [LabelledSentence("Exact", exact[4], 0.9), LabelledSentence("Paraphrase", paraphrase[2], 0.6)]


def test_exact_source_has_the_highest_lexical_score(lexical):
    lexical[0].update({"good": 0.8, "best": 0.95})
    candidates = [candidate("good", 0.99), candidate("best", 0.6)]
    assert label_sentences(matches_for(candidates), THRESHOLDS) == [LabelledSentence("Exact", candidates[1], 0.95)]


def test_the_other_score_breaks_ties_then_the_first_match_is_used(lexical):
    lexical[0].update({"exact": 0.9, "low": 0.1, "high": 0.3})
    exact = [candidate("exact", 0.6), candidate("exact", 0.7, "3")]
    paraphrase = [candidate("low", 0.8), candidate("high", 0.8, "3")]
    same = [candidate("exact", 0.7, "4"), candidate("exact", 0.7, "3")]

    results = label_sentences(matches_for(exact, paraphrase, same), THRESHOLDS)

    assert [(r.label, r.source["source_student"]) for r in results] == [
        ("Exact", "3"), ("Paraphrase", "3"), ("Exact", "4"),
    ]


def test_original_has_no_source_and_uses_the_best_cosine(lexical):
    lexical[0]["match"] = 0.1
    results = label_sentences(matches_for([candidate("match", 0.2), candidate("match", 0.4)], []), THRESHOLDS)
    assert results == [LabelledSentence("Original", None, 0.4), LabelledSentence("Original", None, 0.0)]


@pytest.mark.parametrize(("cosine", "expected"), [(-0.3, 0.0), (1.0000001, 1.0)])
def test_scores_are_kept_between_0_and_1(lexical, cosine, expected):
    lexical[0]["match"] = 0.1
    [result] = label_sentences(matches_for([candidate("match", cosine)]), THRESHOLDS)
    assert result.score == expected


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_invalid_scores_are_rejected(lexical, bad):
    lexical[0].update({"good": 0.9, "bad": bad})
    with pytest.raises(ValueError, match="finite"):
        label_sentences(matches_for([candidate("good", 0.9), candidate("good", bad)]), THRESHOLDS)
    with pytest.raises(ValueError, match="finite"):
        label_sentences(matches_for([candidate("good", 0.9), candidate("bad", 0.9)]), THRESHOLDS)


@pytest.mark.parametrize("bad", [-0.01, 1.01, float("nan"), float("inf")])
def test_invalid_thresholds_are_rejected(bad):
    with pytest.raises(ValueError, match="exact threshold"):
        Thresholds(exact=bad, paraphrase=0.5)
    with pytest.raises(ValueError, match="paraphrase threshold"):
        Thresholds(exact=0.5, paraphrase=bad)


def test_thresholds_must_be_chosen_and_can_be_0_or_1():
    Thresholds(exact=0, paraphrase=1)
    with pytest.raises(TypeError):
        Thresholds()


def test_all_matches_are_scored_in_one_batch(lexical):
    scores, batches = lexical
    scores["match"] = 0.1
    label_sentences(matches_for([candidate("match", 0.1)] * 5, [], [candidate("match", 0.1)] * 2), THRESHOLDS)
    assert batches == [7]


# ---------- Reports ----------

def test_report_with_several_sources(lexical):
    lexical[0].update({"copied": 0.9, "different": 0.1})
    matches = matches_for(
        [candidate("different", 0.6, "3", "11")],
        [candidate("copied", 0.9, "2", "10"), candidate("copied", 0.8, "3", "11")],  # counts once, for student 2
        [candidate("different", 0.2, "4", "10")],
        [candidate("copied", 0.7, "2", "10")],
        [candidate("different", 0.8, "2", "11")],  # the same student, but another assignment
    )
    assert create_report(matches, THRESHOLDS) == {
        "similar_pct": 80.0,
        "new_pct": 20.0,
        "by_source": [
            {"student": "2", "assignment_id": "10", "sentences": 2, "percent": 40.0},
            {"student": "3", "assignment_id": "11", "sentences": 1, "percent": 20.0},
            {"student": "2", "assignment_id": "11", "sentences": 1, "percent": 20.0},
        ],
        "sentences": [
            {"text": "Sentence 0", "label": "Paraphrase", "source": "3:11", "score": 0.6},
            {"text": "Sentence 1", "label": "Exact", "source": "2:10", "score": 0.9},
            {"text": "Sentence 2", "label": "Original", "source": None, "score": 0.2},
            {"text": "Sentence 3", "label": "Exact", "source": "2:10", "score": 0.9},
            {"text": "Sentence 4", "label": "Paraphrase", "source": "2:11", "score": 0.8},
        ],
    }


def test_percentages_always_add_up_to_100(lexical):
    lexical[0]["match"] = 0.1
    similar, different = [candidate("match", 0.9)], [candidate("match", 0.1)]
    for total in range(1, 31):
        for count in range(total + 1):
            report = create_report(matches_for(*[similar] * count, *[different] * (total - count)), THRESHOLDS)
            assert report["similar_pct"] == round(100 * count / total, 1)
            assert round(report["similar_pct"] + report["new_pct"], 6) == 100
            assert report["new_pct"] == round(report["new_pct"], 1)  # for example, 66.7 and not 66.69999
            assert sum(s["sentences"] for s in report["by_source"]) == count


def test_source_percentages_can_differ_slightly_because_of_rounding(lexical):
    lexical[0]["match"] = 0.1
    report = create_report(matches_for(*[[candidate("match", 0.9, student)] for student in "234"]), THRESHOLDS)
    assert (report["similar_pct"], report["new_pct"]) == (100.0, 0.0)
    assert [s["percent"] for s in report["by_source"]] == [33.3, 33.3, 33.3]


def test_submission_with_no_sentences():
    assert create_report([], THRESHOLDS) == {"similar_pct": 0.0, "new_pct": 0.0, "by_source": [], "sentences": []}


def test_submission_with_no_matches():
    assert create_report(matches_for([], []), THRESHOLDS) == {
        "similar_pct": 0.0,
        "new_pct": 100.0,
        "by_source": [],
        "sentences": [
            {"text": "Sentence 0", "label": "Original", "source": None, "score": 0.0},
            {"text": "Sentence 1", "label": "Original", "source": None, "score": 0.0},
        ],
    }


def test_report_can_be_saved_and_matches_the_api_format():
    """Uses the real scorer, which returns float32. JSON can't save float32."""
    matches = matches_for([candidate("Sentence 0", np.float32(0.9))], [candidate("Other text", np.float32(0.6))], [])
    before = copy.deepcopy(matches)

    report = create_report(matches, THRESHOLDS)

    assert [s["label"] for s in report["sentences"]] == ["Exact", "Paraphrase", "Original"]
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    numbers = [report["similar_pct"], report["new_pct"]]
    numbers += [s["score"] for s in report["sentences"]] + [s["percent"] for s in report["by_source"]]
    assert {type(n) for n in numbers} == {float}
    assert ReportOut.model_validate(report).model_dump() == report
    assert matches == before  # the app saves these matches too, so they mustn't change
