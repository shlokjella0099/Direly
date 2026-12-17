"""Tests for deterministic built-in suite identity on every execution path."""

from datetime import datetime

from runner.cases import Case
from runner.evaluator import evaluate_version
from runner.suite_identity import canonical_fingerprint, suite_fingerprint


def sample_case(**overrides):
    values = {
        "case_id": "identity-case",
        "user_input": "What is the refund window?",
        "expected_tools": ("search_policy",),
        "exercises_get_order": False,
        "note": "policy assertion",
    }
    values.update(overrides)
    return Case(**values)


def test_identical_suite_definitions_have_identical_fingerprints():
    first = [sample_case()]
    second = [sample_case()]
    assert suite_fingerprint(first, attempts_per_case=2) == suite_fingerprint(second, attempts_per_case=2)


def test_suite_fingerprint_changes_when_input_changes():
    assert suite_fingerprint([sample_case()]) != suite_fingerprint(
        [sample_case(user_input="What is the exchange window?")]
    )


def test_suite_fingerprint_changes_when_assertions_change():
    assert suite_fingerprint([sample_case()]) != suite_fingerprint(
        [sample_case(expected_tools=("get_order",))]
    )


def test_canonical_fingerprint_ignores_dictionary_insertion_order():
    first = {"input": {"customer": {"id": "c1", "region": "west"}, "question": "status"}}
    second = {"input": {"question": "status", "customer": {"region": "west", "id": "c1"}}}
    assert canonical_fingerprint(first) == canonical_fingerprint(second)


def test_execution_stamps_every_run_with_the_exact_suite_fingerprint():
    cases = [sample_case(), sample_case(case_id="identity-case-2", user_input="How long do exchanges take?")]
    attempts = 2
    expected = suite_fingerprint(cases, attempts_per_case=attempts)

    result = evaluate_version("A", project_id="fingerprint-tests", base_time=datetime(2026, 1, 1), attempts=attempts, cases=cases)

    assert len(result.runs) == len(cases) * attempts
    assert {run["suiteFingerprint"] for run in result.runs} == {expected}


def test_harness_error_runs_keep_the_same_suite_fingerprint(monkeypatch):
    import runner.evaluator as evaluator

    cases = [sample_case()]
    expected = suite_fingerprint(cases, attempts_per_case=2)

    def fail_attempt(**_kwargs):
        raise RuntimeError("simulated harness failure")

    monkeypatch.setattr(evaluator, "run_case_attempt", fail_attempt)
    result = evaluate_version("A", project_id="fingerprint-errors", attempts=2, cases=cases)

    assert len(result.runner_errors) == 2
    assert {run["status"] for run in result.runs} == {"fail"}
    assert {run["suiteFingerprint"] for run in result.runs} == {expected}
