"""Tests for blast-radius analysis (BRIEF section 7, secondary)."""

from backend.app.analysis.blast import blast_radius
from scripts.seed_demo import seed_demo


def test_blast_radius_uses_declared_dependents_and_observed_failures(test_db):
    seed_demo(test_db, run_analysis=False)
    report = blast_radius(test_db, "orderbot", "get_order", version_id="B")

    assert report["status"] == "ok"
    assert [d["name"] for d in report["declaredDependents"]] == ["refund_order", "order_tracking_workflow"]
    observed = {o["name"]: o for o in report["observed"]}
    expected_get_order = {f"c{n:02d}" for n in range(1, 13)}
    assert expected_get_order <= set(observed["get_order"]["failedCases"])
    # The refund flow fails at its get_order lookup, so refund_order is never reached:
    # it is reported as a declared dependent without inventing observed failures.
    assert observed["refund_order"]["failedCases"] == []
    assert observed["order_tracking_workflow"]["failedCases"] == []
    assert "declared only" in observed["order_tracking_workflow"]["evidence"]
    assert report["totalCases"] == 20


def test_blast_radius_healthy_version_has_no_schema_damage(test_db):
    seed_demo(test_db, run_analysis=False)
    report = blast_radius(test_db, "orderbot", "get_order", version_id="C")
    assert report["affectedCases"] == []
    assert report["impactRate"] == 0.0


def test_blast_radius_without_dependency_map(test_db):
    test_db["projects"].insert_one({"_id": "nomap", "name": "No map"})
    assert blast_radius(test_db, "nomap", "get_order")["status"] == "no_dependency_map"
    assert blast_radius(test_db, "missing", "get_order")["status"] == "project_not_found"


def test_blast_radius_version_without_runs_reports_no_runs(test_db):
    seed_demo(test_db, run_analysis=False)
    report = blast_radius(test_db, "orderbot", "get_order", version_id="version-b")
    assert report["status"] == "no_runs"
    assert "impactRate" not in report
    assert report["declaredDependents"]
