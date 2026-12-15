"""Tests for flaky failure detection (BRIEF section 7, secondary)."""

from datetime import datetime, timezone

from backend.app.analysis.flaky import flaky_report
from scripts.seed_demo import seed_demo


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
