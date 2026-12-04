from datetime import datetime, timedelta, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.analyzers.temporal_correlator import TemporalCorrelator
from app.db.repository import PipelineRepository
from app.db.session import build_engine, create_session_factory, get_db
from app.models.db_models import Base, WorkflowRun
from app.models.schemas import (
    ClassificationResult,
    CorrelationTarget,
    FailureCategory,
    JobStepSummary,
    JobSummary,
    ParsedError,
    RepositorySummary,
    StackFrame,
    WorkflowRunSummary,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI_PATH = BACKEND_DIR / "alembic.ini"
BASE_TIME = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture()
def isolated_db(tmp_path):
    """Apply Alembic migrations from an empty database and yield a clean session factory."""
    db_path = tmp_path / "test_pipelinesage.db"
    db_url = f"sqlite:///{db_path.as_posix()}"

    alembic_cfg = Config(str(ALEMBIC_INI_PATH))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(alembic_cfg, "head")

    engine = build_engine(db_url)
    factory = create_session_factory(engine)
    yield engine, factory, alembic_cfg
    engine.dispose()


def _sample_repo_summary(repo_id: int = 101, owner: str = "nidhichougule", name: str = "PipelineSage-demo") -> RepositorySummary:
    return RepositorySummary(
        id=repo_id,
        name=name,
        full_name=f"{owner}/{name}",
        private=False,
        html_url=f"https://github.com/{owner}/{name}",
        default_branch="main",
        description="Controlled CI failure testbed",
    )


def _sample_run_summary(run_id: int, *, branch: str = "main", conclusion: str = "failure", offset_hours: int = 0) -> WorkflowRunSummary:
    ts = BASE_TIME - timedelta(hours=offset_hours)
    return WorkflowRunSummary(
        id=run_id,
        name="CI",
        head_branch=branch,
        head_sha=f"sha_{run_id}",
        event="push",
        status="completed",
        conclusion=conclusion,
        html_url=f"https://github.com/nidhichougule/PipelineSage-demo/actions/runs/{run_id}",
        created_at=ts,
        updated_at=ts,
    )


def _sample_job_summary(job_id: int, run_id: int, conclusion: str = "failure") -> JobSummary:
    return JobSummary(
        id=job_id,
        run_id=run_id,
        name="test",
        status="completed",
        conclusion=conclusion,
        html_url=f"https://github.com/nidhichougule/PipelineSage-demo/actions/runs/{run_id}/job/{job_id}",
        started_at=BASE_TIME,
        completed_at=BASE_TIME + timedelta(minutes=1),
        steps=[
            JobStepSummary(number=1, name="Checkout", status="completed", conclusion="success"),
            JobStepSummary(number=2, name="Run pytest", status="completed", conclusion=conclusion),
        ],
        failed_steps=["Run pytest"] if conclusion == "failure" else [],
    )


def test_alembic_upgrade_downgrade_and_schema_tables(isolated_db):
    engine, _, alembic_cfg = isolated_db
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    expected_tables = set(Base.metadata.tables.keys())
    assert expected_tables.issubset(tables)

    # Verify clean downgrade to base and re-upgrade to head
    command.downgrade(alembic_cfg, "base")
    inspector_after_down = inspect(engine)
    assert set(inspector_after_down.get_table_names()) == {"alembic_version"}

    command.upgrade(alembic_cfg, "head")
    inspector_after_up = inspect(engine)
    assert expected_tables.issubset(set(inspector_after_up.get_table_names()))


def test_idempotent_upserts_and_duplicate_ingestion(isolated_db):
    _, factory, _ = isolated_db

    with factory() as session:
        repo_dao = PipelineRepository(session)
        repo_row = repo_dao.upsert_repository(_sample_repo_summary())
        run_row = repo_dao.upsert_workflow_run(repo_row.id, _sample_run_summary(43486861294))
        job_row = repo_dao.upsert_workflow_job(run_row.id, _sample_job_summary(9001, 43486861294))

        parsed = ParsedError(
            has_error=True,
            error_type="ModuleNotFoundError",
            error_message="No module named 'terraform_validator'",
            normalized_signature="ModuleNotFoundError: No module named 'terraform_validator'",
            failed_step="Run pytest",
            file_reference="src/calculator.py",
            line_number=26,
            stack_trace=[StackFrame(file="src/calculator.py", line=26, function="import_mod")],
            context_lines=["import terraform_validator"],
        )
        repo_dao.upsert_parsed_error(job_row.id, parsed)

        classification = ClassificationResult(
            category=FailureCategory.DEPENDENCY,
            confidence_score=0.70,
            matched_evidence=["Exception type 'ModuleNotFoundError' matches dependency errors."],
            explanation="Classified as Dependency.",
        )
        repo_dao.upsert_classification(job_row.id, classification)

        corr_result = TemporalCorrelator().correlate(
            CorrelationTarget(
                run=_sample_run_summary(43486861294),
                parsed_error=parsed,
                classification=classification,
            ),
            history=[],
        )
        repo_dao.upsert_correlation_result(run_row.id, corr_result)
        session.commit()

    # Re-ingest updated versions of the same repository/run/job/error/classification/correlation
    with factory() as session:
        repo_dao = PipelineRepository(session)
        repo_row_2 = repo_dao.upsert_repository(_sample_repo_summary())
        updated_run = _sample_run_summary(43486861294, conclusion="failure")
        updated_run.status = "completed"
        run_row_2 = repo_dao.upsert_workflow_run(repo_row_2.id, updated_run)
        job_row_2 = repo_dao.upsert_workflow_job(run_row_2.id, _sample_job_summary(9001, 43486861294))

        updated_cls = ClassificationResult(
            category=FailureCategory.DEPENDENCY,
            confidence_score=0.90,
            matched_evidence=["Updated signal"],
            explanation="Updated explanation.",
        )
        repo_dao.upsert_classification(job_row_2.id, updated_cls)
        session.commit()

        runs, total = repo_dao.list_runs_for_repository(repo_row_2.id)
        assert total == 1
        assert len(runs) == 1
        assert len(runs[0].jobs) == 1
        assert runs[0].jobs[0].classification is not None
        assert runs[0].jobs[0].classification.confidence_score == 0.90
        assert runs[0].jobs[0].parsed_error is not None
        assert runs[0].jobs[0].parsed_error.normalized_signature == "ModuleNotFoundError: No module named 'terraform_validator'"
        assert runs[0].correlation_result is not None


def test_repository_scoped_queries_and_pagination(isolated_db):
    _, factory, _ = isolated_db

    with factory() as session:
        repo_dao = PipelineRepository(session)
        repo_a = repo_dao.upsert_repository(_sample_repo_summary(101, "nidhichougule", "PipelineSage-demo"))
        repo_b = repo_dao.upsert_repository(_sample_repo_summary(202, "nidhichougule", "OtherRepo"))

        for idx in range(5):
            conclusion = "failure" if idx % 2 == 0 else "success"
            branch = "main" if idx < 3 else "feat/test"
            repo_dao.upsert_workflow_run(repo_a.id, _sample_run_summary(1000 + idx, branch=branch, conclusion=conclusion, offset_hours=idx))

        repo_dao.upsert_workflow_run(repo_b.id, _sample_run_summary(2001, branch="main", conclusion="failure"))
        session.commit()

        page1, total_a = repo_dao.list_runs_for_repository(repo_a.id, page=1, per_page=2)
        page2, _ = repo_dao.list_runs_for_repository(repo_a.id, page=2, per_page=2)
        failed_only, total_failed = repo_dao.list_runs_for_repository(repo_a.id, conclusion="failure")
        repo_b_runs, total_b = repo_dao.list_runs_for_repository(repo_b.id)

        assert total_a == 5
        assert len(page1) == 2
        assert len(page2) == 2
        assert page1[0].github_run_id == 1000
        assert page2[0].github_run_id == 1002
        assert total_failed == 3
        assert all(r.conclusion == "failure" for r in failed_only)
        assert total_b == 1
        assert repo_b_runs[0].github_run_id == 2001
        assert repo_dao.get_run_with_details(repo_a.id, 2001) is None
        assert repo_dao.get_run_with_details(repo_a.id, 1000) is not None


def test_transaction_rollback_and_session_cleanup(isolated_db):
    _, factory, _ = isolated_db

    with factory() as session:
        repo_dao = PipelineRepository(session)
        repo_row = repo_dao.upsert_repository(_sample_repo_summary())
        repo_dao.upsert_workflow_run(repo_row.id, _sample_run_summary(3001))
        session.commit()
        repo_id = repo_row.id

    # Force a uniqueness violation inside get_db() to verify automatic rollback
    gen = get_db(session_factory=factory)
    db = next(gen)
    try:
        db.add(
            WorkflowRun(
                repository_id=repo_id,
                github_run_id=3001,  # violates uq_workflow_runs_repo_github_run
                name="Duplicate",
                head_branch="main",
                head_sha="dup_sha",
                event="push",
                status="completed",
                conclusion="failure",
                html_url="",
                run_created_at=BASE_TIME,
                run_updated_at=BASE_TIME,
            )
        )
        with pytest.raises(IntegrityError):
            gen.throw(IntegrityError("duplicate", {}, Exception("unique constraint")))
    finally:
        gen.close()

    # Original record remains intact after rollback
    with factory() as verify_session:
        runs, total = PipelineRepository(verify_session).list_runs_for_repository(repo_id)
        assert total == 1
        assert runs[0].name == "CI"
