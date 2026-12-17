"""Flaky failure detection from repeated attempts of the same case."""

from typing import Any, Dict, List

from pymongo.database import Database


def case_outcomes(db: Database, project_id: str, version_id: str) -> Dict[str, Dict[str, int]]:
    """Count passing and failing attempts per case for one version.

    Returns:
        Dict[str, Dict[str, int]]: {caseId: {"passes": int, "failures": int, "attempts": int}}
    """
    pipeline: List[Dict[str, Any]] = [
        {"$match": {"projectId": project_id, "versionId": version_id}},
        {
            "$group": {
                "_id": "$caseId",
                "attempts": {"$sum": 1},
                "passes": {"$sum": {"$cond": [{"$eq": ["$status", "pass"]}, 1, 0]}},
            }
        },
    ]
    outcomes: Dict[str, Dict[str, int]] = {}
    for row in db["runs"].aggregate(pipeline):
        passes = int(row["passes"])
        attempts = int(row["attempts"])
        outcomes[row["_id"]] = {"passes": passes, "failures": attempts - passes, "attempts": attempts}
    return outcomes


def flaky_report(db: Database, project_id: str, version_id: str) -> Dict[str, Any]:
    """Report cases whose outcome alternates across repeated attempts of one version.

    A version has a single manifest, so grouping by caseId within the version is
    grouping by (manifestHash, caseId). A case is flaky only if it has at least two
    attempts with both a pass and a fail.

    Returns:
        Dict[str, Any]: {"status": "ok", "flakyCases": [...], "flakinessRate": float, ...}
            or {"status": "not_enough_repeats", ...} when no case was attempted twice.
    """
    outcomes = case_outcomes(db, project_id, version_id)
    repeated = {case: o for case, o in outcomes.items() if o["attempts"] >= 2}
    cases = []
    for case_id, outcome in sorted(outcomes.items()):
        if outcome["attempts"] < 2:
            classification = "undetermined"
        elif outcome["passes"] and outcome["failures"]:
            classification = "flaky"
        elif outcome["passes"]:
            classification = "consistently_passing"
        else:
            classification = "consistently_failing"
        cases.append({
            "caseId": case_id,
            **outcome,
            "passRate": round(outcome["passes"] / outcome["attempts"], 4),
            "classification": classification,
        })

    if not repeated:
        return {
            "status": "not_enough_repeats",
            "projectId": project_id,
            "versionId": version_id,
            "casesObserved": len(outcomes),
            "cases": cases,
            "reason": "No case has two or more attempts, so flakiness cannot be measured.",
        }

    flaky = [
        {"caseId": case, **o, "passRate": round(o["passes"] / o["attempts"], 4)}
        for case, o in sorted(repeated.items())
        if o["passes"] > 0 and o["failures"] > 0
    ]
    return {
        "status": "ok",
        "projectId": project_id,
        "versionId": version_id,
        "repeatedCases": len(repeated),
        "flakyCases": flaky,
        "cases": cases,
        "flakinessRate": round(len(flaky) / len(repeated), 4),
    }
