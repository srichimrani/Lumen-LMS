"""course self-enrollment: enrollment settings and code-guess throttling

Existing courses start with enrollment closed, so nothing becomes joinable without the teacher deciding.

Revision ID: 0004
Revises: 0003
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("courses") as b:
        b.add_column(sa.Column("enrollment_open", sa.Boolean(), nullable=False, server_default="0"))
        b.add_column(sa.Column("enrollment_code_hash", sa.String(255), nullable=True))
    op.create_table(
        "enrollment_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_enrollment_attempts_course_id", "enrollment_attempts", ["course_id"])
    op.create_index("ix_enrollment_attempts_student_id", "enrollment_attempts", ["student_id"])
    op.create_index("ix_enrollment_attempts_created_at", "enrollment_attempts", ["created_at"])


def downgrade() -> None:
    op.drop_table("enrollment_attempts")
    with op.batch_alter_table("courses") as b:
        b.drop_column("enrollment_code_hash")
        b.drop_column("enrollment_open")
