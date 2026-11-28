from datetime import datetime, timedelta, timezone

from tests.conftest import create_teacher, docx_bytes, login, make_client, pdf_bytes, register


def iso(days: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


def teacher_client(email="teacher@uni.edu"):
    create_teacher(email)
    c = make_client()
    assert login(c, email, "Teach3r!pass").status_code == 200
    return c


def student_client(email="student@uni.edu"):
    c = make_client()
    r = register(c, email=email)
    assert r.status_code == 201
    c.user_id = r.json()["id"]
    c.email = email
    return c


def new_course(t, code="CS-471", students=()):
    r = t.post("/api/teacher/courses", json={"code": code, "name": "Deep Learning"})
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    if students:
        assert t.post(f"/api/teacher/courses/{cid}/students", json={"emails": [s.email for s in students]}).status_code == 200
    return cid


def new_assignment(t, course_id, days=3, late=False, title="Lab 1: Linear Models", publish=True, types=("pdf", "docx"), max_marks=100):
    r = t.post("/api/teacher/assignments", json={
        "course_id": course_id, "title": title, "description": "Fit a linear regression and report MSE.",
        "instructions": "Use the provided dataset.", "deadline": iso(days), "allow_late_submissions": late,
        "is_published": publish, "allowed_file_types": list(types), "max_marks": max_marks})
    assert r.status_code == 201, r.text
    return r.json()


def setup(n_students=1, **kw):
    t = teacher_client()
    students = [student_client(f"s{i}@uni.edu") for i in range(n_students)]
    cid = new_course(t, students=students)
    a = new_assignment(t, cid, **kw)
    return t, students, cid, a


def upload(s, a, name="report.pdf", data=None):
    return s.post(f"/api/student/assignments/{a['id']}/submissions", files={"file": (name, data if data is not None else pdf_bytes())})


def test_unauthenticated_blocked(client):
    assert client.get("/api/student/assignments").status_code == 401
    assert client.get("/api/teacher/students").status_code == 401
    assert client.get("/api/teacher/courses").status_code == 401


def test_student_cannot_use_teacher_apis():
    s = student_client()
    for path in ("/api/teacher/dashboard", "/api/teacher/students", "/api/teacher/courses", "/api/teacher/assignments/1/roster"):
        assert s.get(path).status_code == 403
    assert s.post("/api/teacher/courses", json={"code": "XX", "name": "Hack"}).status_code == 403
    assert s.put("/api/teacher/assignments/1/grades/1", json={"marks": 100, "status": "graded"}).status_code == 403


def test_teacher_cannot_use_student_apis():
    t = teacher_client()
    assert t.get("/api/student/assignments").status_code == 403
    assert t.get("/api/student/grades").status_code == 403


def test_course_crud_and_enrollment():
    t = teacher_client()
    s = student_client()
    assert t.post("/api/teacher/courses", json={"code": "?", "name": "x"}).status_code == 422
    cid = new_course(t)
    assert t.post("/api/teacher/courses", json={"code": "cs-471", "name": "Duplicate"}).status_code == 409
    # Not in any of this teacher's classes yet: hidden from the directory, and can't be enrolled by id
    assert t.get("/api/teacher/students").json() == []
    assert t.get(f"/api/teacher/students/{s.user_id}").status_code == 404
    assert t.post(f"/api/teacher/courses/{cid}/students", json={"student_ids": [s.user_id]}).status_code == 404
    r = t.post(f"/api/teacher/courses/{cid}/students", json={"emails": [" Student@Uni.edu ", "nobody@uni.edu"]})
    assert r.status_code == 200 and r.json()["enrolled"] == 1 and r.json()["not_found"] == ["nobody@uni.edu"]
    assert [x["email"] for x in t.get(f"/api/teacher/courses/{cid}/students").json()] == ["student@uni.edu"]
    assert [x["email"] for x in t.get("/api/teacher/students").json()] == ["student@uni.edu"]
    # Can't enroll a teacher account
    create_teacher("t9@uni.edu")
    assert t.post(f"/api/teacher/courses/{cid}/students", json={"emails": ["t9@uni.edu"]}).status_code == 400
    assert t.post(f"/api/teacher/courses/{cid}/students", json={}).status_code == 422
    assert t.get("/api/teacher/courses").json()[0]["student_count"] == 1
    a = new_assignment(t, cid)
    assert t.delete(f"/api/teacher/courses/{cid}").status_code == 409  # has assignments
    t.delete(f"/api/teacher/assignments/{a['id']}")
    assert t.delete(f"/api/teacher/courses/{cid}/students/{s.user_id}").status_code == 200
    assert t.delete(f"/api/teacher/courses/{cid}").status_code == 200


def test_teacher_isolation():
    t1 = teacher_client("t1@uni.edu")
    cid = new_course(t1)
    a = new_assignment(t1, cid)
    t2 = teacher_client("t2@uni.edu")
    assert t2.get(f"/api/teacher/assignments/{a['id']}").status_code == 404
    assert t2.delete(f"/api/teacher/assignments/{a['id']}").status_code == 404
    assert t2.get(f"/api/teacher/courses/{cid}").status_code == 404
    assert t2.get(f"/api/teacher/assignments/{a['id']}/roster").status_code == 404
    # t2 can't create an assignment in t1's course
    r = t2.post("/api/teacher/assignments", json={"course_id": cid, "title": "Sneaky", "description": "Not my course at all.", "deadline": iso(1)})
    assert r.status_code == 404


def test_assignment_validation_and_fields():
    t = teacher_client()
    cid = new_course(t)
    r = t.post("/api/teacher/assignments", json={"course_id": cid, "title": "ab", "description": "short", "deadline": "2030-01-01T10:00:00",
                                                 "max_marks": 0, "allowed_file_types": []})
    assert r.status_code == 422 and {"title", "description", "deadline", "max_marks", "allowed_file_types"} <= set(r.json()["errors"])
    a = new_assignment(t, cid, types=("pdf",), max_marks=50)
    assert a["allowed_file_types"] == ["pdf"] and a["max_marks"] == 50 and a["course"]["code"] == "CS-471"
    assert a["instructions"] == "Use the provided dataset." and a["deadline"].endswith("Z")


def test_visibility_requires_enrollment_and_publish():
    t, (s,), cid, a = setup(publish=False)
    outsider = student_client("outsider@uni.edu")
    assert s.get("/api/student/assignments").json() == []  # draft hidden
    assert s.get(f"/api/student/assignments/{a['id']}").status_code == 404
    assert upload(s, a).status_code == 404
    t.post(f"/api/teacher/assignments/{a['id']}/publish")
    assert [x["id"] for x in s.get("/api/student/assignments").json()] == [a["id"]]
    assert outsider.get("/api/student/assignments").json() == []  # not enrolled
    assert outsider.get(f"/api/student/assignments/{a['id']}").status_code == 404
    t.post(f"/api/teacher/assignments/{a['id']}/unpublish")
    assert s.get("/api/student/assignments").json() == []


def test_submission_grading_and_feedback_flow():
    t, (s,), cid, a = setup()
    assert upload(s, a).status_code == 201
    assert upload(s, a, "v2.docx", docx_bytes()).status_code == 201

    roster = t.get(f"/api/teacher/assignments/{a['id']}/roster").json()
    assert roster[0]["state"] == "submitted" and roster[0]["attempts"] == 2
    assert t.get(f"/api/teacher/assignments/{a['id']}").json()["stats"]["needs_grading"] == 1

    url = f"/api/teacher/assignments/{a['id']}/grades/{s.user_id}"
    assert t.put(url, json={"marks": 101, "status": "graded"}).status_code == 422
    assert t.put(url, json={"status": "graded"}).status_code == 422
    # Draft grade: hidden from student
    assert t.put(url, json={"marks": 70, "feedback": "Draft", "status": "in_review"}).status_code == 200
    assert s.get(f"/api/student/assignments/{a['id']}").json()["grade"] is None
    assert s.get("/api/student/grades").json() == []
    # Release
    r = t.put(url, json={"marks": 86.5, "feedback": "Clear derivations. Check your learning rate.", "status": "graded"})
    assert r.status_code == 200 and r.json()["released_at"]
    detail = s.get(f"/api/student/assignments/{a['id']}").json()
    assert detail["state"] == "graded" and detail["grade"]["marks"] == 86.5 and detail["can_submit"] is False
    assert "learning rate" in s.get("/api/student/grades").json()[0]["feedback"]
    # Locked after grading
    r = upload(s, a)
    assert r.status_code == 400 and "graded" in r.json()["detail"]
    stats = t.get(f"/api/teacher/assignments/{a['id']}").json()["stats"]
    assert stats["graded"] == 1 and stats["needs_grading"] == 0 and stats["average_marks"] == 86.5
    sub = t.get("/api/teacher/submissions", params={"latest_only": True}).json()[0]
    assert sub["grade"]["marks"] == 86.5
    perf = t.get(f"/api/teacher/students/{s.user_id}").json()
    assert perf["average_percentage"] == 86.5 and perf["completed"] == 1


def test_cannot_lower_max_marks_below_given_grade():
    t, (s,), cid, a = setup()
    upload(s, a)
    t.put(f"/api/teacher/assignments/{a['id']}/grades/{s.user_id}", json={"marks": 80, "status": "graded"})
    body = {"course_id": cid, "title": a["title"], "description": a["description"], "deadline": iso(3), "max_marks": 50, "is_published": True}
    assert t.put(f"/api/teacher/assignments/{a['id']}", json=body).status_code == 400


def test_cannot_grade_unenrolled_student():
    t, _, cid, a = setup()
    outsider = student_client("outsider@uni.edu")
    r = t.put(f"/api/teacher/assignments/{a['id']}/grades/{outsider.user_id}", json={"marks": 1, "status": "graded"})
    assert r.status_code == 400


def test_missing_state_and_grade_without_submission():
    t, (s1, s2), cid, a = setup(n_students=2, days=-1)
    roster = {r["student"]["email"]: r["state"] for r in t.get(f"/api/teacher/assignments/{a['id']}/roster").json()}
    assert roster == {"s0@uni.edu": "missing", "s1@uni.edu": "missing"}
    assert t.get(f"/api/teacher/assignments/{a['id']}").json()["stats"]["missing"] == 2
    r = t.put(f"/api/teacher/assignments/{a['id']}/grades/{s1.user_id}", json={"marks": 0, "feedback": "No submission received.", "status": "graded"})
    assert r.status_code == 200
    assert s1.get("/api/student/grades").json()[0]["marks"] == 0


def test_allowed_types_per_assignment():
    t, (s,), cid, a = setup(types=("pdf",))
    r = upload(s, a, "essay.docx", docx_bytes())
    assert r.status_code == 400 and "PDF" in r.json()["detail"]
    assert upload(s, a).status_code == 201


def test_file_validation():
    t, (s,), cid, a = setup()
    assert upload(s, a, "notes.txt", b"hello").status_code == 400
    assert upload(s, a, "fake.pdf", b"not a pdf at all").status_code == 400
    assert upload(s, a, "fake.docx", b"PK\x03\x04garbage").status_code == 400
    assert upload(s, a, "empty.pdf", b"").status_code == 400
    r = upload(s, a, "big.pdf", pdf_bytes(1024 * 1024 + 10))
    assert r.status_code == 413 and "1 MB" in r.json()["detail"]
    assert s.get("/api/student/submissions").json() == []


def test_deadline_enforced_and_late_allowed():
    t = teacher_client()
    s = student_client()
    cid = new_course(t, students=[s])
    closed = new_assignment(t, cid, days=-1, title="Closed lab")
    late = new_assignment(t, cid, days=-1, late=True, title="Late-friendly lab")
    r = upload(s, closed)
    assert r.status_code == 400 and "deadline" in r.json()["detail"]
    r = upload(s, late)
    assert r.status_code == 201 and r.json()["status"] == "late"
    dash = s.get("/api/student/dashboard").json()
    assert dash["overdue"] == 1 and dash["submitted"] == 1 and dash["course_count"] == 1
    assert t.get(f"/api/teacher/assignments/{late['id']}").json()["stats"]["late"] == 1


def test_attachments():
    t, (s,), cid, a = setup()
    url = f"/api/teacher/assignments/{a['id']}/attachments"
    assert t.post(url, files={"file": ("x.exe", b"MZ...")}).status_code == 400
    r = t.post(url, files={"file": ("brief.pdf", pdf_bytes())})
    assert r.status_code == 201
    att = r.json()
    seen = s.get(f"/api/student/assignments/{a['id']}").json()["attachments"]
    assert [x["file_name"] for x in seen] == ["brief.pdf"]
    f = s.get(f"/api/student/assignments/{a['id']}/attachments/{att['id']}", params={"inline": True})
    assert f.status_code == 200 and f.headers["content-disposition"].startswith("inline")
    outsider = student_client("o@uni.edu")
    assert outsider.get(f"/api/student/assignments/{a['id']}/attachments/{att['id']}").status_code == 404
    for i in range(4):
        t.post(url, files={"file": (f"f{i}.pdf", pdf_bytes())})
    assert t.post(url, files={"file": ("f6.pdf", pdf_bytes())}).status_code == 400
    assert t.delete(f"{url}/{att['id']}").status_code == 200


def test_student_cannot_download_others_file():
    t, (s1, s2), cid, a = setup(n_students=2)
    sub = upload(s1, a).json()
    assert s2.get(f"/api/student/submissions/{sub['id']}/file").status_code == 404
    assert s1.get(f"/api/student/submissions/{sub['id']}/file").status_code == 200
    assert t.get(f"/api/teacher/submissions/{sub['id']}/file", params={"inline": True}).headers["content-disposition"].startswith("inline")


def test_delete_assignment_removes_submissions_and_files():
    from app.core.config import get_settings

    t, (s,), cid, a = setup()
    upload(s, a)
    t.post(f"/api/teacher/assignments/{a['id']}/attachments", files={"file": ("brief.pdf", pdf_bytes())})
    folder = get_settings().upload_dir / f"assignment_{a['id']}"
    assert any(folder.rglob("*.pdf"))
    t.delete(f"/api/teacher/assignments/{a['id']}")
    assert not any(folder.rglob("*.pdf"))
    assert s.get("/api/student/submissions").json() == []


def test_dashboards():
    t, (s,), cid, a = setup()
    new_assignment(t, cid, publish=False, title="Draft lab")
    upload(s, a)
    d = t.get("/api/teacher/dashboard").json()
    assert d["total_students"] == 1 and d["total_assignments"] == 2 and d["draft_count"] == 1 and d["needs_grading"] == 1
    sd = s.get("/api/student/dashboard").json()
    assert sd["total_assignments"] == 1 and sd["submitted"] == 1
