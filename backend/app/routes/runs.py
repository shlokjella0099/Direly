from fastapi import APIRouter, HTTPException, Depends
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
from pymongo.errors import DuplicateKeyError
from app.database import get_db
from app.models import RunIngestRequest, RunModel, EventModel
from app.engine.redaction import redact_sensitive_data

router = APIRouter()

@router.post("/runs")
def ingest_run(payload: Dict[str, Any], db=Depends(get_db)):
    """
    Ingests agent execution runs and fine-grained event traces.
    - Validates required fields for runs and events.
    - Redacts sensitive payload/auth data (Feature 11).
    - Handles unique index on eventId, gracefully skipping or updating duplicates.
    """
    # 1. Parse run object
    run_raw = payload.get("run") if "run" in payload else payload
    events_raw = payload.get("events", [])

    if not isinstance(run_raw, dict):
        raise HTTPException(status_code=400, detail="Invalid request: 'run' must be an object")

    try:
        run_obj = RunModel(**run_raw)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Run validation failed: {str(e)}")

    run_dict = run_obj.model_dump()
    run_dict["metadata"] = redact_sensitive_data(run_dict.get("metadata", {}))

    # 2. Parse & validate events
    validated_events = []
    for idx, ev_data in enumerate(events_raw):
        if not isinstance(ev_data, dict):
            raise HTTPException(status_code=400, detail=f"Event at index {idx} must be an object")
        
        # Ensure event connects to run and version
        ev_data.setdefault("runId", run_obj.runId)
        ev_data.setdefault("versionId", run_obj.versionId)
        ev_data.setdefault("testCaseId", run_obj.testCaseId)

        try:
            ev_obj = EventModel(**ev_data)
        except Exception as e:
            raise HTTPException(status_code=422, detail=f"Event validation failed at index {idx}: {str(e)}")

        ev_dict = ev_obj.model_dump()
        # Apply sensitive data redaction
        ev_dict["inputPayload"] = redact_sensitive_data(ev_dict.get("inputPayload") or {})
        ev_dict["outputPayload"] = redact_sensitive_data(ev_dict.get("outputPayload") or {})
        if ev_dict.get("error"):
            ev_dict["error"] = redact_sensitive_data(ev_dict.get("error"))
        validated_events.append(ev_dict)

    # 3. Upsert run in MongoDB
    db.runs.update_one(
        {"runId": run_obj.runId},
        {"$set": run_dict},
        upsert=True
    )

    # 4. Insert events handling unique eventId index
    inserted_events = 0
    duplicates_skipped = 0
    for ev in validated_events:
        try:
            # Check or insert with unique constraint handling
            existing = db.events.find_one({"eventId": ev["eventId"]})
            if existing:
                duplicates_skipped += 1
            else:
                db.events.insert_one(ev)
                inserted_events += 1
        except DuplicateKeyError:
            duplicates_skipped += 1

    # 5. Ensure Version document exists
    db.versions.update_one(
        {"versionId": run_obj.versionId},
        {
            "$setOnInsert": {
                "versionId": run_obj.versionId,
                "projectId": run_obj.projectId,
                "name": f"Agent Version {run_obj.versionId}",
                "createdAt": datetime.now(timezone.utc).isoformat(),
                "agentConfig": {}
            }
        },
        upsert=True
    )

    return {
        "status": "success",
        "runId": run_obj.runId,
        "versionId": run_obj.versionId,
        "testCaseId": run_obj.testCaseId,
        "eventsIngested": inserted_events,
        "duplicatesSkipped": duplicates_skipped
    }
