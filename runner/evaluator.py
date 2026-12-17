
"""Evaluation runner: execute cases against versions and emit real records.

This is the entry point Shlok's backend and the demo both drive. It executes the
same case suite against each version, in the same order, with the same attempt
counts, and returns run and event documents describing what actually happened.

Three properties this module is responsible for:

1. A runner error is never a pass.
2. The same cases are used for each version.
3. Nothing is precomputed; all metrics are counted from run documents.

Replay can compare a fresh evaluation with a locally generated baseline report.
It does not read from or write to MongoDB.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence

from runner.agent import OrderBot
from runner.cases import ATTEMPTS_PER_CASE, CASES, Case
from runner.faults import timeout_for
from runner.harness import SUITE_VERSION, ExecutionResult, run_case_attempt
from runner.manifests import build_manifest_components
from runner.suite_identity import suite_fingerprint

from backend.app.analysis.event_store import compute_event_id

VERSION_IDS = ("A", "B", "C")

_RUN_SPACING = timedelta(seconds=2)
_TIMEOUT_TOOL = "get_order"


@dataclass
class EvaluationReport:
    """Results from evaluating one or more versions."""

    project_id: str
    runs: List[Dict[str, Any]] = field(default_factory=list)
    events: List[Dict[str, Any]] = field(default_factory=list)
    per_version: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    runner_errors: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def run_count(self) -> int:
        """Return the number of recorded runs."""
        return len(self.runs)

    @property
    def event_count(self) -> int:
        """Return the number of recorded events."""
        return len(self.events)

    def rate(self, version_id: str) -> float:
        """Return a version's pass rate, or zero if it was not evaluated."""
        stats = self.per_version.get(version_id)
        if not stats or not stats["runs"]:
            return 0.0
        return stats["passes"] / stats["runs"]

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serialisable report."""
        return {
            "projectId": self.project_id,
            "runs": self.runs,
            "events": self.events,
            "perVersion": self.per_version,
            "runnerErrors": self.runner_errors,
        }


def _stats_for(version_id: str, runs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Count outcomes for a version from its run documents."""
    total = len(runs)
    passes = sum(1 for run in runs if run["status"] == "pass")
    failures = sum(1 for run in runs if run["status"] == "fail")
    latencies = [run["latencyMs"] for run in runs]

    return {
        "versionId": version_id,
        "runs": total,
        "passes": passes,
        "failures": failures,
        "passRate": round(passes / total, 4) if total else 0.0,
        "failedCases": sorted(
            {run["caseId"] for run in runs if run["status"] == "fail"}
        ),
        "avgLatencyMs": int(sum(latencies) / len(latencies)) if latencies else 0,
        "maxLatencyMs": max(latencies) if latencies else 0,
    }


def _record_runner_error(
    case: Case,
    version_id: str,
    project_id: str,
    attempt: int,
    started_at: datetime,
    exc: BaseException,
    suite_fingerprint_value: str,
) -> Dict[str, Any]:
    """Build a failed run and an error event for a harness-level failure."""
    run_id = f"run_{project_id}_{version_id}_{case.case_id}_att{attempt}"
    message = f"{type(exc).__name__}: {exc}"

    run_doc = {
        "_id": run_id,
        "projectId": project_id,
        "versionId": version_id,
        "caseId": case.case_id,
        "suiteVersion": SUITE_VERSION,
        "suiteFingerprint": suite_fingerprint_value,
        "attempt": attempt,
        "status": "fail",
        "failedChecks": ["runner_error"],
        "latencyMs": 0,
        "startedAt": started_at,
    }

    event_docs = [
        {
            "eventId": compute_event_id(run_id, 1, "error"),
            "runId": run_id,
            "projectId": project_id,
            "versionId": version_id,
            "seq": 1,
            "type": "error",
            "ts": started_at,
            "payload": {
                "tool": None,
                "message": message,
                "errorType": "RunnerError",
                "attempt": attempt,
                "caseId": case.case_id,
            },
        },
        {
            "eventId": compute_event_id(run_id, 2, "output"),
            "runId": run_id,
            "projectId": project_id,
            "versionId": version_id,
            "seq": 2,
            "type": "output",
            "ts": started_at + timedelta(milliseconds=1),
            "payload": {
                "text": "Evaluation aborted: the runner could not execute this case."
            },
        },
    ]

    return {
        "run": run_doc,
        "events": event_docs,
        "error": {
            "versionId": version_id,
            "caseId": case.case_id,
            "attempt": attempt,
            "exception": type(exc).__name__,
            "message": str(exc),
        },
    }


def evaluate_version(
    version_id: str,
    project_id: str = "orderbot",
    base_time: Optional[datetime] = None,
    attempts: int = ATTEMPTS_PER_CASE,
    cases: Optional[Sequence[Case]] = None,
) -> ExecutionResult:
    """Execute the case suite against version A, B, or C."""
    if version_id not in VERSION_IDS:
        raise ValueError(
            f"Unknown version {version_id!r}; expected one of {list(VERSION_IDS)}"
        )

    suite = list(cases) if cases is not None else list(CASES)
    suite_fingerprint_value = suite_fingerprint(suite, attempts)
    components = build_manifest_components(version_id)
    result = ExecutionResult(version_id=version_id)

    start = base_time or datetime(2026, 1, 1, 10, 0, tzinfo=None)
    cursor = 0

    for case in suite:
        for attempt in range(1, attempts + 1):
            started_at = start + _RUN_SPACING * cursor
            cursor += 1

            try:
                executed = run_case_attempt(
                    case=case,
                    version_id=version_id,
                    attempt=attempt,
                    project_id=project_id,
                    started_at=started_at,
                    suite_fingerprint=suite_fingerprint_value,
                    components=components,
                )
            except Exception as exc:  # noqa: BLE001
                executed = _record_runner_error(
                    case, version_id, project_id, attempt, started_at, exc,
                    suite_fingerprint_value,
                )
                result.runner_errors.append(executed["error"])

            result.runs.append(executed["run"])
            result.events.extend(executed["events"])

    result.stats = {
        "runs": len(result.runs),
        "events": len(result.events),
        "passes": sum(1 for run in result.runs if run["status"] == "pass"),
        "failures": sum(1 for run in result.runs if run["status"] == "fail"),
    }
    result.details = _stats_for(version_id, result.runs)
    return result


def evaluate_all_versions(
    project_id: str = "orderbot",
    base_time: Optional[datetime] = None,
    attempts: int = ATTEMPTS_PER_CASE,
    version_ids: Sequence[str] = VERSION_IDS,
) -> EvaluationReport:
    """Evaluate selected versions against the same case suite."""
    anchor = base_time or datetime(2026, 1, 1, 10, 0)
    report = EvaluationReport(project_id=project_id)

    for offset, version_id in enumerate(version_ids):
        result = evaluate_version(
            version_id=version_id,
            project_id=project_id,
            base_time=anchor + timedelta(days=offset),
            attempts=attempts,
        )
        report.runs.extend(result.runs)
        report.events.extend(result.events)
        report.per_version[version_id] = result.details
        report.runner_errors.extend(result.runner_errors)

    return report


def replay_version(
    version_id: str,
    baseline: Optional[EvaluationReport] = None,
    project_id: str = "orderbot",
    attempts: int = ATTEMPTS_PER_CASE,
    baseline_version_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Re-execute a version and optionally compare against baseline run outcomes.

    If baseline_version_id is omitted, the replay compares against the same
    version for backward compatibility. The baseline report must contain runs
    for the selected baseline version. No database access occurs here.
    """
    fresh = evaluate_version(
        version_id=version_id,
        project_id=project_id,
        attempts=attempts,
    )

    outcome = {
        "versionId": version_id,
        "runs": len(fresh.runs),
        "events": len(fresh.events),
        "passRate": fresh.details["passRate"],
        "failedCases": fresh.details["failedCases"],
        "runnerErrors": fresh.runner_errors,
        "deterministic": None if baseline is None else True,
        "comparedAgainst": None,
        "baselineVersionId": None,
        "baselinePassRate": None,
        "passRateDelta": None,
        "changed": [],
        "regressed": [],
        "recovered": [],
    }

    if baseline is None:
        return outcome

    selected_baseline_id = baseline_version_id or version_id
    baseline_runs = [
        run for run in baseline.runs
        if run.get("versionId") == selected_baseline_id
    ]

    if not baseline_runs:
        raise ValueError(
            f"Baseline report contains no runs for version {selected_baseline_id!r}"
        )

    def key(run: Dict[str, Any]) -> str:
        return f"{run['caseId']}/{run['attempt']}"

    before = {key(run): run["status"] for run in baseline_runs}
    after = {key(run): run["status"] for run in fresh.runs}

    common_keys = set(before) & set(after)
    changed = sorted(
        run_key for run_key in common_keys if before[run_key] != after[run_key]
    )

    outcome["comparedAgainst"] = f"local-runner:{selected_baseline_id}"
    outcome["baselineVersionId"] = selected_baseline_id
    outcome["baselinePassRate"] = round(
        sum(status == "pass" for status in before.values()) / len(before), 4
    )
    outcome["passRateDelta"] = round(
        outcome["passRate"] - outcome["baselinePassRate"], 4
    )
    outcome["changed"] = changed
    outcome["regressed"] = [
        run_key for run_key in changed if after[run_key] == "fail"
    ]
    outcome["recovered"] = [
        run_key for run_key in changed if after[run_key] == "pass"
    ]
    outcome["deterministic"] = not changed
    outcome["comparisonRunCount"] = len(common_keys)
    outcome["unmatchedBaselineRuns"] = sorted(set(before) - set(after))
    outcome["unmatchedReplayRuns"] = sorted(set(after) - set(before))

    return outcome


def summarize_report(report: EvaluationReport) -> str:
    """Render an evaluation report as a short human-readable table."""
    lines = []
    for version_id in report.per_version:
        stats = report.per_version[version_id]
        lines.append(
            f"  version {version_id}: {stats['passes']}/{stats['runs']} pass "
            f"({stats['passRate']:.2%}), {stats['failures']} fail, "
            f"avg {stats['avgLatencyMs']}ms"
        )
    if report.runner_errors:
        lines.append(
            f"  RUNNER ERRORS: {len(report.runner_errors)} "
            "(harness defects, not agent findings)"
        )
    else:
        lines.append("  runner errors: none")
    return "\n".join(lines)


def _cli() -> int:
    """Run the evaluation CLI and return a non-zero code for runner errors."""
    import argparse

    parser = argparse.ArgumentParser(description="Run the OrderBot evaluation suite.")
    parser.add_argument("--version", choices=list(VERSION_IDS), help="Evaluate one version.")
    parser.add_argument("--project", default="orderbot", help="Project identifier.")
    args = parser.parse_args()

    if args.version:
        result = evaluate_version(version_id=args.version, project_id=args.project)
        print(f"  version {args.version}: {result.stats}")
        print(f"  failed cases: {result.details['failedCases']}")
        return 1 if result.runner_errors else 0

    report = evaluate_all_versions(project_id=args.project)
    print(f"Project: {report.project_id}")
    print(f"Total: {report.run_count} runs, {report.event_count} events")
    print(summarize_report(report))
    return 1 if report.runner_errors else 0


if __name__ == "__main__":
    raise SystemExit(_cli())
