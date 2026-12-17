"""Tests for custom run schema validation and attempt-index safety."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from pymongo.errors import PyMongoError

from backend.app.analysis.custom_execution import custom_snapshot, next_custom_attempt
from backend.app.analysis.event_store import insert_events_safe
from backend.app.db import ensure_unique_run_attempt_index


def test_unique_attempt_index_refuses_existing_duplicates_without_mutation():
    """Legacy duplicate attempts block unique-index creation without deleting data."""
    class Runs:
        index_created = False

        def aggregate(self, pipeline):
            return [{"_id": {"projectId": "p", "versionId": "v", "caseId": "c", "attempt": 1}, "count": 2}]

        def create_index(self, *args, **kwargs):
            self.index_created = True

    class Db:
        def __init__(self):
            self.runs = Runs()

        def __getitem__(self, name):
            assert name == "runs"
            return self.runs

    db = Db()
    with pytest.raises(RuntimeError, match="existing runs contain duplicate"):
        ensure_unique_run_attempt_index(db)
    assert db.runs.index_created is False


def test_custom_version_and_run_documents_follow_mongodb_validators(test_db, tmp_path):
    """Custom version/run/event documents pass validators and invalid run status is rejected."""
    source_dir = tmp_path / "custom"
    source_dir.mkdir()
    (source_dir / "main.py").write_text("print('valid')")
    snapshot = custom_snapshot("validator-project", source_dir)
    now = datetime.now(timezone.utc)
    version_doc = {
        "_id": snapshot["versionId"],
        "projectId": "validator-project",
        "versionId": snapshot["versionId"],
        "label": "custom test",
        "createdAt": now,
        "components": snapshot["components"],
        "hashes": snapshot["hashes"],
        "manifestHash": snapshot["manifestHash"],
    }
    test_db["versions"].insert_one(version_doc)
    test_db["runs"].insert_one({
        "_id": "valid-run",
        "runId": "valid-run",
        "projectId": "validator-project",
        "versionId": snapshot["versionId"],
        "caseId": "case-1",
        "attempt": 1,
        "status": "pass",
        "failedChecks": [],
        "latencyMs": 1,
        "startedAt": now,
        "recordedAt": now,
        "evaluationId": "evaluation-1",
    })
    event_result = insert_events_safe(test_db, [{
        "runId": "valid-run",
        "projectId": "validator-project",
        "versionId": snapshot["versionId"],
        "seq": 1,
        "type": "user_input",
        "ts": now,
        "payload": {"input": {"question": "hello"}},
    }])
    assert event_result == {"inserted": 1, "duplicates": 0, "rejected": []}

    with pytest.raises(PyMongoError) as raised:
        test_db["runs"].insert_one({
            "_id": "invalid-run",
            "projectId": "validator-project",
            "versionId": snapshot["versionId"],
            "caseId": "case-invalid",
            "attempt": 1,
            "status": "unknown",
            "latencyMs": 1,
            "startedAt": now,
        })
    assert getattr(raised.value, "code", None) == 121
    assert test_db["runs"].list_indexes().next()["name"] == "_id_"
    index = next(
        item for item in test_db["runs"].list_indexes()
        if item["name"] == "idx_runs_unique_project_version_case_attempt"
    )
    assert index["unique"] is True


def test_attempt_counter_recovers_from_highest_existing_run(test_db):
    """A missing counter resumes after the highest persisted attempt."""
    now = datetime.now(timezone.utc)
    test_db["runs"].insert_one({
        "_id": "legacy-run",
        "projectId": "counter-project",
        "versionId": "custom-counter",
        "caseId": "case-1",
        "attempt": 7,
        "status": "pass",
        "latencyMs": 1,
        "startedAt": now,
    })

    assert next_custom_attempt(test_db, "counter-project", "custom-counter", "case-1") == 8
    assert next_custom_attempt(test_db, "counter-project", "custom-counter", "case-1") == 9


def test_attempt_counter_concurrent_first_use_returns_unique_numbers(test_db):
    """Concurrent first-use counter updates reserve distinct, consecutive attempts."""
    count = 16
    with ThreadPoolExecutor(max_workers=8) as pool:
        attempts = list(pool.map(
            lambda _: next_custom_attempt(test_db, "concurrent-project", "custom-v1", "case-1"),
            range(count),
        ))

    assert sorted(attempts) == list(range(1, count + 1))
    assert len(set(attempts)) == count
