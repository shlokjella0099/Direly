"""Unit tests for custom execution snapshot identity and evidence safety."""

from pathlib import Path
from unittest.mock import MagicMock
import importlib.util
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.analysis.custom_execution import (
    MAX_EVENT_PAYLOAD_BYTES,
    bounded_payload,
    custom_snapshot,
    execution_error_type,
    mismatch_signature,
    resolve_custom_version,
    text_diagnostic,
)
from backend.app.analysis.patterns import classify_error, fingerprint_error
from backend.app.analysis.compare import compute_manifest_hashes
from backend.app.analysis.culprit import find_suspects, pattern_matches_component
from backend.app.analysis.event_store import insert_events_safe

if importlib.util.find_spec("multipart") is not None:
    from fastapi.testclient import TestClient
    from backend.app.main import app
else:
    TestClient = None
    app = None


def write_project(path: Path, files: dict[str, bytes]) -> Path:
    """Write fixture project files and return their directory."""
    path.mkdir()
    for filename, content in files.items():
        (path / filename).write_bytes(content)
    return path


def test_custom_snapshot_is_stable_sorted_and_project_scoped(tmp_path):
    """Identical files have stable IDs regardless of ordering or project root."""
    first = write_project(tmp_path / "first", {"main.py": b"print(1)", "helper.py": b"x=1"})
    second = write_project(tmp_path / "second", {"helper.py": b"x=1", "main.py": b"print(1)"})

    a = custom_snapshot("project-one", first)
    b = custom_snapshot("project-one", second)
    other_project = custom_snapshot("project-two", second)

    assert a["versionId"] == b["versionId"]
    assert a["components"] == b["components"]
    assert set(a["components"]["code"]["files"]) == {"helper.py", "main.py"}
    assert all(len(value) == 64 for value in a["components"]["code"]["files"].values())
    assert a["versionId"] != other_project["versionId"]


def test_changed_file_contents_change_snapshot_id(tmp_path):
    """A staged source change produces a distinct manifest and custom version ID."""
    original = write_project(tmp_path / "original", {"main.py": b"print(1)"})
    changed = write_project(tmp_path / "changed", {"main.py": b"print(2)"})

    assert custom_snapshot("project-one", original)["versionId"] != custom_snapshot(
        "project-one", changed
    )["versionId"]


def test_custom_version_reuses_existing_snapshot(tmp_path):
    """The same snapshot reuses its existing project version document."""
    staged = write_project(tmp_path / "project", {"main.py": b"print(1)"})
    snapshot = custom_snapshot("project-one", staged)
    db = MagicMock()
    db["versions"].find_one.return_value = {"_id": snapshot["versionId"]}

    result = resolve_custom_version(db, "project-one", staged)

    assert result["persisted"] is True
    assert result["created"] is False
    assert result["versionId"] == snapshot["versionId"]
    db["versions"].insert_one.assert_not_called()


def test_custom_version_stores_fingerprints_not_source(tmp_path):
    """New versions store required manifest fields and file hashes only."""
    source = b"print('private source')"
    staged = write_project(tmp_path / "project", {"main.py": source})
    db = MagicMock()
    db["versions"].find_one.return_value = None

    result = resolve_custom_version(db, "project-one", staged)
    stored = db["versions"].insert_one.call_args.args[0]

    assert result["persisted"] is True
    assert result["created"] is True
    assert {"_id", "projectId", "components", "hashes", "manifestHash", "createdAt"} <= stored.keys()
    assert stored["components"]["code"]["files"]["main.py"] != source.decode()
    assert source.decode() not in repr(stored)


def test_evidence_values_redact_secret_fields_and_bound_strings():
    """Evidence sanitization redacts secret-like keys and clips long values."""
    safe = bounded_payload({"api_key": "do-not-store", "message": "x" * 20_000})

    assert safe["api_key"] == "[redacted]"
    assert len(safe["message"]) == 2000
    assert "do-not-store" not in repr(safe)

    oversized = bounded_payload({f"field-{index}": "x" * 2000 for index in range(50)})
    assert oversized["truncated"] is True
    import json
    assert len(json.dumps(oversized, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) <= MAX_EVENT_PAYLOAD_BYTES


def test_secret_redaction_covers_authorization_json_and_environment_formats():
    """Raw string and dictionary evidence redact common credential encodings."""
    secrets = [
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.secret.signature",
        "Authorization: Basic dXNlcjpwYXNzd29yZA==",
        '{"api_key":"sk-live-very-secret","access_token":"access-value"}',
        r'{"password":"escaped-json-secret"}',
        "OPENAI_API_KEY=sk-test-secret MONGODB_URI=mongodb+srv://u:pass@host",
        'MY_PASSWORD="two word secret"',
        "https://user:password@example.test/path",
    ]
    stored = repr(bounded_payload({"stdout": "\n".join(secrets), "nested": {
        "client_secret": "private-value",
        "AWS_ACCESS_KEY_ID": "AKIA-PRIVATE",
        "password": "passphrase",
    }}))

    for secret in (
        "eyJhbGciOiJIUzI1NiJ9.secret.signature",
        "dXNlcjpwYXNzd29yZA==",
        "sk-live-very-secret",
        "escaped-json-secret",
        "access-value",
        "sk-test-secret",
        "mongodb+srv://u:pass@host",
        "user:password@",
        "private-value",
        "AKIA-PRIVATE",
        "passphrase",
        "two word secret",
    ):
        assert secret not in stored

    diagnostic = text_diagnostic("Authorization: Bearer never-store-this")
    assert "never-store-this" not in repr(diagnostic)
    assert diagnostic["byteLength"] > 0 and diagnostic["sha256"]


@pytest.mark.parametrize(
    "evidence",
    [
        "mongodb://direct-user:direct-password@db.example.test/app",
        "mongodb+srv://srv-user:srv-password@cluster.example.test/app",
        '{"database":"mongodb://json-user:json-password@db.example.test/app"}',
        r'{\"database\":\"mongodb+srv://escaped-user:escaped-password@cluster.example.test/app\"}',
        r'prefix {\"database\":\"mongodb://embedded-user:embedded-password@db.example.test/app\"} suffix',
        {
            "nested": [
                {"connection": "mongodb+srv://nested-user:nested-password@cluster.example.test/app"}
            ]
        },
    ],
    ids=["direct-mongodb", "direct-mongodb-srv", "json", "escaped-json", "embedded-escaped-json", "nested-json"],
)
def test_redacts_mongodb_uri_credentials_in_text_and_nested_values(evidence):
    """MongoDB URI credentials are removed in direct, serialized, and nested evidence."""
    stored = repr(bounded_payload({"evidence": evidence}))

    for secret in (
        "direct-user", "direct-password",
        "srv-user", "srv-password",
        "json-user", "json-password",
        "escaped-user", "escaped-password",
        "embedded-user", "embedded-password",
        "nested-user", "nested-password",
    ):
        assert secret not in stored

    assert "mongodb://[redacted]@db.example.test/app" in stored or "mongodb://" not in stored
    assert "mongodb+srv://[redacted]@cluster.example.test/app" in stored or "mongodb+srv://" not in stored


@pytest.mark.parametrize(
    ("evidence", "username", "password"),
    [
        (r"mongodb:\/\/slash-user:slash-password@db.example.test/app", "slash-user", "slash-password"),
        (r"mongodb+srv:\/\/srv-user:srv-password@cluster.example.test/app", "srv-user", "srv-password"),
        (
            r'{"database":"mongodb:\/\/json-user:json-password@db.example.test/app"}',
            "json-user", "json-password",
        ),
        (
            r'{\"database\":\"mongodb:\/\/serialized-user:serialized-password@db.example.test/app\"}',
            "serialized-user", "serialized-password",
        ),
        (
            r'prefix {"database":"mongodb+srv:\/\/embedded-user:embedded-password@cluster.example.test/app"} suffix',
            "embedded-user", "embedded-password",
        ),
        (
            r"RuntimeError: connection failed for mongodb:\/\/exception-user:exception-password@db.example.test/app",
            "exception-user", "exception-password",
        ),
        (
            "mongodb://encoded%40user:encoded%3Apassword@db.example.test/app",
            "encoded%40user", "encoded%3Apassword",
        ),
    ],
    ids=["escaped-mongodb", "escaped-mongodb-srv", "escaped-json", "escaped-serialized-json", "embedded-json", "exception-text", "percent-encoded"],
)
def test_redacts_escaped_slash_mongodb_credentials(evidence, username, password):
    """Escaped-slash MongoDB URIs never retain their original userinfo."""
    stored = repr(bounded_payload({"evidence": evidence}))

    assert username not in stored
    assert password not in stored


def test_payload_cap_counts_complete_utf8_serialization():
    """Wrapper fields and multibyte text remain below the byte cap and valid JSON."""
    import json

    payload = bounded_payload({
        "stdout": "🔥" * 3000,
        "stderr": "雪" * 3000,
        "output": {"nearLimit": "ñ" * 2000},
        "nested": [{"details": ["x" * 1000] * 50} for _ in range(50)],
    })
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    assert len(encoded.encode("utf-8")) <= MAX_EVENT_PAYLOAD_BYTES
    assert json.loads(encoded) == payload


def test_mismatch_signatures_and_timeout_classification():
    """Distinct bounded mismatches fingerprint separately and executor timeouts classify."""
    first = mismatch_signature({"answer": 1}, {"answer": 2})
    second = mismatch_signature({"answer": 1}, {"answer": 3})
    assert first != second
    assert fingerprint_error({"payload": {"errorType": "output_mismatch", "message": f"Output mismatch (signature: {first})."}}) != fingerprint_error(
        {"payload": {"errorType": "output_mismatch", "message": f"Output mismatch (signature: {second})."}}
    )
    assert execution_error_type("Project execution exceeded the 10-second limit.") == "timeout"
    assert classify_error({"payload": {"errorType": "timeout", "message": "executor error"}})["pattern"] == "timeout"
    assert classify_error({"payload": {"errorType": "output_mismatch", "message": "Output mismatch"}})["pattern"] == "output_mismatch"
    assert pattern_matches_component("output_mismatch", None, "code", {}) is True
    assert pattern_matches_component("output_mismatch", None, "model", {}) is False


def test_custom_mismatch_evidence_supports_code_suspect_diagnosis(test_db):
    """Repeated output mismatch evidence correlates with changed code without claiming proof."""
    now = datetime.now(timezone.utc)
    project_id = "custom-diagnosis-project"
    base_components = {"prompt": "", "tools": [], "model": {}, "retrieval": {}, "code": {"files": {"main.py": "before"}}}
    candidate_components = {"prompt": "", "tools": [], "model": {}, "retrieval": {}, "code": {"files": {"main.py": "after"}}}
    for index, (version_id, components) in enumerate((("A", base_components), ("B", candidate_components))):
        hashes = compute_manifest_hashes(components)
        test_db["versions"].insert_one({
            "_id": version_id,
            "projectId": project_id,
            "createdAt": now + timedelta(days=index),
            "components": components,
            "hashes": hashes["hashes"],
            "manifestHash": hashes["manifestHash"],
        })

    for attempt in range(1, 11):
        test_db["runs"].insert_one({
            "_id": f"custom-base-{attempt}",
            "projectId": project_id,
            "versionId": "A",
            "caseId": f"case-{attempt}",
            "attempt": attempt,
            "status": "pass",
            "latencyMs": 1,
            "startedAt": now,
        })
        run_id = f"custom-candidate-{attempt}"
        test_db["runs"].insert_one({
            "_id": run_id,
            "projectId": project_id,
            "versionId": "B",
            "caseId": f"case-{attempt}",
            "attempt": attempt,
            "status": "fail",
            "failedChecks": ["output_mismatch"],
            "latencyMs": 1,
            "startedAt": now,
        })
        expected = {"answer": attempt}
        actual = {"answer": attempt + 1}
        signature = mismatch_signature(expected, actual)
        result = insert_events_safe(test_db, [{
            "runId": run_id,
            "projectId": project_id,
            "versionId": "B",
            "seq": 1,
            "type": "error",
            "ts": now,
            "payload": {
                "errorType": "output_mismatch",
                "message": f"Output mismatch (signature: {signature}).",
                "expected": expected,
                "actual": actual,
            },
        }])
        assert result["rejected"] == []

    diagnosis = find_suspects(test_db, project_id, "A", "B", min_runs=10, save=False)

    assert diagnosis["status"] == "diagnosed"
    assert diagnosis["suspects"][0]["component"] == "code"
    assert diagnosis["suspects"][0]["matchingFailedRuns"] == 10
    assert diagnosis["limits"] == "Likely cause from historical evidence, not proof."


@pytest.mark.skipif(app is None, reason="python-multipart is required to import the execution API")
def test_custom_execute_persists_runs_events_and_increments_attempts(tmp_path, monkeypatch):
    """Custom API execution persists versioned runs and structured evidence."""
    from backend.app import main

    class Collection:
        def __init__(self, name):
            self.name = name
            self.docs = []
            self.versions = {}
            self.counters = {}

        def find_one(self, query, *args, **kwargs):
            if self.name == "projects":
                return {"_id": "custom-project"}
            if self.name == "versions":
                return self.versions.get(query.get("_id"))
            return None

        def find(self, query):
            cases = [
                {"_id": "case-pass", "name": "pass", "input": {"mode": "pass"}, "expectedOutput": {"ok": True}},
                {"_id": "case-fail", "name": "mismatch", "input": {"mode": "fail"}, "expectedOutput": {"ok": False}},
                {"_id": "case-exception", "name": "executor error", "input": {"mode": "raise"}, "expectedOutput": {"ok": True}},
            ]
            requested = query.get("_id", {}).get("$in", [])
            return [case for case in cases if case["_id"] in requested]

        def insert_one(self, doc):
            self.docs.append(doc)
            if self.name == "versions":
                self.versions[doc["_id"]] = doc

        def insert_many(self, docs, ordered=False):
            self.docs.extend(docs)
            return SimpleNamespace(inserted_ids=[doc["eventId"] for doc in docs])

        def find_one_and_update(self, query, update, **kwargs):
            counter_id = query["_id"]
            self.counters[counter_id] = self.counters.get(counter_id, 0) + 1
            return {"attempt": self.counters[counter_id]}

    class FakeDb:
        def __init__(self):
            self.collections = {}

        def __getitem__(self, name):
            return self.collections.setdefault(name, Collection(name))

    db = FakeDb()
    client = SimpleNamespace(close=lambda: None)
    stage_count = 0

    def stage_files(*_args):
        nonlocal stage_count
        stage_count += 1
        staged_path = tmp_path / f"stage-{stage_count}"
        staged_path.mkdir()
        (staged_path / "main.py").write_text("print('ok')")
        return staged_path

    event_batches = []

    from backend.app.analysis.event_store import insert_events_safe as real_insert_events_safe

    def save_events(target_db, events):
        event_batches.append(events)
        return real_insert_events_safe(target_db, events)

    def execute(_path, payload):
        if payload.get("mode") == "raise":
            raise RuntimeError("mocked worker failure")
        return {
            "success": True,
            "output": {"ok": True},
            "stdout": "Authorization: Bearer raw-token-must-not-persist",
            "stderr": "",
            "latencyMs": 7,
        }

    monkeypatch.setattr(main, "get_client", lambda: client)
    monkeypatch.setattr(main, "get_db", lambda _client: db)
    monkeypatch.setattr(main, "stage_project_files", stage_files)
    monkeypatch.setattr(main, "execute_python_project", execute)
    monkeypatch.setattr(main, "insert_events_safe", save_events)
    test_client = TestClient(app)
    payload = {"fileIds": ["0123456789abcdef01234567"], "testcaseIds": ["case-pass", "case-fail", "case-exception"]}

    first = test_client.post("/api/projects/custom-project/execute", json=payload)
    second = test_client.post(
        "/api/projects/custom-project/execute",
        json={"fileIds": payload["fileIds"], "testcaseIds": ["case-pass"]},
    )

    assert first.status_code == second.status_code == 200
    body = first.json()
    assert body["versionId"].startswith("custom-")
    assert [result["passed"] for result in body["results"]] == [True, False, False]
    assert body["persistence"]["complete"] is True
    assert body["persistence"]["runsPersisted"] == 3
    runs = db["runs"].docs
    assert [run["attempt"] for run in runs] == [1, 1, 1, 2]
    assert all(run["status"] in {"pass", "fail"} and run["evaluationId"] for run in runs)
    assert {"_id", "runId", "startedAt", "recordedAt", "latencyMs", "failedChecks"} <= runs[0].keys()
    first_three_batches = event_batches[:3]
    assert len(first_three_batches) == 3
    first_request_events = [event for batch in first_three_batches for event in batch]
    assert [event["type"] for event in first_request_events] == [
        "user_input", "output", "user_input", "output", "error", "user_input", "output", "error",
    ]
    assert [[event["seq"] for event in batch] for batch in first_three_batches] == [
        [1, 2], [1, 2, 3], [1, 2, 3],
    ]
    assert all(event["eventId"] for batch in first_three_batches for event in batch)
    error_event = next(event for event in db["events"].docs if event["type"] == "error")
    assert error_event["payload"]["pattern"] == "output_mismatch"
    assert len(error_event["payload"]["fingerprint"]) == 16
    assert any(event["payload"]["pattern"] == "other" for event in db["events"].docs if event["type"] == "error")
    assert all("stdout" not in event["payload"] or isinstance(event["payload"]["stdout"], dict) for event in db["events"].docs)
    assert "raw-token-must-not-persist" not in repr(db["events"].docs)


@pytest.mark.skipif(app is None, reason="python-multipart is required to import the execution API")
def test_custom_execute_reports_rejected_evidence(tmp_path, monkeypatch):
    """Rejected event writes are reported as incomplete evidence persistence."""
    from backend.app import main

    class Collection:
        def __init__(self, name):
            self.name = name
            self.versions = {}
            self.docs = []

        def find_one(self, query, *args, **kwargs):
            if self.name == "projects":
                return {"_id": "custom-project"}
            if self.name == "versions":
                return self.versions.get(query.get("_id"))
            return None

        def find(self, query):
            return [{"_id": "case-pass", "name": "pass", "input": {}, "expectedOutput": {"ok": True}}]

        def insert_one(self, doc):
            self.docs.append(doc)
            if self.name == "versions":
                self.versions[doc["_id"]] = doc

        def find_one_and_update(self, query, update, **kwargs):
            return {"attempt": 1}

    class FakeDb:
        def __init__(self):
            self.collections = {}

        def __getitem__(self, name):
            return self.collections.setdefault(name, Collection(name))

    db = FakeDb()
    client = SimpleNamespace(close=lambda: None)
    staged = tmp_path / "stage"
    staged.mkdir()
    (staged / "main.py").write_text("print('ok')")

    monkeypatch.setattr(main, "get_client", lambda: client)
    monkeypatch.setattr(main, "get_db", lambda _client: db)
    monkeypatch.setattr(main, "stage_project_files", lambda *_args: staged)
    monkeypatch.setattr(main, "execute_python_project", lambda *_args: {"success": True, "output": {"ok": True}, "latencyMs": 1})
    monkeypatch.setattr(main, "insert_events_safe", lambda *_args: {
        "inserted": 1, "duplicates": 0, "rejected": [{"index": 1, "reason": "validator rejected output"}],
    })

    response = TestClient(app).post(
        "/api/projects/custom-project/execute",
        json={"fileIds": ["0123456789abcdef01234567"], "testcaseIds": ["case-pass"]},
    )

    assert response.status_code == 200
    persistence = response.json()["persistence"]
    assert persistence["complete"] is False
    assert persistence["partial"] is True
    assert persistence["rejectedEvents"][0]["reason"] == "validator rejected output"
