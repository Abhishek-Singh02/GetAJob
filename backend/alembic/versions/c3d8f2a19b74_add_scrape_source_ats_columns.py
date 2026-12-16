"""add_scrape_source_ats_columns

Revision ID: c3d8f2a19b74
Revises: b2c7d1e4f908
Create Date: 2026-12-16 18:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3d8f2a19b74"
down_revision: Union[str, Sequence[str], None] = "b2c7d1e4f908"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "scrape_sources" not in set(inspector.get_table_names()):
        return

    columns = {col["name"] for col in inspector.get_columns("scrape_sources")}
    for name in ("ats_type", "ats_slug", "etag"):
        if name not in columns:
            op.add_column("scrape_sources", sa.Column(name, sa.String(), nullable=True))


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "scrape_sources" not in set(inspector.get_table_names()):
        return

    columns = {col["name"] for col in inspector.get_columns("scrape_sources")}
    for name in ("etag", "ats_slug", "ats_type"):
        if name in columns:
            op.drop_column("scrape_sources", name)
