"""Tests for flaky failure detection (BRIEF section 7, secondary)."""

from datetime import datetime, timezone
import importlib.util
from types import SimpleNamespace
import pytest

from backend.app.analysis.flaky import flaky_report
from scripts.seed_demo import seed_demo

if importlib.util.find_spec("multipart") is not None:
    from fastapi.testclient import TestClient
    from backend.app.main import app
else:
    TestClient = None
    app = None


class AggregateRuns:
    def __init__(self, rows):
        self.rows = rows

    def aggregate(self, pipeline):
        assert pipeline[0]["$match"] == {"projectId": "project-x", "versionId": "version-y"}
        return self.rows


class AggregateDb:
    def __init__(self, rows):
        self.runs = AggregateRuns(rows)

    def __getitem__(self, name):
        assert name == "runs"
        return self.runs


def test_flaky_report_classifies_all_cases_without_single_run_flakiness():
    report = flaky_report(AggregateDb([
        {"_id": "flaky", "attempts": 4, "passes": 3},
        {"_id": "passing", "attempts": 2, "passes": 2},
        {"_id": "failing", "attempts": 3, "passes": 0},
        {"_id": "single", "attempts": 1, "passes": 1},
    ]), "project-x", "version-y")

    cases = {case["caseId"]: case for case in report["cases"]}
    assert cases["flaky"]["classification"] == "flaky"
    assert (cases["flaky"]["attempts"], cases["flaky"]["passes"], cases["flaky"]["failures"]) == (4, 3, 1)
    assert cases["passing"]["classification"] == "consistently_passing"
    assert cases["passing"]["passRate"] == 1.0
    assert cases["failing"]["classification"] == "consistently_failing"
    assert cases["failing"]["passRate"] == 0.0
    assert cases["single"]["classification"] == "undetermined"
    assert cases["single"]["attempts"] == 1


def test_flaky_report_labels_single_attempt_only_data_undetermined():
    report = flaky_report(AggregateDb([
        {"_id": "once", "attempts": 1, "passes": 0},
    ]), "project-x", "version-y")

    assert report["status"] == "not_enough_repeats"
    assert "cannot be measured" in report["reason"]
    assert report["cases"] == [{
        "caseId": "once", "attempts": 1, "passes": 0, "failures": 1,
        "passRate": 0.0, "classification": "undetermined",
    }]


@pytest.mark.skipif(app is None, reason="python-multipart is required to import the API")
def test_project_flaky_endpoint_is_scoped_and_returns_case_classifications(monkeypatch):
    from backend.app import main

    class Collection:
        def __init__(self, name):
            self.name = name

        def find_one(self, query):
            assert query == {"projectId": "project-x", "versionId": "version-y"}
            return {"_id": "version-y"}

        def aggregate(self, pipeline):
            assert pipeline[0]["$match"] == {"projectId": "project-x", "versionId": "version-y"}
            return [{"_id": "c-1", "attempts": 3, "passes": 2}]

    class Db:
        def __getitem__(self, name):
            return Collection(name)

    client = SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(main, "get_client", lambda: client)
    monkeypatch.setattr(main, "get_db", lambda _client: Db())

    response = TestClient(app).get("/api/projects/project-x/versions/version-y/flaky")

    assert response.status_code == 200
    body = response.json()
    assert body["projectId"] == "project-x"
    assert body["cases"] == [{
        "caseId": "c-1", "attempts": 3, "passes": 2, "failures": 1,
        "passRate": 0.6667, "classification": "flaky",
    }]


def test_flaky_report_finds_the_alternating_case_in_version_a(test_db):
    seed_demo(test_db, run_analysis=False)
    report = flaky_report(test_db, "orderbot", "A")

    assert report["status"] == "ok"
    assert report["repeatedCases"] == 20
    flaky_ids = [c["caseId"] for c in report["flakyCases"]]
    assert "c03" in flaky_ids
    c03 = next(c for c in report["flakyCases"] if c["caseId"] == "c03")
    assert (c03["passes"], c03["failures"]) == (2, 1)


def test_flaky_report_consistent_failures_are_not_flaky(test_db):
    """Version B fails c01-c12 on every attempt: those are a regression, not flakiness."""
    seed_demo(test_db, run_analysis=False)
    flaky_ids = {c["caseId"] for c in flaky_report(test_db, "orderbot", "B")["flakyCases"]}
    assert not flaky_ids & {f"c{n:02d}" for n in range(1, 13)}


def test_flaky_report_without_repeats_returns_not_enough_repeats(test_db):
    test_db["runs"].insert_one({
        "_id": "solo-run",
        "projectId": "solo",
        "versionId": "v1",
        "caseId": "c01",
        "attempt": 1,
        "status": "fail",
        "latencyMs": 10,
        "startedAt": datetime.now(timezone.utc),
    })
    report = flaky_report(test_db, "solo", "v1")
    assert report["status"] == "not_enough_repeats"
