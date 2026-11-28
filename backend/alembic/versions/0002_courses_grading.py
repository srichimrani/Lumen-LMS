"""courses, enrollments, grading, attachments, publish state

Existing assignments are moved into a "General" course per teacher, every existing
student is enrolled in it, and existing assignments stay published, so nothing that
users could see before the upgrade disappears.

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "courses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("teacher_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("teacher_id", "code", name="uq_course_teacher_code"),
        sa.CheckConstraint("length(code) >= 2", name="ck_courses_code_len"),
        sa.CheckConstraint("length(name) >= 3", name="ck_courses_name_len"),
    )
    op.create_index("ix_courses_teacher_id", "courses", ["teacher_id"])

    op.create_table(
        "course_enrollments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("course_id", "student_id", name="uq_enrollment"),
    )
    op.create_index("ix_course_enrollments_course_id", "course_enrollments", ["course_id"])
    op.create_index("ix_course_enrollments_student_id", "course_enrollments", ["student_id"])

    with op.batch_alter_table("assignments") as b:
        b.add_column(sa.Column("instructions", sa.Text(), nullable=True))
        b.add_column(sa.Column("course_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("max_marks", sa.Integer(), server_default="100", nullable=False))
        b.add_column(sa.Column("allowed_file_types", sa.String(50), server_default="pdf,docx", nullable=False))
        b.add_column(sa.Column("is_published", sa.Boolean(), server_default="0", nullable=False))
        b.add_column(sa.Column("published_at", sa.DateTime(), nullable=True))

    # Data migration for assignments created before courses existed.
    conn = op.get_bind()
    teacher_ids = [r[0] for r in conn.execute(sa.text("SELECT DISTINCT teacher_id FROM assignments"))]
    student_ids = [r[0] for r in conn.execute(sa.text("SELECT id FROM users WHERE role = 'student'"))]
    for tid in teacher_ids:
        conn.execute(
            sa.text(
                "INSERT INTO courses (code, name, description, teacher_id, created_at, updated_at) "
                "VALUES ('GEN', 'General', 'Created automatically for assignments made before courses existed.', "
                ":t, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"t": tid},
        )
        cid = conn.execute(sa.text("SELECT id FROM courses WHERE teacher_id = :t AND code = 'GEN'"), {"t": tid}).scalar()
        conn.execute(
            sa.text("UPDATE assignments SET course_id = :c, is_published = 1, published_at = created_at WHERE teacher_id = :t"),
            {"c": cid, "t": tid},
        )
        for sid in student_ids:
            conn.execute(
                sa.text("INSERT INTO course_enrollments (course_id, student_id, created_at) VALUES (:c, :s, CURRENT_TIMESTAMP)"),
                {"c": cid, "s": sid},
            )

    with op.batch_alter_table("assignments") as b:
        b.alter_column("course_id", existing_type=sa.Integer(), nullable=False)
        b.create_foreign_key("fk_assignments_course_id", "courses", ["course_id"], ["id"], ondelete="RESTRICT")
        b.create_index("ix_assignments_course_id", ["course_id"])
        b.create_index("ix_assignments_is_published", ["is_published"])
        b.create_check_constraint("ck_assignments_max_marks", "max_marks >= 1 AND max_marks <= 1000")

    op.create_table(
        "assignment_attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("assignment_id", sa.Integer(), sa.ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("file_path", sa.String(500), nullable=False, unique=True),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("content_type", sa.String(120), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_assignment_attachments_assignment_id", "assignment_attachments", ["assignment_id"])

    op.create_table(
        "grades",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("assignment_id", sa.Integer(), sa.ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("submission_id", sa.Integer(), sa.ForeignKey("submissions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("marks", sa.Float(), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("graded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("graded_at", sa.DateTime(), nullable=False),
        sa.Column("released_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("assignment_id", "student_id", name="uq_grade_student_assignment"),
        sa.CheckConstraint("marks IS NULL OR marks >= 0", name="ck_grades_marks"),
        sa.CheckConstraint("status IN ('in_review', 'graded')", name="grade_status"),
    )
    op.create_index("ix_grades_assignment_id", "grades", ["assignment_id"])
    op.create_index("ix_grades_student_id", "grades", ["student_id"])


def downgrade() -> None:
    op.drop_table("grades")
    op.drop_table("assignment_attachments")
    with op.batch_alter_table("assignments") as b:
        b.drop_constraint("ck_assignments_max_marks", type_="check")
        b.drop_index("ix_assignments_is_published")
        b.drop_index("ix_assignments_course_id")
        b.drop_constraint("fk_assignments_course_id", type_="foreignkey")
        for c in ("published_at", "is_published", "allowed_file_types", "max_marks", "course_id", "instructions"):
            b.drop_column(c)
    op.drop_table("course_enrollments")
    op.drop_table("courses")
