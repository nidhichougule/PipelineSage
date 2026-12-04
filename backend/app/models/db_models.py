from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for all PipelineSage ORM models."""


class Repository(Base):
    """Persisted GitHub repository metadata."""

    __tablename__ = "repositories"
    __table_args__ = (
        UniqueConstraint("owner", "name", name="uq_repositories_owner_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    github_repo_id: Mapped[Optional[int]] = mapped_column(BigInteger, unique=True, nullable=True)
    owner: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    default_branch: Mapped[str] = mapped_column(String(100), nullable=False, default="main")
    is_private: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    html_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    workflow_runs: Mapped[List["WorkflowRun"]] = relationship(
        back_populates="repository",
        cascade="all, delete-orphan",
    )


class WorkflowRun(Base):
    """Persisted GitHub Actions workflow run scoped to a repository."""

    __tablename__ = "workflow_runs"
    __table_args__ = (
        UniqueConstraint("repository_id", "github_run_id", name="uq_workflow_runs_repo_github_run"),
        Index("ix_workflow_runs_repo_created", "repository_id", "run_created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    repository_id: Mapped[int] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    github_run_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    head_branch: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    head_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    event: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    conclusion: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    html_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    run_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    run_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    repository: Mapped["Repository"] = relationship(back_populates="workflow_runs")
    jobs: Mapped[List["WorkflowJob"]] = relationship(
        back_populates="workflow_run",
        cascade="all, delete-orphan",
    )
    correlation_result: Mapped[Optional["CorrelationRecord"]] = relationship(
        back_populates="workflow_run",
        cascade="all, delete-orphan",
        uselist=False,
    )


class WorkflowJob(Base):
    """Persisted GitHub Actions job and step metadata."""

    __tablename__ = "workflow_jobs"
    __table_args__ = (
        UniqueConstraint("workflow_run_id", "github_job_id", name="uq_workflow_jobs_run_github_job"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_run_id: Mapped[int] = mapped_column(
        ForeignKey("workflow_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    github_job_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    conclusion: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    html_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    steps_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    failed_steps_json: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)

    workflow_run: Mapped["WorkflowRun"] = relationship(back_populates="jobs")
    parsed_error: Mapped[Optional["ParsedErrorRecord"]] = relationship(
        back_populates="workflow_job",
        cascade="all, delete-orphan",
        uselist=False,
    )
    classification: Mapped[Optional["ClassificationRecord"]] = relationship(
        back_populates="workflow_job",
        cascade="all, delete-orphan",
        uselist=False,
    )


class ParsedErrorRecord(Base):
    """Persisted structured LogParser output for a workflow job (redacted; never stores raw secrets)."""

    __tablename__ = "parsed_errors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_job_id: Mapped[int] = mapped_column(
        ForeignKey("workflow_jobs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    has_error: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    error_type: Mapped[Optional[str]] = mapped_column(String(150), nullable=True, index=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    normalized_signature: Mapped[Optional[str]] = mapped_column(String(500), nullable=True, index=True)
    failed_step: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    failed_test: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    file_reference: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    line_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    stack_trace_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    context_lines_json: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    is_truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    workflow_job: Mapped["WorkflowJob"] = relationship(back_populates="parsed_error")


class ClassificationRecord(Base):
    """Persisted deterministic FailureClassifier result for a workflow job."""

    __tablename__ = "classifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_job_id: Mapped[int] = mapped_column(
        ForeignKey("workflow_jobs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    matched_evidence_json: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    alternative_category: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    alternative_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_ambiguous: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    workflow_job: Mapped["WorkflowJob"] = relationship(back_populates="classification")


class CorrelationRecord(Base):
    """Persisted temporal correlation analysis for a workflow run."""

    __tablename__ = "correlation_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_run_id: Mapped[int] = mapped_column(
        ForeignKey("workflow_runs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    target_category: Mapped[str] = mapped_column(String(64), nullable=False)
    has_sufficient_history: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    considered_history_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    top_candidate_run_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    top_heuristic_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    result_json: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    workflow_run: Mapped["WorkflowRun"] = relationship(back_populates="correlation_result")
