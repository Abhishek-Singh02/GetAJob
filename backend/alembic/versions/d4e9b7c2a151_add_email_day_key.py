"""add_email_day_key

Revision ID: d4e9b7c2a151
Revises: c3d8f2a19b74
Create Date: 2026-12-16 21:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4e9b7c2a151"
down_revision: Union[str, Sequence[str], None] = "c3d8f2a19b74"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _constraint_names(conn) -> set[str]:
    inspector = sa.inspect(conn)
    if "emails" not in set(inspector.get_table_names()):
        return set()
    names = set()
    for unique in inspector.get_unique_constraints("emails"):
        if unique.get("name"):
            names.add(unique["name"])
    for index in inspector.get_indexes("emails"):
        if index.get("unique") and index.get("name"):
            names.add(index["name"])
    return names


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "emails" not in set(inspector.get_table_names()):
        return

    columns = {col["name"] for col in inspector.get_columns("emails")}
    if "day_key" not in columns:
        op.add_column("emails", sa.Column("day_key", sa.String(), nullable=True))
        op.create_index("ix_emails_day_key", "emails", ["day_key"], unique=False)

    names = _constraint_names(conn)
    with op.batch_alter_table("emails") as batch:
        if "_contact_kind_uc" in names:
            batch.drop_constraint("_contact_kind_uc", type_="unique")
        if "_contact_kind_day_uc" not in names:
            batch.create_unique_constraint(
                "_contact_kind_day_uc", ["contact_id", "kind", "day_key"]
            )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "emails" not in set(inspector.get_table_names()):
        return

    names = _constraint_names(conn)
    with op.batch_alter_table("emails") as batch:
        if "_contact_kind_day_uc" in names:
            batch.drop_constraint("_contact_kind_day_uc", type_="unique")
        if "_contact_kind_uc" not in names:
            batch.create_unique_constraint("_contact_kind_uc", ["contact_id", "kind"])

    columns = {col["name"] for col in sa.inspect(conn).get_columns("emails")}
    if "day_key" in columns:
        op.drop_index("ix_emails_day_key", table_name="emails")
        op.drop_column("emails", "day_key")
