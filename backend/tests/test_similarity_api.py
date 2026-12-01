"""Similarity check and report tests, from the API to SQLite and ChromaDB.

They use real DOCX files, Module A and temporary databases. Only the model is fake.
"""
import io
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.database import engine as sql_engine
from app.engine.config import EMBEDDING_REVISION
from app.engine.embedder import EmbeddingError, ModelUnavailableError
from app.engine.vectorstore import VectorStoreError, VectorStoreUnavailableError
from app.main import app
from app.models import SimilarityCheck, Submission
from app.routers import similarity as similarity_router
from app.services import similarity
from tests.conftest import HEADERS, WordCountEmbedder, make_client
from tests.test_lms import iso, new_assignment, new_course, setup, student_client, teacher_client, upload

BACKEND_DIR = Path(__file__).resolve().parents[1]
OVERFIT = "Overfitting happens when a model memorises the training data instead of learning general patterns."
DROPOUT = "Dropout randomly disables neurons during every training step."
BACKPROP = "Backpropagation computes gradients of the loss with respect to every weight."
KARACHI = "Karachi is a large coastal city with a busy port and many old markets."


@pytest.fixture
def embedder(store, monkeypatch):
    """Connects the app to a fake embedder and the temporary vector store."""
    fake = WordCountEmbedder()
    monkeypatch.setattr(similarity, "get_engine", lambda: (fake, store))
    return fake


def submit(student, assignment, *paragraphs):
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    r = upload(student, assignment, "work.docx", buffer.getvalue())
    assert r.status_code == 201, r.text
    return r.json()["id"]


def submit_unreadable(student, assignment):
    r = upload(student, assignment)  # looks like a PDF, so it's accepted, but has no readable pages
    assert r.status_code == 201, r.text
    return r.json()["id"]


def check(teacher, submission_id, expected=200):
    r = teacher.post(f"/api/check/{submission_id}")
    assert r.status_code == expected, r.text
    return r.json()


def saved_check(submission_id):
    with SessionLocal() as db:
        return db.scalar(select(SimilarityCheck).where(SimilarityCheck.submission_id == submission_id))


def sources(submission_id):
    """(student, assignment) for every saved match."""
    return {
        (int(c["source_student"]), int(c["source_assignment"]))
        for m in saved_check(submission_id).matches
        for c in m["candidates"]
    }


# ---------- Checks and reports ----------

def test_check_saves_matches_and_report_waits_for_module_c(embedder, monkeypatch):
    monkeypatch.setattr(similarity, "build_report", lambda matches: None)  # like checks saved before Module C
    t, (s1, s2), _, a = setup(n_students=2)
    submit(s2, a, f"{OVERFIT} {KARACHI}")
    sub = submit(s1, a, f"{BACKPROP} {OVERFIT}")
    assert t.get(f"/api/report/{sub}").status_code == 404

    result = check(t, sub)
    assert result.pop("checked_at").endswith("Z")
    assert result == {"submission_id": sub, "sentence_count": 2, "report_status": "pending_module_c"}

    saved = saved_check(sub)
    assert [m["sentence"]["text"] for m in saved.matches] == [BACKPROP, OVERFIT]
    best = saved.matches[1]["candidates"][0]
    assert best["cosine"] == pytest.approx(1.0, abs=1e-4)
    assert (best["sentence"], best["source_student"], best["source_assignment"]) == (OVERFIT, str(s2.user_id), str(a["id"]))
    assert saved.source_assignment_ids == [a["id"]]
    assert saved.model_revision == EMBEDDING_REVISION
    assert saved.report is None

    r = t.get(f"/api/report/{sub}")
    assert r.status_code == 409
    assert set(r.json()) == {"detail"}  # no made-up labels or percentages


def test_module_c_report_is_saved_and_returned(embedder, monkeypatch):
    t, (s1,), _, a = setup()
    sub = submit(s1, a, f"{OVERFIT} {DROPOUT}")
    report = {
        "similar_pct": 50.0,
        "new_pct": 50.0,
        "by_source": [{"student": "2", "percent": 50.0}],
        "sentences": [
            {"text": OVERFIT, "label": "Exact", "source": "2", "score": 0.98},
            {"text": DROPOUT, "label": "Original", "source": None, "score": 0.1},
        ],
    }
    received = []
    monkeypatch.setattr(similarity, "build_report", lambda matches: received.append(matches) or report)
    assert check(t, sub)["report_status"] == "ready"
    # Sentences without any matches still reach Module C.
    assert [(m["sentence"]["text"], m["candidates"]) for m in received[0]] == [(OVERFIT, []), (DROPOUT, [])]
    r = t.get(f"/api/report/{sub}")
    assert r.status_code == 200 and r.json() == report


def test_checking_again_replaces_the_saved_check(embedder):
    t, (s1, s2), _, a = setup(n_students=2)
    sub = submit(s1, a, OVERFIT)
    check(t, sub)
    first = saved_check(sub)
    assert sources(sub) == set()

    submit(s2, a, OVERFIT)  # submitted later, and only included after checking again
    assert sources(sub) == set()
    check(t, sub)
    second = saved_check(sub)
    assert sources(sub) == {(s2.user_id, a["id"])}
    assert second.id == first.id and second.checked_at > first.checked_at
    with SessionLocal() as db:
        assert len(db.scalars(select(SimilarityCheck)).all()) == 1


def test_submission_with_no_sentences_left(embedder):
    t, (s1,), _, a = setup()
    sub = submit(s1, a, "Fit a linear regression and report MSE.", "Use the provided dataset.")  # only the question
    assert check(t, sub)["sentence_count"] == 0
    assert saved_check(sub).matches == []


def test_uploading_does_not_run_a_check(embedder, store):
    _, (s1,), _, a = setup()
    submit(s1, a, OVERFIT)
    assert embedder.calls == []
    assert not store.path.exists()
    assert "/api/upload" not in app.openapi()["paths"]  # the existing upload route is used instead


# ---------- Access ----------

@pytest.mark.parametrize(("method", "path"), [("POST", "/api/check/{}"), ("GET", "/api/report/{}")])
def test_only_the_assignments_teacher_has_access(embedder, method, path):
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)
    check(t, sub)
    embedder.calls.clear()
    other = teacher_client("other@uni.edu")
    url = path.format(sub)
    assert make_client().request(method, url).status_code == 401
    assert s1.request(method, url).status_code == 403
    assert other.request(method, url).status_code == 404
    assert t.request(method, path.format(sub + 100)).status_code == 404
    assert embedder.calls == []


def test_check_needs_the_request_header(embedder):
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)
    del t.headers["X-Requested-With"]
    assert t.post(f"/api/check/{sub}").status_code == 403
    assert saved_check(sub) is None and embedder.calls == []


# ---------- What is compared ----------

def test_check_covers_the_teachers_assignments_but_not_own_work_or_other_teachers(embedder):
    t, (s1, s2), cid, a = setup(n_students=2)
    other_assignment = new_assignment(t, cid, title="Lab 2: Regularisation")
    other_course = new_assignment(t, new_course(t, "CS-472", (s1, s2)), title="Lab 3: Other course")
    other_teacher = teacher_client("other@uni.edu")
    private = new_assignment(other_teacher, new_course(other_teacher, "CS-900", (s2,)), title="Lab 4: Private")

    sub = submit(s1, a, OVERFIT)
    submit(s1, other_assignment, OVERFIT)
    for assignment in (a, other_assignment, other_course, private):
        submit(s2, assignment, OVERFIT)
    check(t, sub)
    expected = [a["id"], other_assignment["id"], other_course["id"]]
    assert sources(sub) == {(s2.user_id, assignment_id) for assignment_id in expected}
    assert saved_check(sub).source_assignment_ids == sorted(expected)


def test_unchanged_submissions_are_not_indexed_again(embedder):
    t, (s1, s2), _, a = setup(n_students=2)
    sub = submit(s1, a, OVERFIT)
    submit(s2, a, DROPOUT)
    check(t, sub)
    assert sorted(embedder.calls) == sorted([[OVERFIT], [DROPOUT], [OVERFIT]])  # index both, then check one
    embedder.calls.clear()
    check(t, sub)
    assert embedder.calls == [[OVERFIT]]  # only the check


def test_only_the_latest_attempt_is_compared(embedder):
    t, (s1, s2), _, a = setup(n_students=2)
    sub = submit(s1, a, OVERFIT)
    submit(s2, a, f"{OVERFIT} {DROPOUT}")
    check(t, sub)
    submit(s2, a, KARACHI)
    check(t, sub)
    assert [c["sentence"] for c in saved_check(sub).matches[0]["candidates"]] == [KARACHI]


def test_unreadable_latest_attempt_removes_the_older_one(embedder, store, caplog):
    t, (s1, s2, s3), _, a = setup(n_students=3)
    sub = submit(s1, a, OVERFIT)
    submit(s2, a, OVERFIT)
    submit(s3, a, DROPOUT)
    check(t, sub)
    unreadable = submit_unreadable(s2, a)
    check(t, sub)  # one unreadable submission doesn't stop the check
    assert sources(sub) == {(s3.user_id, a["id"])}
    assert (str(s2.user_id), str(a["id"])) not in store.indexed([a["id"]])
    assert f"Submission {unreadable} can't be read" in caplog.text


def test_changing_the_question_updates_the_index(embedder):
    t, (s1, s2), cid, a = setup(n_students=2)
    sub = submit(s1, a, DROPOUT)
    submit(s2, a, f"{OVERFIT} {DROPOUT}")
    check(t, sub)
    assert {c["sentence"] for c in saved_check(sub).matches[0]["candidates"]} == {OVERFIT, DROPOUT}

    r = t.put(f"/api/teacher/assignments/{a['id']}", json={
        "course_id": cid, "title": a["title"], "description": a["description"], "instructions": OVERFIT,
        "deadline": iso(3), "is_published": True})
    assert r.status_code == 200, r.text
    check(t, sub)  # OVERFIT is now part of the question, so it's removed from the source
    assert {c["sentence"] for c in saved_check(sub).matches[0]["candidates"]} == {DROPOUT}


def test_changing_the_engine_updates_the_index(embedder, monkeypatch):
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)
    for target, value in [
        ("app.services.similarity.INDEX_VERSION", 99),
        ("app.engine.config.EMBEDDING_REVISION", "new-model"),
        ("app.engine.config.EMBEDDING_MODEL", "another-model"),
    ]:
        check(t, sub)
        embedder.calls.clear()
        monkeypatch.setattr(target, value)
        check(t, sub)
        assert len(embedder.calls) == 2, target  # indexed again, then checked


def test_a_different_file_with_a_reused_submission_id_is_indexed_again():
    """SQLite can reuse a deleted submission's ID, so the ID alone can't show that the file changed."""
    work = similarity._Work(1, 2, 3, "a.docx", "application/pdf", "hash-of-old-file", "question")
    assert work.fingerprint() == replace(work).fingerprint()
    assert work.fingerprint() != replace(work, sha256="hash-of-new-file").fingerprint()


def test_incomplete_and_leftover_index_entries_are_repaired(embedder, store):
    t, (s1, s2), _, a = setup(n_students=2)
    sub = submit(s1, a, OVERFIT)
    submit(s2, a, f"{DROPOUT} {BACKPROP}")
    check(t, sub)
    key = (str(s2.user_id), str(a["id"]))
    store._collection.delete(ids=[f"{key[0]}:{key[1]}:0"])  # like a save that stopped partway
    assert store.indexed([a["id"]])[key] is None
    # For example, left over from a deleted assignment whose ID was used again.
    old = [{"text": OVERFIT, "student": 999, "assignment_id": a["id"], "sent_idx": 0}]
    store.upsert(old, embedder.encode([OVERFIT]), 999, "old")

    check(t, sub)
    assert sources(sub) == {(s2.user_id, a["id"])}
    assert {c["sentence"] for c in saved_check(sub).matches[0]["candidates"]} == {DROPOUT, BACKPROP}


# ---------- Deleted assignments ----------

def delete_assignment(teacher, assignment):
    r = teacher.delete(f"/api/teacher/assignments/{assignment['id']}")
    assert r.status_code == 200, r.text


def test_deleting_an_assignment_removes_its_text_everywhere(embedder, store):
    t, (s1, s2), cid, a = setup(n_students=2)
    other = new_assignment(t, cid, title="Lab 2: Regularisation")
    quoting = submit(s1, other, OVERFIT)
    not_quoting = submit(s2, a, OVERFIT)  # in `a`, which is deleted, so this check goes too
    check(t, quoting)
    check(t, not_quoting)
    unrelated_teacher = teacher_client("other@uni.edu")
    b = new_assignment(unrelated_teacher, new_course(unrelated_teacher, "CS-900", (s1,)), title="Lab 9: Unrelated")
    unrelated = submit(s1, b, DROPOUT)
    check(unrelated_teacher, unrelated)
    assert saved_check(quoting).source_assignment_ids == [a["id"]]

    delete_assignment(t, a)
    assert saved_check(not_quoting) is None  # its submission was deleted
    assert saved_check(quoting) is None  # it quoted the deleted assignment
    assert t.get(f"/api/report/{quoting}").status_code == 404
    assert saved_check(unrelated) is not None
    assert set(store.indexed([a["id"], other["id"], b["id"]])) == {
        (str(s1.user_id), str(other["id"])), (str(s1.user_id), str(b["id"]))
    }
    check(t, quoting)
    assert sources(quoting) == set()


def test_checks_that_do_not_quote_the_deleted_assignment_are_kept(embedder):
    t, (s1, s2), cid, a = setup(n_students=2)
    empty = new_assignment(t, cid, title="Lab 2: No submissions")
    sub = submit(s1, a, OVERFIT)
    submit(s2, a, OVERFIT)
    check(t, sub)
    delete_assignment(t, empty)
    assert sources(sub) == {(s2.user_id, a["id"])}


def test_assignment_can_be_deleted_when_index_cleanup_fails(embedder, store, monkeypatch, caplog):
    t, (s1,), _, a = setup()
    check(t, submit(s1, a, OVERFIT))

    def broken(**_options):
        raise VectorStoreError("index locked")

    monkeypatch.setattr(store, "delete", broken)
    delete_assignment(t, a)
    assert t.get(f"/api/teacher/assignments/{a['id']}").status_code == 404
    assert "Couldn't remove deleted assignment" in caplog.text


def test_assignment_can_be_deleted_without_an_index_or_engine(embedder, store, monkeypatch):
    t, _, cid, a = setup()
    delete_assignment(t, a)
    assert not store.path.exists()  # an index wasn't created just to delete from it

    def missing():
        raise ImportError("No module named 'numpy'")

    second = new_assignment(t, cid, title="Lab 2: Regularisation")
    monkeypatch.setattr(similarity, "get_engine", missing)
    delete_assignment(t, second)


# ---------- Reused IDs ----------
# SQLite can give a deleted row's ID to a new row, possibly for another student and teacher.

def two_teachers():
    """Teacher A and student X, and teacher B and student Y, each with one assignment."""
    teacher_b, y = teacher_client("other@uni.edu"), student_client("y@uni.edu")
    b = new_assignment(teacher_b, new_course(teacher_b, "CS-900", (y,)), title="Lab 9: Other teacher")
    teacher_a, (x,), _, a = setup()
    return teacher_a, x, a, teacher_b, y, b


def test_check_is_never_saved_to_another_students_submission(embedder, monkeypatch):
    teacher_a, x, a, _, y, b = two_teachers()
    sub = submit(x, a, OVERFIT)
    during = {}

    def change_before_saving(_matches):
        during["deletion"] = teacher_a.delete(f"/api/teacher/assignments/{a['id']}").status_code
        during["upload"] = submit(y, b, DROPOUT)

    monkeypatch.setattr(similarity, "build_report", change_before_saving)
    response = teacher_a.post(f"/api/check/{sub}")

    assert saved_check(during["upload"]) is None, "student X's text was saved to student Y's submission"
    assert during["deletion"] == 409
    assert during["upload"] != sub
    assert response.status_code == 200
    assert [m["sentence"]["text"] for m in saved_check(sub).matches] == [OVERFIT]


def test_access_is_checked_again_if_the_submission_id_was_reused(embedder, monkeypatch):
    teacher_a, x, a, teacher_b, y, b = two_teachers()
    sub = submit(x, a, OVERFIT)
    real_check = similarity_router.check_submission
    reused = []

    def change_after_first_access_check(db, *args, **kwargs):
        # Keep the old rows in this request's session, so the second access check must not reuse them.
        old = db.get(Submission, sub)
        assert old.assignment.id == a["id"]
        delete_assignment(teacher_a, a)
        reused.append(submit(y, b, DROPOUT))
        return real_check(db, *args, **kwargs)

    monkeypatch.setattr(similarity_router, "check_submission", change_after_first_access_check)
    response = teacher_a.post(f"/api/check/{sub}")

    assert reused == [sub]  # the ID now belongs to student Y's submission to teacher B
    assert saved_check(sub) is None, "teacher A checked a submission to teacher B"
    assert response.status_code == 404
    assert embedder.calls == []

    monkeypatch.setattr(similarity_router, "check_submission", real_check)
    check(teacher_b, sub)
    assert [m["sentence"]["text"] for m in saved_check(sub).matches] == [DROPOUT]


def test_reused_ids_start_clean_after_a_deletion(embedder, store):
    teacher_b, y = teacher_client("other@uni.edu"), student_client("y@uni.edu")
    course_b = new_course(teacher_b, "CS-900", (y,))
    teacher_a, (x,), _, a = setup()
    sub = submit(x, a, OVERFIT)
    check(teacher_a, sub)
    folder = get_settings().upload_dir / f"assignment_{a['id']}"
    old_files = list(folder.rglob("*.docx"))
    assert len(old_files) == 1
    delete_assignment(teacher_a, a)
    assert saved_check(sub) is None
    assert not old_files[0].exists()
    assert store.indexed([a["id"]]) == {}

    b = new_assignment(teacher_b, course_b, title="Lab 9: Other teacher")
    assert (b["id"], submit(y, b, DROPOUT)) == (a["id"], sub)  # both IDs were reused
    assert saved_check(sub) is None
    assert teacher_b.get(f"/api/report/{sub}").status_code == 404
    assert teacher_a.post(f"/api/check/{sub}").status_code == 404
    check(teacher_b, sub)
    assert [(m["sentence"]["text"], m["candidates"]) for m in saved_check(sub).matches] == [(DROPOUT, [])]


def test_deletion_checks_access_after_getting_the_lock(embedder, monkeypatch):
    """Otherwise, a teacher could delete another teacher's assignment that reused the ID."""
    teacher_b, y = teacher_client("other@uni.edu"), student_client("y@uni.edu")
    course_b = new_course(teacher_b, "CS-900", (y,))
    teacher_a, _, _, a = setup()
    real_access = similarity.exclusive_access
    reused = []

    def change_before_getting_the_lock():
        if not reused:
            reused.append(None)  # so the deletion below doesn't do this again
            delete_assignment(teacher_a, a)
            reused.append(new_assignment(teacher_b, course_b, title="Lab 9: Other teacher")["id"])
        return real_access()

    monkeypatch.setattr(similarity, "exclusive_access", change_before_getting_the_lock)
    response = teacher_a.delete(f"/api/teacher/assignments/{a['id']}")
    assert reused[1] == a["id"]
    assert teacher_b.get(f"/api/teacher/assignments/{a['id']}").status_code == 200, "teacher B's assignment was deleted"
    assert response.status_code == 404


# ---------- Simultaneous requests ----------

def test_database_connection_is_released_during_a_check(embedder, monkeypatch):
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)
    in_use = []
    real_encode = embedder.encode
    monkeypatch.setattr(
        embedder, "encode", lambda texts: in_use.append(sql_engine.pool.checkedout()) or real_encode(texts)
    )
    check(t, sub)
    assert in_use == [0, 0]  # indexing, then checking


def pause_first_call(monkeypatch, target, name):
    """Pause the first call to `target.name` until `resume` is set. Returns (paused, resume)."""
    paused, resume = threading.Event(), threading.Event()
    real = getattr(target, name)

    def pausing(*args, **kwargs):
        if not paused.is_set():
            paused.set()
            assert resume.wait(timeout=20)
        return real(*args, **kwargs)

    monkeypatch.setattr(target, name, pausing)
    return paused, resume


def test_second_check_is_refused_without_waiting(embedder, monkeypatch):
    t, (s1, s2), _, a = setup(n_students=2)
    first, second = submit(s1, a, OVERFIT), submit(s2, a, DROPOUT)
    paused, resume = pause_first_call(monkeypatch, embedder, "encode")
    with ThreadPoolExecutor(2) as pool:
        running = pool.submit(t.post, f"/api/check/{first}")
        try:
            assert paused.wait(timeout=10)
            # If the second check waited for the first, this would time out.
            refused = pool.submit(t.post, f"/api/check/{second}").result(timeout=5)
            assert refused.status_code == 409 and "in progress" in refused.json()["detail"]
            assert not running.done()
        finally:
            resume.set()
        assert running.result(timeout=10).status_code == 200
    assert saved_check(first) is not None
    assert saved_check(second) is None
    check(t, second)


@pytest.mark.parametrize("stage", ["indexing", "searching", "saving"])
def test_deletion_during_a_check_is_refused_and_changes_nothing(embedder, store, monkeypatch, stage):
    t, (s1, s2), _, a = setup(n_students=2)
    sub = submit(s1, a, OVERFIT)
    submit(s2, a, DROPOUT)
    check(t, sub)
    submit(s2, a, BACKPROP)  # gives the next check something to index
    folder = get_settings().upload_dir / f"assignment_{a['id']}"

    def state():
        return (
            t.get(f"/api/teacher/assignments/{a['id']}").status_code,
            len(t.get("/api/teacher/submissions").json()),
            sorted(folder.rglob("*.docx")),
            saved_check(sub).checked_at,
            store.indexed([a["id"]]),
        )

    attempts = []

    def try_to_delete():
        if not attempts:
            unchanged = state()
            attempts.append(t.delete(f"/api/teacher/assignments/{a['id']}").status_code)
            assert state() == unchanged
            assert unchanged[:2] == (200, 3) and len(unchanged[2]) == 3 and len(unchanged[4]) == 2

    target, name = {
        "indexing": (store, "upsert"), "searching": (store, "query"), "saving": (similarity, "build_report"),
    }[stage]
    real = getattr(target, name)
    monkeypatch.setattr(target, name, lambda *args, **kwargs: try_to_delete() or real(*args, **kwargs))

    check(t, sub)
    assert attempts == [409]
    assert sources(sub) == {(s2.user_id, a["id"])}

    delete_assignment(t, a)  # works once the check has finished
    assert saved_check(sub) is None
    assert not list(folder.rglob("*.docx"))
    assert store.indexed([a["id"]]) == {}


def test_checks_and_deletions_are_refused_until_a_deletion_has_cleaned_up(embedder, store, monkeypatch):
    t, (s1,), cid, a = setup()
    other = new_assignment(t, cid, title="Lab 2: Regularisation")
    submit(s1, a, OVERFIT)
    sub = submit(s1, other, DROPOUT)
    check(t, sub)
    embedder.calls.clear()
    # Pause while removing vectors, which is the last step and comes after the database commit.
    paused, resume = pause_first_call(monkeypatch, store, "delete")
    with ThreadPoolExecutor(2) as pool:
        deleting = pool.submit(t.delete, f"/api/teacher/assignments/{a['id']}")
        try:
            assert paused.wait(timeout=10)
            assert t.get(f"/api/teacher/assignments/{a['id']}").status_code == 404
            refused_check = pool.submit(t.post, f"/api/check/{sub}").result(timeout=5)
            refused_deletion = pool.submit(t.delete, f"/api/teacher/assignments/{other['id']}").result(timeout=5)
            assert (refused_check.status_code, refused_deletion.status_code) == (409, 409)
            assert not deleting.done()
        finally:
            resume.set()
        assert deleting.result(timeout=10).status_code == 200
    assert embedder.calls == []
    assert store.indexed([a["id"]]) == {}
    check(t, sub)
    delete_assignment(t, other)


def test_lock_is_released_after_a_refused_or_failed_request(embedder, monkeypatch):
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)

    def broken(*_args):
        raise RuntimeError("unexpected error")

    with monkeypatch.context() as patch:
        patch.setattr(similarity, "build_report", broken)
        with pytest.raises(RuntimeError, match="unexpected error"):
            t.post(f"/api/check/{sub}")
    check(t, sub)

    assert t.delete(f"/api/teacher/assignments/{a['id'] + 100}").status_code == 404
    check(t, sub)

    with monkeypatch.context() as patch:
        patch.setattr(similarity, "delete_checks_quoting", broken)
        with pytest.raises(RuntimeError, match="unexpected error"):
            t.delete(f"/api/teacher/assignments/{a['id']}")
    assert saved_check(sub) is not None  # nothing was deleted
    check(t, sub)
    delete_assignment(t, a)


# ---------- Errors ----------

def test_unreadable_submission_is_reported(embedder):
    t, (s1,), _, a = setup()
    sub = submit_unreadable(s1, a)
    assert "can't be read" in check(t, sub, expected=422)["detail"]
    assert saved_check(sub) is None


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (ModelUnavailableError("C:/secret/model is missing"), 503),
        (VectorStoreUnavailableError("C:/secret/chroma can't be opened"), 503),
        (ImportError("No module named 'torch'"), 503),
        (EmbeddingError("C:/secret out of memory"), 500),
        (VectorStoreError("C:/secret disk full"), 500),
    ],
)
def test_engine_errors_keep_the_earlier_check_and_hide_details(embedder, monkeypatch, error, expected):
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)
    check(t, sub)
    before = saved_check(sub).checked_at

    def broken(_texts):
        raise error

    monkeypatch.setattr(embedder, "encode", broken)
    detail = check(t, sub, expected=expected)["detail"]
    assert "secret" not in detail and "torch" not in detail
    assert saved_check(sub).checked_at == before
    monkeypatch.setattr(embedder, "encode", WordCountEmbedder().encode)
    check(t, sub)  # the lock was released, so checks work again


def test_missing_engine_packages_give_503(monkeypatch):
    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)
    monkeypatch.setitem(sys.modules, "app.engine.retrieval", None)  # makes the import fail
    assert "isn't available" in check(t, sub, expected=503)["detail"]
    assert t.get(f"/api/report/{sub}").status_code == 404
    assert t.get(f"/api/teacher/submissions/{sub}").status_code == 200


def test_missing_model_gives_503(store, monkeypatch, tmp_path):
    from app.engine.embedder import Embedder

    t, (s1,), _, a = setup()
    sub = submit(s1, a, OVERFIT)
    monkeypatch.setattr(similarity, "get_engine", lambda: (Embedder(tmp_path / "no-model"), store))
    check(t, sub, expected=503)


# ---------- Startup ----------

def test_startup_loads_the_model_without_delaying_the_lms(monkeypatch):
    started, may_finish, stopped = threading.Event(), threading.Event(), threading.Event()

    class SlowEmbedder:
        def load(self):
            started.set()
            may_finish.wait(timeout=5)
            stopped.set()  # also set after a timeout, which happens if startup waits for this

    monkeypatch.setattr(similarity, "get_engine", lambda: (SlowEmbedder(), None))
    try:
        with TestClient(app, headers=HEADERS) as client:
            assert started.wait(timeout=10)
            assert client.get("/api/health").status_code == 200
            assert not stopped.is_set()  # the LMS answered while the model was still loading
    finally:
        may_finish.set()
    assert stopped.wait(timeout=10)


@pytest.mark.parametrize("error", [ImportError("no torch"), ModelUnavailableError("no model"), RuntimeError("unexpected")])
def test_startup_continues_when_the_model_cannot_load(monkeypatch, caplog, error):
    def broken():
        raise error

    monkeypatch.setattr(similarity, "get_engine", broken)
    similarity.start_loading_model().join(timeout=10)
    assert f"Similarity checks are unavailable, but the rest of the LMS works: {error}" in caplog.text


# ---------- Migration ----------

def test_migration_adds_the_table_without_changing_existing_data(tmp_path):
    """Runs in a separate process, because the app's database is chosen when it's first imported."""
    code = """
import sqlite3
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from app import models
from app.core.database import Base, engine

config = Config("alembic.ini")
command.upgrade(config, "0005")
with sqlite3.connect(engine.url.database) as db:
    db.execute("INSERT INTO users (full_name, email, password_hash, role, created_at, updated_at) "
               "VALUES ('Sara', 's@uni.edu', 'x', 'student', '2026-01-01', '2026-01-01')")
    before = db.execute("SELECT * FROM users").fetchall()
db.close()
for target, has_table in (("head", True), ("0005", False), ("head", True)):
    (command.upgrade if has_table else command.downgrade)(config, target)
    db = sqlite3.connect(engine.url.database)
    assert db.execute("SELECT * FROM users").fetchall() == before
    assert bool(db.execute("SELECT 1 FROM sqlite_master WHERE name = 'similarity_checks'").fetchall()) == has_table
    db.close()
with engine.connect() as connection:
    differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
assert not [d for d in differences if "similarity" in str(d)], differences
"""
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"}
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=120
    )
    assert done.returncode == 0, done.stderr
