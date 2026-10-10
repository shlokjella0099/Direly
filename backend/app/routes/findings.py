from fastapi import APIRouter, Depends, Query, HTTPException
from typing import Optional, List, Dict, Any
from app.database import get_db
from app.engine.comparator import compare_versions

router = APIRouter()

@router.get("/findings")
def get_version_findings(
    versionId: str = Query(..., description="Target version identifier"),
    baseVersionId: Optional[str] = Query(None, description="Optional baseline version identifier"),
    db=Depends(get_db)
):
    """
    Returns diagnostic findings, ranked culprits, and actual supporting event details for versionId.
    """
    # 1. Look up recent stored finding
    query = {"versionId": versionId}
    if baseVersionId:
        query["baseVersionId"] = baseVersionId

    saved_finding = db.findings.find_one(query, {"_id": 0}, sort=[("createdAt", -1)])

    # 2. If no saved finding, compute dynamically
    if not saved_finding:
        # Determine baseline version
        if not baseVersionId:
            # Pick another version
            other_versions = list(db.versions.find({"versionId": {"$ne": versionId}}).sort("createdAt", 1))
            if other_versions:
                baseVersionId = other_versions[0]["versionId"]
            else:
                baseVersionId = "baseline"

        base_v = db.versions.find_one({"versionId": baseVersionId}, {"_id": 0}) or {"versionId": baseVersionId, "agentConfig": {}}
        target_v = db.versions.find_one({"versionId": versionId}, {"_id": 0}) or {"versionId": versionId, "agentConfig": {}}

        base_runs = list(db.runs.find({"versionId": baseVersionId}, {"_id": 0}))
        target_runs = list(db.runs.find({"versionId": versionId}, {"_id": 0}))
        target_events = list(db.events.find({"versionId": versionId}, {"_id": 0}))

        comparison = compare_versions(base_v, target_v, base_runs, target_runs, target_events)
        
        culprits = comparison.get("culprits", [])
        failure_patterns = comparison.get("failurePatterns", [])
        verdict = comparison.get("verdict", {})
        plain_english = comparison.get("plainEnglishDiagnosis", {})
        blast_radius = comparison.get("blastRadius", {})
    else:
        # Reconstruct from saved or runs
        target_v = db.versions.find_one({"versionId": versionId}, {"_id": 0}) or {"versionId": versionId}
        base_v = db.versions.find_one({"versionId": saved_finding.get("baseVersionId")}, {"_id": 0}) or {}
        base_runs = list(db.runs.find({"versionId": saved_finding.get("baseVersionId")}, {"_id": 0}))
        target_runs = list(db.runs.find({"versionId": versionId}, {"_id": 0}))
        target_events = list(db.events.find({"versionId": versionId}, {"_id": 0}))

        comparison = compare_versions(base_v, target_v, base_runs, target_runs, target_events)
        culprits = comparison.get("culprits", [])
        failure_patterns = comparison.get("failurePatterns", [])
        verdict = comparison.get("verdict", {})
        plain_english = comparison.get("plainEnglishDiagnosis", {})
        blast_radius = comparison.get("blastRadius", {})

    # 3. Retrieve actual supporting event documents
    all_supporting_event_ids = []
    for c in culprits:
        for eid in c.get("supportingEventIds", []):
            if eid not in all_supporting_event_ids:
                all_supporting_event_ids.append(eid)

    supporting_events = list(db.events.find(
        {"eventId": {"$in": all_supporting_event_ids}},
        {"_id": 0}
    ))

    return {
        "versionId": versionId,
        "baseVersionId": baseVersionId,
        "verdict": verdict,
        "plainEnglishDiagnosis": plain_english,
        "culprits": culprits,
        "failurePatterns": failure_patterns,
        "blastRadius": blast_radius,
        "supportingEvents": supporting_events
    }
