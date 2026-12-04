"""
Deterministic, rule-based failure classification engine for PipelineSage.
Categorizes CI/CD errors into standardized failure categories using explainable heuristics.
"""

from typing import Dict, List, Optional, Tuple
import re

from app.analyzers.log_parser import LogParser
from app.models.schemas import ClassificationResult, FailureCategory, ParsedError


class FailureClassifier:
    """
    Pure Python deterministic failure classifier.
    Combines parsed exception signatures, failed tests, step names, and contextual log signals
    into explainable heuristic category scores.
    """

    AMBIGUITY_THRESHOLD = 0.20
    CONFIDENCE_CEILING = 0.98
    MIN_CONFIDENCE_THRESHOLD = 0.35

    # Category matching rules and heuristic weights
    DEPENDENCY_EXCEPTIONS = {
        "ModuleNotFoundError",
        "ImportError",
        "DistributionNotFound",
        "PackageNotFoundError",
        "PipError",
        "ResolutionError",
    }
    DEPENDENCY_KEYWORDS = [
        "no module named",
        "could not find a version that satisfies the requirement",
        "no matching distribution found for",
        "pip install",
        "requirements file not found",
        "package requirement",
        "npm err! code eresolve",
        "npm err! 404 not found",
        "yarn error",
        "gem load error",
    ]
    DEPENDENCY_STEP_KEYWORDS = ["install", "dependency", "dependencies", "setup-python", "poetry", "pip"]

    TEST_EXCEPTIONS = {
        "AssertionError",
        "PytestAssertionError",
        "TestFailed",
        "ComparisonFailure",
    }
    TEST_KEYWORDS = [
        "assert ",
        "assert not",
        "failed tests/",
        "assertionerror",
        "expected:",
        "received:",
        "failed (failures=",
        "failures detected in test suite",
    ]
    TEST_STEP_KEYWORDS = ["test", "pytest", "unit", "integration", "check"]

    SYNTAX_EXCEPTIONS = {
        "SyntaxError",
        "IndentationError",
        "TabError",
        "CompileError",
        "ParseError",
    }
    SYNTAX_KEYWORDS = [
        "invalid syntax",
        "unexpected indent",
        "expected an indented block",
        "unindent does not match any outer indentation level",
        "syntaxerror:",
        "compilation error",
    ]

    CONFIG_EXCEPTIONS = {
        "KeyError",
        "ValueError",
        "FileNotFoundError",
        "yaml.YAMLError",
        "yaml.scanner.ScannerError",
        "yaml.parser.ParserError",
        "json.decoder.JSONDecodeError",
    }
    CONFIG_KEYWORDS = [
        "environment variable",
        "missing required env",
        "config.yml",
        "config.yaml",
        ".env",
        "configuration error",
        "secret not set",
        "is not set or empty",
        "database_url is not set",
        "invalid configuration",
        "settings.py",
        "app_config_path",
    ]
    CONFIG_STEP_KEYWORDS = ["config", "validate-env", "env", "configuration"]

    TIMEOUT_EXCEPTIONS = {
        "TimeoutError",
        "asyncio.TimeoutError",
        "ReadTimeout",
        "ConnectTimeout",
    }
    TIMEOUT_KEYWORDS = [
        "exceeded the maximum execution time",
        "timed out after",
        "execution timed out",
        "job timed out",
        "operation timed out",
        "context deadline exceeded",
        "timeout expired",
    ]

    INFRA_KEYWORDS = [
        "the runner has lost communication with the server",
        "no space left on device",
        "docker daemon is not running",
        "exit code 137",
        "oomkilled",
        "died unexpectedly",
        "runner failure",
        "runner connection lost",
        "fatal error: runtime: out of memory",
        "error response from daemon",
    ]

    PERMISSION_EXCEPTIONS = {
        "PermissionError",
        "AuthenticationError",
    }
    PERMISSION_KEYWORDS = [
        "permission denied",
        "401 unauthorized",
        "403 forbidden",
        "authentication failed",
        "access denied",
        "bad credentials",
        "permission denied (publickey)",
        "not authorized to perform",
        "unauthorized: access is denied",
    ]

    def __init__(self) -> None:
        self.parser = LogParser()

    def classify(
        self,
        parsed_error: Optional[ParsedError] = None,
        raw_logs: Optional[str] = None,
        job_conclusion: Optional[str] = None,
        failed_step_hint: Optional[str] = None,
    ) -> ClassificationResult:
        """
        Classify CI/CD execution outcome deterministically.

        Args:
            parsed_error: Structured error from LogParser, if available.
            raw_logs: Raw log text, used if parsed_error is missing or for additional contextual signals.
            job_conclusion: GitHub workflow/job conclusion (e.g. 'success', 'failure', 'timed_out').
            failed_step_hint: Name of the failed step from job metadata if known.

        Returns:
            ClassificationResult with category, heuristic score, evidence, and ambiguity metrics.
        """
        # Parse logs if parsed_error is not provided but raw_logs is present
        if parsed_error is None and raw_logs is not None:
            parsed_error = self.parser.parse(raw_logs, failed_step_hint=failed_step_hint)

        # Missing all diagnostic inputs cannot be treated as a clean success
        if parsed_error is None and raw_logs is None and job_conclusion != "success":
            return ClassificationResult(
                category=FailureCategory.UNKNOWN,
                confidence_score=0.30,
                matched_evidence=["No parsed error, raw logs, or success conclusion provided."],
                alternative_category=None,
                alternative_score=None,
                is_ambiguous=False,
                explanation="Unable to classify: diagnostic inputs and logs are missing.",
            )

        # Handle clean successful runs
        if (parsed_error is None or not parsed_error.has_error) and job_conclusion not in ("timed_out", "failure", "cancelled"):
            # Check if raw_logs contain any obvious failure, timeout, infra, or permission markers
            has_log_failure = False
            if raw_logs:
                lower_logs = raw_logs.lower()
                if re.search(r"(?:error:|fatal:|(?<!\b0\s)\bfailed\b)", lower_logs):
                    has_log_failure = True
                elif any(
                    kw in lower_logs
                    for kw in (self.TIMEOUT_KEYWORDS + self.INFRA_KEYWORDS + self.PERMISSION_KEYWORDS)
                ):
                    has_log_failure = True

            if not has_log_failure:
                return ClassificationResult(
                    category=FailureCategory.NO_FAILURE,
                    confidence_score=1.0,
                    matched_evidence=["No error signatures detected and job completed without failure."],
                    alternative_category=None,
                    alternative_score=None,
                    is_ambiguous=False,
                    explanation="Clean execution: workflow succeeded with no error signatures or failed assertions.",
                )

        # Collect evidence and calculate scores across all categories
        scores: Dict[FailureCategory, float] = {cat: 0.0 for cat in FailureCategory if cat not in (FailureCategory.NO_FAILURE, FailureCategory.UNKNOWN)}
        evidence: Dict[FailureCategory, List[str]] = {cat: [] for cat in scores}

        # Contextual search strings
        search_corpus: List[str] = []
        if parsed_error:
            if parsed_error.error_message:
                search_corpus.append(parsed_error.error_message.lower())
            if parsed_error.context_lines:
                search_corpus.extend(line.lower() for line in parsed_error.context_lines)
            if parsed_error.normalized_signature:
                search_corpus.append(parsed_error.normalized_signature.lower())
            if parsed_error.file_reference:
                search_corpus.append(parsed_error.file_reference.lower())
            if parsed_error.failed_test:
                search_corpus.append(parsed_error.failed_test.lower())
            for frame in parsed_error.stack_trace:
                if frame.file:
                    search_corpus.append(frame.file.lower())
        if raw_logs:
            search_corpus.append(raw_logs.lower())

        corpus_text = " ".join(search_corpus)

        effective_step = ""
        if failed_step_hint:
            effective_step = failed_step_hint.lower()
        elif parsed_error and parsed_error.failed_step:
            effective_step = parsed_error.failed_step.lower()

        error_type = parsed_error.error_type if parsed_error else None

        # 1. Dependency
        if error_type and error_type in self.DEPENDENCY_EXCEPTIONS:
            scores[FailureCategory.DEPENDENCY] += 0.45
            evidence[FailureCategory.DEPENDENCY].append(f"Exception type '{error_type}' matches known dependency errors.")
        if any(kw in effective_step for kw in self.DEPENDENCY_STEP_KEYWORDS):
            scores[FailureCategory.DEPENDENCY] += 0.25
            evidence[FailureCategory.DEPENDENCY].append(f"Step '{effective_step}' is associated with package/dependency management.")
        matched_dep_kw = [kw for kw in self.DEPENDENCY_KEYWORDS if kw in corpus_text]
        if matched_dep_kw:
            scores[FailureCategory.DEPENDENCY] += 0.25
            evidence[FailureCategory.DEPENDENCY].append(f"Found dependency keywords: '{', '.join(matched_dep_kw[:2])}'.")

        # 2. Test
        if error_type and error_type in self.TEST_EXCEPTIONS:
            scores[FailureCategory.TEST] += 0.45
            evidence[FailureCategory.TEST].append(f"Exception type '{error_type}' indicates an assertion or test verification failure.")
        if parsed_error and parsed_error.failed_test:
            scores[FailureCategory.TEST] += 0.35
            evidence[FailureCategory.TEST].append(f"Identified failed test target '{parsed_error.failed_test}'.")
        if any(kw in effective_step for kw in self.TEST_STEP_KEYWORDS):
            scores[FailureCategory.TEST] += 0.15
            evidence[FailureCategory.TEST].append(f"Step '{effective_step}' is associated with test execution.")
        matched_test_kw = [kw for kw in self.TEST_KEYWORDS if kw in corpus_text]
        if matched_test_kw:
            scores[FailureCategory.TEST] += 0.15
            evidence[FailureCategory.TEST].append(f"Found test failure markers: '{', '.join(matched_test_kw[:2])}'.")

        # 3. Syntax
        if error_type and error_type in self.SYNTAX_EXCEPTIONS:
            scores[FailureCategory.SYNTAX] += 0.55
            evidence[FailureCategory.SYNTAX].append(f"Exception type '{error_type}' indicates invalid language syntax or indentation.")
        matched_syntax_kw = [kw for kw in self.SYNTAX_KEYWORDS if kw in corpus_text]
        if matched_syntax_kw:
            scores[FailureCategory.SYNTAX] += 0.35
            evidence[FailureCategory.SYNTAX].append(f"Found syntax error keywords: '{', '.join(matched_syntax_kw[:2])}'.")

        # 4. Configuration
        matched_config_kw = [kw for kw in self.CONFIG_KEYWORDS if kw in corpus_text]
        if error_type and error_type in self.CONFIG_EXCEPTIONS and matched_config_kw:
            scores[FailureCategory.CONFIGURATION] += 0.40
            evidence[FailureCategory.CONFIGURATION].append(f"Exception '{error_type}' occurred alongside configuration/env indicators.")
        elif error_type and error_type in self.CONFIG_EXCEPTIONS:
            scores[FailureCategory.CONFIGURATION] += 0.20
            evidence[FailureCategory.CONFIGURATION].append(f"Exception '{error_type}' can arise from missing configuration keys.")
        if any(kw in effective_step for kw in self.CONFIG_STEP_KEYWORDS):
            scores[FailureCategory.CONFIGURATION] += 0.20
            evidence[FailureCategory.CONFIGURATION].append(f"Step '{effective_step}' is associated with configuration/environment setup.")
        if matched_config_kw:
            scores[FailureCategory.CONFIGURATION] += 0.35
            evidence[FailureCategory.CONFIGURATION].append(f"Found configuration/environment references: '{', '.join(matched_config_kw[:2])}'.")

        # 5. Timeout
        if job_conclusion == "timed_out":
            scores[FailureCategory.TIMEOUT] += 0.60
            evidence[FailureCategory.TIMEOUT].append("Job conclusion status is 'timed_out'.")
        if error_type and error_type in self.TIMEOUT_EXCEPTIONS:
            scores[FailureCategory.TIMEOUT] += 0.40
            evidence[FailureCategory.TIMEOUT].append(f"Exception type '{error_type}' indicates an execution timeout.")
        matched_timeout_kw = [kw for kw in self.TIMEOUT_KEYWORDS if kw in corpus_text]
        if matched_timeout_kw:
            scores[FailureCategory.TIMEOUT] += 0.40
            evidence[FailureCategory.TIMEOUT].append(f"Found timeout keywords: '{', '.join(matched_timeout_kw[:2])}'.")

        # 6. Infrastructure
        matched_infra_kw = [kw for kw in self.INFRA_KEYWORDS if kw in corpus_text]
        if matched_infra_kw:
            scores[FailureCategory.INFRASTRUCTURE] += 0.60
            evidence[FailureCategory.INFRASTRUCTURE].append(f"Found infrastructure/runner failure markers: '{', '.join(matched_infra_kw[:2])}'.")
        if job_conclusion in ("failure", "cancelled") and not error_type and any(kw in effective_step for kw in ["runner", "setup", "init"]):
            scores[FailureCategory.INFRASTRUCTURE] += 0.25
            evidence[FailureCategory.INFRASTRUCTURE].append("Job aborted during runner initialization without an application stack trace.")

        # 7. Permission
        if error_type and error_type in self.PERMISSION_EXCEPTIONS:
            scores[FailureCategory.PERMISSION] += 0.45
            evidence[FailureCategory.PERMISSION].append(f"Exception type '{error_type}' indicates an unauthorized access attempt.")
        matched_perm_kw = [kw for kw in self.PERMISSION_KEYWORDS if kw in corpus_text]
        if matched_perm_kw:
            scores[FailureCategory.PERMISSION] += 0.45
            evidence[FailureCategory.PERMISSION].append(f"Found permission/auth markers: '{', '.join(matched_perm_kw[:2])}'.")

        # Sort categories by score descending
        sorted_categories: List[Tuple[FailureCategory, float]] = sorted(
            [(cat, min(round(score, 2), self.CONFIDENCE_CEILING)) for cat, score in scores.items()],
            key=lambda x: x[1],
            reverse=True,
        )

        top_category, top_score = sorted_categories[0]
        second_category, second_score = sorted_categories[1]

        # Check if score passes minimum confidence threshold
        if top_score < self.MIN_CONFIDENCE_THRESHOLD:
            return ClassificationResult(
                category=FailureCategory.UNKNOWN,
                confidence_score=max(top_score, 0.30),
                matched_evidence=["Diagnostic signals were inconclusive or did not match known failure patterns."],
                alternative_category=None,
                alternative_score=None,
                is_ambiguous=False,
                explanation="Unable to classify with high confidence. The error signature does not match common CI failure categories.",
            )

        # Ambiguity determination: delta between top and runner-up < threshold
        is_ambiguous = False
        alt_category = None
        alt_score = None

        if second_score > 0.0 and (top_score - second_score) < self.AMBIGUITY_THRESHOLD:
            is_ambiguous = True
            alt_category = second_category
            alt_score = second_score

        top_evidence = evidence[top_category]
        explanation_parts = [
            f"Classified as '{top_category.value}' with heuristic confidence {top_score:.2f}."
        ]
        if top_evidence:
            explanation_parts.append("Key signals: " + "; ".join(top_evidence))
        if is_ambiguous and alt_category:
            explanation_parts.append(
                f"Competing evidence detected for '{alt_category.value}' (score {alt_score:.2f}, delta {top_score - alt_score:.2f} < {self.AMBIGUITY_THRESHOLD:.2f})."
            )

        return ClassificationResult(
            category=top_category,
            confidence_score=top_score,
            matched_evidence=top_evidence,
            alternative_category=alt_category,
            alternative_score=alt_score,
            is_ambiguous=is_ambiguous,
            explanation=" ".join(explanation_parts),
        )
