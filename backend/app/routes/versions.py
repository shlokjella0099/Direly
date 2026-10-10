from fastapi import APIRouter, Depends, Query, HTTPException
from typing import Optional, List, Dict, Any
from app.database import get_db
from app.models import VersionModel
from app.engine.comparator import compute_version_metrics

router = APIRouter()

@router.get("/versions")
def list_versions(
    projectId: Optional[str] = Query(None, description="Filter versions by project ID"),
    db=Depends(get_db)
):
    """
    Returns all registered agent versions with computed performance aggregates.
    """
    query = {}
    if projectId:
        query["projectId"] = projectId

    version_docs = list(db.versions.find(query, {"_id": 0}).sort("createdAt", -1))
    
    results = []
    for v in version_docs:
        vid = v.get("versionId")
        # Fetch runs for this version to calculate summary
        runs = list(db.runs.find({"versionId": vid}, {"_id": 0}))
        metrics = compute_version_metrics(runs)
        
        results.append({
            "versionId": vid,
            "projectId": v.get("projectId", "default-project"),
            "name": v.get("name", vid),
            "description": v.get("description"),
            "commitSha": v.get("commitSha"),
            "agentConfig": v.get("agentConfig", {}),
            "createdAt": v.get("createdAt"),
            "metrics": metrics
        })

    return {
        "count": len(results),
        "versions": results
    }

@router.post("/versions")
def register_version(version: VersionModel, db=Depends(get_db)):
    """Registers or updates agent version metadata including configuration and tool schemas."""
    v_dict = version.model_dump()
    db.versions.update_one(
        {"versionId": version.versionId},
        {"$set": v_dict},
        upsert=True
    )
    return {
        "status": "success",
        "versionId": version.versionId,
        "message": f"Version {version.versionId} registered successfully"
    }
