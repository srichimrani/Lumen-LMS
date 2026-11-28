"""teacher self-registration: users.department and registration throttling

Revision ID: 0003
Revises: 0002
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("department", sa.String(120), nullable=True))
    op.create_table(
        "registration_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ip_address", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_registration_attempts_ip_address", "registration_attempts", ["ip_address"])
    op.create_index("ix_registration_attempts_created_at", "registration_attempts", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_registration_attempts_created_at", "registration_attempts")
    op.drop_index("ix_registration_attempts_ip_address", "registration_attempts")
    op.drop_table("registration_attempts")
    with op.batch_alter_table("users") as b:
        b.drop_column("department")
