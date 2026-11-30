"""Embedder tests. They use a fake model, so they need no download or internet access."""
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import huggingface_hub
import numpy as np
import pytest

from app.engine import embedder as embedder_module
from app.engine.config import EMBEDDING_DIM, EMBEDDING_MODEL, EMBEDDING_REVISION
from app.engine.embedder import (
    MODEL_FILES,
    REVISION_FILE,
    Embedder,
    EmbeddingError,
    ModelUnavailableError,
    download_model,
    get_embedder,
)


class FakeModel:
    """Puts each text's length in its own vector, so tests can check the order."""

    def __init__(self):
        self.calls = []

    def encode(self, texts, **kwargs):
        self.calls.append((list(texts), kwargs))
        vectors = np.zeros((len(texts), EMBEDDING_DIM), dtype=np.float64)
        vectors[:, 0] = [len(text) for text in texts]
        return vectors


def write_model_files(folder, revision=EMBEDDING_REVISION):
    for name in MODEL_FILES:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    if revision:
        (folder / REVISION_FILE).write_text(revision + "\n")


@pytest.fixture
def model_dir(tmp_path):
    folder = tmp_path / "model"
    write_model_files(folder)
    return folder


@pytest.fixture
def fake_model(monkeypatch):
    model = FakeModel()
    monkeypatch.setattr(embedder_module, "_load_sentence_transformer", lambda _path: model)
    return model


# ---------- Loading ----------

def test_simultaneous_calls_load_the_model_once(model_dir, monkeypatch):
    loads = []

    def slow_load(path):
        loads.append(path)
        time.sleep(0.05)  # long enough for every thread to reach load()
        return FakeModel()

    monkeypatch.setattr(embedder_module, "_load_sentence_transformer", slow_load)
    embedder = Embedder(model_dir)
    start = threading.Barrier(8)

    def call(_):
        start.wait(timeout=10)
        return embedder.encode(["hello"]).shape

    with ThreadPoolExecutor(8) as pool:
        shapes = list(pool.map(call, range(8)))
    assert shapes == [(1, EMBEDDING_DIM)] * 8
    assert loads == [model_dir]
    assert embedder.loaded


def test_shared_embedder_is_one_object():
    assert get_embedder() is get_embedder()


@pytest.mark.parametrize("missing", ["model.safetensors", "1_Pooling/config.json", REVISION_FILE])
def test_missing_or_incomplete_model_is_rejected(model_dir, fake_model, missing):
    (model_dir / missing).unlink()
    embedder = Embedder(model_dir)
    with pytest.raises(ModelUnavailableError, match="python -m app.engine.embedder"):
        embedder.encode(["hello"])
    assert not embedder.loaded
    assert fake_model.calls == []


def test_wrong_model_version_is_rejected(tmp_path, fake_model):
    write_model_files(tmp_path, revision="old-version")
    with pytest.raises(ModelUnavailableError, match="wrong version"):
        Embedder(tmp_path).load()


def test_failed_load_is_reported_and_can_be_retried(model_dir, monkeypatch):
    def broken(_path):
        raise OSError("corrupt file")

    monkeypatch.setattr(embedder_module, "_load_sentence_transformer", broken)
    embedder = Embedder(model_dir)
    with pytest.raises(ModelUnavailableError, match="corrupt file"):
        embedder.load()
    assert not embedder.loaded

    monkeypatch.setattr(embedder_module, "_load_sentence_transformer", lambda _path: FakeModel())
    embedder.load()
    assert embedder.loaded


def test_missing_packages_are_reported(model_dir, monkeypatch):
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)  # makes the import fail
    with pytest.raises(ModelUnavailableError, match="requirements-engine.txt"):
        Embedder(model_dir).load()


# ---------- Encoding ----------

def test_encode_keeps_order_and_uses_batches(model_dir, fake_model):
    texts = ["a", "bbb", "cc", "dddd", "eeeee"]
    vectors = Embedder(model_dir, batch_size=2).encode(texts)
    assert vectors.shape == (5, EMBEDDING_DIM)
    assert vectors.dtype == np.float32
    assert vectors[:, 0].tolist() == [1, 3, 2, 4, 5]

    # All texts go to the model in one call, and the model splits them into batches.
    assert len(fake_model.calls) == 1
    sent, options = fake_model.calls[0]
    assert sent == texts
    assert options["batch_size"] == 2
    assert options["normalize_embeddings"] is True


def test_empty_list_does_not_need_the_model(tmp_path):
    embedder = Embedder(tmp_path / "missing")
    vectors = embedder.encode([])
    assert vectors.shape == (0, EMBEDDING_DIM)
    assert vectors.dtype == np.float32
    assert not embedder.loaded


@pytest.mark.parametrize(
    ("texts", "error"),
    [("one string", TypeError), ([None], TypeError), (["ok", 5], TypeError), ([""], ValueError), (["ok", " \n"], ValueError)],
)
def test_invalid_texts_are_rejected(model_dir, fake_model, texts, error):
    with pytest.raises(error):
        Embedder(model_dir).encode(texts)
    assert fake_model.calls == []


def test_invalid_batch_size_is_rejected(model_dir):
    with pytest.raises(ValueError):
        Embedder(model_dir, batch_size=0)


def test_encoding_failure_is_reported(model_dir, fake_model, monkeypatch):
    def out_of_memory(*_args, **_kwargs):
        raise RuntimeError("out of memory")

    monkeypatch.setattr(fake_model, "encode", out_of_memory)
    with pytest.raises(EmbeddingError, match="out of memory") as error:
        Embedder(model_dir).encode(["hello"])
    assert not isinstance(error.value, ModelUnavailableError)


@pytest.mark.parametrize(
    ("output", "message"),
    [
        (np.zeros((1, 10)), "shape"),
        (np.zeros((2, EMBEDDING_DIM)), "shape"),
        (np.full((1, EMBEDDING_DIM), np.nan), "invalid numbers"),
    ],
)
def test_bad_model_output_is_rejected(model_dir, fake_model, monkeypatch, output, message):
    monkeypatch.setattr(fake_model, "encode", lambda *_args, **_kwargs: output)
    with pytest.raises(EmbeddingError, match=message):
        Embedder(model_dir).encode(["hello"])


def test_only_one_thread_encodes_at_a_time(model_dir, fake_model, monkeypatch):
    running = 0
    most_running = 0

    def slow_encode(texts, **_kwargs):
        nonlocal running, most_running
        running += 1
        most_running = max(most_running, running)
        time.sleep(0.02)
        running -= 1
        return np.zeros((len(texts), EMBEDDING_DIM))

    monkeypatch.setattr(fake_model, "encode", slow_encode)
    embedder = Embedder(model_dir)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: embedder.encode(["hello"]), range(4)))
    assert most_running == 1


# ---------- Downloading ----------

def test_download_uses_the_pinned_version_and_needed_files(tmp_path, monkeypatch):
    target = tmp_path / "models" / "minilm"
    calls = []

    def fake_download(repo, **options):
        calls.append((repo, options))
        assert not (target / REVISION_FILE).exists()  # only written after the download finishes
        write_model_files(target, revision=None)

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake_download)
    assert download_model(target) == target

    repo, options = calls[0]
    assert repo == EMBEDDING_MODEL
    assert options["revision"] == EMBEDDING_REVISION
    assert options["allow_patterns"] == list(MODEL_FILES)
    assert options["token"] is False
    assert (target / REVISION_FILE).read_text().strip() == EMBEDDING_REVISION


def test_existing_model_is_not_downloaded_again(model_dir, fake_model, monkeypatch):
    def offline(*_args, **_kwargs):
        raise ConnectionError("no internet")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", offline)
    assert download_model(model_dir) == model_dir
    Embedder(model_dir).load()


def test_failed_download_leaves_the_model_unusable(model_dir, fake_model, monkeypatch):
    write_model_files(model_dir, revision="old-version")  # so a new download is needed

    def interrupted(*_args, **_kwargs):
        raise ConnectionError("connection lost")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", interrupted)
    with pytest.raises(ModelUnavailableError, match="connection lost"):
        download_model(model_dir)
    with pytest.raises(ModelUnavailableError, match="incomplete"):
        Embedder(model_dir).load()
