"""Sentence embeddings with the pretrained all-MiniLM-L6-v2 model.

Download the model once, with internet access, from the `backend` folder:

    python -m app.engine.embedder

After that it loads only from local files. The ML libraries are imported when they're
needed, so importing this module doesn't load PyTorch.
"""
from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path

import numpy as np

from .config import (
    EMBEDDING_BATCH_SIZE,
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
    EMBEDDING_REVISION,
    MODEL_DIR,
)

logger = logging.getLogger(__name__)

# The repository also has the same weights in several other formats, which we don't need.
MODEL_FILES = (
    "1_Pooling/config.json",
    "config.json",
    "config_sentence_transformers.json",
    "model.safetensors",
    "modules.json",
    "sentence_bert_config.json",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.txt",
)
# Written after every file has downloaded, so an interrupted download is never used.
REVISION_FILE = "REVISION"
DOWNLOAD_HINT = "Run `python -m app.engine.embedder` from the backend folder while online."
INSTALL_HINT = "Run `pip install -r requirements-engine.txt`."


class EmbeddingError(Exception):
    """Embedding failed."""


class ModelUnavailableError(EmbeddingError):
    """The model can't be used: it's missing, incomplete, the wrong version or fails to load."""


def check_model_files(model_dir: Path, revision: str = EMBEDDING_REVISION) -> None:
    """Raise ModelUnavailableError unless the pinned model is fully downloaded."""
    marker = model_dir / REVISION_FILE
    missing = [name for name in (*MODEL_FILES, REVISION_FILE) if not (model_dir / name).is_file()]
    if missing:
        raise ModelUnavailableError(
            f"The embedding model in {model_dir} is missing or incomplete ({missing[0]} not found). {DOWNLOAD_HINT}"
        )
    found = marker.read_text(encoding="utf-8").strip()
    if found != revision:
        raise ModelUnavailableError(
            f"The embedding model in {model_dir} is the wrong version ({found}, expected {revision}). {DOWNLOAD_HINT}"
        )


def download_model(model_dir: Path = MODEL_DIR) -> Path:
    """Download the pinned model. This is the only function here that uses the internet.

    Does nothing if the model is already there, so running it offline can't break a working
    copy. To replace a damaged copy, delete the model folder first.
    """
    model_dir = Path(model_dir)
    try:
        check_model_files(model_dir)
        return model_dir
    except ModelUnavailableError:
        pass  # missing, incomplete or the wrong version, so download it

    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise ModelUnavailableError(f"The ML packages aren't installed. {INSTALL_HINT}") from exc

    marker = model_dir / REVISION_FILE
    try:
        model_dir.mkdir(parents=True, exist_ok=True)
        marker.unlink(missing_ok=True)
        snapshot_download(
            EMBEDDING_MODEL,
            revision=EMBEDDING_REVISION,
            allow_patterns=list(MODEL_FILES),
            local_dir=str(model_dir),
            token=False,  # public model, so never send a saved Hugging Face login
        )
        marker.write_text(EMBEDDING_REVISION + "\n", encoding="utf-8")
    except Exception as exc:
        raise ModelUnavailableError(f"Couldn't download the embedding model: {exc}") from exc
    check_model_files(model_dir)
    return model_dir


def _load_sentence_transformer(model_dir: Path):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise ModelUnavailableError(f"The ML packages couldn't be imported ({exc}). {INSTALL_HINT}") from exc
    return SentenceTransformer(
        str(model_dir),
        device="cpu",
        local_files_only=True,
        trust_remote_code=False,
        model_kwargs={"use_safetensors": True},
    )


class Embedder:
    """Loads the model once and turns sentences into unit-length vectors. Safe to share between threads."""

    def __init__(self, model_dir: Path = MODEL_DIR, batch_size: int = EMBEDDING_BATCH_SIZE) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self.model_dir = Path(model_dir)
        self.batch_size = batch_size
        self._model = None
        self._load_lock = threading.Lock()
        # The tokenizer isn't safe to use from several threads at once.
        self._encode_lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        """Load the model if it isn't loaded yet. A failed load can be retried."""
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:  # another thread loaded it while this one waited
                return
            try:
                check_model_files(self.model_dir)
                model = _load_sentence_transformer(self.model_dir)
            except ModelUnavailableError:
                raise
            except Exception as exc:
                raise ModelUnavailableError(f"Couldn't load the embedding model: {exc}") from exc
            self._model = model
            logger.info("Loaded embedding model from %s", self.model_dir)

    def encode(self, texts: list[str]) -> np.ndarray:
        """Return one unit-length float32 vector per text, in the same order.

        The result has shape (len(texts), EMBEDDING_DIM). The model only reads the first
        256 tokens of each text, which is longer than almost any sentence.
        """
        if isinstance(texts, str):
            raise TypeError("encode needs a list of texts, not a single string")
        texts = list(texts)
        if any(not isinstance(text, str) for text in texts):
            raise TypeError("every text must be a string")
        if any(not text.strip() for text in texts):
            raise ValueError("texts can't be blank")
        if not texts:
            return np.zeros((0, EMBEDDING_DIM), dtype=np.float32)

        self.load()
        try:
            with self._encode_lock:
                vectors = self._model.encode(
                    texts,
                    batch_size=self.batch_size,
                    normalize_embeddings=True,
                    convert_to_numpy=True,
                    show_progress_bar=False,
                )
            vectors = np.asarray(vectors, dtype=np.float32)
        except Exception as exc:
            raise EmbeddingError(f"Couldn't encode {len(texts)} text(s): {exc}") from exc

        if vectors.shape != (len(texts), EMBEDDING_DIM):
            raise EmbeddingError(
                f"The model returned shape {vectors.shape}, expected {(len(texts), EMBEDDING_DIM)}"
            )
        if not np.isfinite(vectors).all():
            raise EmbeddingError("The model returned invalid numbers")
        return vectors


_shared = Embedder()


def get_embedder() -> Embedder:
    """The embedder shared by the whole app, so the model is loaded only once per process."""
    return _shared


def main() -> int:
    try:
        print(f"Preparing {EMBEDDING_MODEL} ({EMBEDDING_REVISION[:8]}) in {MODEL_DIR}")
        download_model()
        vectors = Embedder().encode(["The model is ready."])
    except EmbeddingError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Model is ready: {vectors.shape[1]} numbers per sentence. It can now be used offline.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
