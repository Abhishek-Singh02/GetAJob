"""add_scrape_sources_and_runs

Revision ID: b2c7d1e4f908
Revises: a4ee46c419b1
Create Date: 2026-12-16 10:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c7d1e4f908"
down_revision: Union[str, Sequence[str], None] = "a4ee46c419b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing_tables = set(inspector.get_table_names())

    if "scrape_sources" not in existing_tables:
        op.create_table(
            "scrape_sources",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("(CURRENT_TIMESTAMP)"),
                nullable=True,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("(CURRENT_TIMESTAMP)"),
                nullable=True,
            ),
            sa.Column("kind", sa.String(), nullable=True),
            sa.Column("provider", sa.String(), nullable=True),
            sa.Column("name", sa.String(), nullable=True),
            sa.Column("url", sa.String(), nullable=True),
            sa.Column("company_id", sa.Integer(), nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=True),
            sa.Column("status", sa.String(), nullable=True),
            sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_status", sa.String(), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("last_inserted", sa.Integer(), nullable=True),
            sa.Column("total_inserted", sa.Integer(), nullable=True),
            sa.Column("jobs_found", sa.Integer(), nullable=True),
            sa.Column("jobs_inserted", sa.Integer(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_scrape_sources_id"), "scrape_sources", ["id"], unique=False)
        op.create_index(op.f("ix_scrape_sources_name"), "scrape_sources", ["name"], unique=True)

    if "scrape_runs" not in existing_tables:
        op.create_table(
            "scrape_runs",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column(
                "started_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("(CURRENT_TIMESTAMP)"),
                nullable=True,
            ),
            sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("status", sa.String(), nullable=True),
            sa.Column("trigger", sa.String(), nullable=True),
            sa.Column("inserted", sa.Integer(), nullable=True),
            sa.Column("found", sa.Integer(), nullable=True),
            sa.Column("sources_ok", sa.Integer(), nullable=True),
            sa.Column("sources_failed", sa.Integer(), nullable=True),
            sa.Column("duration_seconds", sa.Float(), nullable=True),
            sa.Column("detail", sa.JSON(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_scrape_runs_id"), "scrape_runs", ["id"], unique=False)

    job_columns = {col["name"] for col in inspector.get_columns("jobs")}
    if "scrape_source_id" not in job_columns:
        op.add_column("jobs", sa.Column("scrape_source_id", sa.Integer(), nullable=True))
        with op.batch_alter_table("jobs") as batch_op:
            batch_op.create_foreign_key(
                "fk_jobs_scrape_source_id",
                "scrape_sources",
                ["scrape_source_id"],
                ["id"],
            )

    job_indexes = {idx["name"] for idx in inspector.get_indexes("jobs")}
    if "ix_jobs_scrape_source_id" not in job_indexes:
        op.create_index(op.f("ix_jobs_scrape_source_id"), "jobs", ["scrape_source_id"], unique=False)
    if "ix_jobs_source" not in job_indexes:
        op.create_index(op.f("ix_jobs_source"), "jobs", ["source"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_jobs_source"), table_name="jobs")
    op.drop_index(op.f("ix_jobs_scrape_source_id"), table_name="jobs")
    with op.batch_alter_table("jobs") as batch_op:
        batch_op.drop_constraint("fk_jobs_scrape_source_id", type_="foreignkey")
        batch_op.drop_column("scrape_source_id")
    op.drop_index(op.f("ix_scrape_runs_id"), table_name="scrape_runs")
    op.drop_table("scrape_runs")
    op.drop_index(op.f("ix_scrape_sources_name"), table_name="scrape_sources")
    op.drop_index(op.f("ix_scrape_sources_id"), table_name="scrape_sources")
    op.drop_table("scrape_sources")
