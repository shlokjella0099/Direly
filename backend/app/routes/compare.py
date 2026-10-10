from fastapi import APIRouter, Depends, Query, HTTPException
from typing import Dict, Any
from datetime import datetime, timezone
from app.database import get_db
from app.engine.comparator import compare_versions

router = APIRouter()

@router.get("/compare")
def compare_agent_versions(
    baseVersion: str = Query(..., description="Base version ID (e.g. Version A)"),
    targetVersion: str = Query(..., description="Target version ID (e.g. Version B)"),
    db=Depends(get_db)
):
    """
    Compares two agent versions:
    1. Performance & reliability delta
    2. Failure pattern clustering
    3. Evidence-based culprit ranking
    4. Blast radius & impact analysis
    5. Release verdict
    6. Plain-English diagnostic briefing
    """
    # 1. Fetch versions
    base_v = db.versions.find_one({"versionId": baseVersion}, {"_id": 0})
    target_v = db.versions.find_one({"versionId": targetVersion}, {"_id": 0})

    if not base_v:
        # Fallback to stub if runs exist
        base_v = {"versionId": baseVersion, "name": f"Version {baseVersion}", "agentConfig": {}}
    if not target_v:
        target_v = {"versionId": targetVersion, "name": f"Version {targetVersion}", "agentConfig": {}}

    # 2. Fetch runs
    base_runs = list(db.runs.find({"versionId": baseVersion}, {"_id": 0}))
    target_runs = list(db.runs.find({"versionId": targetVersion}, {"_id": 0}))

    if not base_runs and not target_runs:
        raise HTTPException(
            status_code=404,
            detail=f"No run data found for versions '{baseVersion}' and '{targetVersion}'"
        )

    # 3. Fetch events for target version
    target_events = list(db.events.find({"versionId": targetVersion}, {"_id": 0}))

    # 4. Execute deterministic comparison engine
    comparison_result = compare_versions(
        base_v,
        target_v,
        base_runs,
        target_runs,
        target_events
    )

    # 5. Persist finding in MongoDB (Feature 9: History & reliability)
    finding_record = {
        "findingId": f"find_{baseVersion}_{targetVersion}_{int(datetime.now(timezone.utc).timestamp())}",
        "baseVersionId": baseVersion,
        "versionId": targetVersion,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "verdict": comparison_result["verdict"],
        "plainEnglish": comparison_result["plainEnglishDiagnosis"],
        "topCulprit": comparison_result["culprits"][0] if comparison_result["culprits"] else None,
        "culpritsCount": len(comparison_result["culprits"]),
        "patternsCount": len(comparison_result["failurePatterns"]),
        "metricsDelta": comparison_result["metricsDelta"]
    }
    db.findings.insert_one(finding_record)

    return comparison_result
