import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import statistics
import time
from typing import Dict, List, Optional

import pytest

from app.analyzers.temporal_correlator import TemporalCorrelator
from app.models.schemas import (
    ClassificationResult,
    CommitChangeSummary,
    CorrelationTarget,
    FailureCategory,
    HistoricalRunRecord,
    JobSummary,
    ParsedError,
    WorkflowRunSummary,
)

EVAL_PATH = Path(__file__).parent / "fixtures" / "temporal_eval_dataset.json"
BASE_TIME = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


def _make_run(
    run_id: int,
    *,
    branch: Optional[str] = "main",
    sha: Optional[str] = None,
    created_at: Optional[datetime] = BASE_TIME,
    conclusion: Optional[str] = "failure",
    name: str = "CI",
) -> WorkflowRunSummary:
    return WorkflowRunSummary(
        id=run_id,
        name=name,
        head_branch=branch,
        head_sha=sha or f"sha_{run_id}",
        event="push",
        status="completed",
        conclusion=conclusion,
        html_url=f"https://github.com/nidhichougule/PipelineSage-demo/actions/runs/{run_id}",
        created_at=created_at or BASE_TIME,
        updated_at=created_at or BASE_TIME,
    )


def _make_classification(category: FailureCategory, score: float = 0.85) -> ClassificationResult:
    return ClassificationResult(
        category=category,
        confidence_score=score,
        matched_evidence=[f"Classified as {category.value}"],
        explanation=f"Rule classification: {category.value}",
    )


def _make_target(
    run_id: int = 500,
    *,
    branch: str = "main",
    created_at: datetime = BASE_TIME,
    category: FailureCategory = FailureCategory.DEPENDENCY,
    error_type: Optional[str] = "ModuleNotFoundError",
    error_message: Optional[str] = "No module named 'terraform_validator'",
    normalized_signature: Optional[str] = "ModuleNotFoundError: No module named 'terraform_validator'",
    file_reference: Optional[str] = "src/calculator.py",
    failed_test: Optional[str] = None,
    commit_files: Optional[List[str]] = None,
) -> CorrelationTarget:
    parsed = ParsedError(
        has_error=True,
        error_type=error_type,
        error_message=error_message,
        normalized_signature=normalized_signature,
        file_reference=file_reference,
        failed_test=failed_test,
    )
    commit = (
        CommitChangeSummary(sha=f"sha_{run_id}", timestamp=created_at, changed_files=commit_files)
        if commit_files is not None
        else None
    )
    return CorrelationTarget(
        run=_make_run(run_id, branch=branch, created_at=created_at, conclusion="failure"),
        parsed_error=parsed,
        classification=_make_classification(category),
        commit=commit,
    )


def _signal_map(candidate) -> Dict[str, object]:
    return {s.signal_name: s for s in candidate.signal_breakdown}


# --- Individual Signal Unit Tests ---


def test_signal_signature_similarity_exact_and_partial():
    correlator = TemporalCorrelator()
    target = _make_target(500)

    exact = HistoricalRunRecord(
        run=_make_run(499, created_at=BASE_TIME - timedelta(hours=1)),
        parsed_error=ParsedError(
            has_error=True,
            error_type="ModuleNotFoundError",
            error_message="No module named 'terraform_validator'",
            normalized_signature="ModuleNotFoundError: No module named 'terraform_validator'",
        ),
        classification=_make_classification(FailureCategory.DEPENDENCY),
    )
    partial = HistoricalRunRecord(
        run=_make_run(498, created_at=BASE_TIME - timedelta(hours=1)),
        parsed_error=ParsedError(
            has_error=True,
            error_type="ModuleNotFoundError",
            error_message="No module named 'numpy'",
            normalized_signature="ModuleNotFoundError: No module named 'numpy'",
        ),
        classification=_make_classification(FailureCategory.DEPENDENCY),
    )

    result = correlator.correlate(target, [partial, exact])
    assert len(result.candidates) == 2
    assert result.candidates[0].run_id == 499
    assert _signal_map(result.candidates[0])["signature_similarity"].raw_score == 1.0
    assert 0.40 <= _signal_map(result.candidates[1])["signature_similarity"].raw_score < 1.0


def test_signal_temporal_proximity_and_branch_heuristic_caveat():
    correlator = TemporalCorrelator()
    target = _make_target(500, branch="feat/alpha")

    same_branch = HistoricalRunRecord(
        run=_make_run(499, branch="feat/alpha", created_at=BASE_TIME - timedelta(hours=2)),
        parsed_error=target.parsed_error,
        classification=target.classification,
    )
    main_branch = HistoricalRunRecord(
        run=_make_run(498, branch="main", created_at=BASE_TIME - timedelta(hours=2)),
        parsed_error=target.parsed_error,
        classification=target.classification,
    )
    other_branch = HistoricalRunRecord(
        run=_make_run(497, branch="feat/unrelated", created_at=BASE_TIME - timedelta(hours=2)),
        parsed_error=target.parsed_error,
        classification=target.classification,
    )

    result = correlator.correlate(target, [other_branch, main_branch, same_branch])
    by_id = {c.run_id: c for c in result.candidates}
    s_same = _signal_map(by_id[499])["temporal_proximity"].raw_score
    s_main = _signal_map(by_id[498])["temporal_proximity"].raw_score
    s_other = _signal_map(by_id[497])["temporal_proximity"].raw_score

    assert s_same > s_main > s_other
    assert "not proof of shared commit ancestry" in result.limitations_notice.lower()
    assert any("heuristic" in ev.lower() for ev in _signal_map(by_id[499])["temporal_proximity"].evidence)


def test_separate_target_commit_and_candidate_commit_file_relevance():
    correlator = TemporalCorrelator()
    # Target commit touched src/calculator.py, candidate 499 has NO commit files,
    # candidate 498 explicitly modified src/calculator.py.
    target = _make_target(500, commit_files=["src/calculator.py"])

    cand_missing_files = HistoricalRunRecord(
        run=_make_run(499, created_at=BASE_TIME - timedelta(hours=1)),
        parsed_error=target.parsed_error,
        classification=target.classification,
        commit=None,
    )
    cand_with_files = HistoricalRunRecord(
        run=_make_run(498, created_at=BASE_TIME - timedelta(hours=2)),
        parsed_error=target.parsed_error,
        classification=target.classification,
        commit=CommitChangeSummary(sha="sha_498", changed_files=["requirements.txt", "src/calculator.py"]),
    )

    result = correlator.correlate(target, [cand_missing_files, cand_with_files])
    assert result.target_commit_relevance.available is True
    assert "src/calculator.py" in result.target_commit_relevance.matched_files
    assert any("Target commit" in ev for ev in result.target_commit_relevance.evidence)

    by_id = {c.run_id: c for c in result.candidates}
    sig_missing = _signal_map(by_id[499])["candidate_changed_file_relevance"]
    sig_present = _signal_map(by_id[498])["candidate_changed_file_relevance"]

    # Target commit files must NEVER be substituted for missing candidate commit files
    assert sig_missing.available is False
    assert sig_missing.raw_score is None
    assert any(
        "Historical candidate commit changed files were not supplied" in note
        for note in by_id[499].missing_evidence_notes
    )
    assert sig_present.available is True
    assert sig_present.raw_score == 1.0
    assert any("Candidate commit" in ev for ev in sig_present.evidence)


def test_signal_test_flakiness_requires_explicit_test_observations():
    correlator = TemporalCorrelator()
    test_id = "tests/test_calc.py::test_timing"
    target = _make_target(
        500,
        category=FailureCategory.TEST,
        error_type="AssertionError",
        error_message="assert 4 == 5",
        normalized_signature="AssertionError: assert 4 == 5",
        failed_test=test_id,
        file_reference="tests/test_calc.py",
    )

    # Case A: Overall workflow succeeded, but NO explicit test_outcomes supplied -> must remain unavailable
    passing_without_test_obs = HistoricalRunRecord(
        run=_make_run(499, created_at=BASE_TIME - timedelta(hours=1), conclusion="success"),
    )
    failing_once = HistoricalRunRecord(
        run=_make_run(498, created_at=BASE_TIME - timedelta(hours=2), conclusion="failure"),
        parsed_error=target.parsed_error,
        classification=target.classification,
    )
    res_no_obs = correlator.correlate(target, [passing_without_test_obs, failing_once])
    flaky_sig_no_obs = _signal_map(res_no_obs.candidates[0])["test_flakiness"]
    assert flaky_sig_no_obs.available is False
    assert flaky_sig_no_obs.raw_score is None

    # Case B: Explicit test_outcomes show pass -> fail -> pass transitions -> flakiness available
    pass_obs_1 = HistoricalRunRecord(
        run=_make_run(499, created_at=BASE_TIME - timedelta(hours=1), conclusion="success"),
        test_outcomes={test_id: "passed"},
    )
    fail_obs = HistoricalRunRecord(
        run=_make_run(498, created_at=BASE_TIME - timedelta(hours=2), conclusion="failure"),
        parsed_error=target.parsed_error,
        classification=target.classification,
        test_outcomes={test_id: "failed"},
    )
    pass_obs_0 = HistoricalRunRecord(
        run=_make_run(497, created_at=BASE_TIME - timedelta(hours=3), conclusion="success"),
        test_outcomes={test_id: "passed"},
    )
    res_with_obs = correlator.correlate(target, [pass_obs_1, fail_obs, pass_obs_0])
    flaky_sig = _signal_map(res_with_obs.candidates[0])["test_flakiness"]
    assert flaky_sig.available is True
    assert flaky_sig.raw_score is not None and flaky_sig.raw_score > 0.5


# --- Safeguard Tests ---


def test_prefilter_excludes_target_duplicates_and_future_runs_before_recurrence():
    correlator = TemporalCorrelator()
    target = _make_target(500, created_at=BASE_TIME)

    target_copy = HistoricalRunRecord(
        run=_make_run(500, created_at=BASE_TIME),
        parsed_error=target.parsed_error,
        classification=target.classification,
    )
    future_run = HistoricalRunRecord(
        run=_make_run(505, created_at=BASE_TIME + timedelta(hours=1)),
        parsed_error=target.parsed_error,
        classification=target.classification,
    )
    valid_run = HistoricalRunRecord(
        run=_make_run(499, created_at=BASE_TIME - timedelta(hours=1)),
        jobs=[JobSummary(id=10, run_id=499, name="test", status="completed", conclusion="failure", html_url="")],
        parsed_error=target.parsed_error,
        classification=target.classification,
    )
    duplicate_valid = HistoricalRunRecord(
        run=_make_run(499, created_at=BASE_TIME - timedelta(hours=1)),
        jobs=[JobSummary(id=10, run_id=499, name="test", status="completed", conclusion="failure", html_url="")],
        parsed_error=target.parsed_error,
        classification=target.classification,
        commit=CommitChangeSummary(sha="sha_499", changed_files=["src/calculator.py"]),
    )

    result = correlator.correlate(target, [target_copy, future_run, valid_run, duplicate_valid])
    assert result.excluded_target_count == 1
    assert result.excluded_future_count == 1
    assert result.excluded_duplicate_count == 1
    assert result.considered_history_count == 1
    assert len(result.candidates) == 1
    # Recurrence count must be 1 (not inflated by target, duplicate, or future run)
    rec_sig = _signal_map(result.candidates[0])["failure_recurrence"]
    assert rec_sig.raw_score == 0.25
    assert "1 time(s)" in rec_sig.evidence[0]
    # Deduplication retained the richer record containing changed_files
    assert result.candidates[0].changed_files == ["src/calculator.py"]


def test_empty_history_and_insufficient_history():
    correlator = TemporalCorrelator()
    target = _make_target(500)

    empty_res = correlator.correlate(target, [])
    assert empty_res.has_sufficient_history is False
    assert empty_res.candidates == []
    assert empty_res.insufficiency_reasons

    single_res = correlator.correlate(
        target,
        [
            HistoricalRunRecord(
                run=_make_run(499, created_at=BASE_TIME - timedelta(hours=1)),
                parsed_error=target.parsed_error,
                classification=target.classification,
            )
        ],
    )
    assert single_res.considered_history_count == 1
    assert single_res.has_sufficient_history is False
    assert any("Limited history" in r for r in single_res.insufficiency_reasons)


def test_contradictory_evidence_and_ablation_behavior():
    target = _make_target(
        500,
        category=FailureCategory.TEST,
        error_type="AssertionError",
        error_message="expected 5 got 4",
        normalized_signature="AssertionError: expected 5 got 4",
        file_reference="src/calculator.py",
    )

    # Candidate A: exact signature match, no file match
    cand_sig = HistoricalRunRecord(
        run=_make_run(499, created_at=BASE_TIME - timedelta(hours=4)),
        parsed_error=target.parsed_error,
        classification=target.classification,
        commit=CommitChangeSummary(sha="sha_499", changed_files=["docs/notes.md"]),
    )
    # Candidate B: different category/signature, exact file match + closer in time
    cand_file = HistoricalRunRecord(
        run=_make_run(498, created_at=BASE_TIME - timedelta(minutes=15)),
        parsed_error=ParsedError(
            has_error=True,
            error_type="SyntaxError",
            error_message="unexpected indent",
            normalized_signature="SyntaxError: unexpected indent",
            file_reference="src/calculator.py",
        ),
        classification=_make_classification(FailureCategory.SYNTAX),
        commit=CommitChangeSummary(sha="sha_498", changed_files=["src/calculator.py"]),
    )

    full_res = TemporalCorrelator().correlate(target, [cand_sig, cand_file])
    no_sig_res = TemporalCorrelator(weights={"signature_similarity": 0.0}).correlate(target, [cand_sig, cand_file])
    no_file_res = TemporalCorrelator(weights={"candidate_changed_file_relevance": 0.0}).correlate(target, [cand_sig, cand_file])

    full_scores = {c.run_id: c.heuristic_score for c in full_res.candidates}
    no_sig_scores = {c.run_id: c.heuristic_score for c in no_sig_res.candidates}
    no_file_scores = {c.run_id: c.heuristic_score for c in no_file_res.candidates}

    assert full_scores[499] > no_sig_scores[499]
    assert no_sig_res.candidates[0].run_id == 498
    assert no_file_res.candidates[0].run_id == 499
    assert full_scores[498] > no_file_scores[498]


# --- Held-Out Evaluation: Phase 6 Log-Only Baseline vs TemporalCorrelator ---


def _build_target_from_fixture(raw: dict) -> CorrelationTarget:
    created = datetime.fromisoformat(raw["created_at"].replace("Z", "+00:00"))
    return CorrelationTarget(
        run=_make_run(
            raw["run_id"],
            branch=raw.get("head_branch"),
            sha=raw.get("head_sha"),
            created_at=created,
            conclusion=raw.get("conclusion"),
            name=raw.get("name", "CI"),
        ),
        parsed_error=ParsedError(
            has_error=True,
            error_type=raw.get("error_type"),
            error_message=raw.get("error_message"),
            normalized_signature=raw.get("normalized_signature"),
            failed_step=raw.get("failed_step"),
            failed_test=raw.get("failed_test"),
            file_reference=raw.get("file_reference"),
        ),
        classification=_make_classification(FailureCategory(raw["category"])),
        commit=CommitChangeSummary(
            sha=raw.get("head_sha", f"sha_{raw['run_id']}"),
            timestamp=created,
            changed_files=raw.get("commit_files", []),
        )
        if "commit_files" in raw
        else None,
    )


def _build_history_from_fixture(items: List[dict]) -> List[HistoricalRunRecord]:
    records: List[HistoricalRunRecord] = []
    for item in items:
        created = datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
        has_err = item.get("conclusion") != "success"
        parsed = (
            ParsedError(
                has_error=True,
                error_type=item.get("error_type"),
                error_message=item.get("error_message"),
                normalized_signature=item.get("normalized_signature"),
                failed_test=item.get("failed_test"),
                file_reference=item.get("file_reference"),
            )
            if has_err and (item.get("error_type") or item.get("normalized_signature"))
            else None
        )
        classification = (
            _make_classification(FailureCategory(item["category"]))
            if item.get("category")
            else None
        )
        commit = (
            CommitChangeSummary(
                sha=item.get("head_sha", f"sha_{item['run_id']}"),
                timestamp=created,
                changed_files=item.get("commit_files", []),
            )
            if "commit_files" in item
            else None
        )
        records.append(
            HistoricalRunRecord(
                run=_make_run(
                    item["run_id"],
                    branch=item.get("head_branch"),
                    sha=item.get("head_sha"),
                    created_at=created,
                    conclusion=item.get("conclusion"),
                    name=item.get("name", "CI"),
                ),
                parsed_error=parsed,
                classification=classification,
                commit=commit,
                test_outcomes=item.get("test_outcomes", {}),
            )
        )
    return records


def _log_only_baseline_rank(
    correlator: TemporalCorrelator,
    target: CorrelationTarget,
    history: List[HistoricalRunRecord],
) -> List[int]:
    """
    Phase 6 log-only baseline: ranks filtered historical runs using ONLY signature/category
    similarity from the current log, without temporal proximity, changed files, recurrence, or flakiness.
    """
    filtered, _, _, _ = correlator._prefilter_history(target, history)
    scored = []
    for _, rec, job in filtered:
        is_fail = correlator._is_failing_record(rec, job)
        sig = correlator._score_signature_similarity(target, rec, is_fail)
        if sig.available and (sig.raw_score or 0.0) > 0.0:
            # Deterministic ascending run_id tie-break reflects absence of temporal/file ranking
            scored.append((sig.raw_score or 0.0, -rec.run.id, rec.run.id))
    scored.sort(reverse=True)
    return [item[2] for item in scored]


def _evaluate_predictions(ranked_lists: List[List[int]], expected_ids: List[Optional[int]]) -> Dict[str, float]:
    positive_indices = [i for i, exp in enumerate(expected_ids) if exp is not None]
    negative_indices = [i for i, exp in enumerate(expected_ids) if exp is None]

    top1_hits = 0
    top3_hits = 0
    rr_sum = 0.0

    for idx in positive_indices:
        exp = expected_ids[idx]
        preds = ranked_lists[idx]
        if preds and preds[0] == exp:
            top1_hits += 1
        if exp in preds[:3]:
            top3_hits += 1
        if exp in preds:
            rr_sum += 1.0 / (preds.index(exp) + 1)

    fp_count = sum(1 for idx in negative_indices if len(ranked_lists[idx]) > 0)
    pos_n = max(1, len(positive_indices))
    neg_n = max(1, len(negative_indices))

    return {
        "top1": top1_hits / pos_n,
        "top3": top3_hits / pos_n,
        "mrr": rr_sum / pos_n,
        "fpr": fp_count / neg_n,
    }


def test_held_out_evaluation_baseline_vs_temporal_correlator():
    assert EVAL_PATH.exists(), f"Missing evaluation fixture {EVAL_PATH}"
    with open(EVAL_PATH, "r", encoding="utf-8") as f:
        payload = json.load(f)

    cases = payload["cases"]
    tuning_ids = {c["id"] for c in cases if c["split"] == "tuning"}
    held_out = [c for c in cases if c["split"] == "held_out"]
    held_out_ids = {c["id"] for c in held_out}

    assert len(tuning_ids) >= 2
    assert len(held_out) >= 6
    assert tuning_ids.isdisjoint(held_out_ids), "Tuning and held-out splits must stay strictly separate"
    for case in cases:
        assert case.get("is_synthetic") is True, f"Case {case['id']} must be labelled is_synthetic=true"
        assert case.get("source"), f"Case {case['id']} must declare provenance source"

    correlator = TemporalCorrelator()
    baseline_ranked: List[List[int]] = []
    temporal_ranked: List[List[int]] = []
    expected_ids: List[Optional[int]] = []
    latencies_ms: List[float] = []

    for case in held_out:
        target = _build_target_from_fixture(case["target"])
        history = _build_history_from_fixture(case["history"])
        expected_ids.append(case["expected_related_run_id"])

        baseline_ranked.append(_log_only_baseline_rank(correlator, target, history))

        t0 = time.perf_counter()
        result = correlator.correlate(target, history, top_k=5)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        temporal_ranked.append([c.run_id for c in result.candidates])

    baseline_metrics = _evaluate_predictions(baseline_ranked, expected_ids)
    temporal_metrics = _evaluate_predictions(temporal_ranked, expected_ids)
    median_latency_ms = statistics.median(latencies_ms)

    assert temporal_metrics["top1"] > baseline_metrics["top1"]
    assert temporal_metrics["mrr"] > baseline_metrics["mrr"]
    assert temporal_metrics["top1"] == 1.0
    assert temporal_metrics["top3"] == 1.0
    assert temporal_metrics["fpr"] == 0.0
    assert median_latency_ms >= 0.0
