"""
Reproducible evaluation runner for PipelineSage.

Evaluates:
1. LogParser + FailureClassifier on frozen_classification_eval.v1.json
2. Phase 6 Log-Only Baseline vs TemporalCorrelator on frozen_temporal_eval.v1.json (held_out split only)

Generates benchmark_results.json, benchmark_chart.svg, and BENCHMARK_REPORT.md
strictly from measured predictions without hardcoded metric values.
"""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.analyzers.failure_classifier import FailureClassifier
from app.analyzers.log_parser import LogParser
from app.analyzers.temporal_correlator import TemporalCorrelator
from app.models.schemas import (
    ClassificationResult,
    CommitChangeSummary,
    CorrelationTarget,
    FailureCategory,
    HistoricalRunRecord,
    ParsedError,
    WorkflowRunSummary,
)

EVAL_DIR = Path(__file__).resolve().parent
CLASSIFICATION_DATASET_PATH = EVAL_DIR / "frozen_classification_eval.v1.json"
TEMPORAL_DATASET_PATH = EVAL_DIR / "frozen_temporal_eval.v1.json"
REPORT_MD_PATH = EVAL_DIR / "BENCHMARK_REPORT.md"
RESULTS_JSON_PATH = EVAL_DIR / "benchmark_results.json"
CHART_SVG_PATH = EVAL_DIR / "benchmark_chart.svg"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def get_git_commit_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(REPO_ROOT),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or "unknown"
    except Exception:
        return "unknown"


def percentile_95(values: List[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))
    return ordered[idx]


def evaluate_classification(dataset_path: Path = CLASSIFICATION_DATASET_PATH) -> Dict[str, Any]:
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    cases = payload["cases"]
    parser = LogParser()
    classifier = FailureClassifier()

    categories = [c.value for c in FailureCategory]
    matrix: Dict[str, Dict[str, int]] = {exp: {pred: 0 for pred in categories} for exp in categories}

    parse_latencies_ms: List[float] = []
    classify_latencies_ms: List[float] = []
    failure_cases: List[Dict[str, Any]] = []
    provenance_counts: Dict[str, int] = {}
    correct = 0

    for case in cases:
        prov = case.get("provenance", "unknown")
        provenance_counts[prov] = provenance_counts.get(prov, 0) + 1

        t0 = time.perf_counter()
        parsed = parser.parse(case["raw_logs"], failed_step_hint=case.get("failed_step_hint"))
        parse_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        t1 = time.perf_counter()
        result = classifier.classify(
            parsed_error=parsed,
            raw_logs=case["raw_logs"],
            job_conclusion=case.get("job_conclusion"),
            failed_step_hint=case.get("failed_step_hint"),
        )
        classify_latencies_ms.append((time.perf_counter() - t1) * 1000.0)

        expected = case["expected_category"]
        predicted = result.category.value
        matrix[expected][predicted] += 1

        if expected == predicted:
            correct += 1
        else:
            failure_cases.append(
                {
                    "id": case["id"],
                    "provenance": prov,
                    "expected": expected,
                    "predicted": predicted,
                    "confidence_score": result.confidence_score,
                    "is_ambiguous": result.is_ambiguous,
                    "notes": case.get("notes", ""),
                    "explanation": result.explanation,
                }
            )

    per_category: Dict[str, Dict[str, Any]] = {}
    f1_scores_with_support: List[float] = []
    for cat in categories:
        tp = matrix[cat][cat]
        fp = sum(matrix[other][cat] for other in categories if other != cat)
        fn = sum(matrix[cat][other] for other in categories if other != cat)
        support = sum(matrix[cat].values())

        precision = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
        recall = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

        per_category[cat] = {
            "support": support,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        }
        if support > 0:
            f1_scores_with_support.append(f1)

    total = len(cases)
    return {
        "dataset_version": payload["dataset_version"],
        "dataset_sha256_prefix": sha256_file(dataset_path),
        "total_cases": total,
        "contains_real_github_logs": payload.get("contains_real_github_logs", False),
        "provenance_counts": provenance_counts,
        "correct_predictions": correct,
        "accuracy": round(correct / total, 4) if total else 0.0,
        "macro_f1": round(sum(f1_scores_with_support) / len(f1_scores_with_support), 4) if f1_scores_with_support else 0.0,
        "per_category": per_category,
        "confusion_matrix": matrix,
        "failure_cases": failure_cases,
        "latency_ms": {
            "parser_median": round(statistics.median(parse_latencies_ms), 4),
            "parser_p95": round(percentile_95(parse_latencies_ms), 4),
            "classifier_median": round(statistics.median(classify_latencies_ms), 4),
            "classifier_p95": round(percentile_95(classify_latencies_ms), 4),
        },
    }


def _build_run(raw: Dict[str, Any]) -> WorkflowRunSummary:
    ts = datetime.fromisoformat(raw["created_at"].replace("Z", "+00:00"))
    return WorkflowRunSummary(
        id=raw["run_id"],
        name=raw.get("name", "CI"),
        head_branch=raw.get("head_branch"),
        head_sha=raw.get("head_sha", f"sha_{raw['run_id']}"),
        event="push",
        status="completed",
        conclusion=raw.get("conclusion", "failure"),
        html_url=f"https://github.com/nidhichougule/PipelineSage-demo/actions/runs/{raw['run_id']}",
        created_at=ts,
        updated_at=ts,
    )


def _build_target(raw: Dict[str, Any]) -> CorrelationTarget:
    run = _build_run(raw)
    parsed = ParsedError(
        has_error=True,
        error_type=raw.get("error_type"),
        error_message=raw.get("error_message"),
        normalized_signature=raw.get("normalized_signature"),
        failed_step=raw.get("failed_step"),
        failed_test=raw.get("failed_test"),
        file_reference=raw.get("file_reference"),
    )
    classification = ClassificationResult(
        category=FailureCategory(raw["category"]),
        confidence_score=0.85,
        matched_evidence=[f"Fixture category {raw['category']}"],
        explanation=f"Fixture classification: {raw['category']}",
    )
    commit = (
        CommitChangeSummary(sha=run.head_sha, timestamp=run.created_at, changed_files=raw.get("commit_files", []))
        if "commit_files" in raw
        else None
    )
    return CorrelationTarget(run=run, parsed_error=parsed, classification=classification, commit=commit)


def _build_history(items: List[Dict[str, Any]]) -> List[HistoricalRunRecord]:
    out: List[HistoricalRunRecord] = []
    for item in items:
        run = _build_run(item)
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
        cls = (
            ClassificationResult(
                category=FailureCategory(item["category"]),
                confidence_score=0.85,
                matched_evidence=[f"Fixture category {item['category']}"],
                explanation=f"Fixture classification: {item['category']}",
            )
            if item.get("category")
            else None
        )
        commit = (
            CommitChangeSummary(sha=run.head_sha, timestamp=run.created_at, changed_files=item.get("commit_files", []))
            if "commit_files" in item
            else None
        )
        out.append(
            HistoricalRunRecord(
                run=run,
                parsed_error=parsed,
                classification=cls,
                commit=commit,
                test_outcomes=item.get("test_outcomes", {}),
            )
        )
    return out


def _baseline_rank(correlator: TemporalCorrelator, target: CorrelationTarget, history: List[HistoricalRunRecord]) -> List[int]:
    filtered, _, _, _ = correlator._prefilter_history(target, history)
    scored: List[Tuple[float, int, int]] = []
    for _, rec, job in filtered:
        is_fail = correlator._is_failing_record(rec, job)
        sig = correlator._score_signature_similarity(target, rec, is_fail)
        if sig.available and (sig.raw_score or 0.0) > 0.0:
            scored.append((sig.raw_score or 0.0, -rec.run.id, rec.run.id))
    scored.sort(reverse=True)
    return [item[2] for item in scored]


def _score_rankings(ranked_lists: List[List[int]], expected_ids: List[Optional[int]]) -> Dict[str, float]:
    pos_indices = [i for i, e in enumerate(expected_ids) if e is not None]
    neg_indices = [i for i, e in enumerate(expected_ids) if e is None]

    top1 = 0
    top3 = 0
    rr_sum = 0.0
    for idx in pos_indices:
        exp = expected_ids[idx]
        preds = ranked_lists[idx]
        if preds and preds[0] == exp:
            top1 += 1
        if exp in preds[:3]:
            top3 += 1
        if exp in preds:
            rr_sum += 1.0 / (preds.index(exp) + 1)

    fp = sum(1 for idx in neg_indices if len(ranked_lists[idx]) > 0)
    pos_n = max(1, len(pos_indices))
    neg_n = max(1, len(neg_indices))
    return {
        "top1": round(top1 / pos_n, 4),
        "top3": round(top3 / pos_n, 4),
        "mrr": round(rr_sum / pos_n, 4),
        "false_positive_rate": round(fp / neg_n, 4),
    }


def evaluate_temporal(dataset_path: Path = TEMPORAL_DATASET_PATH) -> Dict[str, Any]:
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    cases = payload["cases"]
    tuning_cases = [c for c in cases if c["split"] == "tuning"]
    held_out = [c for c in cases if c["split"] == "held_out"]

    correlator = TemporalCorrelator()
    parser = LogParser()
    classifier = FailureClassifier()

    baseline_ranked: List[List[int]] = []
    temporal_ranked: List[List[int]] = []
    expected_ids: List[Optional[int]] = []
    correlate_latencies_ms: List[float] = []
    e2e_latencies_ms: List[float] = []
    failure_cases: List[Dict[str, Any]] = []
    provenance_counts: Dict[str, int] = {}

    for case in held_out:
        prov = case.get("provenance", "unknown")
        provenance_counts[prov] = provenance_counts.get(prov, 0) + 1

        target = _build_target(case["target"])
        history = _build_history(case["history"])
        exp = case["expected_related_run_id"]
        expected_ids.append(exp)

        baseline_ranked.append(_baseline_rank(correlator, target, history))

        t0 = time.perf_counter()
        result = correlator.correlate(target, history, top_k=5)
        corr_ms = (time.perf_counter() - t0) * 1000.0
        correlate_latencies_ms.append(corr_ms)

        # Measure full parse + classify + correlate end-to-end latency on synthetic error log line
        synthetic_log = f"{target.parsed_error.error_type}: {target.parsed_error.error_message}"
        te0 = time.perf_counter()
        p_out = parser.parse(synthetic_log, failed_step_hint=target.parsed_error.failed_step)
        c_out = classifier.classify(parsed_error=p_out, raw_logs=synthetic_log, job_conclusion="failure")
        e2e_target = CorrelationTarget(
            run=target.run,
            parsed_error=p_out,
            classification=c_out,
            commit=target.commit,
        )
        correlator.correlate(e2e_target, history, top_k=5)
        e2e_latencies_ms.append((time.perf_counter() - te0) * 1000.0)

        preds = [c.run_id for c in result.candidates]
        temporal_ranked.append(preds)

        top1_pred = preds[0] if preds else None
        if top1_pred != exp:
            failure_cases.append(
                {
                    "id": case["id"],
                    "provenance": prov,
                    "expected_run_id": exp,
                    "predicted_ranked_run_ids": preds,
                    "notes": case.get("notes", ""),
                }
            )

    return {
        "dataset_version": payload["dataset_version"],
        "dataset_sha256_prefix": sha256_file(dataset_path),
        "contains_real_github_logs": payload.get("contains_real_github_logs", False),
        "tuning_case_count": len(tuning_cases),
        "held_out_case_count": len(held_out),
        "held_out_provenance_counts": provenance_counts,
        "log_only_baseline": _score_rankings(baseline_ranked, expected_ids),
        "temporal_correlator": _score_rankings(temporal_ranked, expected_ids),
        "failure_cases": failure_cases,
        "latency_ms": {
            "correlate_median": round(statistics.median(correlate_latencies_ms), 4),
            "correlate_p95": round(percentile_95(correlate_latencies_ms), 4),
            "end_to_end_median": round(statistics.median(e2e_latencies_ms), 4),
            "end_to_end_p95": round(percentile_95(e2e_latencies_ms), 4),
        },
    }


def render_svg_chart(results: Dict[str, Any]) -> str:
    cls_res = results["classification"]
    base = results["temporal"]["log_only_baseline"]
    temp = results["temporal"]["temporal_correlator"]

    bars = [
        ("Cls Accuracy", cls_res["accuracy"], "#3b82f6"),
        ("Cls Macro-F1", cls_res["macro_f1"], "#60a5fa"),
        ("Base Top-1", base["top1"], "#f59e0b"),
        ("Temporal Top-1", temp["top1"], "#10b981"),
        ("Base MRR", base["mrr"], "#fbbf24"),
        ("Temporal MRR", temp["mrr"], "#34d399"),
    ]

    width = 680
    height = 290
    chart_left = 155
    chart_width = 430
    row_height = 36

    rows_svg: List[str] = []
    for idx, (label, val, color) in enumerate(bars):
        y = 58 + idx * row_height
        bar_w = max(2, int(round(val * chart_width)))
        pct = f"{val * 100:.1f}%"
        rows_svg.append(
            f'<text x="145" y="{y + 16}" fill="#e5e7eb" font-size="12" font-family="monospace" text-anchor="end">{label}</text>'
            f'<rect x="{chart_left}" y="{y}" width="{chart_width}" height="22" rx="4" fill="#1f2937"/>'
            f'<rect x="{chart_left}" y="{y}" width="{bar_w}" height="22" rx="4" fill="{color}"/>'
            f'<text x="{chart_left + chart_width + 12}" y="{y + 16}" fill="#f3f4f6" font-size="12" font-family="monospace">{pct}</text>'
        )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" rx="8" fill="#0b0f19"/>'
        f'<text x="20" y="30" fill="#f9fafb" font-size="15" font-weight="bold" font-family="sans-serif">'
        f'PipelineSage Synthetic Held-Out Evaluation (v{cls_res["dataset_version"]})</text>'
        + "".join(rows_svg)
        + "</svg>\n"
    )


def render_markdown_report(results: Dict[str, Any]) -> str:
    env = results["environment"]
    cls_res = results["classification"]
    tmp_res = results["temporal"]
    base = tmp_res["log_only_baseline"]
    temp = tmp_res["temporal_correlator"]

    lines: List[str] = [
        "# PipelineSage Benchmark & Evaluation Report",
        "",
        "> **Scope & Provenance Disclaimer**: All metrics below are generated programmatically from frozen **synthetic and demo-inspired** held-out datasets (`contains_real_github_logs: false`). They do **not** represent production accuracy on arbitrary real-world repositories.",
        "",
        "## 1. Environment & Measurement Metadata",
        f"- **Generated (UTC)**: `{results['generated_at_utc']}`",
        f"- **Git Base Commit SHA**: `{env['git_commit_sha']}`",
        f"- **Platform / Python**: `{env['os']}` / Python `{env['python_version']}`",
        f"- **Classification Dataset**: `frozen_classification_eval.v1.json` (`v{cls_res['dataset_version']}`, sha256 prefix `{cls_res['dataset_sha256_prefix']}`, `n={cls_res['total_cases']}`)",
        f"- **Temporal Dataset**: `frozen_temporal_eval.v1.json` (`v{tmp_res['dataset_version']}`, sha256 prefix `{tmp_res['dataset_sha256_prefix']}`, tuning `n={tmp_res['tuning_case_count']}`, held-out `n={tmp_res['held_out_case_count']}`)",
        "",
        "## 2. Classification Evaluation (`LogParser` + `FailureClassifier`)",
        f"- **Accuracy**: `{cls_res['accuracy']:.4f}` ({cls_res['correct_predictions']}/{cls_res['total_cases']})",
        f"- **Macro F1**: `{cls_res['macro_f1']:.4f}`",
        f"- **Parser Latency**: median `{cls_res['latency_ms']['parser_median']:.4f} ms`, p95 `{cls_res['latency_ms']['parser_p95']:.4f} ms`",
        f"- **Classifier Latency**: median `{cls_res['latency_ms']['classifier_median']:.4f} ms`, p95 `{cls_res['latency_ms']['classifier_p95']:.4f} ms`",
        "",
        "### Per-Category Metrics",
        "| Category | Support | TP | FP | FN | Precision | Recall | F1 |",
        "|---|---|---|---|---|---|---|---|",
    ]

    for cat, m in cls_res["per_category"].items():
        lines.append(
            f"| {cat} | {m['support']} | {m['tp']} | {m['fp']} | {m['fn']} | "
            f"{m['precision']:.4f} | {m['recall']:.4f} | {m['f1']:.4f} |"
        )

    lines.extend(["", "### Confusion Matrix (rows = expected, columns = predicted)"])
    cats = list(cls_res["confusion_matrix"].keys())
    lines.append("| Expected \\\\ Predicted | " + " | ".join(cats) + " |")
    lines.append("|---|" + "|".join(["---"] * len(cats)) + "|")
    for exp_cat in cats:
        row_vals = [str(cls_res["confusion_matrix"][exp_cat][p]) for p in cats]
        lines.append(f"| **{exp_cat}** | " + " | ".join(row_vals) + " |")

    lines.extend(["", "### Observed Classification Failure Cases"])
    if cls_res["failure_cases"]:
        for fc in cls_res["failure_cases"]:
            lines.append(
                f"- `{fc['id']}`: expected **{fc['expected']}**, predicted **{fc['predicted']}** "
                f"(score `{fc['confidence_score']:.2f}`, ambiguous=`{fc['is_ambiguous']}`). {fc['notes']}"
            )
    else:
        lines.append("- None observed on this dataset.")

    lines.extend(
        [
            "",
            "## 3. Temporal Correlation Evaluation (`held_out` Split Only)",
            "",
            "| System | Top-1 | Top-3 | MRR | False-Positive Rate |",
            "|---|---|---|---|---|",
            f"| Phase 6 Log-Only Baseline | {base['top1']:.4f} | {base['top3']:.4f} | {base['mrr']:.4f} | {base['false_positive_rate']:.4f} |",
            f"| TemporalCorrelator (5 Signals) | {temp['top1']:.4f} | {temp['top3']:.4f} | {temp['mrr']:.4f} | {temp['false_positive_rate']:.4f} |",
            "",
            f"- **Correlation Latency**: median `{tmp_res['latency_ms']['correlate_median']:.4f} ms`, p95 `{tmp_res['latency_ms']['correlate_p95']:.4f} ms`",
            f"- **End-to-End (Parse + Classify + Correlate) Latency**: median `{tmp_res['latency_ms']['end_to_end_median']:.4f} ms`, p95 `{tmp_res['latency_ms']['end_to_end_p95']:.4f} ms`",
            "",
            "![Benchmark Chart](./benchmark_chart.svg)",
            "",
            "### Observed Temporal Ranking Failure / Limitation Cases",
        ]
    )

    if tmp_res["failure_cases"]:
        for fc in tmp_res["failure_cases"]:
            lines.append(
                f"- `{fc['id']}`: expected Run `#{fc['expected_run_id']}`, predicted ranking `{fc['predicted_ranked_run_ids']}`. {fc['notes']}"
            )
    else:
        lines.append("- None observed on this held-out split.")

    lines.extend(
        [
            "",
            "## 4. Known Limitations",
            f"1. Synthetic and demo-inspired datasets (`n={cls_res['total_cases']}` classification, `n={tmp_res['held_out_case_count']}` held-out temporal) are small and cannot establish production generalization.",
            "2. Live GitHub Actions job-log downloads remain unverified locally without an `actions:read` token in `backend/.env`.",
            "3. Rule-based classification struggles on generic exceptions (`RuntimeError`, `KeyError` in tests, `503` apt mirrors) that lack explicit taxonomy keywords.",
            "4. Temporal correlation cannot recover cross-branch commit lineage after squash-merges/rebases from branch names alone.",
            "",
        ]
    )
    return "\n".join(lines)


def run_all(write_outputs: bool = True) -> Dict[str, Any]:
    cls_res = evaluate_classification()
    tmp_res = evaluate_temporal()

    results: Dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "os": platform.platform(),
            "python_version": platform.python_version(),
            "git_commit_sha": get_git_commit_sha(),
        },
        "classification": cls_res,
        "temporal": tmp_res,
    }

    if write_outputs:
        RESULTS_JSON_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
        CHART_SVG_PATH.write_text(render_svg_chart(results), encoding="utf-8")
        REPORT_MD_PATH.write_text(render_markdown_report(results), encoding="utf-8")

    return results


if __name__ == "__main__":
    summary = run_all(write_outputs=True)
    print(
        json.dumps(
            {
                "classification_accuracy": summary["classification"]["accuracy"],
                "classification_macro_f1": summary["classification"]["macro_f1"],
                "classification_failures": len(summary["classification"]["failure_cases"]),
                "temporal_baseline": summary["temporal"]["log_only_baseline"],
                "temporal_correlator": summary["temporal"]["temporal_correlator"],
                "temporal_failures": len(summary["temporal"]["failure_cases"]),
            },
            indent=2,
        )
    )
