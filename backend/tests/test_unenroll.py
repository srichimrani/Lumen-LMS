from app.core.database import SessionLocal
from app.models import CourseEnrollment, Grade, Submission
from tests.conftest import make_client, pdf_bytes
from tests.test_enrollment import course
from tests.test_lms import new_assignment, student_client, teacher_client


def submit(s, aid, name="work.pdf"):
    return s.post(f"/api/student/assignments/{aid}/submissions", files={"file": (name, pdf_bytes(), "application/pdf")})


def rows(course_id):
    with SessionLocal() as db:
        return db.query(CourseEnrollment).filter_by(course_id=course_id).all()


def test_unenroll_keeps_history_and_reenroll_reuses_record():
    t = teacher_client()
    c = course(t, "DSA", "Data Structures and Algorithms")
    a = new_assignment(t, c["id"], title="Linked Lists", types=("pdf",), max_marks=20)
    s = student_client()
    assert s.post(f"/api/student/courses/{c['id']}/enroll", json={}).status_code == 201
    assert submit(s, a["id"]).status_code == 201
    assert t.put(f"/api/teacher/assignments/{a['id']}/grades/{s.user_id}", json={"marks": 17, "feedback": "Good work", "status": "graded"}).status_code == 200

    r = s.delete(f"/api/student/courses/{c['id']}/enroll")
    assert r.status_code == 200 and "kept" in r.json()["message"]
    # Gone from My courses and from active lists; count drops
    assert s.get("/api/student/courses/mine").json() == []
    assert s.get("/api/student/assignments").json() == []
    assert s.get(f"/api/student/courses/{c['id']}").json()["is_enrolled"] is False
    assert t.get(f"/api/teacher/courses/{c['id']}").json()["student_count"] == 0
    assert t.get(f"/api/teacher/courses/{c['id']}/students").json() == []
    former = t.get(f"/api/teacher/courses/{c['id']}/students", params={"status": "former"}).json()
    assert [(x["email"], x["status"]) for x in former] == [("student@uni.edu", "left")] and former[0]["ended_at"]
    # History preserved, still visible to the student (read-only) and to the teacher
    with SessionLocal() as db:
        assert db.query(Submission).count() == 1 and db.query(Grade).one().feedback == "Good work"
    assert [g["marks"] for g in s.get("/api/student/grades").json()] == [17]
    subs = s.get("/api/student/submissions").json()
    assert len(subs) == 1 and s.get(f"/api/student/submissions/{subs[0]['id']}/file").status_code == 200
    detail = s.get(f"/api/student/assignments/{a['id']}").json()
    assert detail["course_enrolled"] is False and detail["can_submit"] is False and detail["grade"]["marks"] == 17
    assert submit(s, a["id"]).status_code == 404  # can't submit after leaving
    roster = t.get(f"/api/teacher/assignments/{a['id']}/roster").json()
    assert [(x["student"]["email"], x["enrolled"], x["grade"]["marks"]) for x in roster] == [("student@uni.edu", False, 17)]
    # Leaving twice is refused
    assert s.delete(f"/api/student/courses/{c['id']}/enroll").status_code == 404

    # Re-enroll: same single record, history consistent
    first_id = rows(c["id"])[0].id
    assert s.post(f"/api/student/courses/{c['id']}/enroll", json={}).status_code == 201
    rs = rows(c["id"])
    assert len(rs) == 1 and rs[0].id == first_id and rs[0].status == "active" and rs[0].ended_at is None
    assert t.get(f"/api/teacher/courses/{c['id']}").json()["student_count"] == 1
    again = s.get(f"/api/student/assignments/{a['id']}").json()
    assert again["course_enrolled"] and again["attempts"] == 1 and again["grade"]["marks"] == 17
    assert again["can_submit"] is False  # graded work stays locked, as before
    assert s.post(f"/api/student/courses/{c['id']}/enroll", json={}).status_code == 409


def test_unenroll_security():
    t = teacher_client()
    c = course(t, "CS-101", "Intro")
    s1 = student_client("one@uni.edu")
    s2 = student_client("two@uni.edu")
    s1.post(f"/api/student/courses/{c['id']}/enroll", json={})
    # Another student can't touch s1's enrollment: the endpoint only ever acts on the caller
    assert s2.delete(f"/api/student/courses/{c['id']}/enroll").status_code == 404
    assert s2.delete(f"/api/student/courses/{c['id']}/enroll?student_id={s1.user_id}").status_code == 404
    assert [x["code"] for x in s1.get("/api/student/courses/mine").json()] == ["CS-101"]
    # Teachers and anonymous users can't use it; students can't use the teacher removal route
    assert t.delete(f"/api/student/courses/{c['id']}/enroll").status_code == 403
    assert make_client().delete(f"/api/student/courses/{c['id']}/enroll").status_code == 401
    assert s2.delete(f"/api/teacher/courses/{c['id']}/students/{s1.user_id}").status_code == 403
    # CSRF header is required
    raw = make_client()
    raw.headers.pop("X-Requested-With", None)
    assert raw.delete(f"/api/student/courses/{c['id']}/enroll").status_code in (401, 403)
    assert s1.delete("/api/student/courses/99999/enroll").status_code == 404
    assert rows(c["id"])[0].status == "active"


def test_rejoin_rules_follow_course_settings():
    t = teacher_client()
    c = course(t, "DSA", "Data Structures", code_value="DSA2026")
    s = student_client()
    assert s.post(f"/api/student/courses/{c['id']}/enroll", json={"code": "DSA2026"}).status_code == 201
    assert s.delete(f"/api/student/courses/{c['id']}/enroll").status_code == 200
    # Code still needed to come back
    assert s.post(f"/api/student/courses/{c['id']}/enroll", json={}).status_code == 400
    assert s.post(f"/api/student/courses/{c['id']}/enroll", json={"code": "dsa2026"}).status_code == 201
    s.delete(f"/api/student/courses/{c['id']}/enroll")
    # Enrollment closed: can't rejoin alone, but the teacher can add them back (same record)
    t.put(f"/api/teacher/courses/{c['id']}", json={"code": "DSA", "name": "Data Structures", "enrollment_open": False})
    assert s.post(f"/api/student/courses/{c['id']}/enroll", json={"code": "DSA2026"}).status_code == 403
    r = t.post(f"/api/teacher/courses/{c['id']}/students", json={"emails": ["student@uni.edu"]})
    assert r.json()["enrolled"] == 1 and len(rows(c["id"])) == 1 and rows(c["id"])[0].status == "active"


def test_teacher_removal_is_recorded_not_deleted():
    t = teacher_client()
    c = course(t, "CS-101", "Intro")
    s = student_client()
    s.post(f"/api/student/courses/{c['id']}/enroll", json={})
    assert t.delete(f"/api/teacher/courses/{c['id']}/students/{s.user_id}").status_code == 200
    assert rows(c["id"])[0].status == "removed"
    assert t.get(f"/api/teacher/courses/{c['id']}/students", params={"status": "former"}).json()[0]["status"] == "removed"
    assert s.get("/api/student/courses/mine").json() == []
    assert t.delete(f"/api/teacher/courses/{c['id']}/students/{s.user_id}").status_code == 404
