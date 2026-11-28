"""Management commands.

    python -m app.cli init-db                 Create or upgrade the database schema
    python -m app.cli create-teacher          Create a teacher account (interactive)
    python -m app.cli seed-demo               Optional: add demo students and assignments
"""

import argparse
import getpass
import secrets
import sys
from datetime import timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select

from app.core.config import BACKEND_DIR
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.core.time import utcnow
from app.models import Assignment, Course, CourseEnrollment, User, UserRole
from app.schemas.common import FullName, Password
from pydantic import EmailStr


def init_db() -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")
    print("Database is up to date.")


def _ask(prompt: str, adapter: TypeAdapter, secret: bool = False, value: str | None = None):
    while True:
        raw = value if value is not None else (getpass.getpass(prompt) if secret else input(prompt))
        try:
            return adapter.validate_python(raw.strip() if not secret else raw)
        except ValidationError as exc:
            print("  " + exc.errors()[0]["msg"].removeprefix("Value error, "))
            if value is not None:
                sys.exit(1)


def create_teacher(name: str | None, email: str | None) -> None:
    full_name = _ask("Full name: ", TypeAdapter(FullName), value=name)
    mail = str(_ask("Email: ", TypeAdapter(EmailStr), value=email)).lower()
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email == mail)):
            print(f"An account with {mail} already exists.")
            sys.exit(1)
        while True:
            pw = _ask("Password: ", TypeAdapter(Password), secret=True)
            if getpass.getpass("Confirm password: ") == pw:
                break
            print("  Passwords do not match.")
        db.add(User(full_name=full_name, email=mail, password_hash=hash_password(pw), role=UserRole.teacher))
        db.commit()
    print(f"Teacher account created for {mail}.")


DEMO_ASSIGNMENTS = [
    (
        "Lab 3: Backpropagation from Scratch",
        "Implement forward and backward passes for a two-layer fully connected network using only NumPy.\n\n"
        "Requirements:\n- Derive the gradients for a ReLU hidden layer and softmax output.\n"
        "- Verify your gradients with numerical gradient checking (relative error below 1e-6).\n"
        "- Train on the provided MNIST subset and report test accuracy.\n\n"
        "Submit a single PDF report with your derivations, code listings and a loss curve.",
        6,
    ),
    (
        "Essay: Regularisation in Deep Networks",
        "Write a 1,500 to 2,000 word essay comparing dropout, weight decay and batch normalisation as "
        "regularisers. Discuss when each helps or hurts generalisation, citing at least three papers.\n\n"
        "Submit as DOCX or PDF.",
        12,
    ),
    (
        "Project Proposal: Course Project",
        "Submit a two-page proposal describing your team's project: the problem, dataset, baseline, "
        "evaluation metric and a week-by-week plan. Include all team members' names on the first page.",
        20,
    ),
    (
        "Lab 2: Convolutional Networks",
        "Train a small CNN on CIFAR-10. Compare at least two architectures and report accuracy, parameter "
        "count and training time. Include confusion matrices for your best model.",
        -4,
    ),
]

DEMO_STUDENTS = [
    ("Ayesha Siddiqui", "ayesha.siddiqui@student.example.edu"),
    ("Hamza Qureshi", "hamza.qureshi@student.example.edu"),
    ("Fatima Noor", "fatima.noor@student.example.edu"),
]


def seed_demo() -> None:
    """Adds a demo teacher, students and assignments. Passwords are random and printed once."""
    with SessionLocal() as db:
        created: list[tuple[str, str, str]] = []
        teacher = db.scalar(select(User).where(User.email == "dr.imran.malik@faculty.example.edu"))
        if teacher is None:
            pw = secrets.token_urlsafe(9) + "7a"
            teacher = User(
                full_name="Dr. Imran Malik",
                email="dr.imran.malik@faculty.example.edu",
                password_hash=hash_password(pw),
                role=UserRole.teacher,
            )
            db.add(teacher)
            db.flush()
            created.append(("teacher", teacher.email, pw))
        students = []
        for name, mail in DEMO_STUDENTS:
            u = db.scalar(select(User).where(User.email == mail))
            if u is None:
                pw = secrets.token_urlsafe(9) + "7a"
                u = User(full_name=name, email=mail, password_hash=hash_password(pw), role=UserRole.student)
                db.add(u)
                created.append(("student", mail, pw))
            students.append(u)
        db.flush()
        course = db.scalar(select(Course).where(Course.teacher_id == teacher.id, Course.code == "CS-471"))
        if course is None:
            course = Course(code="CS-471", name="Deep Learning", teacher_id=teacher.id, enrollment_open=True,
                            description="Neural networks, optimisation and modern architectures. Fall 2026.")
            db.add(course)
            db.flush()
            db.add_all(CourseEnrollment(course_id=course.id, student_id=u.id) for u in students)
        if not db.scalar(select(Assignment.id).where(Assignment.teacher_id == teacher.id)):
            base = utcnow().replace(hour=18, minute=59, second=0, microsecond=0)
            for title, desc, days in DEMO_ASSIGNMENTS:
                summary, _, rest = desc.partition("\n\n")
                db.add(
                    Assignment(
                        title=title,
                        description=summary,
                        instructions=rest or None,
                        deadline=base + timedelta(days=days),
                        teacher_id=teacher.id,
                        course_id=course.id,
                        max_marks=100 if days < 15 else 20,
                        allowed_file_types="pdf" if title.startswith("Lab") else "pdf,docx",
                        allow_late_submissions=days < 0,
                        is_published=True,
                        published_at=utcnow(),
                    )
                )
        db.commit()
    if created:
        print("Demo accounts created (passwords are shown only once):")
        for role, mail, pw in created:
            print(f"  {role:8} {mail:45} {pw}")
    else:
        print("Demo data already present.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db", help="create or upgrade the database schema")
    t = sub.add_parser("create-teacher", help="create a teacher account")
    t.add_argument("--name")
    t.add_argument("--email")
    sub.add_parser("seed-demo", help="add optional demo data")
    args = parser.parse_args()
    if args.cmd == "init-db":
        init_db()
    elif args.cmd == "create-teacher":
        create_teacher(args.name, args.email)
    elif args.cmd == "seed-demo":
        seed_demo()


if __name__ == "__main__":
    main()
