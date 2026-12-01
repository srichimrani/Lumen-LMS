"""Tests of Module C's reports in the app, from the API to SQLite and ChromaDB.

They use real DOCX files, Modules A and C, and temporary databases. Only the model is fake, so they
check how the app works. They don't measure how accurate the labels or thresholds are.
"""
import copy
import json
import sys

import numpy as np
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.database import SessionLocal
from app.engine.aggregate import create_report
from app.engine.similarity import Thresholds
from app.models import SimilarityCheck
from app.schemas.similarity import ReportOut
from app.services import similarity
from tests.conftest import make_client
from tests.test_lms import new_assignment, setup, teacher_client
from tests.test_similarity_api import (  # noqa: F401 (embedder is a fixture)
    BACKPROP, DROPOUT, KARACHI, OVERFIT, check, embedder, saved_check, submit, submit_unreadable,
)

# The fake model scores these 0.91 because they share most words, but their wording score is only 0.57.
REWORDED = "It is easy to see why we do it this way in a lab with convolutional networks."
REWORDED_SOURCE = "It is easy to see why we do it this way in a lab with recurrent transformers."


def get_report(teacher, submission_id, expected=200):
    r = teacher.get(f"/api/report/{submission_id}")
    assert r.status_code == expected, r.text
    return r.json()


def get_summaries(teacher, assignment, expected=200):
    r = teacher.get(f"/api/teacher/assignments/{assignment['id']}/similarity")
    assert r.status_code == expected, r.text
    return r.json()


def change_saved_report(submission_id, report):
    with SessionLocal() as db:
        db.scalar(select(SimilarityCheck).where(SimilarityCheck.submission_id == submission_id)).report = report
        db.commit()


# ---------- Thresholds ----------

@pytest.fixture
def no_threshold_settings(monkeypatch):
    for name in ("SIMILARITY_EXACT_THRESHOLD", "SIMILARITY_PARAPHRASE_THRESHOLD"):
        monkeypatch.delenv(name, raising=False)


def test_provisional_thresholds_have_not_changed(no_threshold_settings):
    settings = Settings(_env_file=None)
    assert (settings.similarity_exact_threshold, settings.similarity_paraphrase_threshold) == (0.80, 0.74)


def test_each_threshold_can_be_changed_in_the_settings(no_threshold_settings, tmp_path):
    env = tmp_path / ".env"
    env.write_text("SIMILARITY_EXACT_THRESHOLD=0.9\nSIMILARITY_PARAPHRASE_THRESHOLD=0.85\n")
    settings = Settings(_env_file=env)
    assert (settings.similarity_exact_threshold, settings.similarity_paraphrase_threshold) == (0.9, 0.85)


@pytest.mark.parametrize("name", ["similarity_exact_threshold", "similarity_paraphrase_threshold"])
@pytest.mark.parametrize("value", ["0", "-0.1", "1.01", "nan", "inf", "high", ""])
def test_invalid_thresholds_stop_the_app_from_starting(name, value):
    with pytest.raises(ValidationError, match=name):
        Settings(_env_file=None, **{name: value})


# ---------- Creating reports ----------

def made_up_matches(*scores):
    """One sentence for each cosine score, or None for no matches."""
    return [
        {
            "sentence": {"text": f"First wording number {i}.", "student": "1", "assignment_id": "5", "sent_idx": i},
            "candidates": [] if score is None else [
                {"sentence": "Something else.", "source_student": "2", "source_assignment": "7", "cosine": score}
            ],
        }
        for i, score in enumerate(scores)
    ]


def use_thresholds(monkeypatch, exact, paraphrase):
    changed = get_settings().model_copy(
        update={"similarity_exact_threshold": exact, "similarity_paraphrase_threshold": paraphrase}
    )
    monkeypatch.setattr(similarity, "get_settings", lambda: changed)


def test_build_report_uses_module_c_and_the_threshold_settings(monkeypatch):
    matches = made_up_matches(0.74, 0.73, None)
    matches[2]["candidates"] = [
        {"sentence": matches[2]["sentence"]["text"], "source_student": "3", "source_assignment": "8", "cosine": 0.1}
    ]
    before = copy.deepcopy(matches)

    use_thresholds(monkeypatch, 0.80, 0.74)
    report = similarity.build_report(matches)
    assert report == create_report(matches, Thresholds(exact=0.80, paraphrase=0.74))
    assert [s["label"] for s in report["sentences"]] == ["Paraphrase", "Original", "Exact"]

    use_thresholds(monkeypatch, 1.0, 0.73)
    assert [s["label"] for s in similarity.build_report(matches)["sentences"]] == ["Paraphrase", "Paraphrase", "Exact"]
    use_thresholds(monkeypatch, 0.80, 1.0)
    assert [s["label"] for s in similarity.build_report(matches)["sentences"]] == ["Original", "Original", "Exact"]
    assert matches == before


def test_report_has_all_three_labels_and_is_saved(embedder, monkeypatch):  # noqa: F811
    use_thresholds(monkeypatch, 0.80, 0.74)
    t, (s1, s2, s3), course, a = setup(n_students=3)
    other = new_assignment(t, course, title="Another assignment")
    submit(s2, a, OVERFIT)
    submit(s3, other, REWORDED_SOURCE)
    sub = submit(s1, a, f"{OVERFIT} {REWORDED} {KARACHI}", DROPOUT)

    result = check(t, sub)
    assert (result["report_status"], result["sentence_count"]) == ("ready", 4)

    report = get_report(t, sub)
    assert set(report) == {"similar_pct", "new_pct", "by_source", "sentences"}
    assert (report["similar_pct"], report["new_pct"]) == (50.0, 50.0)
    assert [(s["text"], s["label"], s["source"]) for s in report["sentences"]] == [
        (OVERFIT, "Exact", f"{s2.user_id}:{a['id']}"),
        (REWORDED, "Paraphrase", f"{s3.user_id}:{other['id']}"),
        (KARACHI, "Original", None),
        (DROPOUT, "Original", None),
    ]
    assert report["by_source"] == [
        {"student": str(s2.user_id), "assignment_id": str(a["id"]), "sentences": 1, "percent": 25.0},
        {"student": str(s3.user_id), "assignment_id": str(other["id"]), "sentences": 1, "percent": 25.0},
    ]
    scores = [s["score"] for s in report["sentences"]]
    assert scores[0] == 1.0  # the wording score
    assert scores[1] == pytest.approx(0.913, abs=0.001)  # the cosine score, not the wording score (0.57)

    saved = saved_check(sub)
    assert saved.report == report == create_report(saved.matches, Thresholds(exact=0.80, paraphrase=0.74))
    assert get_report(t, sub) == report  # reading it again doesn't change it


def test_checking_again_replaces_the_report(embedder):  # noqa: F811
    t, (s1, s2), _, a = setup(n_students=2)
    sub = submit(s1, a, OVERFIT)
    check(t, sub)
    assert get_report(t, sub)["similar_pct"] == 0.0
    submit(s2, a, OVERFIT)
    assert get_report(t, sub)["similar_pct"] == 0.0  # it only changes after checking again
    check(t, sub)
    assert get_report(t, sub)["similar_pct"] == 100.0


def test_report_without_any_matches(embedder):  # noqa: F811
    t, (s1,), _, a = setup()
    sub = submit(s1, a, f"{OVERFIT} {DROPOUT}")
    check(t, sub)
    assert [m["candidates"] for m in saved_check(sub).matches] == [[], []]
    assert get_report(t, sub) == {
        "similar_pct": 0.0,
        "new_pct": 100.0,
        "by_source": [],
        "sentences": [
            {"text": OVERFIT, "label": "Original", "source": None, "score": 0.0},
            {"text": DROPOUT, "label": "Original", "source": None, "score": 0.0},
        ],
    }


def test_report_without_any_text(embedder):  # noqa: F811
    t, (s1,), _, a = setup()
    sub = submit(s1, a, "Fit a linear regression and report MSE.", "Use the provided dataset.")  # only the question
    assert check(t, sub)["report_status"] == "ready"
    assert get_report(t, sub) == {"similar_pct": 0.0, "new_pct": 0.0, "by_source": [], "sentences": []}


# ---------- Checking reports before saving ----------

def valid_report():
    """A valid report for a submission with OVERFIT, DROPOUT and BACKPROP."""
    return {
        "similar_pct": 66.7,
        "new_pct": 33.3,
        "by_source": [
            {"student": "2", "assignment_id": "7", "sentences": 1, "percent": 33.3},
            {"student": "3", "assignment_id": "7", "sentences": 1, "percent": 33.3},
        ],
        "sentences": [
            {"text": OVERFIT, "label": "Exact", "source": "2:7", "score": 0.95},
            {"text": DROPOUT, "label": "Paraphrase", "source": "3:7", "score": 0.8},
            {"text": BACKPROP, "label": "Original", "source": None, "score": 0.3},
        ],
    }


def test_rounded_percentages_are_accepted():
    assert ReportOut.model_validate(valid_report()).model_dump() == valid_report()


@pytest.mark.parametrize("total", range(1, 31))
def test_every_report_module_c_creates_is_valid(total):
    """Each similar sentence has a different source, so this has the most rounding."""
    for similar in range(total + 1):
        matches = made_up_matches(*[0.9] * similar, *[0.1] * (total - similar))
        for i, match in enumerate(matches):
            match["candidates"][0]["source_student"] = str(i + 2)
        report = create_report(matches, Thresholds(exact=0.80, paraphrase=0.74))
        assert len(report["by_source"]) == similar
        assert ReportOut.model_validate(json.loads(json.dumps(report)), strict=True).model_dump() == report


def change(*path, value):
    """Return a function that changes one value in a report."""

    def apply(report):
        target = report
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return apply


def remove(*path):
    def apply(report):
        target = report
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]

    return apply


NAN, INF = float("nan"), float("inf")
INVALID_REPORTS = {
    "score is NaN": change("sentences", 0, "score", value=NAN),
    "score is infinite": change("sentences", 0, "score", value=INF),
    "score is minus infinity": change("sentences", 2, "score", value=-INF),
    "score is above 1": change("sentences", 0, "score", value=1.01),
    "score is below 0": change("sentences", 2, "score", value=-0.01),
    "score is text": change("sentences", 0, "score", value="0.95"),
    "score is float32": change("sentences", 0, "score", value=np.float32(0.95)),
    "unknown label": change("sentences", 0, "label", value="Plagiarised"),
    "label has the wrong case": change("sentences", 0, "label", value="exact"),
    "Exact has no source": change("sentences", 0, "source", value=None),
    "Paraphrase has no source": change("sentences", 1, "source", value=None),
    "Original has a source": change("sentences", 2, "source", value="2:7"),
    "similar_pct is NaN": change("similar_pct", value=NAN),
    "similar_pct doesn't match the labels": change("similar_pct", value=66.0),
    "only the labels don't match": lambda r: r.update(
        similar_pct=33.3, new_pct=66.7, by_source=r["by_source"][:1]
    ),  # all the percentages agree with each other
    "new_pct is infinite": change("new_pct", value=INF),
    "percentages don't add up to 100": change("new_pct", value=33.0),
    "similar_pct is above 100": change("similar_pct", value=100.1),
    "new_pct is below 0": change("new_pct", value=-0.1),
    "source percent is NaN": change("by_source", 0, "percent", value=NAN),
    "source percent is float32": change("by_source", 0, "percent", value=np.float32(33.3)),
    "source percent is text": change("by_source", 0, "percent", value="33.3"),
    "source percentages don't match": change("by_source", 0, "percent", value=10.0),
    "a source percent is below 0": lambda r: (
        change("by_source", 0, "percent", value=-10.0)(r), change("by_source", 1, "percent", value=76.6)(r)
    ),  # these still add up to 66.6
    "an extra source value is NaN": change("by_source", 0, "extra", value=NAN),
    "source has no student": remove("by_source", 0, "student"),
    "source has no percent": remove("by_source", 0, "percent"),
    "source has no sentences": change("by_source", 0, "sentences", value=0),
    "by_source isn't a list": change("by_source", value={}),
    "a source isn't a dictionary": change("by_source", 0, value="2:7"),
    "similar_pct is missing": remove("similar_pct"),
    "sentences are missing": remove("sentences"),
    "a score is missing": remove("sentences", 0, "score"),
    "a sentence is missing": lambda r: (remove("sentences", 2)(r), r.update(similar_pct=100.0, new_pct=0.0)),
    "a sentence's text is different": change("sentences", 2, "text", value="Another student's private text."),
    "the sentences are in the wrong order": lambda r: r["sentences"].reverse(),
}


@pytest.mark.parametrize("make_invalid", INVALID_REPORTS.values(), ids=INVALID_REPORTS.keys())
def test_invalid_reports_are_not_saved(embedder, monkeypatch, caplog, make_invalid):  # noqa: F811
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT, DROPOUT, BACKPROP)
    report = valid_report()
    with monkeypatch.context() as patch:
        patch.setattr(similarity, "build_report", lambda matches: valid_report())
        check(t, sub)  # the unchanged report is accepted
        assert get_report(t, sub) == report
        before = saved_check(sub).checked_at

        make_invalid(report)
        patch.setattr(similarity, "build_report", lambda matches: report)
        detail = check(t, sub, expected=500)["detail"]

    assert "couldn't be created, so nothing was saved" in detail
    assert saved_check(sub).checked_at == before and get_report(t, sub) == valid_report()
    # Students' text must not be in the response or the logs. Errors can show just part of a
    # sentence, so look for a word from each one.
    for word in ("Overfitting", "Dropout", "Backpropagation", "private"):
        assert word not in detail and word not in caplog.text
    assert f"submission {sub}" in caplog.text
    check(t, sub)  # the lock was released, so checks work again


@pytest.mark.parametrize("bad", [NAN, INF, -INF])
@pytest.mark.parametrize("path", [
    ("similar_pct",), ("new_pct",), ("by_source", 0, "percent"), ("sentences", 0, "score"),
])
def test_api_format_rejects_numbers_that_are_not_finite(path, bad):
    """Reading a saved report uses this check too, without converting the report to JSON first."""
    report = valid_report()
    change(*path, value=bad)(report)
    with pytest.raises(ValidationError, match="finite number"):
        ReportOut.model_validate(report)


def test_validation_errors_do_not_show_students_text():
    report = valid_report()
    report["sentences"][0]["source"] = None
    report["sentences"][1]["label"] = "Dropout answer"
    with pytest.raises(ValidationError) as error:
        ReportOut.model_validate(report)
    assert "input_value" not in str(error.value)
    assert not any(word in str(error.value) for word in ("Overfitting", "Dropout", "Backpropagation"))


@pytest.mark.parametrize("report", [
    {"similar_pct": 0.0, "new_pct": 100.0, "by_source": [], "sentences": []},
    {"similar_pct": 50.0, "new_pct": 50.0, "by_source": [], "sentences": []},
    {"similar_pct": 0.0, "new_pct": 0.0, "by_source": [{"student": "2", "percent": 0.0}], "sentences": []},
])
def test_report_with_no_sentences_cannot_have_results(report):
    with pytest.raises(ValidationError, match="no sentences"):
        ReportOut.model_validate(report)


def test_first_check_with_an_invalid_report_saves_nothing(embedder, monkeypatch):  # noqa: F811
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)
    monkeypatch.setattr(similarity, "build_report", lambda matches: {})
    check(t, sub, expected=500)
    assert saved_check(sub) is None
    get_report(t, sub, expected=404)
    assert get_summaries(t, a) == []


@pytest.mark.parametrize("bad", [NAN, INF, -INF])
def test_invalid_match_scores_are_rejected(embedder, store, monkeypatch, bad):  # noqa: F811
    t, (s1, s2), _, a = setup(n_students=2)
    submit(s2, a, OVERFIT)
    sub = submit(s1, a, OVERFIT)
    check(t, sub)
    before, report = saved_check(sub).checked_at, get_report(t, sub)
    real_query = store.query

    def query(*args, **options):
        results = real_query(*args, **options)
        results[0][0]["cosine"] = bad
        return results

    monkeypatch.setattr(store, "query", query)
    assert "couldn't be created" in check(t, sub, expected=500)["detail"]
    assert saved_check(sub).checked_at == before and get_report(t, sub) == report


def test_saved_numbers_are_normal_python_numbers(monkeypatch):
    matches = made_up_matches(None, None, None)
    for match, text in zip(matches, (OVERFIT, DROPOUT, BACKPROP)):
        match["sentence"]["text"] = text
    report = valid_report()
    report["similar_pct"], report["new_pct"] = np.float64(66.7), np.float64(33.3)
    report["by_source"][0]["percent"] = np.float64(33.3)
    report["sentences"][0]["score"] = np.float64(0.95)
    report["sentences"][0]["extra"] = "This field isn't in the agreed format."
    monkeypatch.setattr(similarity, "build_report", lambda matches: report)

    checked = similarity._valid_report(matches)
    assert checked == valid_report()  # the extra field is left out
    numbers = [checked["similar_pct"], checked["new_pct"]]
    numbers += [s["score"] for s in checked["sentences"]] + [s["percent"] for s in checked["by_source"]]
    assert {type(number) for number in numbers} == {float}


# ---------- Reading reports ----------

def test_report_needs_a_successful_check(embedder):  # noqa: F811
    t, (s1,), _, a = setup()
    sub = submit_unreadable(s1, a)
    assert "hasn't been checked" in get_report(t, sub, expected=404)["detail"]
    check(t, sub, expected=422)
    assert "hasn't been checked" in get_report(t, sub, expected=404)["detail"]
    assert get_summaries(t, a) == []


def test_older_check_without_a_report_can_be_checked_again(embedder):  # noqa: F811
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)
    check(t, sub)
    change_saved_report(sub, None)
    detail = get_report(t, sub, expected=409)["detail"]
    assert detail == "This check doesn't have a report. Check the submission again to create one."
    [summary] = get_summaries(t, a)
    assert (summary["report_status"], summary["similar_pct"], summary["new_pct"]) == ("pending_module_c", None, None)

    assert check(t, sub)["report_status"] == "ready"
    assert get_report(t, sub)["new_pct"] == 100.0


def test_damaged_saved_report_is_not_shown(embedder, caplog):  # noqa: F811
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)
    check(t, sub)
    report = get_report(t, sub)
    change_saved_report(sub, {**report, "sentences": [{**report["sentences"][0], "label": "Plagiarised"}]})
    detail = get_report(t, sub, expected=409)["detail"]
    assert detail == "The saved report can't be used. Check the submission again to replace it."
    assert "Overfitting" not in caplog.text and "Plagiarised" not in caplog.text
    assert f"submission {sub}" in caplog.text

    check(t, sub)
    assert get_report(t, sub) == report


def test_missing_module_c_packages_give_503(embedder, monkeypatch):  # noqa: F811
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)
    monkeypatch.setitem(sys.modules, "app.engine.aggregate", None)  # makes the import fail
    assert "isn't available" in check(t, sub, expected=503)["detail"]
    assert saved_check(sub) is None
    assert t.get(f"/api/teacher/submissions/{sub}").status_code == 200  # the rest of the LMS works


# ---------- Class overview ----------

def test_summaries_show_each_saved_check_without_any_text(embedder):  # noqa: F811
    t, (s1, s2, s3), course, a = setup(n_students=3)
    other = new_assignment(t, course, title="Another assignment")
    assert get_summaries(t, a) == []
    first = submit(s1, a, KARACHI)
    first_check = check(t, first)  # there's no other work yet
    source = submit(s2, a, OVERFIT)
    second = submit(s1, a, OVERFIT, DROPOUT, BACKPROP)  # another attempt
    second_check = check(t, second)
    empty = submit(s3, a, "Fit a linear regression and report MSE.", "Use the provided dataset.")
    empty_check = check(t, empty)
    check(t, submit(s2, other, DROPOUT))  # another assignment, so it isn't included

    r = t.get(f"/api/teacher/assignments/{a['id']}/similarity")
    assert r.json() == [
        {
            "submission_id": first, "checked_at": first_check["checked_at"], "report_status": "ready",
            "sentence_count": 1, "has_comparisons": False, "similar_pct": 0.0, "new_pct": 100.0,
        },
        {
            "submission_id": second, "checked_at": second_check["checked_at"], "report_status": "ready",
            "sentence_count": 3, "has_comparisons": True, "similar_pct": 33.3, "new_pct": 66.7,
        },
        {
            "submission_id": empty, "checked_at": empty_check["checked_at"], "report_status": "ready",
            "sentence_count": 0, "has_comparisons": False, "similar_pct": 0.0, "new_pct": 0.0,
        },
    ]
    assert source not in [summary["submission_id"] for summary in r.json()]  # not checked yet
    assert not any(text in r.text for text in (KARACHI, OVERFIT, DROPOUT, BACKPROP))


def test_only_the_assignments_teacher_can_see_its_summaries(embedder):  # noqa: F811
    t, (s1,), _, a = setup()
    check(t, submit(s1, a, OVERFIT))
    url = f"/api/teacher/assignments/{a['id']}/similarity"
    assert make_client().get(url).status_code == 401
    assert s1.get(url).status_code == 403
    assert teacher_client("other@uni.edu").get(url).status_code == 404
    assert t.get(f"/api/teacher/assignments/{a['id'] + 100}/similarity").status_code == 404
    assert len(get_summaries(t, a)) == 1


def test_reports_are_only_for_the_assignments_teacher(embedder):  # noqa: F811
    t, (s1, s2), _, a = setup(n_students=2)
    submit(s2, a, OVERFIT)
    sub = submit(s1, a, OVERFIT)
    check(t, sub)
    assert get_report(t, sub)["similar_pct"] == 100.0
    other = teacher_client("other@uni.edu")
    for client, expected in ((make_client(), 401), (s1, 403), (s2, 403), (other, 404)):
        for r in (client.get(f"/api/report/{sub}"), client.post(f"/api/check/{sub}")):
            assert r.status_code == expected
            assert OVERFIT not in r.text
