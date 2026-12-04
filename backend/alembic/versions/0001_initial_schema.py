"""initial schema for repositories, runs, jobs, parsed errors, classifications, and correlation results

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-05 00:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "repositories",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("github_repo_id", sa.BigInteger(), nullable=True),
        sa.Column("owner", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("default_branch", sa.String(length=100), nullable=False),
        sa.Column("is_private", sa.Boolean(), nullable=False),
        sa.Column("html_url", sa.String(length=500), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("github_repo_id"),
        sa.UniqueConstraint("owner", "name", name="uq_repositories_owner_name"),
    )
    op.create_index(op.f("ix_repositories_full_name"), "repositories", ["full_name"], unique=True)

    op.create_table(
        "workflow_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("repository_id", sa.Integer(), nullable=False),
        sa.Column("github_run_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("head_branch", sa.String(length=255), nullable=True),
        sa.Column("head_sha", sa.String(length=64), nullable=False),
        sa.Column("event", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("conclusion", sa.String(length=32), nullable=True),
        sa.Column("html_url", sa.String(length=500), nullable=False),
        sa.Column("run_created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("run_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("repository_id", "github_run_id", name="uq_workflow_runs_repo_github_run"),
    )
    op.create_index(op.f("ix_workflow_runs_conclusion"), "workflow_runs", ["conclusion"], unique=False)
    op.create_index(op.f("ix_workflow_runs_head_branch"), "workflow_runs", ["head_branch"], unique=False)
    op.create_index("ix_workflow_runs_repo_created", "workflow_runs", ["repository_id", "run_created_at"], unique=False)
    op.create_index(op.f("ix_workflow_runs_repository_id"), "workflow_runs", ["repository_id"], unique=False)
    op.create_index(op.f("ix_workflow_runs_run_created_at"), "workflow_runs", ["run_created_at"], unique=False)

    op.create_table(
        "correlation_results",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("workflow_run_id", sa.Integer(), nullable=False),
        sa.Column("target_category", sa.String(length=64), nullable=False),
        sa.Column("has_sufficient_history", sa.Boolean(), nullable=False),
        sa.Column("considered_history_count", sa.Integer(), nullable=False),
        sa.Column("top_candidate_run_id", sa.BigInteger(), nullable=True),
        sa.Column("top_heuristic_score", sa.Float(), nullable=True),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workflow_run_id"], ["workflow_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workflow_run_id"),
    )

    op.create_table(
        "workflow_jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("workflow_run_id", sa.Integer(), nullable=False),
        sa.Column("github_job_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("conclusion", sa.String(length=32), nullable=True),
        sa.Column("html_url", sa.String(length=500), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("steps_json", sa.JSON(), nullable=False),
        sa.Column("failed_steps_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["workflow_run_id"], ["workflow_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workflow_run_id", "github_job_id", name="uq_workflow_jobs_run_github_job"),
    )
    op.create_index(op.f("ix_workflow_jobs_conclusion"), "workflow_jobs", ["conclusion"], unique=False)
    op.create_index(op.f("ix_workflow_jobs_workflow_run_id"), "workflow_jobs", ["workflow_run_id"], unique=False)

    op.create_table(
        "classifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("workflow_job_id", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column("matched_evidence_json", sa.JSON(), nullable=False),
        sa.Column("alternative_category", sa.String(length=64), nullable=True),
        sa.Column("alternative_score", sa.Float(), nullable=True),
        sa.Column("is_ambiguous", sa.Boolean(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workflow_job_id"], ["workflow_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workflow_job_id"),
    )
    op.create_index(op.f("ix_classifications_category"), "classifications", ["category"], unique=False)

    op.create_table(
        "parsed_errors",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("workflow_job_id", sa.Integer(), nullable=False),
        sa.Column("has_error", sa.Boolean(), nullable=False),
        sa.Column("error_type", sa.String(length=150), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("normalized_signature", sa.String(length=500), nullable=True),
        sa.Column("failed_step", sa.String(length=255), nullable=True),
        sa.Column("failed_test", sa.String(length=500), nullable=True),
        sa.Column("file_reference", sa.String(length=500), nullable=True),
        sa.Column("line_number", sa.Integer(), nullable=True),
        sa.Column("stack_trace_json", sa.JSON(), nullable=False),
        sa.Column("context_lines_json", sa.JSON(), nullable=False),
        sa.Column("is_truncated", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workflow_job_id"], ["workflow_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workflow_job_id"),
    )
    op.create_index(op.f("ix_parsed_errors_error_type"), "parsed_errors", ["error_type"], unique=False)
    op.create_index(op.f("ix_parsed_errors_normalized_signature"), "parsed_errors", ["normalized_signature"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_parsed_errors_normalized_signature"), table_name="parsed_errors")
    op.drop_index(op.f("ix_parsed_errors_error_type"), table_name="parsed_errors")
    op.drop_table("parsed_errors")

    op.drop_index(op.f("ix_classifications_category"), table_name="classifications")
    op.drop_table("classifications")

    op.drop_index(op.f("ix_workflow_jobs_workflow_run_id"), table_name="workflow_jobs")
    op.drop_index(op.f("ix_workflow_jobs_conclusion"), table_name="workflow_jobs")
    op.drop_table("workflow_jobs")

    op.drop_table("correlation_results")

    op.drop_index(op.f("ix_workflow_runs_run_created_at"), table_name="workflow_runs")
    op.drop_index(op.f("ix_workflow_runs_repository_id"), table_name="workflow_runs")
    op.drop_index("ix_workflow_runs_repo_created", table_name="workflow_runs")
    op.drop_index(op.f("ix_workflow_runs_head_branch"), table_name="workflow_runs")
    op.drop_index(op.f("ix_workflow_runs_conclusion"), table_name="workflow_runs")
    op.drop_table("workflow_runs")

    op.drop_index(op.f("ix_repositories_full_name"), table_name="repositories")
    op.drop_table("repositories")
