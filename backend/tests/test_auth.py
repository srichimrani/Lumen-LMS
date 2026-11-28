import re

from app.core.config import get_settings
from tests.conftest import create_teacher, login, make_client, register


def test_register_login_logout(client):
    r = register(client)
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "student"
    assert client.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert login(client, "STUDENT@uni.edu", "Stud3ntpass").status_code == 200


def test_logout_revokes_session_server_side(client):
    register(client)
    token = client.cookies.get("lms_session")
    client.post("/api/auth/logout")
    other = make_client()
    other.cookies.set("lms_session", token)
    assert other.get("/api/auth/me").status_code == 401


def test_duplicate_email_is_rejected(client):
    register(client)
    r = register(make_client(), email="Student@Uni.edu")
    assert r.status_code == 409


def test_register_validation(client):
    r = client.post(
        "/api/auth/register",
        json={"full_name": "A", "email": "not-an-email", "password": "short", "confirm_password": "x"},
    )
    assert r.status_code == 422
    errs = r.json()["errors"]
    assert {"full_name", "email", "password"} <= set(errs)

    r = client.post(
        "/api/auth/register",
        json={"full_name": "Ali Khan", "email": "a@b.edu", "password": "Passw0rd1", "confirm_password": "Passw0rd2"},
    )
    assert r.status_code == 422 and "do not match" in r.json()["detail"]


def test_password_is_hashed_with_argon2id():
    from app.core.database import SessionLocal
    from app.models import User

    register(make_client())
    with SessionLocal() as db:
        u = db.query(User).one()
        assert u.password_hash.startswith("$argon2id$")
        assert "Stud3ntpass" not in u.password_hash


def test_wrong_password_and_throttle(client):
    register(make_client())
    for _ in range(get_settings().login_max_attempts):
        assert login(client, "student@uni.edu", "wrong-pass1").status_code == 401
    assert login(client, "student@uni.edu", "Stud3ntpass").status_code == 429


def test_unknown_email_same_error(client):
    r = login(client, "nobody@uni.edu", "whatever1")
    assert r.status_code == 401 and r.json()["detail"] == "Incorrect email or password."


def test_csrf_header_required():
    from fastapi.testclient import TestClient

    from app.main import app

    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": "a@b.edu", "password": "x"})
    assert r.status_code == 403


def test_student_signup_ignores_role_field(client):
    r = client.post(
        "/api/auth/register",
        json={"full_name": "Eve", "email": "eve@uni.edu", "password": "Passw0rd1",
              "confirm_password": "Passw0rd1", "role": "teacher"},
    )
    assert r.status_code == 201 and r.json()["role"] == "student"


def test_change_password_flow(client):
    register(client)
    other_device = make_client()
    login(other_device, "student@uni.edu", "Stud3ntpass")

    r = client.post("/api/users/me/password", json={"current_password": "bad", "new_password": "N3wpassword", "confirm_password": "N3wpassword"})
    assert r.status_code == 400
    r = client.post("/api/users/me/password", json={"current_password": "Stud3ntpass", "new_password": "N3wpassword", "confirm_password": "N3wpassword"})
    assert r.status_code == 200
    assert client.get("/api/auth/me").status_code == 200  # current session kept
    assert other_device.get("/api/auth/me").status_code == 401  # others revoked
    assert login(make_client(), "student@uni.edu", "N3wpassword").status_code == 200


def test_profile_update_and_email_conflict(client):
    register(make_client(), email="taken@uni.edu")
    register(client)
    r = client.put("/api/users/me", json={"full_name": "Sara  Khan", "email": "taken@uni.edu"})
    assert r.status_code == 409
    r = client.put("/api/users/me", json={"full_name": "Sara  Khan", "email": "sara@uni.edu"})
    assert r.status_code == 200 and r.json()["full_name"] == "Sara Khan"


def test_password_reset_flow(client, capsys):
    register(make_client())
    r = client.post("/api/auth/forgot-password", json={"email": "student@uni.edu"})
    assert r.status_code == 200 and r.json()["delivery"] == "console"
    token = re.search(r"token=([\w-]+)", capsys.readouterr().out).group(1)

    assert client.get("/api/auth/reset-password/validate", params={"token": token}).status_code == 200
    r = client.post("/api/auth/reset-password", json={"token": token, "new_password": "Res3tpass", "confirm_password": "Res3tpass"})
    assert r.status_code == 200
    # Single use
    r = client.post("/api/auth/reset-password", json={"token": token, "new_password": "Res3tpass2", "confirm_password": "Res3tpass2"})
    assert r.status_code == 400
    assert login(client, "student@uni.edu", "Res3tpass").status_code == 200


def test_reset_token_expiry_and_newer_token_invalidates_older(client, capsys):
    from datetime import timedelta

    from app.core.database import SessionLocal
    from app.models import PasswordResetToken

    register(make_client())
    client.post("/api/auth/forgot-password", json={"email": "student@uni.edu"})
    t1 = re.search(r"token=([\w-]+)", capsys.readouterr().out).group(1)
    client.post("/api/auth/forgot-password", json={"email": "student@uni.edu"})
    t2 = re.search(r"token=([\w-]+)", capsys.readouterr().out).group(1)
    assert client.get("/api/auth/reset-password/validate", params={"token": t1}).status_code == 400

    with SessionLocal() as db:
        for t in db.query(PasswordResetToken).filter(PasswordResetToken.used_at.is_(None)):
            t.expires_at = t.expires_at - timedelta(hours=2)
        db.commit()
    assert client.get("/api/auth/reset-password/validate", params={"token": t2}).status_code == 400


def test_forgot_password_unknown_email_same_response(client, capsys):
    r = client.post("/api/auth/forgot-password", json={"email": "ghost@uni.edu"})
    assert r.status_code == 200 and r.json()["delivery"] == "console"
    assert "token=" not in capsys.readouterr().out


def test_forgot_password_unavailable_without_email(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "reset_link_console_fallback", False)
    r = client.post("/api/auth/forgot-password", json={"email": "student@uni.edu"})
    assert r.json()["delivery"] == "unavailable"


def test_teacher_login_role(client):
    create_teacher()
    r = login(client, "teacher@uni.edu", "Teach3r!pass")
    assert r.status_code == 200 and r.json()["role"] == "teacher"


def test_portal_must_match_real_role(client):
    create_teacher()
    register(make_client())
    # Student credentials on the teacher portal: refused, no session created.
    r = client.post("/api/auth/login", json={"email": "student@uni.edu", "password": "Stud3ntpass", "portal": "teacher"})
    assert r.status_code == 403 and "student account" in r.json()["detail"]
    assert client.get("/api/auth/me").status_code == 401
    # Teacher on the student portal: refused.
    r = client.post("/api/auth/login", json={"email": "teacher@uni.edu", "password": "Teach3r!pass", "portal": "student"})
    assert r.status_code == 403 and "teacher account" in r.json()["detail"]
    # Correct portals work and the role comes from the database.
    r = client.post("/api/auth/login", json={"email": "teacher@uni.edu", "password": "Teach3r!pass", "portal": "teacher"})
    assert r.status_code == 200 and r.json()["role"] == "teacher"
    assert client.get("/api/teacher/dashboard").status_code == 200
    # Bogus portal value is rejected by validation.
    r = make_client().post("/api/auth/login", json={"email": "teacher@uni.edu", "password": "Teach3r!pass", "portal": "admin"})
    assert r.status_code == 422


def test_wrong_password_on_teacher_portal_counts_as_failure(client):
    create_teacher()
    r = client.post("/api/auth/login", json={"email": "teacher@uni.edu", "password": "nope12345", "portal": "teacher"})
    assert r.status_code == 401 and r.json()["detail"] == "Incorrect email or password."


# ---------- Teacher self-registration ----------

def register_teacher(c, email="newteacher@uni.edu", password="Teach3rpass", name="Dr. Nadia Aslam", **extra):
    return c.post("/api/auth/register/teacher", json={
        "full_name": name, "email": email, "password": password, "confirm_password": password, **extra})


def test_teacher_registers_and_gets_teacher_role(client):
    r = register_teacher(client, department="  Computer   Science ")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["role"] == "teacher" and body["department"] == "Computer Science"
    # Signed in straight away, with teacher access only
    assert client.get("/api/auth/me").json()["role"] == "teacher"
    assert client.get("/api/teacher/dashboard").status_code == 200
    assert client.get("/api/student/dashboard").status_code == 403
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/teacher/dashboard").status_code == 401
    # Logs in on the teacher portal, refused on the student portal
    c2 = make_client()
    assert c2.post("/api/auth/login", json={"email": "newteacher@uni.edu", "password": "Teach3rpass", "portal": "student"}).status_code == 403
    assert c2.post("/api/auth/login", json={"email": "NewTeacher@uni.edu", "password": "Teach3rpass", "portal": "teacher"}).status_code == 200


def test_teacher_signup_ignores_role_field_and_stores_argon2(client):
    r = register_teacher(client, role="student")
    assert r.status_code == 201 and r.json()["role"] == "teacher"
    from app.core.database import SessionLocal
    from app.models import User
    with SessionLocal() as db:
        u = db.query(User).filter_by(email="newteacher@uni.edu").one()
        assert u.password_hash.startswith("$argon2id$") and "Teach3rpass" not in u.password_hash


def test_teacher_signup_validation(client):
    assert register_teacher(client, email="not-an-email").status_code == 422
    assert register_teacher(client, password="short1").status_code == 422
    assert register_teacher(client, password="lettersonly").status_code == 422
    r = client.post("/api/auth/register/teacher", json={"full_name": "Dr X", "email": "x@uni.edu", "password": "Teach3rpass", "confirm_password": "Teach3rpas"})
    assert r.status_code == 422
    assert register_teacher(client, department="x" * 121).status_code == 422
    assert register_teacher(client, name=" ").status_code == 422
    # Email shared with a student account (any case) is a duplicate
    register(make_client(), email="taken@uni.edu")
    assert register_teacher(make_client(), email="TAKEN@uni.edu").status_code == 409
    assert register_teacher(make_client()).status_code == 201
    assert register_teacher(make_client()).status_code == 409
    assert register(make_client(), email="newteacher@uni.edu").status_code == 409


def test_profile_update_cannot_change_role(client):
    register(client)
    r = client.put("/api/users/me", json={"full_name": "Sara Student", "email": "student@uni.edu", "role": "teacher", "department": "CS"})
    assert r.status_code == 200 and r.json()["role"] == "student" and r.json()["department"] is None
    assert client.get("/api/teacher/dashboard").status_code == 403
    t = make_client()
    register_teacher(t)
    r = t.put("/api/users/me", json={"full_name": "Dr. Nadia Aslam", "email": "newteacher@uni.edu", "role": "student", "department": "Mathematics"})
    assert r.status_code == 200 and r.json()["role"] == "teacher" and r.json()["department"] == "Mathematics"


def test_registration_is_rate_limited_per_address(client, monkeypatch):
    from app.routers import auth
    monkeypatch.setattr(auth.settings, "register_max_per_ip", 2)
    assert register(make_client(), email="a@uni.edu").status_code == 201
    assert register_teacher(make_client(), email="b@uni.edu").status_code == 201
    assert register_teacher(make_client(), email="c@uni.edu").status_code == 429
    assert register(make_client(), email="d@uni.edu").status_code == 429
    # Refused sign-ups create nothing
    c = make_client()
    assert login(c, "c@uni.edu", "Teach3rpass").status_code == 401


def test_self_registered_teacher_resets_password(client, capsys):
    register_teacher(make_client())
    r = client.post("/api/auth/forgot-password", json={"email": "newteacher@uni.edu"})
    assert r.status_code == 200 and r.json()["delivery"] == "console"
    token = re.search(r"token=([\w-]+)", capsys.readouterr().out).group(1)
    r = client.post("/api/auth/reset-password", json={"token": token, "new_password": "N3wteachpass", "confirm_password": "N3wteachpass"})
    assert r.status_code == 200
    assert client.post("/api/auth/login", json={"email": "newteacher@uni.edu", "password": "N3wteachpass", "portal": "teacher"}).status_code == 200


def test_new_teacher_sees_no_students_until_they_enroll_someone(client):
    register(make_client(), email="private@uni.edu")
    register_teacher(client)
    assert client.get("/api/teacher/students").json() == []
    assert client.get("/api/teacher/dashboard").json()["total_students"] == 0
