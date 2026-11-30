import gc
import io
import os
import re
import shutil
import tempfile
import zipfile
import zlib
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="lms-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_tmp / "uploads")
os.environ["ENVIRONMENT"] = "test"
os.environ["RESET_LINK_CONSOLE_FALLBACK"] = "true"
os.environ["SMTP_HOST"] = ""
os.environ["MAX_UPLOAD_MB"] = "1"
os.environ["REGISTER_MAX_PER_IP"] = "10000"
# Keep tests away from the real similarity index and model.
os.environ["ENGINE_CHROMA_DIR"] = str(_tmp / "chroma")
os.environ["ENGINE_MODEL_DIR"] = str(_tmp / "model")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User, UserRole  # noqa: E402

HEADERS = {"X-Requested-With": "XMLHttpRequest"}


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    shutil.rmtree(_tmp / "uploads", ignore_errors=True)
    yield


def make_client() -> TestClient:
    c = TestClient(app)
    c.headers.update(HEADERS)
    return c


@pytest.fixture
def client():
    return make_client()


def create_teacher(email="teacher@uni.edu", password="Teach3r!pass") -> User:
    with SessionLocal() as db:
        u = User(full_name="Dr. Test Teacher", email=email, password_hash=hash_password(password), role=UserRole.teacher)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u


def login(c: TestClient, email: str, password: str):
    return c.post("/api/auth/login", json={"email": email, "password": password})


def register(c: TestClient, email="student@uni.edu", password="Stud3ntpass", name="Sara Student"):
    return c.post(
        "/api/auth/register",
        json={"full_name": name, "email": email, "password": password, "confirm_password": password},
    )


def pdf_bytes(size: int = 2000) -> bytes:
    return b"%PDF-1.4\n" + b"0" * size + b"\n%%EOF"


def docx_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<document/>")
    return buf.getvalue()


# ---------- Similarity engine ----------
# The engine packages are imported only when needed, so the other tests don't depend on them.

class WordCountEmbedder:
    """A fake embedder that needs no model. Sentences that share more words score higher."""

    def __init__(self):
        self.calls: list[list[str]] = []

    def encode(self, texts):
        import numpy as np

        from app.engine.config import EMBEDDING_DIM

        vectors = np.zeros((len(texts), EMBEDDING_DIM), dtype=np.float32)
        if texts:
            self.calls.append(list(texts))
        for row, text in zip(vectors, texts):
            for word in re.findall(r"\w+", text.lower()):
                row[zlib.crc32(word.encode()) % EMBEDDING_DIM] += 1
            row /= np.linalg.norm(row)
        return vectors


def close_and_delete(store, monkeypatch):
    """Each database can take about 18 MB, and pytest keeps old temporary folders, so delete it.
    Windows can't delete open files, so ChromaDB has to close them first."""
    from chromadb.api.shared_system_client import SharedSystemClient

    monkeypatch.undo()  # patches can keep the database open
    store._collection = None
    SharedSystemClient.clear_system_cache()
    gc.collect()
    shutil.rmtree(store.path, ignore_errors=True)


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A temporary vector store. It uses exact search, like the app does for normal amounts of data."""
    from app.engine.vectorstore import VectorStore

    store = VectorStore(tmp_path / "chroma")
    yield store
    close_and_delete(store, monkeypatch)
