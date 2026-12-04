from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.db_models import (
    ClassificationRecord,
    CorrelationRecord,
    ParsedErrorRecord,
    Repository,
    WorkflowJob,
    WorkflowRun,
    utcnow,
)
from app.models.schemas import (
    ClassificationResult,
    CorrelationResult,
    JobSummary,
    ParsedError,
    RepositorySummary,
    WorkflowRunSummary,
)


class PipelineRepository:
    """Repository pattern providing idempotent persistence and repository-scoped queries."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def upsert_repository(self, summary: RepositorySummary) -> Repository:
        """Insert or update a repository keyed by owner/name or full_name."""
        owner, _, name = summary.full_name.partition("/")
        if not name:
            owner = owner or "unknown"
            name = summary.name

        existing = self.session.execute(
            select(Repository).where(
                (Repository.full_name == summary.full_name)
                | (Repository.github_repo_id == summary.id)
            )
        ).scalar_one_or_none()

        if existing is not None:
            existing.github_repo_id = summary.id
            existing.owner = owner
            existing.name = name
            existing.full_name = summary.full_name
            existing.default_branch = summary.default_branch
            existing.is_private = summary.private
            existing.html_url = summary.html_url
            existing.description = summary.description
            existing.updated_at = utcnow()
            self.session.flush()
            return existing

        repo = Repository(
            github_repo_id=summary.id,
            owner=owner,
            name=name,
            full_name=summary.full_name,
            default_branch=summary.default_branch,
            is_private=summary.private,
            html_url=summary.html_url,
            description=summary.description,
        )
        self.session.add(repo)
        self.session.flush()
        return repo

    def get_repository_by_full_name(self, owner: str, name: str) -> Optional[Repository]:
        return self.session.execute(
            select(Repository).where(Repository.owner == owner, Repository.name == name)
        ).scalar_one_or_none()

    def upsert_workflow_run(self, repository_id: int, run: WorkflowRunSummary) -> WorkflowRun:
        """Idempotently persist or update a workflow run scoped to a repository."""
        existing = self.session.execute(
            select(WorkflowRun).where(
                WorkflowRun.repository_id == repository_id,
                WorkflowRun.github_run_id == run.id,
            )
        ).scalar_one_or_none()

        if existing is not None:
            existing.name = run.name
            existing.head_branch = run.head_branch
            existing.head_sha = run.head_sha
            existing.event = run.event
            existing.status = run.status
            existing.conclusion = run.conclusion
            existing.html_url = run.html_url
            existing.run_created_at = run.created_at
            existing.run_updated_at = run.updated_at
            self.session.flush()
            return existing

        record = WorkflowRun(
            repository_id=repository_id,
            github_run_id=run.id,
            name=run.name,
            head_branch=run.head_branch,
            head_sha=run.head_sha,
            event=run.event,
            status=run.status,
            conclusion=run.conclusion,
            html_url=run.html_url,
            run_created_at=run.created_at,
            run_updated_at=run.updated_at,
        )
        self.session.add(record)
        self.session.flush()
        return record

    def upsert_workflow_job(self, workflow_run_id: int, job: JobSummary) -> WorkflowJob:
        """Idempotently persist or update a workflow job and its step metadata."""
        steps_payload = [s.model_dump(mode="json") for s in job.steps]
        existing = self.session.execute(
            select(WorkflowJob).where(
                WorkflowJob.workflow_run_id == workflow_run_id,
                WorkflowJob.github_job_id == job.id,
            )
        ).scalar_one_or_none()

        if existing is not None:
            existing.name = job.name
            existing.status = job.status
            existing.conclusion = job.conclusion
            existing.html_url = job.html_url
            existing.started_at = job.started_at
            existing.completed_at = job.completed_at
            existing.steps_json = steps_payload
            existing.failed_steps_json = list(job.failed_steps)
            self.session.flush()
            return existing

        record = WorkflowJob(
            workflow_run_id=workflow_run_id,
            github_job_id=job.id,
            name=job.name,
            status=job.status,
            conclusion=job.conclusion,
            html_url=job.html_url,
            started_at=job.started_at,
            completed_at=job.completed_at,
            steps_json=steps_payload,
            failed_steps_json=list(job.failed_steps),
        )
        self.session.add(record)
        self.session.flush()
        return record

    def upsert_parsed_error(self, workflow_job_id: int, parsed: ParsedError) -> ParsedErrorRecord:
        """Idempotently persist or update structured LogParser output for a job."""
        stack_payload = [f.model_dump(mode="json") for f in parsed.stack_trace]
        existing = self.session.execute(
            select(ParsedErrorRecord).where(ParsedErrorRecord.workflow_job_id == workflow_job_id)
        ).scalar_one_or_none()

        if existing is not None:
            existing.has_error = parsed.has_error
            existing.error_type = parsed.error_type
            existing.error_message = parsed.error_message
            existing.normalized_signature = parsed.normalized_signature
            existing.failed_step = parsed.failed_step
            existing.failed_test = parsed.failed_test
            existing.file_reference = parsed.file_reference
            existing.line_number = parsed.line_number
            existing.stack_trace_json = stack_payload
            existing.context_lines_json = list(parsed.context_lines)
            existing.is_truncated = parsed.is_truncated
            self.session.flush()
            return existing

        record = ParsedErrorRecord(
            workflow_job_id=workflow_job_id,
            has_error=parsed.has_error,
            error_type=parsed.error_type,
            error_message=parsed.error_message,
            normalized_signature=parsed.normalized_signature,
            failed_step=parsed.failed_step,
            failed_test=parsed.failed_test,
            file_reference=parsed.file_reference,
            line_number=parsed.line_number,
            stack_trace_json=stack_payload,
            context_lines_json=list(parsed.context_lines),
            is_truncated=parsed.is_truncated,
        )
        self.session.add(record)
        self.session.flush()
        return record

    def upsert_classification(
        self,
        workflow_job_id: int,
        classification: ClassificationResult,
    ) -> ClassificationRecord:
        """Idempotently persist or update FailureClassifier output for a job."""
        existing = self.session.execute(
            select(ClassificationRecord).where(ClassificationRecord.workflow_job_id == workflow_job_id)
        ).scalar_one_or_none()

        alt_cat = classification.alternative_category.value if classification.alternative_category else None

        if existing is not None:
            existing.category = classification.category.value
            existing.confidence_score = classification.confidence_score
            existing.matched_evidence_json = list(classification.matched_evidence)
            existing.alternative_category = alt_cat
            existing.alternative_score = classification.alternative_score
            existing.is_ambiguous = classification.is_ambiguous
            existing.explanation = classification.explanation
            self.session.flush()
            return existing

        record = ClassificationRecord(
            workflow_job_id=workflow_job_id,
            category=classification.category.value,
            confidence_score=classification.confidence_score,
            matched_evidence_json=list(classification.matched_evidence),
            alternative_category=alt_cat,
            alternative_score=classification.alternative_score,
            is_ambiguous=classification.is_ambiguous,
            explanation=classification.explanation,
        )
        self.session.add(record)
        self.session.flush()
        return record

    def upsert_correlation_result(
        self,
        workflow_run_id: int,
        result: CorrelationResult,
    ) -> CorrelationRecord:
        """Idempotently persist or update TemporalCorrelator output for a workflow run."""
        top = result.candidates[0] if result.candidates else None
        payload = result.model_dump(mode="json")

        existing = self.session.execute(
            select(CorrelationRecord).where(CorrelationRecord.workflow_run_id == workflow_run_id)
        ).scalar_one_or_none()

        if existing is not None:
            existing.target_category = result.target_category.value
            existing.has_sufficient_history = result.has_sufficient_history
            existing.considered_history_count = result.considered_history_count
            existing.top_candidate_run_id = top.run_id if top else None
            existing.top_heuristic_score = top.heuristic_score if top else None
            existing.result_json = payload
            existing.updated_at = utcnow()
            self.session.flush()
            return existing

        record = CorrelationRecord(
            workflow_run_id=workflow_run_id,
            target_category=result.target_category.value,
            has_sufficient_history=result.has_sufficient_history,
            considered_history_count=result.considered_history_count,
            top_candidate_run_id=top.run_id if top else None,
            top_heuristic_score=top.heuristic_score if top else None,
            result_json=payload,
        )
        self.session.add(record)
        self.session.flush()
        return record

    def list_runs_for_repository(
        self,
        repository_id: int,
        *,
        page: int = 1,
        per_page: int = 20,
        conclusion: Optional[str] = None,
        branch: Optional[str] = None,
    ) -> Tuple[List[WorkflowRun], int]:
        """Return repository-scoped paginated workflow runs ordered newest first."""
        safe_page = max(1, page)
        safe_per_page = max(1, min(per_page, 100))

        filters = [WorkflowRun.repository_id == repository_id]
        if conclusion:
            filters.append(WorkflowRun.conclusion == conclusion)
        if branch:
            filters.append(WorkflowRun.head_branch == branch)

        total = self.session.execute(
            select(func.count(WorkflowRun.id)).where(*filters)
        ).scalar_one()

        stmt = (
            select(WorkflowRun)
            .where(*filters)
            .options(
                selectinload(WorkflowRun.jobs).selectinload(WorkflowJob.parsed_error),
                selectinload(WorkflowRun.jobs).selectinload(WorkflowJob.classification),
                selectinload(WorkflowRun.correlation_result),
            )
            .order_by(WorkflowRun.run_created_at.desc(), WorkflowRun.id.desc())
            .offset((safe_page - 1) * safe_per_page)
            .limit(safe_per_page)
        )
        items = list(self.session.execute(stmt).scalars().all())
        return items, int(total)

    def get_run_with_details(
        self,
        repository_id: int,
        github_run_id: int,
    ) -> Optional[WorkflowRun]:
        """Fetch a single repository-scoped workflow run with jobs and diagnosis artifacts."""
        stmt = (
            select(WorkflowRun)
            .where(
                WorkflowRun.repository_id == repository_id,
                WorkflowRun.github_run_id == github_run_id,
            )
            .options(
                selectinload(WorkflowRun.jobs).selectinload(WorkflowJob.parsed_error),
                selectinload(WorkflowRun.jobs).selectinload(WorkflowJob.classification),
                selectinload(WorkflowRun.correlation_result),
            )
        )
        return self.session.execute(stmt).scalar_one_or_none()
