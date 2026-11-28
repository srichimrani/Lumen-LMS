import io
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="lms-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_tmp / "uploads")
os.environ["ENVIRONMENT"] = "test"
os.environ["RESET_LINK_CONSOLE_FALLBACK"] = "true"
os.environ["SMTP_HOST"] = ""
os.environ["MAX_UPLOAD_MB"] = "1"
os.environ["REGISTER_MAX_PER_IP"] = "10000"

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
