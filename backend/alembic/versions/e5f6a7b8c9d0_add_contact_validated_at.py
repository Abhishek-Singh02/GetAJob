"""add_contact_validated_at

Revision ID: e5f6a7b8c9d0
Revises: d4e9b7c2a151
Create Date: 2026-12-17 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, Sequence[str], None] = "d4e9b7c2a151"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "contacts" not in set(inspector.get_table_names()):
        return

    columns = {col["name"] for col in inspector.get_columns("contacts")}
    if "validated_at" not in columns:
        op.add_column(
            "contacts", sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "contacts" not in set(inspector.get_table_names()):
        return

    columns = {col["name"] for col in inspector.get_columns("contacts")}
    if "validated_at" in columns:
        op.drop_column("contacts", "validated_at")
