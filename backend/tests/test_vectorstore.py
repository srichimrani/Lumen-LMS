"""Vector store tests. They use real ChromaDB in temporary folders, with simple made-up vectors."""
import logging
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

import chromadb
import numpy as np
import pytest
from chromadb.config import Settings

from app.engine import vectorstore as vectorstore_module
from app.engine.config import CHROMA_DIR, EMBEDDING_DIM, TOP_K
from app.engine.vectorstore import (
    IndexedSubmission,
    VectorStore,
    VectorStoreError,
    VectorStoreUnavailableError,
    get_vector_store,
)
from tests.conftest import close_and_delete

BACKEND_DIR = Path(__file__).resolve().parents[1]


def vec(cosine: float = 1.0, axis: int = 1) -> np.ndarray:
    """A unit vector whose cosine similarity with QUERY is `cosine`."""
    v = np.zeros(EMBEDDING_DIM, dtype=np.float32)
    v[0] = cosine
    v[axis] = np.sqrt(1 - cosine**2)
    return v


QUERY = np.stack([vec(1.0)])


def make_sentences(student, assignment_id, texts):
    return [
        {"text": text, "student": student, "assignment_id": assignment_id, "sent_idx": i}
        for i, text in enumerate(texts)
    ]


def save(store, student, assignment_id, cosines, submission_id=1, fingerprint="v1", prefix=None, method="upsert"):
    prefix = prefix or f"s{student}a{assignment_id}"
    sentences = make_sentences(student, assignment_id, [f"{prefix}-{i}" for i in range(len(cosines))])
    getattr(store, method)(sentences, np.stack([vec(c) for c in cosines]), submission_id, fingerprint)


def texts(candidates):
    return [c["sentence"] for c in candidates]


@pytest.fixture
def hnsw_store(tmp_path, monkeypatch):
    """Always uses ChromaDB's approximate search.

    It can miss matches, so these tests either allow at most k sentences (a miss then gives a
    short result, which is corrected) or use made-up search results.
    """
    store = VectorStore(tmp_path / "hnsw", exact_search_limit=0)
    yield store
    close_and_delete(store, monkeypatch)


@pytest.fixture(params=["store", "hnsw_store"])
def any_store(request):
    return request.getfixturevalue(request.param)


# ---------- Searching ----------

def test_query_returns_candidates_with_cosine_scores_best_first(any_store):
    store = any_store
    save(store, 2, 10, [0.5, 0.9, -0.4])
    [candidates] = store.query(QUERY, exclude_student=1, allowed_assignments=[10])
    assert texts(candidates) == ["s2a10-1", "s2a10-0", "s2a10-2"]
    assert [c["cosine"] for c in candidates] == pytest.approx([0.9, 0.5, -0.4], abs=1e-4)
    assert set(candidates[0]) == {"sentence", "source_student", "source_assignment", "cosine"}
    assert candidates[0]["source_student"] == "2"
    assert candidates[0]["source_assignment"] == "10"


def test_cosine_ignores_vector_length(any_store):
    store = any_store
    store.upsert(make_sentences(2, 10, ["long vector"]), QUERY * 7, 1, "v1")
    [[candidate]] = store.query(QUERY, 1, [10])
    assert candidate["cosine"] == pytest.approx(1.0, abs=1e-4)
    assert candidate["cosine"] <= 1.0


@pytest.mark.parametrize("saved_id", [1, "1"])
@pytest.mark.parametrize("excluded_id", [1, "1", " 1 "])
def test_own_work_is_excluded_for_any_id_type(any_store, saved_id, excluded_id):
    store = any_store
    save(store, saved_id, 10, [1.0])
    save(store, saved_id, 11, [1.0])  # another assignment
    save(store, 2, 10, [0.3])
    [candidates] = store.query(QUERY, excluded_id, [10, 11])
    assert texts(candidates) == ["s2a10-0"]


def test_own_work_does_not_use_up_the_top_five(store):
    save(store, 1, 10, [1.0] * 20)
    save(store, 2, 10, [0.6, 0.5, 0.4, 0.3, 0.2, 0.1])
    [candidates] = store.query(QUERY, 1, [10])
    assert TOP_K == 5
    assert texts(candidates) == [f"s2a10-{i}" for i in range(5)]


@pytest.mark.parametrize("allowed", [[10], ["10"], (10, "10")])
def test_only_allowed_assignments_are_searched(any_store, allowed):
    store = any_store
    save(store, 2, 10, [0.2])
    save(store, 3, 99, [1.0])  # for example, another teacher's assignment
    [candidates] = store.query(QUERY, 1, iter(allowed))
    assert texts(candidates) == ["s2a10-0"]


def test_no_allowed_assignments_means_no_matches(store):
    save(store, 2, 10, [1.0])
    assert store.query(np.vstack([QUERY, QUERY]), 1, []) == [[], []]


def test_empty_store_and_empty_query(any_store):
    store = any_store
    assert store.query(QUERY, 1, [10]) == [[]]
    assert store.query(np.zeros((0, EMBEDDING_DIM)), 1, [10]) == []


def test_fewer_than_k_and_custom_k(store):
    save(store, 2, 10, [0.9, 0.8, 0.7])
    assert len(store.query(QUERY, 1, [10])[0]) == 3
    assert texts(store.query(QUERY, 1, [10], k=2)[0]) == ["s2a10-0", "s2a10-1"]
    with pytest.raises(ValueError):
        store.query(QUERY, 1, [10], k=0)


def test_exact_search_finds_the_best_matches_among_many_identical_sentences(store, monkeypatch):
    """ChromaDB's approximate search sometimes gets this wrong, so it must not be used here."""
    save(store, 1, 10, [1.0] * 100)  # own work
    save(store, 2, 10, [0.2] * 100, prefix="repeated")
    save(store, 3, 10, [0.1, 0.9, 0.8, 0.7, 0.6, 0.5])
    monkeypatch.setattr(store._collection, "query", None)
    [candidates] = store.query(QUERY * 3, 1, [10])
    assert texts(candidates) == [f"s3a10-{i}" for i in (1, 2, 3, 4, 5)]
    assert [c["cosine"] for c in candidates] == pytest.approx([0.9, 0.8, 0.7, 0.6, 0.5], abs=1e-4)


def test_approximate_search_is_only_used_above_the_limit(store, monkeypatch):
    store.exact_search_limit = 3
    used = []
    for name in ("_exact_search", "_approximate_search"):
        real = getattr(store, name)
        monkeypatch.setattr(
            store, name, lambda *args, name=name, real=real: used.append(name) or real(*args)
        )
    # Only allowed sentences count: not the student's own work or other assignments.
    save(store, 1, 10, [1.0] * 5)
    save(store, 2, 99, [1.0] * 5)
    save(store, 2, 10, [0.9, 0.8, 0.7])
    assert len(store.query(QUERY, 1, [10])[0]) == 3
    assert used == ["_exact_search"]

    used.clear()
    save(store, 3, 10, [0.6])
    assert len(store.query(QUERY, 1, [10])[0]) == 4
    assert used[0] == "_approximate_search"


def test_short_approximate_results_are_replaced_by_exact_search(hnsw_store, monkeypatch, caplog):
    store = hnsw_store
    save(store, 1, 10, [1.0] * 3)  # own work
    save(store, 2, 99, [1.0])  # not an allowed assignment
    save(store, 2, 10, [0.1, 0.7, 0.3, 0.9, 0.5, -0.2])
    store.upsert(make_sentences(3, 10, ["long vector"]), np.stack([vec(0.8)]) * 5, 1, "v1")
    meta = {"student": "2", "assignment_id": "10"}

    def fake_query(**_options):
        # The first vector gets only one result, and the second gets all five.
        sizes = (1, 5)
        return {
            "documents": [[f"chroma-{i}" for i in range(size)] for size in sizes],
            "metadatas": [[meta] * size for size in sizes],
            "distances": [[0.5] * size for size in sizes],
        }

    monkeypatch.setattr(store._collection, "query", fake_query)
    with caplog.at_level(logging.WARNING):
        first, second = store.query(np.vstack([QUERY * 2, QUERY]), 1, [10])
    assert "checking 1 sentence(s) exactly" in caplog.text
    assert texts(first) == ["s2a10-3", "long vector", "s2a10-1", "s2a10-4", "s2a10-2"]
    assert [c["cosine"] for c in first] == pytest.approx([0.9, 0.8, 0.7, 0.5, 0.3], abs=1e-4)
    assert first[1]["source_student"] == "3"
    assert texts(second) == [f"chroma-{i}" for i in range(5)]


def test_batched_queries_keep_their_order(any_store, monkeypatch):
    monkeypatch.setattr(vectorstore_module, "QUERY_BATCH_SIZE", 3)
    count = TOP_K
    vectors = np.eye(EMBEDDING_DIM, dtype=np.float32)[:count]
    any_store.upsert(make_sentences(2, 10, [f"t{i}" for i in range(count)]), vectors, 1, "v1")
    order = [4, 0, 2, 3, 3, 1, 0]
    results = any_store.query(vectors[order], 1, [10])
    assert [r[0]["sentence"] for r in results] == [f"t{i}" for i in order]


# ---------- Saving ----------

def test_add_refuses_to_replace_a_submission(store):
    save(store, 2, 10, [0.9], prefix="first", method="add")
    with pytest.raises(VectorStoreError, match="already has a submission"):
        save(store, "2", "10", [0.1, 0.2], submission_id=2, prefix="second", method="add")
    assert texts(store.query(QUERY, 1, [10])[0]) == ["first-0"]
    save(store, 2, 11, [0.5], method="add")  # a different assignment is fine
    assert store.count() == 2


def test_shorter_resubmission_leaves_nothing_behind(store):
    save(store, 2, 10, [0.9] * 6, prefix="old")
    save(store, 2, 11, [0.5], prefix="other-assignment")
    save(store, 3, 10, [0.4], prefix="other-student")
    save(store, 2, 10, [0.8, 0.7], submission_id=2, fingerprint="v2", prefix="new")
    assert store.count() == 4
    [candidates] = store.query(QUERY, 1, [10, 11], k=10)
    assert texts(candidates) == ["new-0", "new-1", "other-assignment-0", "other-student-0"]


def test_large_submissions_are_saved_and_deleted_in_batches(store):
    store.open()
    store._batch_size = 4
    save(store, 2, 10, [0.5] * 11)
    assert store.count() == 11
    save(store, 2, 10, [0.5], submission_id=2)
    assert store.count() == 1
    save(store, 2, 10, [0.5] * 9, submission_id=3)
    assert store.delete(student=2) == 9
    assert store.count() == 0


def test_indexed_reports_what_is_saved(store):
    save(store, 2, 10, [0.9, 0.8], submission_id=7, fingerprint="abc")
    save(store, 3, 99, [0.9])
    assert store.indexed([10, "11"]) == {("2", "10"): IndexedSubmission("7", "abc")}
    assert store.indexed([]) == {}


def test_interrupted_save_is_detected_and_can_be_repaired(store, monkeypatch):
    save(store, 2, 10, [0.9] * 6, submission_id=1, fingerprint="v1")
    store._batch_size = 2
    real_upsert = store._collection.upsert
    calls = []

    def fail_on_second_batch(**rows):
        calls.append(rows)
        if len(calls) == 2:
            raise OSError("disk full")
        real_upsert(**rows)

    monkeypatch.setattr(store._collection, "upsert", fail_on_second_batch)
    with pytest.raises(VectorStoreError, match="disk full"):
        save(store, 2, 10, [0.8] * 6, submission_id=2, fingerprint="v2")
    assert store.indexed([10]) == {("2", "10"): None}

    monkeypatch.undo()
    save(store, 2, 10, [0.8] * 6, submission_id=2, fingerprint="v2")
    assert store.indexed([10]) == {("2", "10"): IndexedSubmission("2", "v2")}


def test_interrupted_first_save_is_detected(store, monkeypatch):
    store.open()
    store._batch_size = 2
    real_upsert = store._collection.upsert
    calls = []

    def fail_on_second_batch(**rows):
        calls.append(rows)
        if len(calls) == 2:
            raise OSError("disk full")
        real_upsert(**rows)

    monkeypatch.setattr(store._collection, "upsert", fail_on_second_batch)
    with pytest.raises(VectorStoreError):
        save(store, 2, 10, [0.8] * 5)
    # The two saved rows agree with each other, so only the sentence count shows the problem.
    assert store.indexed([10]) == {("2", "10"): None}


@pytest.mark.parametrize(
    ("sentences", "vectors", "message"),
    [
        ([], np.zeros((0, EMBEDDING_DIM)), "no sentences"),
        (make_sentences(2, 10, ["a", "b"]), QUERY, "2 sentences but 1 vectors"),
        (make_sentences(2, 10, ["a"]), np.ones((1, 3)), "shape"),
        (make_sentences(2, 10, ["a"]), np.ones(EMBEDDING_DIM), "shape"),
        (make_sentences(2, 10, ["a"]), np.zeros((1, EMBEDDING_DIM)), "all zeros"),
        (make_sentences(2, 10, ["a"]), np.full((1, EMBEDDING_DIM), np.nan), "invalid numbers"),
        (make_sentences(2, 10, ["a"]) + make_sentences(3, 10, ["b"]), np.vstack([QUERY, QUERY]), "same student"),
        (make_sentences(2, 10, ["a"]) * 2, np.vstack([QUERY, QUERY]), "different sent_idx"),
        (make_sentences("2:1", 10, ["a"]), QUERY, "':'"),
        (make_sentences(" ", 10, ["a"]), QUERY, "blank"),
    ],
)
def test_invalid_submissions_are_rejected(store, sentences, vectors, message):
    for method in (store.add, store.upsert):
        with pytest.raises(ValueError, match=message):
            method(sentences, vectors, 1, "v1")
    assert store.count() == 0


@pytest.mark.parametrize("bad_id", [None, True, 1.0])
def test_invalid_student_id_never_turns_off_the_filter(store, bad_id):
    save(store, 1, 10, [1.0])
    with pytest.raises(TypeError):
        store.query(QUERY, bad_id, [10])


# ---------- Deleting ----------

def test_delete_by_student_assignment_or_both(store):
    for student in (2, 3):
        for assignment in (10, 11):
            save(store, student, assignment, [0.5, 0.4])
    assert store.delete(student="2", assignment_id=10) == 2
    assert set(store.indexed([10, 11])) == {("2", "11"), ("3", "10"), ("3", "11")}
    assert store.delete(assignment_id=11) == 4
    assert set(store.indexed([10, 11])) == {("3", "10")}
    assert store.delete(student=3) == 2
    assert store.delete(student=3) == 0
    assert store.count() == 0


def test_delete_needs_a_filter(store):
    save(store, 2, 10, [0.5])
    with pytest.raises(ValueError, match="by mistake"):
        store.delete()
    with pytest.raises(ValueError):
        store.delete(student="")
    assert store.count() == 1


# ---------- Opening and errors ----------

def test_data_is_still_there_in_a_new_process(tmp_path):
    """Uses separate processes because ChromaDB reuses open databases within one process."""
    path = tmp_path / "chroma"
    setup = (
        "import sys, numpy as np\n"
        "from app.engine.vectorstore import VectorStore\n"
        "store = VectorStore(sys.argv[1])\n"
        "v = np.eye(384, dtype=np.float32)[:1]\n"
    )
    write = setup + (
        "store.upsert([{'text': 'kept', 'student': 2, 'assignment_id': 10, 'sent_idx': 0}], v, 7, 'abc')\n"
    )
    read = setup + (
        "found = store.query(v, 1, [10])\n"
        "assert found[0][0]['sentence'] == 'kept' and abs(found[0][0]['cosine'] - 1) < 1e-4, found\n"
        "assert store.query(v, 2, [10]) == [[]]\n"
        "assert store.indexed([10]) == {('2', '10'): ('7', 'abc')}\n"
    )
    for code in (write, read):
        done = subprocess.run(
            [sys.executable, "-c", code, str(path)], cwd=BACKEND_DIR, capture_output=True, text=True, timeout=120
        )
        assert done.returncode == 0, done.stderr
    shutil.rmtree(path, ignore_errors=True)


def test_database_with_the_wrong_distance_is_rejected(tmp_path):
    path = tmp_path / "chroma"
    client = chromadb.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))
    client.create_collection("wrong-distance", configuration={"hnsw": {"space": "l2"}}, embedding_function=None)
    with pytest.raises(VectorStoreUnavailableError, match="l2"):
        VectorStore(path, "wrong-distance").count()


def test_database_uses_the_accurate_search_settings(store):
    store.open()
    settings = store._collection.configuration_json["hnsw"]
    used = {name: settings[name] for name in ("space", "max_neighbors", "ef_construction", "ef_search")}
    assert used == {"space": "cosine", "max_neighbors": 32, "ef_construction": 200, "ef_search": 500}


def test_unopenable_database_is_reported(tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    with pytest.raises(VectorStoreUnavailableError, match="Couldn't open"):
        VectorStore(blocked).count()


def test_missing_chromadb_is_reported(store, monkeypatch):
    monkeypatch.setitem(sys.modules, "chromadb", None)  # makes the import fail
    with pytest.raises(VectorStoreUnavailableError, match="requirements-engine.txt"):
        store.count()


@pytest.mark.parametrize(("fixture", "method"), [("store", "get"), ("hnsw_store", "query")])
def test_search_failure_is_reported(request, monkeypatch, fixture, method):
    store = request.getfixturevalue(fixture)
    save(store, 2, 10, [0.9])

    def broken(**_options):
        raise RuntimeError("index damaged")

    monkeypatch.setattr(store._collection, method, broken)
    with pytest.raises(VectorStoreError, match="index damaged"):
        store.query(QUERY, 1, [10])


def test_reads_wait_for_an_update_to_finish(store, monkeypatch):
    save(store, 2, 10, [0.9] * 3, submission_id=1, prefix="old")
    halfway, may_finish = threading.Event(), threading.Event()
    real_upsert = store._collection.upsert

    def pause_after_writing(**rows):
        real_upsert(**rows)  # the new sentence is saved, but the old ones aren't deleted yet
        halfway.set()
        assert may_finish.wait(timeout=10)

    monkeypatch.setattr(store._collection, "upsert", pause_after_writing)
    with ThreadPoolExecutor(3) as pool:
        update = pool.submit(save, store, 2, 10, [0.9], submission_id=2, prefix="new")
        try:
            assert halfway.wait(timeout=10)
            search = pool.submit(store.query, QUERY, 1, [10])
            listing = pool.submit(store.indexed, [10])
            # Without the lock, these would finish now and see a mix of old and new.
            done, _ = wait([search, listing], timeout=1)
            assert not done
        finally:
            may_finish.set()
        update.result(timeout=10)
        assert texts(search.result(timeout=10)[0]) == ["new-0"]
        assert listing.result(timeout=10) == {("2", "10"): IndexedSubmission("2", "v1")}


@pytest.mark.parametrize(
    ("fixture", "method", "read"),
    [
        ("store", "get", lambda store: store.query(QUERY, 1, [10])),
        ("hnsw_store", "query", lambda store: store.query(QUERY, 1, [10])),
        ("store", "get", lambda store: store.indexed([10])),
    ],
)
def test_updates_wait_for_a_read_to_finish(request, monkeypatch, fixture, method, read):
    store = request.getfixturevalue(fixture)
    save(store, 2, 10, [0.9] * 3, submission_id=1, prefix="old")
    reading, may_finish = threading.Event(), threading.Event()
    real_read = getattr(store._collection, method)

    def pause_before_reading(**options):
        # Only pause the first call, because saving also uses get().
        if not reading.is_set():
            reading.set()
            assert may_finish.wait(timeout=10)
        return real_read(**options)

    monkeypatch.setattr(store._collection, method, pause_before_reading)
    with ThreadPoolExecutor(2) as pool:
        result = pool.submit(read, store)
        try:
            assert reading.wait(timeout=10)
            update = pool.submit(save, store, 2, 10, [0.9], submission_id=2, prefix="new")
            # Without the lock, the update would finish now, partway through the read.
            done, _ = wait([update], timeout=1)
            assert not done
        finally:
            may_finish.set()
        result.result(timeout=10)
        update.result(timeout=10)
    assert store.count() == 1


def test_shared_store_is_one_object_in_the_configured_folder():
    assert get_vector_store() is get_vector_store()
    assert get_vector_store().path == CHROMA_DIR
