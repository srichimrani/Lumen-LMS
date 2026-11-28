from app.core.database import SessionLocal
from app.models import Course
from tests.conftest import create_teacher, make_client
from tests.test_lms import new_assignment, student_client, teacher_client


def course(t, code, name, open_=True, code_value=None):
    body = {"code": code, "name": name, "description": "About " + name, "enrollment_open": open_,
            "require_code": code_value is not None, "enrollment_code": code_value}
    r = t.post("/api/teacher/courses", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_open_course_direct_enrollment():
    t = teacher_client()
    c = course(t, "CS-101", "Introduction to Programming")
    assert c["enrollment_open"] and not c["requires_code"]
    new_assignment(t, c["id"], title="Lab 1: Hello")
    s = student_client()
    found = s.get("/api/student/courses", params={"q": "intro"}).json()
    assert [x["id"] for x in found] == [c["id"]]
    assert found[0]["instructor"]["full_name"] and found[0]["assignment_count"] == 1 and not found[0]["is_enrolled"]
    assert s.get("/api/student/courses", params={"q": "nothing-like-this"}).json() == []
    # Not enrolled: can see the course card but not its assignments
    assert s.get(f"/api/student/courses/{c['id']}/assignments").status_code == 403
    assert s.get("/api/student/assignments").json() == []
    r = s.post(f"/api/student/courses/{c['id']}/enroll", json={})
    assert r.status_code == 201 and r.json()["is_enrolled"]
    assert s.post(f"/api/student/courses/{c['id']}/enroll", json={}).status_code == 409  # no duplicates
    mine = s.get("/api/student/courses/mine").json()
    assert [x["code"] for x in mine] == ["CS-101"] and mine[0]["open_assignments"] == 1
    assert [a["title"] for a in s.get(f"/api/student/courses/{c['id']}/assignments").json()] == ["Lab 1: Hello"]
    assert [a["title"] for a in s.get("/api/student/assignments").json()] == ["Lab 1: Hello"]
    # Teacher sees them on the roster
    assert [x["email"] for x in t.get(f"/api/teacher/courses/{c['id']}/students").json()] == ["student@uni.edu"]
    assert t.get(f"/api/teacher/courses/{c['id']}").json()["student_count"] == 1


def test_code_protected_course():
    t = teacher_client()
    c = course(t, "DSA", "Data Structures and Algorithms", code_value=" dsa2026 ")
    assert c["requires_code"]
    s = student_client()
    url = f"/api/student/courses/{c['id']}/enroll"
    assert s.post(url, json={}).status_code == 400
    r = s.post(url, json={"code": "WRONG1"})
    assert r.status_code == 400 and "isn't correct" in r.json()["detail"]
    assert s.get("/api/student/courses/mine").json() == []
    r = s.post(url, json={"code": "Dsa2026"})  # case-insensitive
    assert r.status_code == 201 and r.json()["is_enrolled"]


def test_code_never_exposed_and_stored_hashed():
    t = teacher_client()
    c = course(t, "DSA", "Data Structures", code_value="DSA2026")
    s = student_client()
    for payload in (t.get("/api/teacher/courses").text, t.get(f"/api/teacher/courses/{c['id']}").text,
                    s.get("/api/student/courses").text, s.get(f"/api/student/courses/{c['id']}").text):
        assert "DSA2026" not in payload and "argon2" not in payload and "code_hash" not in payload
    with SessionLocal() as db:
        h = db.get(Course, c["id"]).enrollment_code_hash
        assert h.startswith("$argon2id$") and "DSA2026" not in h


def test_wrong_codes_are_throttled(monkeypatch):
    from app.routers import student_courses
    monkeypatch.setattr(student_courses.settings, "enroll_code_max_attempts", 3)
    t = teacher_client()
    c = course(t, "DSA", "Data Structures", code_value="DSA2026")
    s = student_client()
    url = f"/api/student/courses/{c['id']}/enroll"
    for _ in range(3):
        assert s.post(url, json={"code": "NOPE"}).status_code == 400
    # Even the right code is refused while locked out
    assert s.post(url, json={"code": "DSA2026"}).status_code == 429
    # Other students are not affected
    s2 = student_client("other@uni.edu")
    assert s2.post(url, json={"code": "DSA2026"}).status_code == 201


def test_closed_course_hidden_and_refused():
    t = teacher_client()
    c = course(t, "ML", "Machine Learning", open_=False)
    s = student_client()
    assert s.get("/api/student/courses").json() == []
    assert s.get(f"/api/student/courses/{c['id']}").status_code == 404
    assert s.post(f"/api/student/courses/{c['id']}/enroll", json={}).status_code == 403
    assert s.post("/api/student/courses/9999/enroll", json={}).status_code == 404
    # Teacher-added students keep access when enrollment is closed
    t.post(f"/api/teacher/courses/{c['id']}/students", json={"emails": ["student@uni.edu"]})
    assert s.get(f"/api/student/courses/{c['id']}").status_code == 200
    assert [x["code"] for x in s.get("/api/student/courses/mine").json()] == ["ML"]


def test_teacher_manages_settings_and_changes_code():
    t = teacher_client()
    c = course(t, "DSA", "Data Structures", code_value="OLDCODE")
    url = f"/api/teacher/courses/{c['id']}"
    base = {"code": "DSA", "name": "Data Structures", "description": None}
    # Blank code on edit keeps the current one
    r = t.put(url, json={**base, "enrollment_open": True, "require_code": True})
    assert r.status_code == 200 and r.json()["requires_code"]
    r = t.put(url, json={**base, "enrollment_open": True, "require_code": True, "enrollment_code": "NEWCODE"})
    assert r.status_code == 200
    s = student_client()
    assert s.post(f"/api/student/courses/{c['id']}/enroll", json={"code": "OLDCODE"}).status_code == 400
    assert s.post(f"/api/student/courses/{c['id']}/enroll", json={"code": "NEWCODE"}).status_code == 201
    # Turning the code off makes it open; turning enrollment off closes it
    assert not t.put(url, json={**base, "enrollment_open": True, "require_code": False}).json()["requires_code"]
    assert t.put(url, json={**base, "enrollment_open": False, "require_code": False}).json()["enrollment_open"] is False
    # Validation
    r = t.post("/api/teacher/courses", json={"code": "X-1", "name": "Needs code", "require_code": True})
    assert r.status_code == 422 and "enrollment_code" in r.json()["errors"]
    r = t.post("/api/teacher/courses", json={"code": "X-2", "name": "Bad code", "require_code": True, "enrollment_code": "a b"})
    assert r.status_code == 422


def test_only_students_can_enroll_and_teachers_cannot_change_others():
    t = teacher_client()
    c = course(t, "CS-101", "Intro")
    other = make_client()
    create_teacher("other.t@uni.edu")
    other.post("/api/auth/login", json={"email": "other.t@uni.edu", "password": "Teach3r!pass"})
    # Teachers can't use student enrollment
    assert other.post(f"/api/student/courses/{c['id']}/enroll", json={}).status_code == 403
    assert other.get("/api/student/courses").status_code == 403
    # Nor change another teacher's enrollment settings
    assert other.put(f"/api/teacher/courses/{c['id']}", json={"code": "CS-101", "name": "Intro", "enrollment_open": False}).status_code == 404
    # Students can't reach teacher course settings
    s = student_client()
    assert s.put(f"/api/teacher/courses/{c['id']}", json={"code": "CS-101", "name": "Intro"}).status_code == 403
    assert make_client().get("/api/student/courses").status_code == 401
