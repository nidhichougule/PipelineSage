"""
Pure Python, deterministic temporal failure-correlation engine for PipelineSage.

Correlates a target CI/CD failure against explicitly supplied historical workflow runs,
commit file changes, and explicit test-level pass/fail observations using five
explainable heuristic signals. Heuristic correlation scores are ranking aids only and
never constitute causal proof or calibrated probabilities.
"""

from datetime import datetime, timezone
import math
from pathlib import PurePosixPath
import re
from typing import Dict, List, Optional, Sequence, Tuple

from app.models.schemas import (
    CorrelatedCandidate,
    CorrelationResult,
    CorrelationTarget,
    FailureCategory,
    HistoricalRunRecord,
    JobSummary,
    ParsedError,
    SignalScore,
    TargetCommitRelevance,
)


class TemporalCorrelator:
    """
    Deterministic temporal correlation engine independent of FastAPI, databases, and HTTP services.

    Requires callers to supply historical run snapshots explicitly; does not fetch or persist
    complete repository history on its own.
    """

    DEFAULT_WEIGHTS: Dict[str, float] = {
        "signature_similarity": 0.30,
        "temporal_proximity": 0.20,
        "candidate_changed_file_relevance": 0.25,
        "failure_recurrence": 0.15,
        "test_flakiness": 0.10,
    }

    TIME_DECAY_HOURS = 24.0
    RECURRENCE_SATURATION_COUNT = 4
    SCORE_CEILING = 0.98
    DEFAULT_MIN_CANDIDATE_SCORE = 0.20
    DEFAULT_BRANCH_NAMES = {"main", "master"}

    CATEGORY_FILE_HINTS: Dict[FailureCategory, Tuple[str, ...]] = {
        FailureCategory.DEPENDENCY: (
            "requirements",
            "pyproject.toml",
            "setup.py",
            "setup.cfg",
            "poetry.lock",
            "pipfile",
            "package.json",
            "package-lock.json",
            "yarn.lock",
        ),
        FailureCategory.CONFIGURATION: (
            ".env",
            "config",
            "settings",
            ".yml",
            ".yaml",
            ".toml",
            ".json",
            ".ini",
        ),
        FailureCategory.SYNTAX: (".py", ".js", ".jsx", ".ts", ".tsx"),
        FailureCategory.TEST: ("test", "tests/", "conftest.py"),
        FailureCategory.INFRASTRUCTURE: ("dockerfile", "compose", ".github/workflows"),
        FailureCategory.PERMISSION: (".github/workflows", "deploy", "iam", "policy"),
    }

    LIMITATIONS_NOTICE = (
        "Heuristic correlation ranking is based strictly on caller-supplied historical snapshots "
        "and explicit test observations. Correlation scores are not calibrated probabilities, "
        "branch matching is only a coarse heuristic (not proof of shared commit ancestry), "
        "and temporal correlation does not prove causation."
    )

    def __init__(
        self,
        weights: Optional[Dict[str, float]] = None,
        min_candidate_score: float = DEFAULT_MIN_CANDIDATE_SCORE,
    ) -> None:
        merged = dict(self.DEFAULT_WEIGHTS)
        if weights:
            for key, value in weights.items():
                if key in merged:
                    merged[key] = max(0.0, float(value))
        self.weights = merged
        self.min_candidate_score = min_candidate_score

    @staticmethod
    def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
        if dt is None:
            return None
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    @staticmethod
    def _normalize_path(path: str) -> str:
        cleaned = path.replace("\\", "/").strip()
        while cleaned.startswith("./"):
            cleaned = cleaned[2:]
        return cleaned.lower()

    @staticmethod
    def _tokenize(text: str) -> set:
        return {tok for tok in re.findall(r"[a-z0-9_]+", text.lower()) if len(tok) > 1}

    @staticmethod
    def _select_primary_job(
        record: HistoricalRunRecord,
        target_job: Optional[JobSummary],
    ) -> Optional[JobSummary]:
        if not record.jobs:
            return None
        failed_jobs = [j for j in record.jobs if j.conclusion in ("failure", "timed_out", "cancelled")]
        if target_job and target_job.name:
            for job in failed_jobs or record.jobs:
                if job.name == target_job.name:
                    return job
        return failed_jobs[0] if failed_jobs else record.jobs[0]

    @staticmethod
    def _record_richness(record: HistoricalRunRecord) -> int:
        score = 0
        if record.parsed_error:
            score += 3 if record.parsed_error.normalized_signature else 1
        if record.classification:
            score += 2
        if record.commit and record.commit.changed_files:
            score += 3
        elif record.commit:
            score += 1
        if record.test_outcomes:
            score += 2
        if record.jobs:
            score += 1
        return score

    @staticmethod
    def _is_failing_record(record: HistoricalRunRecord, primary_job: Optional[JobSummary]) -> bool:
        if record.parsed_error and record.parsed_error.has_error:
            return True
        if record.run.conclusion in ("failure", "timed_out", "cancelled"):
            return True
        if primary_job and primary_job.conclusion in ("failure", "timed_out", "cancelled"):
            return True
        return False

    def _extract_target_file_references(self, target: CorrelationTarget) -> List[str]:
        refs: List[str] = []
        seen = set()

        def _add(raw: Optional[str]) -> None:
            if not raw:
                return
            norm = self._normalize_path(raw)
            if norm and norm not in seen:
                seen.add(norm)
                refs.append(norm)

        if target.parsed_error:
            _add(target.parsed_error.file_reference)
            for frame in target.parsed_error.stack_trace:
                _add(frame.file)
            if target.parsed_error.failed_test:
                test_file = target.parsed_error.failed_test.split("::", 1)[0]
                _add(test_file)
        return refs

    def _score_file_list_against_target(
        self,
        changed_files: Sequence[str],
        target_refs: Sequence[str],
        target_category: FailureCategory,
    ) -> Tuple[float, List[str], List[str]]:
        """Score a commit's changed_files against target failure file references and category hints."""
        if not changed_files:
            return 0.0, [], []

        best_score = 0.0
        matched_files: List[str] = []
        reasons: List[str] = []

        target_ref_paths = [PurePosixPath(r) for r in target_refs]
        category_hints = self.CATEGORY_FILE_HINTS.get(target_category, ())

        for raw_file in changed_files:
            norm_file = self._normalize_path(raw_file)
            if not norm_file:
                continue
            c_path = PurePosixPath(norm_file)
            file_score = 0.0
            file_reason: Optional[str] = None

            for t_str, t_path in zip(target_refs, target_ref_paths):
                if norm_file == t_str or norm_file.endswith("/" + t_str) or t_str.endswith("/" + norm_file):
                    file_score = max(file_score, 1.0)
                    file_reason = f"'{raw_file}' directly matches failure reference '{t_str}'"
                elif c_path.name and c_path.name == t_path.name:
                    if file_score < 0.75:
                        file_score = 0.75
                        file_reason = f"'{raw_file}' shares filename '{c_path.name}' with '{t_str}'"
                elif str(c_path.parent) not in ("", ".") and c_path.parent == t_path.parent:
                    if file_score < 0.50:
                        file_score = 0.50
                        file_reason = f"'{raw_file}' is in the same directory as '{t_str}'"

            if file_score < 0.65 and category_hints:
                if any(hint in norm_file for hint in category_hints):
                    file_score = 0.65
                    file_reason = f"'{raw_file}' matches file pattern typical of '{target_category.value}' failures"

            if file_score > 0.0:
                matched_files.append(raw_file)
                if file_reason:
                    reasons.append(file_reason)
                best_score = max(best_score, file_score)

        return round(best_score, 4), matched_files, reasons

    def _analyze_target_commit(
        self,
        target: CorrelationTarget,
        target_refs: Sequence[str],
    ) -> TargetCommitRelevance:
        """Evaluate the current target commit's changed files separately from historical candidates."""
        if target.commit is None:
            return TargetCommitRelevance(
                commit_sha=target.run.head_sha or None,
                changed_files=[],
                matched_files=[],
                heuristic_relevance_score=None,
                available=False,
                evidence=[],
                missing_evidence_notes=["Target commit changed files were not supplied."],
                explanation="Target commit changed-file relevance is unavailable because no target commit diff was supplied.",
            )

        if not target.commit.changed_files:
            return TargetCommitRelevance(
                commit_sha=target.commit.sha,
                changed_files=[],
                matched_files=[],
                heuristic_relevance_score=None,
                available=False,
                evidence=[],
                missing_evidence_notes=[f"Target commit '{target.commit.sha[:12]}' has no changed files listed."],
                explanation=f"Target commit '{target.commit.sha[:12]}' lists no changed files to compare against the failure.",
            )

        score, matched_files, reasons = self._score_file_list_against_target(
            changed_files=target.commit.changed_files,
            target_refs=target_refs,
            target_category=target.classification.category,
        )
        if matched_files:
            evidence = [f"Target commit {target.commit.sha[:12]}: {r}." for r in reasons[:4]]
            explanation = (
                f"Target commit '{target.commit.sha[:12]}' modified {len(matched_files)} file(s) "
                f"heuristically relevant to the current {target.classification.category.value} failure (score {score:.2f})."
            )
        else:
            evidence = [
                f"Target commit {target.commit.sha[:12]} modified {len(target.commit.changed_files)} file(s), "
                "none matching current failure file references or category patterns."
            ]
            explanation = (
                f"Target commit '{target.commit.sha[:12]}' changed files did not overlap "
                "with the current failure's file references."
            )

        return TargetCommitRelevance(
            commit_sha=target.commit.sha,
            changed_files=list(target.commit.changed_files),
            matched_files=matched_files,
            heuristic_relevance_score=score,
            available=True,
            evidence=evidence,
            missing_evidence_notes=[] if target_refs else ["Target failure had no extracted file references; category patterns used."],
            explanation=explanation,
        )

    def _prefilter_history(
        self,
        target: CorrelationTarget,
        history: Sequence[HistoricalRunRecord],
    ) -> Tuple[List[Tuple[str, HistoricalRunRecord, Optional[JobSummary]]], int, int, int]:
        """
        Filter out target run, future runs, and duplicate events BEFORE recurrence,
        flakiness, or candidate scoring.
        """
        target_ts = self._ensure_utc(target.run.created_at)
        excluded_target = 0
        excluded_future = 0
        excluded_duplicates = 0

        deduped: Dict[str, Tuple[HistoricalRunRecord, Optional[JobSummary]]] = {}

        for record in history:
            primary_job = self._select_primary_job(record, target.job)
            if record.run.id == target.run.id:
                excluded_target += 1
                continue

            record_ts = self._ensure_utc(record.run.created_at)
            if target_ts is not None and record_ts is not None and record_ts > target_ts:
                excluded_future += 1
                continue

            cand_id = f"{record.run.id}:{primary_job.id if primary_job else 'run'}"
            if cand_id in deduped:
                excluded_duplicates += 1
                existing_rec, _ = deduped[cand_id]
                if self._record_richness(record) > self._record_richness(existing_rec):
                    deduped[cand_id] = (record, primary_job)
                continue

            deduped[cand_id] = (record, primary_job)

        ordered = [(cid, rec, job) for cid, (rec, job) in deduped.items()]
        return ordered, excluded_target, excluded_duplicates, excluded_future

    def _compute_recurrence_counts(
        self,
        filtered: Sequence[Tuple[str, HistoricalRunRecord, Optional[JobSummary]]],
    ) -> Tuple[Dict[str, int], Dict[str, int]]:
        sig_counts: Dict[str, int] = {}
        type_counts: Dict[str, int] = {}
        for _, record, job in filtered:
            if not self._is_failing_record(record, job):
                continue
            pe = record.parsed_error
            if pe and pe.normalized_signature:
                key = pe.normalized_signature.strip().lower()
                sig_counts[key] = sig_counts.get(key, 0) + 1
            if pe and pe.error_type:
                tkey = pe.error_type.strip().lower()
                type_counts[tkey] = type_counts.get(tkey, 0) + 1
        return sig_counts, type_counts

    def _collect_test_observations(
        self,
        target_test: Optional[str],
        filtered: Sequence[Tuple[str, HistoricalRunRecord, Optional[JobSummary]]],
    ) -> List[Tuple[datetime, str, int]]:
        """
        Collect ONLY explicit test-level pass/fail observations for target_test.
        Never infers test outcomes from overall workflow or job conclusion.
        """
        if not target_test:
            return []

        observations: List[Tuple[datetime, str, int]] = []
        epoch_fallback = datetime(1970, 1, 1, tzinfo=timezone.utc)

        for idx, (_, record, _) in enumerate(filtered):
            explicit_outcome = record.test_outcomes.get(target_test)
            if explicit_outcome is None and record.parsed_error and record.parsed_error.failed_test == target_test:
                explicit_outcome = "failed"
            if explicit_outcome in ("passed", "failed"):
                ts = self._ensure_utc(record.run.created_at) or epoch_fallback
                observations.append((ts, explicit_outcome, idx))

        observations.sort(key=lambda item: (item[0], item[2]))
        return observations

    def _score_signature_similarity(
        self,
        target: CorrelationTarget,
        record: HistoricalRunRecord,
        is_failing: bool,
    ) -> SignalScore:
        weight = self.weights["signature_similarity"]
        t_pe: Optional[ParsedError] = target.parsed_error
        r_pe: Optional[ParsedError] = record.parsed_error

        if not is_failing:
            return SignalScore(
                signal_name="signature_similarity",
                raw_score=0.0,
                weight=weight,
                weighted_contribution=0.0,
                available=True,
                evidence=["Historical run did not fail; no matching failure signature."],
            )

        t_sig = (t_pe.normalized_signature or "").strip() if t_pe else ""
        r_sig = (r_pe.normalized_signature or "").strip() if r_pe else ""
        t_type = (t_pe.error_type or "").strip() if t_pe else ""
        r_type = (r_pe.error_type or "").strip() if r_pe else ""

        if t_sig and r_sig and t_sig.lower() == r_sig.lower():
            return SignalScore(
                signal_name="signature_similarity",
                raw_score=1.0,
                weight=weight,
                weighted_contribution=round(weight, 4),
                available=True,
                evidence=[f"Exact normalized error signature match: '{t_sig}'."],
            )

        if t_type and r_type and t_type.lower() == r_type.lower():
            t_tokens = self._tokenize(t_sig or (t_pe.error_message if t_pe and t_pe.error_message else ""))
            r_tokens = self._tokenize(r_sig or (r_pe.error_message if r_pe and r_pe.error_message else ""))
            union = t_tokens | r_tokens
            jaccard = (len(t_tokens & r_tokens) / len(union)) if union else 0.0
            raw = round(0.40 + 0.50 * jaccard, 4)
            return SignalScore(
                signal_name="signature_similarity",
                raw_score=raw,
                weight=weight,
                weighted_contribution=round(raw * weight, 4),
                available=True,
                evidence=[
                    f"Matching exception type '{t_type}' with signature token Jaccard {jaccard:.2f}."
                ],
            )

        if (
            record.classification
            and target.classification.category not in (FailureCategory.NO_FAILURE, FailureCategory.UNKNOWN)
            and record.classification.category == target.classification.category
        ):
            raw = 0.25
            return SignalScore(
                signal_name="signature_similarity",
                raw_score=raw,
                weight=weight,
                weighted_contribution=round(raw * weight, 4),
                available=True,
                evidence=[
                    f"Same failure category '{target.classification.category.value}', "
                    "though specific error signatures differ."
                ],
            )

        if (t_sig or t_type) and (r_sig or r_type):
            return SignalScore(
                signal_name="signature_similarity",
                raw_score=0.0,
                weight=weight,
                weighted_contribution=0.0,
                available=True,
                evidence=["Error signatures do not match."],
            )

        return SignalScore(
            signal_name="signature_similarity",
            raw_score=None,
            weight=weight,
            weighted_contribution=0.0,
            available=False,
            missing_reason="Parsed error signature unavailable on target or historical run.",
        )

    def _score_temporal_proximity(
        self,
        target: CorrelationTarget,
        record: HistoricalRunRecord,
        same_branch_only: bool,
    ) -> Tuple[SignalScore, bool]:
        weight = self.weights["temporal_proximity"]
        target_ts = self._ensure_utc(target.run.created_at)
        record_ts = self._ensure_utc(record.run.created_at)

        if target_ts is None or record_ts is None:
            return (
                SignalScore(
                    signal_name="temporal_proximity",
                    raw_score=None,
                    weight=weight,
                    weighted_contribution=0.0,
                    available=False,
                    missing_reason="Missing workflow run timestamp for temporal distance calculation.",
                ),
                False,
            )

        t_branch = (target.run.head_branch or "").strip()
        r_branch = (record.run.head_branch or "").strip()

        if same_branch_only and t_branch and r_branch and t_branch != r_branch:
            return (
                SignalScore(
                    signal_name="temporal_proximity",
                    raw_score=0.0,
                    weight=weight,
                    weighted_contribution=0.0,
                    available=True,
                    evidence=[f"Excluded by same-branch filter ('{r_branch}' != '{t_branch}')."],
                ),
                True,
            )

        delta_hours = max(0.0, (target_ts - record_ts).total_seconds() / 3600.0)
        time_decay = math.exp(-delta_hours / self.TIME_DECAY_HOURS)

        if t_branch and r_branch:
            if t_branch == r_branch:
                branch_factor = 1.0
                branch_note = f"same branch '{r_branch}' (branch-name heuristic only, not proof of shared git ancestry)"
            elif r_branch in self.DEFAULT_BRANCH_NAMES or t_branch in self.DEFAULT_BRANCH_NAMES:
                branch_factor = 0.60
                branch_note = (
                    f"cross-branch involving default branch ('{r_branch}' vs '{t_branch}'; "
                    "down-weighted heuristic, not proof of shared git ancestry)"
                )
            else:
                branch_factor = 0.35
                branch_note = (
                    f"different branches ('{r_branch}' vs '{t_branch}'; "
                    "heavily down-weighted heuristic)"
                )
        else:
            branch_factor = 0.50
            branch_note = "branch metadata missing on target or historical run (heuristic fallback factor 0.50)"

        raw = round(time_decay * branch_factor, 4)
        return (
            SignalScore(
                signal_name="temporal_proximity",
                raw_score=raw,
                weight=weight,
                weighted_contribution=round(raw * weight, 4),
                available=True,
                evidence=[
                    f"Occurred {delta_hours:.1f}h before target run; {branch_note}."
                ],
            ),
            False,
        )

    def _score_candidate_files(
        self,
        target: CorrelationTarget,
        record: HistoricalRunRecord,
        target_refs: Sequence[str],
    ) -> SignalScore:
        """
        Evaluate ONLY the historical candidate commit's changed files against the target failure.
        Never substitutes target commit changed files for missing historical commit files.
        """
        weight = self.weights["candidate_changed_file_relevance"]

        if record.commit is None or not record.commit.changed_files:
            return SignalScore(
                signal_name="candidate_changed_file_relevance",
                raw_score=None,
                weight=weight,
                weighted_contribution=0.0,
                available=False,
                missing_reason="Historical candidate commit changed files were not supplied.",
            )

        score, matched_files, reasons = self._score_file_list_against_target(
            changed_files=record.commit.changed_files,
            target_refs=target_refs,
            target_category=target.classification.category,
        )

        if matched_files:
            evidence = [f"Candidate commit {record.commit.sha[:12]}: {r}." for r in reasons[:4]]
        else:
            evidence = [
                f"Candidate commit {record.commit.sha[:12]} changed {len(record.commit.changed_files)} file(s) "
                "with no match to target failure file references."
            ]

        return SignalScore(
            signal_name="candidate_changed_file_relevance",
            raw_score=score,
            weight=weight,
            weighted_contribution=round(score * weight, 4),
            available=True,
            evidence=evidence,
        )

    def _score_failure_recurrence(
        self,
        record: HistoricalRunRecord,
        is_failing: bool,
        sig_counts: Dict[str, int],
        type_counts: Dict[str, int],
    ) -> SignalScore:
        weight = self.weights["failure_recurrence"]
        if not is_failing:
            return SignalScore(
                signal_name="failure_recurrence",
                raw_score=0.0,
                weight=weight,
                weighted_contribution=0.0,
                available=True,
                evidence=["Historical run did not fail; recurrence count is 0."],
            )

        pe = record.parsed_error
        if pe and pe.normalized_signature:
            count = sig_counts.get(pe.normalized_signature.strip().lower(), 0)
            raw = round(min(1.0, count / self.RECURRENCE_SATURATION_COUNT), 4)
            return SignalScore(
                signal_name="failure_recurrence",
                raw_score=raw,
                weight=weight,
                weighted_contribution=round(raw * weight, 4),
                available=True,
                evidence=[f"Normalized signature appeared {count} time(s) in filtered prior runs."],
            )

        if pe and pe.error_type:
            count = type_counts.get(pe.error_type.strip().lower(), 0)
            raw = round(min(1.0, count / self.RECURRENCE_SATURATION_COUNT), 4)
            return SignalScore(
                signal_name="failure_recurrence",
                raw_score=raw,
                weight=weight,
                weighted_contribution=round(raw * weight, 4),
                available=True,
                evidence=[f"Exception type '{pe.error_type}' appeared {count} time(s) in filtered prior runs."],
            )

        return SignalScore(
            signal_name="failure_recurrence",
            raw_score=None,
            weight=weight,
            weighted_contribution=0.0,
            available=False,
            missing_reason="No parsed error signature or type available on historical run to measure recurrence.",
        )

    def _score_test_flakiness(
        self,
        target: CorrelationTarget,
        record: HistoricalRunRecord,
        observations: Sequence[Tuple[datetime, str, int]],
    ) -> SignalScore:
        weight = self.weights["test_flakiness"]
        target_test = target.parsed_error.failed_test if target.parsed_error else None

        if not target_test:
            return SignalScore(
                signal_name="test_flakiness",
                raw_score=None,
                weight=weight,
                weighted_contribution=0.0,
                available=False,
                missing_reason="Target failure has no specific failed_test identifier.",
            )

        if len(observations) < 2:
            return SignalScore(
                signal_name="test_flakiness",
                raw_score=None,
                weight=weight,
                weighted_contribution=0.0,
                available=False,
                missing_reason=(
                    f"Test flakiness unavailable for '{target_test}': "
                    f"fewer than 2 explicit test-level pass/fail observations supplied ({len(observations)} found)."
                ),
            )

        cand_outcome = record.test_outcomes.get(target_test)
        if cand_outcome is None and record.parsed_error and record.parsed_error.failed_test == target_test:
            cand_outcome = "failed"

        if cand_outcome is None:
            return SignalScore(
                signal_name="test_flakiness",
                raw_score=None,
                weight=weight,
                weighted_contribution=0.0,
                available=False,
                missing_reason=f"Candidate run has no explicit test-level observation for '{target_test}'.",
            )

        outcomes_seq = [obs[1] for obs in observations]
        transitions = sum(1 for a, b in zip(outcomes_seq, outcomes_seq[1:]) if a != b)
        transition_rate = transitions / (len(outcomes_seq) - 1)
        fail_rate = sum(1 for o in outcomes_seq if o == "failed") / len(outcomes_seq)

        if transitions > 0:
            raw = round(min(1.0, 0.55 * transition_rate + 0.45 * fail_rate), 4)
            evidence = [
                f"Explicit test observations for '{target_test}' show {transitions} pass/fail transition(s) "
                f"across {len(outcomes_seq)} observation(s) (candidate outcome: {cand_outcome}), suggesting possible flakiness."
            ]
        else:
            raw = round(0.35 * fail_rate, 4) if cand_outcome == "failed" else 0.0
            evidence = [
                f"Explicit test observations for '{target_test}' show 0 pass/fail transitions "
                f"across {len(outcomes_seq)} observation(s) (candidate outcome: {cand_outcome})."
            ]

        return SignalScore(
            signal_name="test_flakiness",
            raw_score=raw,
            weight=weight,
            weighted_contribution=round(raw * weight, 4),
            available=True,
            evidence=evidence,
        )

    def correlate(
        self,
        target: CorrelationTarget,
        history: Sequence[HistoricalRunRecord],
        top_k: int = 5,
        same_branch_only: bool = False,
    ) -> CorrelationResult:
        """
        Rank historical workflow runs/jobs temporally correlated with the target failure.
        """
        target_refs = self._extract_target_file_references(target)
        target_commit_analysis = self._analyze_target_commit(target, target_refs)

        filtered, excluded_target, excluded_duplicates, excluded_future = self._prefilter_history(
            target=target,
            history=history,
        )

        insufficiency_reasons: List[str] = []
        if not filtered:
            insufficiency_reasons.append("No eligible historical workflow runs supplied after excluding target, duplicates, and future runs.")
            return CorrelationResult(
                target_run_id=target.run.id,
                target_category=target.classification.category,
                target_commit_relevance=target_commit_analysis,
                candidates=[],
                considered_history_count=0,
                excluded_target_count=excluded_target,
                excluded_duplicate_count=excluded_duplicates,
                excluded_future_count=excluded_future,
                has_sufficient_history=False,
                insufficiency_reasons=insufficiency_reasons,
                summary_explanation=(
                    "Insufficient historical evidence: no prior workflow runs remain after filtering. "
                    + target_commit_analysis.explanation
                ),
                limitations_notice=self.LIMITATIONS_NOTICE,
            )

        sig_counts, type_counts = self._compute_recurrence_counts(filtered)
        target_test = target.parsed_error.failed_test if target.parsed_error else None
        test_observations = self._collect_test_observations(target_test, filtered)

        candidates: List[CorrelatedCandidate] = []
        total_weight = sum(self.weights.values())

        for cand_id, record, primary_job in filtered:
            is_failing = self._is_failing_record(record, primary_job)
            sig_score = self._score_signature_similarity(target, record, is_failing)
            time_score, branch_excluded = self._score_temporal_proximity(target, record, same_branch_only)
            if branch_excluded:
                continue
            file_score = self._score_candidate_files(target, record, target_refs)
            rec_score = self._score_failure_recurrence(record, is_failing, sig_counts, type_counts)
            flaky_score = self._score_test_flakiness(target, record, test_observations)

            breakdown = [sig_score, time_score, file_score, rec_score, flaky_score]

            # Relevance gate: temporal proximity or recurrence alone cannot promote an unrelated run
            has_relevance_match = any(
                (s.available and (s.raw_score or 0.0) > 0.0)
                for s in (sig_score, file_score, flaky_score)
            )
            if not has_relevance_match:
                continue

            active_weight = sum(s.weight for s in breakdown if s.available)
            if active_weight <= 0.0 or total_weight <= 0.0:
                continue

            coverage = round(active_weight / total_weight, 4)
            weighted_sum = sum(
                (s.raw_score or 0.0) * s.weight for s in breakdown if s.available
            )
            base_score = weighted_sum / active_weight
            heuristic_score = round(
                min(self.SCORE_CEILING, base_score * (0.50 + 0.50 * coverage)),
                4,
            )

            if heuristic_score < self.min_candidate_score:
                continue

            matched_evidence: List[str] = []
            missing_notes: List[str] = []
            for s in breakdown:
                if s.available:
                    if (s.raw_score or 0.0) > 0.0:
                        matched_evidence.extend(s.evidence)
                elif s.missing_reason:
                    missing_notes.append(s.missing_reason)

            cand_files = list(record.commit.changed_files) if record.commit else []
            top_signals = ", ".join(
                f"{s.signal_name}={s.raw_score:.2f}"
                for s in breakdown
                if s.available and (s.raw_score or 0.0) > 0.0
            )
            explanation = (
                f"Run #{record.run.id} ({record.run.name}) is temporally correlated with the target "
                f"{target.classification.category.value} failure (heuristic score {heuristic_score:.2f}, "
                f"signal coverage {coverage:.0%}; active signals: {top_signals}). "
                "Heuristic correlation indicates historical similarity, not causal proof."
            )

            candidates.append(
                CorrelatedCandidate(
                    candidate_id=cand_id,
                    run_id=record.run.id,
                    job_id=primary_job.id if primary_job else None,
                    run_name=record.run.name,
                    head_branch=record.run.head_branch,
                    head_sha=record.run.head_sha,
                    commit_sha=record.commit.sha if record.commit else None,
                    changed_files=cand_files,
                    heuristic_score=heuristic_score,
                    signal_coverage=coverage,
                    signal_breakdown=breakdown,
                    matched_evidence=matched_evidence,
                    missing_evidence_notes=missing_notes,
                    explanation=explanation,
                )
            )

        candidates.sort(key=lambda c: (c.heuristic_score, c.signal_coverage, c.run_id), reverse=True)
        ranked = candidates[: max(0, top_k)]

        has_sufficient = len(filtered) >= 2 and len(ranked) > 0
        if len(filtered) < 2:
            insufficiency_reasons.append(
                f"Limited history: only {len(filtered)} eligible historical run(s) supplied (recommended >= 2)."
            )
        if not ranked:
            insufficiency_reasons.append(
                "No historical runs met minimum relevance and heuristic score thresholds."
            )

        if ranked:
            lead = ranked[0]
            summary = (
                f"Evaluated {len(filtered)} deduplicated prior run(s); ranked {len(ranked)} correlated candidate(s). "
                f"Top candidate is Run #{lead.run_id} (heuristic score {lead.heuristic_score:.2f}, "
                f"coverage {lead.signal_coverage:.0%}). {target_commit_analysis.explanation}"
            )
        else:
            summary = (
                f"Evaluated {len(filtered)} deduplicated prior run(s); no historical run crossed "
                f"minimum correlation threshold ({self.min_candidate_score:.2f}). {target_commit_analysis.explanation}"
            )

        return CorrelationResult(
            target_run_id=target.run.id,
            target_category=target.classification.category,
            target_commit_relevance=target_commit_analysis,
            candidates=ranked,
            considered_history_count=len(filtered),
            excluded_target_count=excluded_target,
            excluded_duplicate_count=excluded_duplicates,
            excluded_future_count=excluded_future,
            has_sufficient_history=has_sufficient,
            insufficiency_reasons=insufficiency_reasons,
            summary_explanation=summary,
            limitations_notice=self.LIMITATIONS_NOTICE,
        )
