import json
from pathlib import Path

from evaluation.run_evaluation import (
    CLASSIFICATION_DATASET_PATH,
    TEMPORAL_DATASET_PATH,
    run_all,
)

FIXTURE_CLS_PATH = Path(__file__).parent / "fixtures" / "eval_dataset.json"
FIXTURE_TMP_PATH = Path(__file__).parent / "fixtures" / "temporal_eval_dataset.json"


def test_frozen_datasets_have_explicit_provenance_and_zero_leakage():
    frozen_cls = json.loads(CLASSIFICATION_DATASET_PATH.read_text(encoding="utf-8"))
    tuning_cls = json.loads(FIXTURE_CLS_PATH.read_text(encoding="utf-8"))

    assert frozen_cls["contains_real_github_logs"] is False
    frozen_cls_ids = {c["id"] for c in frozen_cls["cases"]}
    tuning_cls_ids = {c["id"] for c in tuning_cls}
    assert frozen_cls_ids.isdisjoint(tuning_cls_ids)
    for case in frozen_cls["cases"]:
        assert case["is_synthetic"] is True
        assert case["provenance"] in ("pure_synthetic", "demo_inspired_synthetic")

    frozen_tmp = json.loads(TEMPORAL_DATASET_PATH.read_text(encoding="utf-8"))
    assert frozen_tmp["contains_real_github_logs"] is False
    tune_ids = {c["id"] for c in frozen_tmp["cases"] if c["split"] == "tuning"}
    held_ids = {c["id"] for c in frozen_tmp["cases"] if c["split"] == "held_out"}
    assert len(tune_ids) >= 3
    assert len(held_ids) >= 8
    assert tune_ids.isdisjoint(held_ids)

    phase7_tmp = json.loads(FIXTURE_TMP_PATH.read_text(encoding="utf-8"))
    phase7_ids = {c["id"] for c in phase7_tmp["cases"]}
    assert held_ids.isdisjoint(phase7_ids)

    for case in frozen_tmp["cases"]:
        assert case["is_synthetic"] is True
        assert case["provenance"] in ("pure_synthetic_timeline", "demo_inspired_synthetic_timeline")


def test_evaluation_runner_is_reproducible_and_computes_all_metrics():
    run1 = run_all(write_outputs=False)
    run2 = run_all(write_outputs=False)

    # Deterministic quality metrics must match identically across repeated runs
    assert run1["classification"]["accuracy"] == run2["classification"]["accuracy"]
    assert run1["classification"]["macro_f1"] == run2["classification"]["macro_f1"]
    assert run1["classification"]["per_category"] == run2["classification"]["per_category"]
    assert run1["classification"]["confusion_matrix"] == run2["classification"]["confusion_matrix"]
    assert run1["classification"]["failure_cases"] == run2["classification"]["failure_cases"]

    assert run1["temporal"]["log_only_baseline"] == run2["temporal"]["log_only_baseline"]
    assert run1["temporal"]["temporal_correlator"] == run2["temporal"]["temporal_correlator"]
    assert run1["temporal"]["failure_cases"] == run2["temporal"]["failure_cases"]

    # Temporal correlator improves Top-1 and MRR over log-only baseline on held-out cases
    base = run1["temporal"]["log_only_baseline"]
    temp = run1["temporal"]["temporal_correlator"]
    assert temp["top1"] > base["top1"]
    assert temp["mrr"] > base["mrr"]
    assert temp["false_positive_rate"] == 0.0

    # Latency fields are populated dynamically (> 0)
    assert run1["classification"]["latency_ms"]["parser_median"] > 0.0
    assert run1["classification"]["latency_ms"]["classifier_median"] > 0.0
    assert run1["temporal"]["latency_ms"]["correlate_median"] > 0.0
    assert run1["temporal"]["latency_ms"]["end_to_end_median"] > 0.0
