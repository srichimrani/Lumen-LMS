"""enrollment status: students can leave a course without losing history

Revision ID: 0005
Revises: 0004
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("course_enrollments") as b:
        b.add_column(sa.Column("status", sa.String(10), nullable=False, server_default="active"))
        b.add_column(sa.Column("ended_at", sa.DateTime(), nullable=True))
        b.create_check_constraint("ck_enrollment_status", "status in ('active', 'left', 'removed')")
        b.create_index("ix_course_enrollments_status", ["status"])


def downgrade() -> None:
    op.execute("DELETE FROM course_enrollments WHERE status != 'active'")
    with op.batch_alter_table("course_enrollments") as b:
        b.drop_index("ix_course_enrollments_status")
        b.drop_constraint("ck_enrollment_status", type_="check")
        b.drop_column("ended_at")
        b.drop_column("status")
