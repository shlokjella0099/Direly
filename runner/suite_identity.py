"""Deterministic identity for the built-in runner test suite."""

from dataclasses import fields
import hashlib
import json
from typing import Any, Dict, Iterable

from runner.cases import ATTEMPTS_PER_CASE, CASES, Case
from runner.faults import FLAKY_CASE, INCIDENTAL_TIMEOUTS, TIMEOUT_MESSAGES, TIMEOUT_TOOL


def canonical_fingerprint(definition: Any) -> str:
    """Return a SHA-256 fingerprint of JSON-compatible definition data."""
    encoded = json.dumps(
        definition,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def suite_definition(
    cases: Iterable[Case] = CASES,
    attempts_per_case: int = ATTEMPTS_PER_CASE,
) -> Dict[str, Any]:
    """Describe the actual cases and outcome-affecting runner configuration.

    Every dataclass field is included so additions to the Case definition are
    automatically part of the identity. Lists retain execution order; mapping
    key order is normalized by ``canonical_fingerprint``.
    """
    case_definitions = [
        {field.name: getattr(case, field.name) for field in fields(case)}
        for case in cases
    ]
    timeout_rules = {
        version_id: [list(pair) for pair in sorted(pairs)]
        for version_id, pairs in sorted(INCIDENTAL_TIMEOUTS.items())
    }
    return {
        "format": "direly-suite-definition-v1",
        "cases": case_definitions,
        "executionConfig": {
            "attemptsPerCase": attempts_per_case,
            "timeoutTool": TIMEOUT_TOOL,
            "timeoutMessages": list(TIMEOUT_MESSAGES),
            "timeoutRules": timeout_rules,
            "flakyCase": FLAKY_CASE,
        },
    }


def suite_fingerprint(
    cases: Iterable[Case] = CASES,
    attempts_per_case: int = ATTEMPTS_PER_CASE,
) -> str:
    """Fingerprint the exact case sequence and shared execution configuration."""
    return canonical_fingerprint(suite_definition(cases, attempts_per_case))
