import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.database import db_manager, get_db
from demo.seed_demo import seed_demo_data

client = TestClient(app)

@pytest.fixture(autouse=True, scope="module")
def setup_database():
    """Ensure database is seeded before running tests."""
    seed_demo_data()

def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "DIRELY"
    assert "database" in data
    assert data["database"]["status"] == "connected"

def test_versions_endpoint():
    response = client.get("/api/versions")
    assert response.status_code == 200
    data = response.json()
    assert data["count"] >= 3
    version_ids = [v["versionId"] for v in data["versions"]]
    assert "version-a" in version_ids
    assert "version-b" in version_ids
    assert "version-c" in version_ids

    # Verify Version A has 100% pass rate
    ver_a = next(v for v in data["versions"] if v["versionId"] == "version-a")
    assert ver_a["metrics"]["passRate"] == 100.0

    # Verify Version B has 30% pass rate
    ver_b = next(v for v in data["versions"] if v["versionId"] == "version-b")
    assert ver_b["metrics"]["passRate"] == 30.0

def test_compare_endpoint_detects_regression_and_culprit():
    response = client.get("/api/compare?baseVersion=version-a&targetVersion=version-b")
    assert response.status_code == 200
    data = response.json()

    # 1. Detect regression
    assert data["metricsDelta"]["passRateDelta"] == -70.0
    assert data["verdict"]["verdict"] == "NO_GO"

    # 2. Failure pattern detection
    assert len(data["failurePatterns"]) > 0
    top_pattern = data["failurePatterns"][0]
    assert top_pattern["toolName"] == "order_details"
    assert top_pattern["count"] == 7

    # 3. Culprit ranking
    assert len(data["culprits"]) > 0
    top_culprit = data["culprits"][0]
    assert top_culprit["changeType"] == "TOOL_SCHEMA_MISMATCH"
    assert top_culprit["confidence"] >= 0.8
    assert "order_id" in top_culprit["title"] or "orderId" in top_culprit["title"]
    # Check supporting event IDs
    assert len(top_culprit["supportingEventIds"]) > 0
    assert top_culprit["supportingEventIds"][0].startswith("ev_b_")

    # 4. Blast radius
    assert data["blastRadius"]["severity"] == "CRITICAL"
    assert data["blastRadius"]["affectedTestCasesCount"] == 7

    # 5. Plain English diagnosis
    assert "DIRELY" in data["plainEnglishDiagnosis"]["summary"]
    assert "order_details" in data["plainEnglishDiagnosis"]["summary"]

def test_findings_endpoint():
    response = client.get("/api/findings?versionId=version-b")
    assert response.status_code == 200
    data = response.json()
    assert data["versionId"] == "version-b"
    assert len(data["culprits"]) > 0
    assert len(data["supportingEvents"]) > 0
    
    # Check sensitive data was redacted in supporting events
    for ev in data["supportingEvents"]:
        input_p = ev.get("inputPayload", {})
        if "auth_token" in input_p:
            assert "[REDACTED" in input_p["auth_token"]
        if "customer_email" in input_p:
            assert "[REDACTED" in input_p["customer_email"]

def test_run_ingestion_and_duplicate_event_handling():
    db = get_db()
    db.runs.delete_many({"runId": "run_test_custom_101"})
    db.events.delete_many({"eventId": "ev_custom_unique_1"})
    db.versions.delete_many({"versionId": "version-test-custom"})

    payload = {
        "run": {
            "runId": "run_test_custom_101",
            "versionId": "version-test-custom",
            "testCaseId": "case_101",
            "status": "PASSED",
            "latencyMs": 150.0,
            "tokensUsed": 100
        },
        "events": [
            {
                "eventId": "ev_custom_unique_1",
                "runId": "run_test_custom_101",
                "versionId": "version-test-custom",
                "testCaseId": "case_101",
                "type": "tool_call",
                "name": "search",
                "status": "SUCCESS",
                "inputPayload": {"query": "test", "auth_token": "Bearer secret_123"},
                "outputPayload": {"results": []}
            }
        ]
    }
    # First ingestion
    resp1 = client.post("/api/runs", json=payload)
    assert resp1.status_code == 200
    res_data1 = resp1.json()
    assert res_data1["eventsIngested"] == 1
    assert res_data1["duplicatesSkipped"] == 0

    # Second ingestion with SAME eventId (duplicate event test)
    resp2 = client.post("/api/runs", json=payload)
    assert resp2.status_code == 200
    res_data2 = resp2.json()
    assert res_data2["eventsIngested"] == 0
    assert res_data2["duplicatesSkipped"] == 1

def test_regression_replay_and_fix_verification():
    # Replay Version B's failures against Version C
    replay_payload = {
        "baseVersionId": "version-a",
        "targetVersionId": "version-b",
        "fixVersionId": "version-c"
    }
    response = client.post("/api/replay", json=replay_payload)
    assert response.status_code == 200
    data = response.json()

    # Verify fix verification verdict
    assert data["verdict"] == "FIX_VERIFIED"
    assert data["replayedCasesCount"] == 7
    assert data["passedCount"] == 7
    assert data["failedCount"] == 0
    assert data["passRate"] == 100.0
    assert len(data["resolvedFailures"]) == 7
    assert len(data["remainingFailures"]) == 0
    assert "Fix Verified!" in data["message"]
