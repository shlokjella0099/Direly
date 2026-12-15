"""API tests for the unified execute -> persist -> verify pipeline against a real database."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from scripts.seed_demo import seed_demo

client = TestClient(app)


@pytest.fixture
def api_db(test_db):
    seed_demo(test_db)
    with (
        patch("backend.app.main.get_client", return_value=MagicMock()),
        patch("backend.app.main.get_db", return_value=test_db),
    ):
        yield test_db


def test_evaluate_and_save_persists_under_canonical_ids(api_db):
    before = api_db["runs"].count_documents({"projectId": "orderbot", "versionId": "C"})
    response = client.post("/api/evaluate-and-save", json={"projectId": "order-support-service", "versionId": "version-c"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["persisted"] is True
    assert (body["projectId"], body["versionId"]) == ("orderbot", "C")
    assert body["runsInserted"] == 60
    assert api_db["runs"].count_documents({"projectId": "orderbot", "versionId": "C"}) == before + 60
    assert api_db["runs"].count_documents({"projectId": "order-support-service"}) == 0
    newest = client.get("/api/history", params={"version_id": "C", "limit": 60}).json()["runs"]
    assert {run["evaluationId"] for run in newest} == {body["evaluationId"]}
    assert all(run["runId"].startswith(f"run_{body['evaluationId']}_") for run in newest)
    assert api_db["events"].count_documents({"versionId": "C", "runId": {"$regex": f"^run_{body['evaluationId']}_"}}) == body["eventsInserted"]


def test_verify_executes_fix_and_records_resolved_verdict(api_db):
    response = client.post(
        "/api/verify",
        json={"badVersionId": "B", "fixVersionId": "C", "baselineVersionId": "A", "execute": True},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["result"] == "resolved"
    assert body["executed"] is True
    assert body["execution"]["runsInserted"] == 60
    assert body["newRegressions"] == []
    stored = api_db["verifications"].find_one({"_id": body["verificationId"]})
    assert stored["result"] == "resolved"
    assert stored["evaluationId"] == body["evaluationId"]


def test_verify_bad_version_as_its_own_fix_remains(api_db):
    response = client.post("/api/verify", json={"badVersionId": "B", "fixVersionId": "B", "baselineVersionId": "A"})
    assert response.status_code == 200, response.text
    assert response.json()["result"] == "remains"


def test_verify_unknown_fix_version_is_rejected_without_writes(api_db):
    runs_before = api_db["runs"].count_documents({})
    response = client.post(
        "/api/verify", json={"badVersionId": "B", "fixVersionId": "totally-made-up", "execute": True}
    )
    assert response.status_code == 404
    assert api_db["runs"].count_documents({}) == runs_before
    assert api_db["verifications"].count_documents({}) == 0


def test_flaky_endpoint_reports_seeded_flaky_case(api_db):
    response = client.get("/api/flaky", params={"version_id": "A"})
    assert response.status_code == 200, response.text
    assert "c03" in [c["caseId"] for c in response.json()["flakyCases"]]


def test_blast_radius_endpoint(api_db):
    response = client.get("/api/blast-radius", params={"target": "get_order", "version_id": "B"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["impactRate"] > 0
    assert client.get("/api/blast-radius", params={"target": "get_order", "project_id": "missing"}).status_code == 404


def test_verify_accepts_legacy_version_aliases(api_db):
    response = client.post(
        "/api/verify",
        json={"badVersionId": "version-b", "fixVersionId": "version-c", "baselineVersionId": "version-a"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["badVersionId"], body["fixVersionId"], body["baselineVersionId"]) == ("B", "C", "A")
    assert body["result"] == "resolved"


def test_back_to_back_evaluations_do_not_interleave_in_history(api_db):
    first = client.post("/api/evaluate-and-save", json={"versionId": "C"}).json()
    latest = max(r["startedAt"] for r in api_db.runs.find({"evaluationId": first["evaluationId"]}))
    latest = latest.replace(tzinfo=timezone.utc) if latest.tzinfo is None else latest
    assert latest <= datetime.now(timezone.utc)
    second = client.post("/api/evaluate-and-save", json={"versionId": "C"}).json()
    newest = client.get("/api/history", params={"version_id": "C", "limit": 60}).json()["runs"]
    assert first["evaluationId"] != second["evaluationId"]
    assert {run["evaluationId"] for run in newest} == {second["evaluationId"]}
    other = client.post("/api/evaluate-and-save", json={"versionId": "B"}).json()
    newest_any = client.get("/api/history", params={"limit": 60}).json()["runs"]
    assert {run["evaluationId"] for run in newest_any} == {other["evaluationId"]}
    for doc in api_db.runs.find({"evaluationId": {"$in": [second["evaluationId"], other["evaluationId"]]}}):
        started = doc["startedAt"].replace(tzinfo=timezone.utc)
        assert started <= datetime.now(timezone.utc)


def test_saved_evaluation_events_follow_attempt_order(api_db):
    body = client.post("/api/evaluate-and-save", json={"versionId": "C"}).json()
    runs = sorted(
        api_db.runs.find({"evaluationId": body["evaluationId"]}),
        key=lambda r: (r["caseId"], r["attempt"]),
    )
    for earlier, later in zip(runs, runs[1:]):
        earlier_last = max(e["ts"] for e in api_db.events.find({"runId": earlier["_id"]}))
        later_first = min(e["ts"] for e in api_db.events.find({"runId": later["_id"]}))
        assert earlier_last < later_first
