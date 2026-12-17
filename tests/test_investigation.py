"""Read-only tests for persisted investigation evidence summaries."""

from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
from types import SimpleNamespace

import pytest

from backend.app.analysis.compare import compute_manifest_hashes
from backend.app.analysis.investigation import investigation_summary

if importlib.util.find_spec("multipart") is not None:
    from fastapi.testclient import TestClient
    from backend.app.main import app
else:
    TestClient = None
    app = None


class Cursor:
    def __init__(self, docs):
        self.docs = list(docs)

    def sort(self, key, direction=1):
        keys = key if isinstance(key, list) else [(key, direction)]
        for field, order in reversed(keys):
            self.docs.sort(key=lambda item: item.get(field) or datetime.min.replace(tzinfo=timezone.utc), reverse=order < 0)
        return self

    def limit(self, count):
        self.docs = self.docs[:count]
        return self

    def __iter__(self):
        return iter(self.docs)


class Collection:
    def __init__(self, docs):
        self.docs = docs

    def find_one(self, query):
        return next((doc for doc in self.docs if matches(doc, query)), None)

    def find(self, query, projection=None):
        return Cursor([doc for doc in self.docs if matches(doc, query)])

    def count_documents(self, query):
        return sum(1 for doc in self.docs if matches(doc, query))


class FakeDb:
    def __init__(self, collections):
        self.collections = {name: Collection(docs) for name, docs in collections.items()}

    def __getitem__(self, name):
        return self.collections.setdefault(name, Collection([]))


def matches(document, query):
    for key, value in query.items():
        if key == "$or":
            if not any(matches(document, clause) for clause in value):
                return False
        elif isinstance(value, dict) and "$in" in value:
            if document.get(key) not in value["$in"]:
                return False
        elif document.get(key) != value:
            return False
    return True


def version(version_id, project_id, code_marker, created_at, source="builtin"):
    components = {"prompt": "", "tools": [], "model": {}, "retrieval": {}, "code": {"marker": code_marker}}
    manifest = compute_manifest_hashes(components)
    return {
        "_id": version_id,
        "versionId": version_id,
        "projectId": project_id,
        "createdAt": created_at,
        "label": version_id,
        "components": components,
        "hashes": manifest["hashes"],
        "manifestHash": manifest["manifestHash"],
        "source": source,
    }


def test_investigation_summary_links_scoped_runs_events_findings_and_verification():
    now = datetime.now(timezone.utc)
    project = "investigation-project"
    docs = {
        "versions": [
            version("A", project, "before", now),
            version("intermediate", project, "between", now + timedelta(seconds=1)),
            version("B", project, "after", now + timedelta(seconds=2)),
            version("C", project, "fixed", now + timedelta(seconds=3)),
            version("B", "other-project", "other", now),
        ],
        "runs": [
            {"_id": "run-a1", "projectId": project, "versionId": "A", "caseId": "case-1", "attempt": 1, "status": "pass", "startedAt": now, "suiteFingerprint": "a" * 64},
            {"_id": "run-a2", "projectId": project, "versionId": "A", "caseId": "case-1", "attempt": 2, "status": "pass", "startedAt": now, "suiteFingerprint": "a" * 64},
            {"_id": "run-mid1", "projectId": project, "versionId": "intermediate", "caseId": "case-1", "attempt": 1, "status": "pass", "startedAt": now, "suiteFingerprint": "a" * 64},
            {"_id": "run-mid2", "projectId": project, "versionId": "intermediate", "caseId": "case-1", "attempt": 2, "status": "pass", "startedAt": now, "suiteFingerprint": "a" * 64},
            {"_id": "run-bad", "projectId": project, "versionId": "B", "caseId": "case-1", "attempt": 1, "status": "fail", "startedAt": now, "suiteFingerprint": "a" * 64},
            {"_id": "run-bad-2", "projectId": project, "versionId": "B", "caseId": "case-1", "attempt": 2, "status": "fail", "startedAt": now, "suiteFingerprint": "a" * 64},
            {"_id": "other-run", "projectId": "other-project", "versionId": "B", "caseId": "case-1", "attempt": 1, "status": "fail", "startedAt": now},
        ],
        "events": [
            {"eventId": "event-bad", "projectId": project, "versionId": "B", "runId": "run-bad", "type": "error", "ts": now, "payload": {"pattern": "output_mismatch", "fingerprint": "fp-bad", "message": "Stored mismatch"}},
            {"eventId": "other-event", "projectId": "other-project", "versionId": "B", "runId": "other-run", "type": "error", "ts": now, "payload": {"fingerprint": "fp-other"}},
        ],
        "findings": [
            {"projectId": project, "versionId": "B", "baselineVersionId": "A", "suspectedComponent": "code", "confidence": "medium", "status": "open", "reason": "Code changed alongside the mismatch.", "evidenceRefs": ["event-bad", "missing-event"]},
        ],
        "verifications": [
            {"_id": "verification-1", "projectId": project, "badVersionId": "B", "fixVersionId": "C", "baselineVersionId": "A", "result": "resolved", "reason": "Stored verification passed.", "createdAt": now},
            {"_id": "unrelated-verification", "projectId": project, "badVersionId": "X", "fixVersionId": "C", "baselineVersionId": "A", "result": "remains"},
        ],
    }

    summary = investigation_summary(FakeDb(docs), project, "A", "B", "C")

    assert summary["versionChanges"]["changedComponents"] == ["code"]
    assert summary["fingerprints"][0]["fingerprint"] == "fp-bad"
    assert summary["failedRuns"][0]["runId"] == "run-bad"
    assert summary["failedRuns"][0]["errorEvents"][0]["eventId"] == "event-bad"
    assert summary["suspectedCauses"][0]["supportingEvents"] == summary["supportingErrorEvents"]
    assert [item["verificationId"] for item in summary["fixVerifications"]] == ["verification-1"]
    assert summary["regressionIsolation"]["status"] == "observed"
    assert summary["regressionIsolation"]["earliestObservedFailingVersionId"] == "B"
    assert summary["regressionIsolation"]["intermediateVersions"] == ["intermediate"]
    assert "other-run" not in repr(summary)


def test_investigation_summary_rejects_cross_project_versions():
    db = FakeDb({"versions": [version("A", "project-one", "a", datetime.now(timezone.utc))]})

    with pytest.raises(ValueError, match="not found in this project"):
        investigation_summary(db, "project-two", "A", "B")


def test_historical_isolation_requires_unique_version_order():
    now = datetime.now(timezone.utc)
    project = "tied-version-times"
    db = FakeDb({"versions": [
        version("A", project, "before", now),
        version("B", project, "after", now),
    ]})

    summary = investigation_summary(db, project, "A", "B")

    assert summary["regressionIsolation"]["status"] == "insufficient_evidence"
    assert "unique order" in summary["regressionIsolation"]["reason"]


def _identity_summary(suite_fingerprints):
    now = datetime.now(timezone.utc)
    project = "suite-identity"
    versions = [version("A", project, "a", now), version("M", project, "m", now + timedelta(seconds=1)), version("B", project, "b", now + timedelta(seconds=2))]
    runs = []
    for version_id, status in (("A", "pass"), ("M", "pass"), ("B", "fail")):
        for attempt in (1, 2):
            item = {"_id": f"{version_id}-{attempt}", "projectId": project, "versionId": version_id, "caseId": "reused-case-id", "attempt": attempt, "status": status, "startedAt": now}
            fingerprint = suite_fingerprints.get((version_id, attempt), suite_fingerprints.get(version_id))
            if fingerprint is not None:
                item["suiteFingerprint"] = hashlib.sha256(fingerprint.encode()).hexdigest()
            runs.append(item)
    return investigation_summary(FakeDb({"versions": versions, "runs": runs}), project, "A", "B")["regressionIsolation"]


def test_historical_isolation_accepts_matching_suite_fingerprint():
    result = _identity_summary({"A": "suite-v1", "M": "suite-v1", "B": "suite-v1"})
    assert result["status"] == "observed"
    assert result["earliestObservedFailingVersionId"] == "B"


def test_historical_isolation_rejects_changed_suite_definition_for_reused_case_id():
    result = _identity_summary({"A": "suite-v1", "M": "suite-v2", "B": "suite-v2"})
    assert result["status"] == "insufficient_evidence"
    assert "identity changed" in result["reason"]


def test_historical_isolation_rejects_missing_suite_fingerprint():
    result = _identity_summary({"A": "suite-v1", "M": None, "B": "suite-v1"})
    assert result["status"] == "insufficient_evidence"
    assert "identity cannot be established" in result["reason"]


def test_historical_isolation_rejects_inconsistent_fingerprints_within_a_version():
    result = _identity_summary({"A": "suite-v1", ("A", 2): "suite-v2", "M": "suite-v1", "B": "suite-v1"})
    assert result["status"] == "insufficient_evidence"
    assert "inconsistent" in result["reason"]


def test_historical_isolation_rejects_custom_suite_version_as_test_identity():
    now = datetime.now(timezone.utc)
    project = "custom-suite-identity"
    versions = [version("A", project, "a", now), version("C", project, "c", now + timedelta(seconds=1), source="custom_execution"), version("B", project, "b", now + timedelta(seconds=2))]
    runs = [{"_id": f"{version_id}-{attempt}", "projectId": project, "versionId": version_id, "caseId": "reused-case-id", "attempt": attempt, "status": status, "startedAt": now, "suiteVersion": "custom-execution-v1"}
        for version_id, status in (("A", "pass"), ("C", "pass"), ("B", "fail")) for attempt in (1, 2)]
    result = investigation_summary(FakeDb({"versions": versions, "runs": runs}), project, "A", "B")["regressionIsolation"]
    assert result["status"] == "insufficient_evidence"
    assert "custom execution" in result["reason"]


def _evidence_limit_db(size):
    now = datetime.now(timezone.utc)
    project = "evidence-limits"
    versions = [version("A", project, "a", now), version("B", project, "b", now + timedelta(seconds=1)), version("C", project, "c", now + timedelta(seconds=2))]
    runs = [{"_id": f"run-{i}", "projectId": project, "versionId": "B", "caseId": "case", "attempt": i + 1, "status": "fail", "startedAt": now, "recordedAt": now} for i in range(size["runs"])]
    relevant_run_count = min(size["runs"], 100)
    events = [{"eventId": f"event-{i}", "projectId": project, "versionId": "B", "runId": f"run-{i % max(1, relevant_run_count)}", "type": "error", "ts": now, "payload": {"message": "failure"}} for i in range(size["events"])]
    findings = [{"_id": f"finding-{i}", "projectId": project, "versionId": "B", "baselineVersionId": "A", "createdAt": now} for i in range(size["findings"])]
    verifications = [{"_id": f"verification-{i}", "projectId": project, "badVersionId": "B", "fixVersionId": "C", "baselineVersionId": "A", "createdAt": now} for i in range(size["verifications"])]
    return FakeDb({"versions": versions, "runs": runs, "events": events, "findings": findings, "verifications": verifications})


@pytest.mark.parametrize("count, run_truncated", [(100, False), (101, True)])
@pytest.mark.parametrize("event_count, event_truncated", [(500, False), (501, True)])
def test_investigation_reports_run_and_event_limit_totals(count, run_truncated, event_count, event_truncated):
    summary = investigation_summary(_evidence_limit_db({"runs": count, "events": event_count, "findings": 50, "verifications": 20}), "evidence-limits", "A", "B", "C")
    run_counts = summary["evidenceCounts"]["failedRuns"]
    event_counts = summary["evidenceCounts"]["supportingErrorEvents"]
    assert run_counts == {"total": count, "returned": min(count, 100), "truncated": run_truncated}
    assert event_counts == {"total": event_count, "returned": min(event_count, 500), "truncated": event_truncated}


@pytest.mark.parametrize("category, limit", [("findings", 50), ("verifications", 20)])
@pytest.mark.parametrize("extra, expected_truncated", [(0, False), (1, True)])
def test_investigation_reports_exact_and_over_limit_counts(category, limit, extra, expected_truncated):
    sizes = {"runs": 0, "events": 0, "findings": 0, "verifications": 0}
    sizes[category] = limit + extra
    summary = investigation_summary(_evidence_limit_db(sizes), "evidence-limits", "A", "B", "C")
    key = "suspectedCauses" if category == "findings" else "fixVerifications"
    counts = summary["evidenceCounts"][key]
    assert counts == {"total": limit + extra, "returned": limit, "truncated": expected_truncated}


@pytest.mark.skipif(app is None, reason="python-multipart is required to import the API")
def test_investigation_endpoint_returns_read_only_scoped_summary(monkeypatch):
    from backend.app import main

    now = datetime.now(timezone.utc)
    project = "api-project"
    db = FakeDb({"versions": [
        version("A", project, "before", now),
        version("B", project, "after", now + timedelta(seconds=1)),
    ]})
    client = SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(main, "get_client", lambda: client)
    monkeypatch.setattr(main, "get_db", lambda _client: db)

    response = TestClient(app).get(
        f"/api/projects/{project}/investigation",
        params={"baseline_version_id": "A", "candidate_version_id": "B"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["projectId"] == project
    assert body["baseline"]["versionId"] == "A"
    assert body["candidate"]["versionId"] == "B"
    assert body["regressionIsolation"]["status"] == "insufficient_evidence"
    assert body["failedRuns"] == []
