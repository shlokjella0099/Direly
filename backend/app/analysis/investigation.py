"""Read-only evidence summaries for version regression investigations."""

from typing import Any, Dict, List, Optional
import re

from pymongo.database import Database

from backend.app.analysis.compare import compare_versions
from backend.app.analysis.custom_execution import bounded_payload


def _find_project_version(db: Database, project_id: str, version_id: str) -> Optional[Dict[str, Any]]:
    return db["versions"].find_one({
        "projectId": project_id,
        "$or": [{"versionId": version_id}, {"_id": version_id}],
    })


def _version_summary(document: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "versionId": document.get("versionId") or document.get("_id"),
        "label": document.get("label") or document.get("versionId") or document.get("_id"),
        "createdAt": document.get("createdAt"),
        "manifestHash": document.get("manifestHash"),
        "componentHashes": document.get("hashes") or {},
    }


def _historical_regression_window(
    db: Database, project_id: str, baseline_version_id: str, candidate_version_id: str
) -> Dict[str, Any]:
    """Find the earliest repeated failure in a fully comparable stored version sequence."""
    versions = list(
        db["versions"].find(
            {"projectId": project_id},
            {"_id": 1, "versionId": 1, "createdAt": 1, "source": 1},
        ).sort("createdAt", 1).limit(501)
    )
    if len(versions) > 500:
        return {
            "status": "insufficient_evidence",
            "reason": "The project has more than 500 versions; the chronological comparison was capped.",
        }
    version_ids = [item.get("versionId") or item.get("_id") for item in versions]
    if baseline_version_id not in version_ids or candidate_version_id not in version_ids:
        return {"status": "insufficient_evidence", "reason": "Version ordering is incomplete for the selected pair."}
    start = version_ids.index(baseline_version_id)
    end = version_ids.index(candidate_version_id)
    if start >= end:
        return {
            "status": "insufficient_evidence",
            "reason": "The selected passing baseline does not precede the candidate by stored creation time.",
        }
    sequence = versions[start:end + 1]
    if any(not item.get("createdAt") for item in sequence):
        return {"status": "insufficient_evidence", "reason": "A version in the selected sequence has no creation timestamp."}
    timestamps = [item["createdAt"] for item in sequence]
    if len(set(timestamps)) != len(timestamps):
        return {
            "status": "insufficient_evidence",
            "reason": "Version creation timestamps do not establish a unique order for this sequence.",
            "intermediateVersions": version_ids[start + 1:end],
        }

    sequence_ids = [item.get("versionId") or item.get("_id") for item in sequence]
    run_docs = list(
        db["runs"].find(
            {"projectId": project_id, "versionId": {"$in": sequence_ids}},
            {"_id": 1, "versionId": 1, "caseId": 1, "attempt": 1, "status": 1, "startedAt": 1, "suiteFingerprint": 1, "suiteVersion": 1},
        ).limit(10_001)
    )
    if len(run_docs) > 10_000:
        return {"status": "insufficient_evidence", "reason": "Run history exceeded the 10,000-record comparison limit."}

    # Custom execution's suiteVersion is constant regardless of user supplied
    # test definitions, so custom history is excluded from this built-in suite
    # comparison.
    version_sources = {item.get("versionId") or item.get("_id"): item.get("source") for item in sequence}
    if (
        any(version_sources.get(version_id) == "custom_execution" for version_id in sequence_ids)
        or any(run.get("suiteVersion") == "custom-execution-v1" for run in run_docs)
    ):
        return {
            "status": "insufficient_evidence",
            "reason": "Test-definition identity cannot be established for custom execution versions.",
            "intermediateVersions": sequence_ids[1:-1],
        }

    fingerprint_pattern = re.compile(r"^[a-f0-9]{64}$")
    fingerprints_by_version: Dict[str, set] = {version_id: set() for version_id in sequence_ids}
    invalid_fingerprint_runs = []
    for run in run_docs:
        fingerprint = run.get("suiteFingerprint")
        if not isinstance(fingerprint, str) or not fingerprint_pattern.fullmatch(fingerprint):
            invalid_fingerprint_runs.append(str(run.get("_id")))
        else:
            fingerprints_by_version[run["versionId"]].add(fingerprint)
    if invalid_fingerprint_runs:
        return {
            "status": "insufficient_evidence",
            "reason": "Test-definition identity cannot be established because one or more persisted runs lack a valid suite fingerprint.",
            "runsMissingSuiteFingerprint": invalid_fingerprint_runs[:20],
        }
    versions_missing_fingerprint = [version_id for version_id in sequence_ids if not fingerprints_by_version[version_id]]
    if versions_missing_fingerprint:
        return {
            "status": "insufficient_evidence",
            "reason": "Test-definition identity cannot be established because one or more versions have no persisted suite fingerprint.",
            "versionsMissingSuiteFingerprint": versions_missing_fingerprint,
        }
    versions_with_inconsistent_fingerprint = [version_id for version_id, values in fingerprints_by_version.items() if len(values) != 1]
    if versions_with_inconsistent_fingerprint:
        return {
            "status": "insufficient_evidence",
            "reason": "Test-definition identity is inconsistent within one or more versions.",
            "versionsWithInconsistentSuiteFingerprint": versions_with_inconsistent_fingerprint,
        }
    fingerprint_by_version = {version_id: next(iter(values)) for version_id, values in fingerprints_by_version.items()}
    if len(set(fingerprint_by_version.values())) != 1:
        return {
            "status": "insufficient_evidence",
            "reason": "Test-definition identity changed across the selected version sequence.",
            "suiteFingerprintsByVersion": fingerprint_by_version,
        }

    outcome_map: Dict[str, Dict[str, Dict[str, int]]] = {version_id: {} for version_id in sequence_ids}
    for run in run_docs:
        version_id = run.get("versionId")
        case_id = run.get("caseId")
        if version_id not in outcome_map or case_id is None:
            continue
        outcome = outcome_map[version_id].setdefault(case_id, {"attempts": 0, "passes": 0, "failures": 0})
        outcome["attempts"] += 1
        if run.get("status") == "pass":
            outcome["passes"] += 1
        elif run.get("status") == "fail":
            outcome["failures"] += 1

    baseline_outcomes = outcome_map[baseline_version_id]
    candidate_outcomes = outcome_map[candidate_version_id]
    passing_cases = {
        case_id for case_id, outcome in baseline_outcomes.items()
        if outcome["attempts"] >= 2 and outcome["failures"] == 0
    }
    failing_cases = {
        case_id for case_id, outcome in candidate_outcomes.items()
        if outcome["attempts"] >= 2 and outcome["failures"] > outcome["passes"]
    }
    comparable_cases = sorted(passing_cases & failing_cases)
    if not comparable_cases:
        return {
            "status": "insufficient_evidence",
            "reason": "No test case has repeated passing outcomes at baseline and repeated majority failures at candidate with matching test-definition identity.",
            "intermediateVersions": sequence_ids[1:-1],
        }

    insufficient_versions = []
    for version_id in sequence_ids[1:]:
        if any(outcome_map[version_id].get(case_id, {"attempts": 0})["attempts"] < 2 for case_id in comparable_cases):
            insufficient_versions.append(version_id)
    if insufficient_versions:
        return {
            "status": "insufficient_evidence",
            "reason": "Comparable cases do not have at least two persisted runs in every version in the selected sequence.",
            "intermediateVersions": sequence_ids[1:-1],
            "versionsMissingRepeatedCases": insufficient_versions,
            "comparableCaseIds": comparable_cases,
        }

    earliest = None
    failing_at_earliest = []
    for version_id in sequence_ids[1:]:
        failures_here = [
            case_id for case_id in comparable_cases
            if outcome_map[version_id][case_id]["failures"] > outcome_map[version_id][case_id]["passes"]
        ]
        if failures_here:
            earliest = version_id
            failing_at_earliest = failures_here
            break

    if earliest is None:
        return {"status": "insufficient_evidence", "reason": "No repeated majority failure was observed after the passing baseline."}

    supporting_runs = [
        {
            "runId": str(run.get("_id")),
            "versionId": earliest,
            "caseId": run.get("caseId"),
            "attempt": run.get("attempt"),
            "status": run.get("status"),
            "startedAt": run.get("startedAt"),
        }
        for run in run_docs
        if run.get("versionId") == earliest
        and run.get("caseId") in failing_at_earliest
        and run.get("status") == "fail"
    ]
    return {
        "status": "observed",
        "orderingBasis": "version createdAt",
        "baselineVersionId": baseline_version_id,
        "candidateVersionId": candidate_version_id,
        "earliestObservedFailingVersionId": earliest,
        "suspectedRegressionWindow": {"after": baseline_version_id, "by": earliest},
        "intermediateVersions": sequence_ids[1:-1],
        "comparableCaseIds": comparable_cases,
        "failingCaseIds": failing_at_earliest,
        "supportingFailedRuns": supporting_runs,
        "reason": "Earliest version in creation-time order with repeated majority failures for cases that repeatedly passed at baseline. This is historical evidence, not replay or proof of causality.",
    }


def investigation_summary(
    db: Database,
    project_id: str,
    baseline_version_id: str,
    candidate_version_id: str,
    fix_version_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Connect stored version changes, candidate failures, findings, and verification.

    All reads are scoped to the requested project. This function does not run
    diagnosis, create findings, or modify persisted records.
    """
    baseline_doc = _find_project_version(db, project_id, baseline_version_id)
    candidate_doc = _find_project_version(db, project_id, candidate_version_id)
    if baseline_doc is None or candidate_doc is None:
        raise ValueError("Baseline or candidate version was not found in this project.")
    fix_doc = None
    if fix_version_id:
        fix_doc = _find_project_version(db, project_id, fix_version_id)
        if fix_doc is None:
            raise ValueError("Fix version was not found in this project.")

    comparison = compare_versions(
        db,
        project_id,
        str(baseline_doc.get("_id") or baseline_version_id),
        str(candidate_doc.get("_id") or candidate_version_id),
    )
    failed_runs_query = {
            "projectId": project_id,
            "versionId": candidate_version_id,
            "status": "fail",
        }
    failed_runs_total = db["runs"].count_documents(failed_runs_query)
    failed_runs = list(db["runs"].find(failed_runs_query).sort([("recordedAt", -1), ("startedAt", -1)]).limit(100))
    failed_runs_truncated = failed_runs_total > len(failed_runs)
    failed_by_id = {str(run.get("_id")): run for run in failed_runs}
    # Fetch only identifiers for all matching failed runs so the error-event
    # total and limited page cover the same full, project-scoped run cohort.
    all_failed_ids = [str(run.get("_id")) for run in db["runs"].find(failed_runs_query, {"_id": 1})]

    error_events = []
    error_events_total = 0
    if all_failed_ids:
        error_events_query = {
            "projectId": project_id,
            "versionId": candidate_version_id,
            "runId": {"$in": all_failed_ids},
            "type": "error",
        }
        error_events_total = db["events"].count_documents(error_events_query)
        error_events = list(
            db["events"].find(error_events_query).sort("ts", 1).limit(500)
        )
    error_events_truncated = error_events_total > len(error_events)

    run_by_id = {str(run.get("_id")): run for run in failed_runs}
    errors_by_run: Dict[str, List[Dict[str, Any]]] = {}
    event_summaries = []
    fingerprint_groups: Dict[str, Dict[str, Any]] = {}
    for event in error_events:
        run_id = str(event.get("runId") or "")
        run = run_by_id.get(run_id, {})
        payload = bounded_payload(event.get("payload") or {})
        raw_pattern = payload.get("pattern") or payload.get("errorType") or "other"
        raw_message = payload.get("message")
        summary = {
            "eventId": event.get("eventId"),
            "runId": run_id,
            "caseId": run.get("caseId"),
            "ts": event.get("ts"),
            "pattern": str(raw_pattern),
            "fingerprint": str(payload.get("fingerprint")) if payload.get("fingerprint") else None,
            "message": str(raw_message) if raw_message else "No error message was stored.",
        }
        errors_by_run.setdefault(run_id, []).append(summary)
        event_summaries.append(summary)
        fingerprint = summary["fingerprint"] or "unfingerprinted"
        group = fingerprint_groups.setdefault(fingerprint, {
            "fingerprint": fingerprint,
            "pattern": summary["pattern"],
            "message": summary["message"],
            "eventCount": 0,
            "caseIds": set(),
        })
        group["eventCount"] += 1
        if summary["caseId"]:
            group["caseIds"].add(summary["caseId"])

    run_summaries = []
    for run in failed_runs:
        run_id = str(run.get("_id"))
        run_summaries.append({
            "runId": run_id,
            "caseId": run.get("caseId"),
            "attempt": run.get("attempt"),
            "startedAt": run.get("startedAt"),
            "recordedAt": run.get("recordedAt"),
            "failedChecks": run.get("failedChecks") or [],
            "errorEvents": errors_by_run.get(run_id, []),
        })

    findings_query = {
            "projectId": project_id,
            "versionId": candidate_version_id,
            "baselineVersionId": baseline_version_id,
        }
    findings_total = db["findings"].count_documents(findings_query)
    findings = list(db["findings"].find(findings_query).sort("createdAt", -1).limit(50))
    events_by_id = {event.get("eventId"): event for event in event_summaries if event.get("eventId")}
    finding_summaries = []
    for finding in findings:
        evidence_refs = finding.get("evidenceRefs") or []
        finding_summaries.append({
            "suspectedComponent": finding.get("suspectedComponent"),
            "confidence": finding.get("confidence"),
            "score": finding.get("score"),
            "status": finding.get("status"),
            "reason": finding.get("reason") or "No diagnosis reason was stored.",
            "evidenceRefs": evidence_refs,
            "supportingEvents": [events_by_id[event_id] for event_id in evidence_refs if event_id in events_by_id],
        })

    verification_query: Dict[str, Any] = {
        "projectId": project_id,
        "badVersionId": candidate_version_id,
        "baselineVersionId": baseline_version_id,
    }
    if fix_version_id:
        verification_query["fixVersionId"] = fix_version_id
    verifications_total = db["verifications"].count_documents(verification_query)
    verifications = list(db["verifications"].find(verification_query).sort("createdAt", -1).limit(20))
    verification_summaries = [{
        "verificationId": item.get("_id"),
        "badVersionId": item.get("badVersionId"),
        "fixVersionId": item.get("fixVersionId"),
        "baselineVersionId": item.get("baselineVersionId"),
        "result": item.get("result") or item.get("status"),
        "reason": item.get("reason") or "No verification explanation was stored.",
        "createdAt": item.get("createdAt"),
        "metrics": item.get("metrics") or {},
    } for item in verifications]

    fingerprints = []
    for group in fingerprint_groups.values():
        fingerprints.append({**group, "caseIds": sorted(group["caseIds"])})

    return {
        "projectId": project_id,
        "baseline": _version_summary(baseline_doc),
        "candidate": _version_summary(candidate_doc),
        "fix": _version_summary(fix_doc) if fix_doc else None,
        "versionChanges": {
            "changedComponents": comparison["changedComponents"],
            "unchangedComponents": comparison["unchangedComponents"],
            "toolDiff": comparison["toolDiff"],
        },
        "fingerprints": sorted(fingerprints, key=lambda item: (-item["eventCount"], item["fingerprint"])),
        "failedRuns": run_summaries,
        "supportingErrorEvents": event_summaries,
        "suspectedCauses": finding_summaries,
        "fixVerifications": verification_summaries,
        "evidenceCounts": {
            "failedRuns": {"total": failed_runs_total, "returned": len(run_summaries), "truncated": failed_runs_truncated},
            "supportingErrorEvents": {"total": error_events_total, "returned": len(event_summaries), "truncated": error_events_truncated},
            "suspectedCauses": {"total": findings_total, "returned": len(finding_summaries), "truncated": findings_total > len(finding_summaries)},
            "fixVerifications": {"total": verifications_total, "returned": len(verification_summaries), "truncated": verifications_total > len(verification_summaries)},
        },
        "regressionIsolation": _historical_regression_window(
            db, project_id, baseline_version_id, candidate_version_id
        ),
    }
