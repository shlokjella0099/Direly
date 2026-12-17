from datetime import datetime, timedelta, timezone
import logging
import time
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, UploadFile, File
from gridfs import GridFSBucket
from bson import ObjectId
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.app.analysis.compare import (
    COMPONENT_KEYS,
    canonical_json_hash,
    diff_tools,
)
from backend.app.analysis.event_store import compute_event_id, insert_events_safe
from backend.app.analysis.custom_execution import (
    bounded_payload,
    execution_error_type,
    mismatch_signature,
    next_custom_attempt,
    resolve_custom_version,
    text_diagnostic,
)
from backend.app.analysis.flaky import flaky_report
from backend.app.analysis.investigation import investigation_summary
from backend.app.analysis.stats import (
    failure_counts_by_fingerprint,
    success_rate_by_version,
)
from backend.app.analysis.verify import verify_fix
from backend.app.db import get_client, get_db
from runner.evaluator import evaluate_version, replay_version

import shutil

from runner.custom_executor.staging import (
    StagingError,
    stage_project_files,
)
from runner.custom_executor.service import (
    ExecutionError,
    execute_python_project,
)


app = FastAPI(
    title="DIRELY API",
    description="AI agent regression detection and diagnosis",
    version="0.2.0",
)

logger = logging.getLogger(__name__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
        "http://localhost:3002",
        "http://127.0.0.1:3002",
        "http://localhost:3003",
        "http://127.0.0.1:3003",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


VERSION_MAP = {
    "version-a": "A",
    "version-b": "B",
    "version-c": "C",
    "A": "A",
    "B": "B",
    "C": "C",
}


DEMO_PROJECT_ID = "orderbot"
PROJECT_ALIASES = {"order-support-service": DEMO_PROJECT_ID, DEMO_PROJECT_ID: DEMO_PROJECT_ID}


class ReplayRequest(BaseModel):
    projectId: str = DEMO_PROJECT_ID
    versionId: str
    baselineVersionId: Optional[str] = None


class VerifyRequest(BaseModel):
    projectId: str = DEMO_PROJECT_ID
    badVersionId: str
    fixVersionId: str
    baselineVersionId: Optional[str] = None
    execute: bool = False
    minRuns: int = Field(default=10, ge=1, le=1000)


class ProjectCreateRequest(BaseModel):
    projectId: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Unique project identifier",
    )
    name: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Human-readable project name",
    )
    description: str = Field(default="", max_length=2000)



class TestCaseCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    input: Dict[str, Any]
    expectedOutput: Any



class CustomExecutionRequest(BaseModel):
    fileIds: List[str] = Field(..., min_length=1, max_length=100)
    testcaseIds: List[str] = Field(..., min_length=1, max_length=20)


def _json_safe(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, tuple):
        return [_json_safe(v) for v in value]
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except (TypeError, ValueError):
            return str(value)
    return value


def _components_for_version(doc: Dict[str, Any]) -> Dict[str, Any]:
    if isinstance(doc.get("components"), dict):
        components = dict(doc["components"])
        components.setdefault("prompt", "")
        components.setdefault("tools", [])
        components.setdefault("model", {})
        components.setdefault("retrieval", {})
        components.setdefault("code", {})
        return components

    config = doc.get("agentConfig") or {}
    return {
        "prompt": config.get("systemPrompt", ""),
        "tools": config.get("toolSchemas", []),
        "model": {
            "name": config.get("modelName"),
            "temperature": config.get("temperature"),
        },
        "retrieval": {},
        "code": {},
    }


def _find_version(db, project_id: str, version_id: str):
    doc = db["versions"].find_one(
        {"projectId": project_id, "versionId": version_id}
    )
    if doc is None:
        doc = db["versions"].find_one(
            {"projectId": project_id, "_id": version_id}
        )
    return doc


def _parameter_alignment(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Describe the stored get_order schema and code commit for one version.

    The OrderBot manifests keep the parameter the tool requires on the tool
    schema, and the code change as a commit id. This check reports those stored
    fields. It does not re-run the agent.
    """
    components = _components_for_version(doc)
    tools = components.get("tools") or []
    order_tool = next(
        (
            tool
            for tool in tools
            if isinstance(tool, dict) and tool.get("name") in {"get_order", "order_details"}
        ),
        None,
    )
    code = components.get("code") if isinstance(components.get("code"), dict) else {}
    commit = code.get("commit")

    if order_tool is None:
        return {
            "schemaParameter": None,
            "promptParameter": None,
            "schemaProperties": [],
            "requiredParameters": [],
            "codeCommit": commit,
            "tool": None,
            "message": "No get_order tool schema was stored for this version.",
        }

    parameters = order_tool.get("parameters") or {}
    properties = list((parameters.get("properties") or {}).keys())
    required = list(parameters.get("required") or [])
    schema_parameter = required[0] if required else None
    message = (
        f"Stored {order_tool.get('name')} schema requires "
        f"'{schema_parameter}'. Code commit is {commit or 'not recorded'}."
    )
    return {
        "schemaParameter": schema_parameter,
        "promptParameter": schema_parameter,
        "schemaProperties": properties,
        "requiredParameters": required,
        "codeCommit": commit,
        "tool": order_tool.get("name"),
        "message": message,
    }


def _median(values: List[Any]) -> Optional[float]:
    numbers = sorted(value for value in values if isinstance(value, (int, float)))
    if not numbers:
        return None
    middle = len(numbers) // 2
    if len(numbers) % 2:
        return float(numbers[middle])
    return (numbers[middle - 1] + numbers[middle]) / 2.0


def _failed_cases(db, project_id: str, version_id: str) -> Dict[str, set]:
    rows = db["runs"].aggregate([
        {"$match": {"projectId": project_id, "versionId": version_id}},
        {
            "$group": {
                "_id": "$caseId",
                "fails": {"$sum": {"$cond": [{"$eq": ["$status", "fail"]}, 1, 0]}},
            }
        },
    ])
    all_cases = set()
    failed = set()
    for row in rows:
        case_id = row.get("_id")
        if not case_id:
            continue
        all_cases.add(case_id)
        if row.get("fails"):
            failed.add(case_id)
    return {"all": all_cases, "failed": failed}

@app.post("/api/projects", status_code=201)
def create_project(request: ProjectCreateRequest):
    """Create a project without modifying existing projects."""
    project_id = request.projectId.strip()
    name = request.name.strip()
    description = request.description.strip()

    if not project_id:
        raise HTTPException(status_code=422, detail="projectId cannot be blank")
    if not name:
        raise HTTPException(status_code=422, detail="name cannot be blank")

    client = None
    try:
        client = get_client()
        db = get_db(client)
        projects = db["projects"]

        if projects.find_one({"$or": [{"_id": project_id}, {"projectId": project_id}]}, {"_id": 1}):
            raise HTTPException(
                status_code=409,
                detail=f"Project '{project_id}' already exists",
            )

        project = {
            "_id": project_id,
            "name": name,
            "description": description,
            "createdAt": datetime.now(timezone.utc),
        }
        projects.insert_one(project)
        return {"project": _json_safe(project)}

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Project storage is unavailable",
        ) from exc
    finally:
        if client is not None:
            client.close()


@app.get("/api/projects")
def list_projects(limit: int = Query(default=100, ge=1, le=500)):
    """List projects, newest first."""
    client = None
    try:
        client = get_client()
        db = get_db(client)
        projects = db["projects"]

        documents = list(
            projects.find({}).sort("createdAt", -1).limit(limit)
        )
        return {"projects": [_json_safe(doc) for doc in documents]}

    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Project storage is unavailable",
        ) from exc
    finally:
        if client is not None:
            client.close()



MAX_UPLOAD_SIZE = 10 * 1024 * 1024
ALLOWED_UPLOAD_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx",
    ".json", ".yaml", ".yml", ".txt", ".md",
    ".toml", ".ini", ".zip",
}


@app.post("/api/projects/{project_id}/files", status_code=201)
async def upload_project_file(
    project_id: str,
    file: UploadFile = File(...),
):
    """Store a validated project file in MongoDB GridFS."""
    from pathlib import PurePath

    filename = PurePath(file.filename or "").name
    extension = PurePath(filename).suffix.lower()

    if not filename or filename in {".", ".."}:
        raise HTTPException(status_code=400, detail="A valid filename is required")

    if filename.lower() in {".env", "id_rsa", "id_ed25519"}:
        raise HTTPException(status_code=400, detail="Sensitive files cannot be uploaded")

    if extension not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type")

    client = None
    try:
        client = get_client()
        db = get_db(client)

        if not db["projects"].find_one({"$or": [{"_id": project_id}, {"projectId": project_id}]}, {"_id": 1}):
            raise HTTPException(status_code=404, detail="Project not found")

        content = await file.read(MAX_UPLOAD_SIZE + 1)
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")
        if len(content) > MAX_UPLOAD_SIZE:
            raise HTTPException(status_code=413, detail="File exceeds the 10 MB limit")

        bucket = GridFSBucket(db, bucket_name="project_uploads")
        file_id = bucket.upload_from_stream(
            filename,
            content,
            metadata={
                "projectId": project_id,
                "contentType": file.content_type or "application/octet-stream",
                "uploadedAt": datetime.now(timezone.utc),
            },
        )

        return {
            "file": {
                "id": str(file_id),
                "projectId": project_id,
                "filename": filename,
                "size": len(content),
                "contentType": file.content_type or "application/octet-stream",
            }
        }

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="File storage is unavailable",
        ) from exc
    finally:
        await file.close()
        if client is not None:
            client.close()



@app.get("/api/projects/{project_id}/files")
def list_project_files(project_id: str):
    """List files belonging to a project without exposing file contents."""
    client = None
    try:
        client = get_client()
        db = get_db(client)

        if not db["projects"].find_one({"$or": [{"_id": project_id}, {"projectId": project_id}]}, {"_id": 1}):
            raise HTTPException(status_code=404, detail="Project not found")

        bucket = GridFSBucket(db, bucket_name="project_uploads")
        files = bucket.find({"metadata.projectId": project_id}).sort("uploadDate", -1)

        return {
            "files": [
                {
                    "id": str(item._id),
                    "filename": item.filename,
                    "size": item.length,
                    "contentType": (item.metadata or {}).get("contentType"),
                    "uploadedAt": item.upload_date.isoformat(),
                }
                for item in files
            ]
        }

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="File listing is unavailable",
        ) from exc
    finally:
        if client is not None:
            client.close()


@app.post("/api/projects/{project_id}/testcases", status_code=201)
def create_project_testcase(
    project_id: str,
    request: TestCaseCreateRequest,
):
    """Save a test case under its owning project."""
    name = request.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Test-case name cannot be blank")

    client = None
    try:
        client = get_client()
        db = get_db(client)

        if not db["projects"].find_one({"$or": [{"_id": project_id}, {"projectId": project_id}]}, {"_id": 1}):
            raise HTTPException(status_code=404, detail="Project not found")

        testcase = {
            "_id": str(uuid4()),
            "projectId": project_id,
            "name": name,
            "input": request.input,
            "expectedOutput": request.expectedOutput,
            "createdAt": datetime.now(timezone.utc),
        }

        db["testcases"].insert_one(testcase)
        return {"testcase": _json_safe(testcase)}

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Test-case storage is unavailable",
        ) from exc
    finally:
        if client is not None:
            client.close()


@app.get("/api/projects/{project_id}/testcases")
def list_project_testcases(
    project_id: str,
    limit: int = Query(default=100, ge=1, le=500),
):
    """List test cases belonging to a project, newest first."""
    client = None
    try:
        client = get_client()
        db = get_db(client)

        if not db["projects"].find_one({"$or": [{"_id": project_id}, {"projectId": project_id}]}, {"_id": 1}):
            raise HTTPException(status_code=404, detail="Project not found")

        documents = list(
            db["testcases"]
            .find({"projectId": project_id})
            .sort("createdAt", -1)
            .limit(limit)
        )

        return {"testcases": [_json_safe(doc) for doc in documents]}

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Test-case listing is unavailable",
        ) from exc
    finally:
        if client is not None:
            client.close()


@app.post("/api/projects/{project_id}/execute")
def execute_project(
    project_id: str,
    request: CustomExecutionRequest,
):
    """Execute selected project files against saved test cases."""

    if len(request.testcaseIds) > 20:
        raise HTTPException(
            status_code=422,
            detail="A maximum of 20 test cases can be executed per batch.",
        )

    if len(set(request.fileIds)) != len(request.fileIds):
        raise HTTPException(status_code=422, detail="Duplicate file IDs are not allowed.")

    if len(set(request.testcaseIds)) != len(request.testcaseIds):
        raise HTTPException(status_code=422, detail="Duplicate testcase IDs are not allowed.")

    client = None
    staging_dir = None

    try:
        client = get_client()
        db = get_db(client)

        project = db["projects"].find_one(
            {"$or": [{"_id": project_id}, {"projectId": project_id}]},
            {"_id": 1},
        )
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        testcases = list(
            db["testcases"].find({
                "projectId": project_id,
                "_id": {"$in": request.testcaseIds},
            })
        )

        if len(testcases) != len(request.testcaseIds):
            raise HTTPException(
                status_code=404,
                detail="One or more test cases were not found in this project.",
            )

        staging_dir = stage_project_files(
            db,
            project_id,
            request.fileIds,
        )

        try:
            version = resolve_custom_version(db, project_id, staging_dir)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "message": "Custom version snapshot could not be persisted; no tests were executed.",
                    "persistence": {
                        "versionPersisted": False,
                        "runsPersisted": 0,
                        "eventsInserted": 0,
                        "complete": False,
                        "partial": False,
                        "errors": [{"stage": "version", "reason": str(exc)[:500]}],
                    },
                },
            ) from exc

        evaluation_id = str(uuid4())
        persistence_errors = []
        rejected_events = []
        runs_persisted = 0
        events_inserted = 0
        duplicate_events = 0

        results = []

        for testcase in testcases:
            run_id = str(uuid4())
            case_id = str(testcase["_id"])
            started_at = datetime.now(timezone.utc)
            monotonic_start = time.monotonic()
            failed_checks = []
            error_message = None
            error_type = None
            try:
                execution = execute_python_project(
                    staging_dir,
                    testcase.get("input", {}),
                )

                passed = (
                    execution.get("success") is True
                    and execution.get("output") == testcase.get("expectedOutput")
                )

                if execution.get("success") is not True:
                    failed_checks.append("execution_error")
                    error_message = str(execution.get("error") or "Project execution reported failure.")
                    error_type = execution_error_type(error_message)
                elif not passed:
                    failed_checks.append("output_mismatch")
                    signature = mismatch_signature(
                        testcase.get("expectedOutput"), execution.get("output")
                    )
                    error_message = f"Output mismatch (signature: {signature})."
                    error_type = "output_mismatch"

                results.append({
                    "testcaseId": testcase["_id"],
                    "name": testcase.get("name", ""),
                    "passed": passed,
                    "expectedOutput": testcase.get("expectedOutput"),
                    "actualOutput": execution.get("output"),
                    "stdout": execution.get("stdout", ""),
                    "stderr": execution.get("stderr", ""),
                    "error": error_message or execution.get("error"),
                    "latencyMs": execution.get("latencyMs"),
                })

            except ExecutionError as exc:
                passed = False
                failed_checks.append("execution_error")
                error_message = str(exc)
                error_type = execution_error_type(error_message)
                execution = {
                    "output": None,
                    "stdout": "",
                    "stderr": "",
                    "error": error_message,
                }
                results.append({
                    "testcaseId": testcase["_id"],
                    "name": testcase.get("name", ""),
                    "passed": False,
                    "expectedOutput": testcase.get("expectedOutput"),
                    "actualOutput": None,
                    "stdout": "",
                    "stderr": "",
                    "error": str(exc),
                    "latencyMs": round((time.monotonic() - monotonic_start) * 1000),
                })
            except Exception as exc:
                logger.error(
                    "Unexpected custom executor exception for project=%s testcase=%s type=%s details=%s",
                    project_id,
                    case_id,
                    type(exc).__name__,
                    bounded_payload(str(exc)),
                )
                passed = False
                failed_checks.append("execution_error")
                error_message = f"Unexpected executor exception ({type(exc).__name__}): {exc}"
                error_type = execution_error_type(error_message)
                execution = {
                    "output": None,
                    "stdout": "",
                    "stderr": "",
                    "error": error_message,
                }
                results.append({
                    "testcaseId": testcase["_id"],
                    "name": testcase.get("name", ""),
                    "passed": False,
                    "expectedOutput": testcase.get("expectedOutput"),
                    "actualOutput": None,
                    "stdout": "",
                    "stderr": "",
                    "error": error_message,
                    "latencyMs": round((time.monotonic() - monotonic_start) * 1000),
                })

            latency_ms = execution.get("latencyMs")
            if not isinstance(latency_ms, int) or latency_ms < 0:
                latency_ms = round((time.monotonic() - monotonic_start) * 1000)
            recorded_at = datetime.now(timezone.utc)
            try:
                attempt = next_custom_attempt(db, project_id, version["versionId"], case_id)
                run_doc = {
                    "_id": run_id,
                    "runId": run_id,
                    "projectId": project_id,
                    "versionId": version["versionId"],
                    "caseId": case_id,
                    "attempt": attempt,
                    "status": "pass" if passed else "fail",
                    "failedChecks": failed_checks,
                    "latencyMs": latency_ms,
                    "startedAt": started_at,
                    "recordedAt": recorded_at,
                    "evaluationId": evaluation_id,
                    "suiteVersion": "custom-execution-v1",
                }
                db["runs"].insert_one(run_doc)
                runs_persisted += 1
            except Exception as exc:
                persistence_errors.append({
                    "runId": run_id,
                    "stage": "run",
                    "reason": str(exc)[:500],
                })
                results[-1].update({"runId": run_id, "attempt": None, "persisted": False})
                continue

            evidence_events = [
                {
                    "runId": run_id,
                    "projectId": project_id,
                    "versionId": version["versionId"],
                    "seq": 1,
                    "type": "user_input",
                    "ts": started_at,
                    "payload": bounded_payload({"input": testcase.get("input", {})}),
                },
                {
                    "runId": run_id,
                    "projectId": project_id,
                    "versionId": version["versionId"],
                    "seq": 2,
                    "type": "output",
                    "ts": recorded_at,
                    "payload": bounded_payload({
                        "output": execution.get("output"),
                        "stdout": text_diagnostic(execution.get("stdout", "")),
                        "stderr": text_diagnostic(execution.get("stderr", "")),
                        "success": bool(execution.get("success")),
                    }),
                },
            ]
            if error_message:
                error_payload = {
                    "message": error_message,
                    "errorType": error_type or "execution_error",
                }
                if "output_mismatch" in failed_checks:
                    error_payload.update({
                        "expected": testcase.get("expectedOutput"),
                        "actual": execution.get("output"),
                    })
                evidence_events.append({
                    "runId": run_id,
                    "projectId": project_id,
                    "versionId": version["versionId"],
                    "seq": 3,
                    "type": "error",
                    "ts": recorded_at,
                    "payload": bounded_payload(error_payload),
                })
            for evidence_event in evidence_events:
                evidence_event["eventId"] = compute_event_id(
                    run_id, evidence_event["seq"], evidence_event["type"]
                )
            try:
                event_result = insert_events_safe(db, evidence_events)
                events_inserted += event_result["inserted"]
                duplicate_events += event_result["duplicates"]
                rejected_events.extend(
                    [{"runId": run_id, **item} for item in event_result["rejected"]]
                )
            except Exception as exc:
                persistence_errors.append({
                    "runId": run_id,
                    "stage": "events",
                    "reason": str(exc)[:500],
                })

            results[-1].update({
                "runId": run_id,
                "attempt": attempt,
                "versionId": version["versionId"],
                "persisted": True,
            })

        total = len(results)
        passed_count = sum(1 for result in results if result["passed"])
        failed_count = total - passed_count
        expected_events = sum(3 if not result["passed"] else 2 for result in results if result.get("persisted"))
        evidence_complete = (
            runs_persisted == total
            and events_inserted + duplicate_events == expected_events
            and not rejected_events
            and not persistence_errors
        )

        return {
            "projectId": project_id,
            "total": total,
            "passed": passed_count,
            "failed": failed_count,
            "passRate": round((passed_count / total) * 100, 2) if total else 0,
            "results": results,
            "versionId": version["versionId"],
            "persistence": {
                "versionPersisted": version["persisted"],
                "versionStatus": "created" if version["created"] else "reused",
                "runsPersisted": runs_persisted,
                "eventsInserted": events_inserted,
                "duplicateEvents": duplicate_events,
                "rejectedEvents": rejected_events,
                "errors": persistence_errors,
                "complete": evidence_complete,
                "partial": not evidence_complete,
            },
        }

    except HTTPException:
        raise
    except StagingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Custom project execution is unavailable.",
        ) from exc
    finally:
        if staging_dir is not None:
            shutil.rmtree(staging_dir, ignore_errors=True)
        if client is not None:
            client.close()


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "direly-api"}


@app.get("/api/compare")
def compare(
    baseline: str = Query(...),
    candidate: str = Query(...),
    project_id: str = Query("orderbot"),
):
    client = None
    try:
        client = get_client()
        db = get_db(client)
        baseline_doc = _find_version(db, project_id, baseline)
        candidate_doc = _find_version(db, project_id, candidate)
        if baseline_doc is None or candidate_doc is None:
            raise HTTPException(status_code=404, detail="Baseline or candidate version was not found.")

        before = _components_for_version(baseline_doc)
        after = _components_for_version(candidate_doc)
        changed, diffs = [], {}
        for component in COMPONENT_KEYS:
            if canonical_json_hash(before.get(component)) != canonical_json_hash(after.get(component)):
                changed.append(component)
                diffs[component] = {
                    "baseline": before.get(component),
                    "candidate": after.get(component),
                }

        return {
            "success": True,
            "source": "mongodb",
            "projectId": project_id,
            "baselineVersionId": baseline,
            "candidateVersionId": candidate,
            "changedComponents": changed,
            "componentDiffs": diffs,
            "toolDiff": diff_tools(before.get("tools", []), after.get("tools", [])),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Comparison service unavailable. Check the database connection and API logs.") from exc
    finally:
        if client is not None:
            client.close()


@app.get("/api/findings")
def findings(
    version_id: str = Query(...),
    project_id: str = Query("orderbot"),
):
    client = None
    try:
        client = get_client()
        db = get_db(client)
        records = list(
            db["findings"].find(
                {"projectId": project_id, "versionId": version_id}
            ).sort("createdAt", -1)
        )
        if not records:
            records = list(
                db["findings"].find({"versionId": version_id}).sort("createdAt", -1)
            )
        for record in records:
            record.pop("_id", None)
        return {
            "success": True,
            "source": "mongodb",
            "projectId": project_id,
            "versionId": version_id,
            "count": len(records),
            "findings": _json_safe(records),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Findings service unavailable. Check the database connection and API logs.") from exc
    finally:
        if client is not None:
            client.close()


@app.get("/api/projects/{project_id}/versions/{version_id}/flaky")
def project_flaky_report(project_id: str, version_id: str):
    """Return project-scoped repeated-case outcome classifications for one version."""
    client = None
    try:
        client = get_client()
        db = get_db(client)
        if _find_version(db, project_id, version_id) is None:
            raise HTTPException(status_code=404, detail="Version was not found in this project.")
        return {"success": True, "source": "mongodb", **flaky_report(db, project_id, version_id)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Flaky-test analysis is unavailable.") from exc
    finally:
        if client is not None:
            client.close()


@app.get("/api/projects/{project_id}/investigation")
def project_investigation(
    project_id: str,
    baseline_version_id: str = Query(...),
    candidate_version_id: str = Query(...),
    fix_version_id: Optional[str] = Query(None),
):
    """Return a read-only, project-scoped summary of persisted regression evidence."""
    client = None
    try:
        client = get_client()
        db = get_db(client)
        try:
            summary = investigation_summary(
                db,
                project_id,
                baseline_version_id,
                candidate_version_id,
                fix_version_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"success": True, "source": "mongodb", **_json_safe(summary)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Investigation evidence is unavailable.") from exc
    finally:
        if client is not None:
            client.close()


@app.get("/api/events")
def events(
    version_id: str = Query(...),
    event_ids: Optional[List[str]] = Query(None),
    run_id: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
):
    client = None
    try:
        client = get_client()
        db = get_db(client)
        query: Dict[str, Any] = {"versionId": version_id}
        if event_ids:
            query["eventId"] = {"$in": event_ids}
        if run_id:
            query["runId"] = run_id
        records = list(
            db["events"].find(query, {"_id": 0}).sort([("ts", 1), ("seq", 1)]).limit(limit)
        )
        return {
            "success": True,
            "source": "mongodb",
            "versionId": version_id,
            "count": len(records),
            "events": _json_safe(records),
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Event retrieval service unavailable. Check the database connection and API logs.") from exc
    finally:
        if client is not None:
            client.close()


@app.get("/api/history")
def history(
    project_id: str = Query("orderbot"),
    version_id: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
):
    """Return persisted run history from MongoDB, newest first."""
    client = None
    try:
        client = get_client()
        db = get_db(client)
        query: Dict[str, Any] = {"projectId": project_id}
        if version_id:
            query["versionId"] = version_id
        records = list(
            db["runs"]
            .find(query, {"_id": 0})
            .sort([("recordedAt", -1), ("startedAt", -1)])
            .limit(limit)
        )
        return {
            "success": True,
            "source": "mongodb",
            "projectId": project_id,
            "count": len(records),
            "runs": _json_safe(records),
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Run history unavailable. Check database connectivity and schema validation.") from exc
    finally:
        if client is not None:
            client.close()


@app.get("/api/verify-config")
def verify_config(
    project_id: str = Query("orderbot"),
    baseline: str = Query("A"),
    regressed: str = Query("B"),
    candidate: str = Query("C"),
):
    client = None
    try:
        client = get_client()
        db = get_db(client)
        requested = {
            "baseline": baseline,
            "regressed": regressed,
            "candidate": candidate,
        }
        docs = {}
        for role, version_id in requested.items():
            doc = _find_version(db, project_id, version_id)
            if doc is None:
                raise HTTPException(status_code=404, detail=f"Version '{version_id}' was not found in project '{project_id}'.")
            docs[role] = doc
        checks = {
            requested[role]: _parameter_alignment(doc)
            for role, doc in docs.items()
        }
        return {
            "success": True,
            "source": "mongodb",
            "projectId": project_id,
            "versions": requested,
            "configurationChecks": checks,
            "summary": {
                "baselineSchema": checks[baseline]["schemaParameter"],
                "regressedSchema": checks[regressed]["schemaParameter"],
                "candidateSchema": checks[candidate]["schemaParameter"],
                "baselineCommit": checks[baseline]["codeCommit"],
                "regressedCommit": checks[regressed]["codeCommit"],
                "candidateCommit": checks[candidate]["codeCommit"],
                "schemaChanged": checks[baseline]["schemaParameter"] != checks[regressed]["schemaParameter"],
                "codeCommitChanged": checks[regressed]["codeCommit"] != checks[candidate]["codeCommit"],
            },
            "runtimeReplayPerformed": False,
            "databaseWrites": False,
            "note": "This reads the stored tool schema and code commit. It does not execute the agent.",
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Configuration verification unavailable. Check database connectivity.") from exc
    finally:
        if client is not None:
            client.close()


@app.get("/api/overview")
def overview(
    project_id: str = Query("orderbot"),
    baseline: str = Query("A"),
    candidate: str = Query("B"),
    patch: str = Query("C"),
):
    """Return stored pass rates, failure patterns, and the saved finding.

    Reads the runs, events, and findings already saved for the project.
    Pass rates are refreshed through the existing stats aggregation.
    """
    client = None
    try:
        client = get_client()
        db = get_db(client)
        project = db["projects"].find_one(
            {"$or": [{"_id": project_id}, {"projectId": project_id}]},
            {"_id": 1, "name": 1},
        )
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' was not found.")

        rates = success_rate_by_version(db, project_id)
        rate_map = {row["versionId"]: row for row in rates}
        for version_id in (baseline, candidate, patch):
            latencies = [
                doc.get("latencyMs")
                for doc in db["runs"].find(
                    {"projectId": project_id, "versionId": version_id},
                    {"latencyMs": 1, "_id": 0},
                )
            ]
            if version_id in rate_map:
                rate_map[version_id]["medianLatencyMs"] = _median(latencies)

        baseline_cases = _failed_cases(db, project_id, baseline)
        candidate_cases = _failed_cases(db, project_id, candidate)
        all_cases = baseline_cases["all"] | candidate_cases["all"]
        regressed = candidate_cases["failed"] - baseline_cases["failed"]
        persisted = candidate_cases["failed"] & baseline_cases["failed"]
        recovered = baseline_cases["failed"] - candidate_cases["failed"]
        stable = all_cases - baseline_cases["failed"] - candidate_cases["failed"]

        baseline_fingerprints = {
            row["fingerprint"]
            for row in failure_counts_by_fingerprint(db, project_id, baseline)
        }
        pattern_rows = list(db["events"].aggregate([
            {
                "$match": {
                    "projectId": project_id,
                    "versionId": candidate,
                    "type": "error",
                }
            },
            {
                "$lookup": {
                    "from": "runs",
                    "localField": "runId",
                    "foreignField": "_id",
                    "as": "run",
                }
            },
            {"$unwind": {"path": "$run", "preserveNullAndEmptyArrays": True}},
            {
                "$group": {
                    "_id": "$payload.fingerprint",
                    "pattern": {"$first": "$payload.pattern"},
                    "tool": {"$first": "$payload.tool"},
                    "message": {"$first": "$payload.message"},
                    "count": {"$sum": 1},
                    "cases": {"$addToSet": "$run.caseId"},
                }
            },
            {"$sort": {"count": -1}},
        ]))
        patterns = []
        for row in pattern_rows:
            cases = sorted(case for case in row.get("cases") or [] if case)
            fingerprint = row.get("_id") or "unknown"
            is_new = fingerprint not in baseline_fingerprints
            patterns.append({
                "id": fingerprint,
                "errorCategory": row.get("pattern") or "other",
                "description": row.get("message") or row.get("pattern") or "Stored error",
                "affectedCount": len(cases),
                "affectedCases": cases,
                "affectedPct": f"{len(cases)}/{len(all_cases) or len(cases)} cases",
                "targetTool": row.get("tool") or "unknown",
                "eventCount": row.get("count") or 0,
                "isNewRegression": is_new,
                "status": "NEW REGRESSION" if is_new else "ALSO ON BASELINE",
                "firstSeen": candidate,
                "previewSnippet": row.get("message") or "",
            })

        findings = []
        for record in db["findings"].find(
            {"projectId": project_id, "versionId": candidate}
        ).sort("createdAt", -1):
            record.pop("_id", None)
            findings.append(record)

        return {
            "success": True,
            "source": "mongodb",
            "projectId": project_id,
            "projectName": project.get("name") or project_id,
            "versions": {"baseline": baseline, "candidate": candidate, "patch": patch},
            "rates": [rate_map[version_id] for version_id in (baseline, candidate, patch) if version_id in rate_map],
            "cohort": {
                "baseline": baseline,
                "candidate": candidate,
                "totalCases": len(all_cases),
                "regressedCases": len(regressed),
                "persistedFailures": len(persisted),
                "recoveredCases": len(recovered),
                "stableCases": len(stable),
            },
            "patterns": patterns,
            "findings": _json_safe(findings),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Overview is unavailable. Check the database connection and API logs.") from exc
    finally:
        if client is not None:
            client.close()


def _execute_and_persist(db, project_id: str, runner_version: str) -> Dict[str, Any]:
    """Run the local runner for one version and save its runs and events.

    Runs are stored under the same projectId/versionId the analysis reads, with
    unique per-evaluation run IDs and globally increasing case attempts so both
    the unique attempt index and existing A/B/C replay history remain consistent.
    """
    evaluation_id = uuid4().hex[:12]
    # Evaluate in memory first; no DB changes until execution finishes.
    now = datetime.now(timezone.utc)
    result = evaluate_version(version_id=runner_version, project_id=project_id, base_time=now)
    # The runner spaces attempts seconds apart in synthetic time. Lay the attempts back to back,
    # each lasting as long as its own events and ending at `now`, so attempts never interleave
    # and nothing is dated in the future. History orders evaluations by `recordedAt`.
    last_event_ts = {}
    for event in result.events:
        if isinstance(event.get("ts"), datetime):
            run_key = event.get("runId")
            last_event_ts[run_key] = max(event["ts"], last_event_ts.get(run_key, event["ts"]))
    durations = []
    for original in result.runs:
        run_key = original.get("_id") or original.get("runId")
        start = original.get("startedAt")
        if not isinstance(start, datetime):
            continue
        duration = max(last_event_ts.get(run_key, start) - start, timedelta(0)) + timedelta(milliseconds=1)
        durations.append((run_key, start, duration))
    batch_start = now - sum((d for _, _, d in durations), timedelta(0))
    time_shift = {}
    cursor = batch_start
    for run_key, start, duration in durations:
        time_shift[run_key] = start - cursor
        cursor += duration
    run_docs = []
    event_docs = []
    run_id_map = {}
    reserved_attempts = {}

    for original in result.runs:
        old_id = original.get("_id") or original.get("runId")
        new_id = f"run_{evaluation_id}_{original.get('caseId')}_att{original.get('attempt')}"
        run_id_map[old_id] = new_id
        case_id = str(original.get("caseId"))
        reserved_attempts[old_id] = next_custom_attempt(db, project_id, runner_version, case_id)
        run_doc = dict(original)
        run_doc["_id"] = new_id
        run_doc["runId"] = new_id
        run_doc["projectId"] = project_id
        run_doc["versionId"] = runner_version
        run_doc["caseId"] = case_id
        run_doc["attempt"] = reserved_attempts[old_id]
        run_doc["evaluationId"] = evaluation_id
        run_doc["recordedAt"] = now
        run_doc["status"] = "pass" if str(run_doc.get("status", "")).lower() in {"pass", "passed"} else "fail"
        run_doc["latencyMs"] = int(run_doc.get("latencyMs") or 0)
        if not isinstance(run_doc.get("startedAt"), datetime):
            run_doc["startedAt"] = now
        elif old_id in time_shift:
            run_doc["startedAt"] = run_doc["startedAt"] - time_shift[old_id]
        run_docs.append(run_doc)

    for original_event in result.events:
        event = dict(original_event)
        old_run_id = event.get("runId")
        new_run_id = run_id_map.get(old_run_id)
        if not new_run_id:
            continue
        seq = int(event.get("seq") or 1)
        event["runId"] = new_run_id
        event["projectId"] = project_id
        event["versionId"] = runner_version
        event["eventId"] = compute_event_id(new_run_id, seq, event.get("type"))
        event["seq"] = seq
        if not isinstance(event.get("ts"), datetime):
            event["ts"] = now
        elif old_run_id in time_shift:
            event["ts"] = event["ts"] - time_shift[old_run_id]
        event_docs.append(event)

    inserted_runs = 0
    duplicate_runs = 0
    for run_doc in run_docs:
        try:
            db["runs"].insert_one(run_doc)
            inserted_runs += 1
        except Exception as exc:
            if getattr(exc, "code", None) == 11000:
                duplicate_runs += 1
            else:
                raise

    event_result = insert_events_safe(db, event_docs)
    return {
        "projectId": project_id,
        "versionId": runner_version,
        "evaluationId": evaluation_id,
        "runsGenerated": len(run_docs),
        "runsInserted": inserted_runs,
        "runsDuplicate": duplicate_runs,
        "eventsGenerated": len(event_docs),
        "eventsInserted": event_result["inserted"],
        "eventsDuplicate": event_result["duplicates"],
        "eventRejections": event_result["rejected"][:10],
        "runnerStats": result.stats,
    }


def _resolve_runner_target(db, project_id: str, version_id: str) -> str:
    """Map a request to a stored, runner-supported version or raise an HTTP error."""
    runner_version = VERSION_MAP.get(version_id)
    if runner_version is None:
        raise HTTPException(status_code=400, detail="Unknown versionId. Expected A, B, or C (or version-a/b/c).")
    if _find_version(db, project_id, runner_version) is None:
        raise HTTPException(
            status_code=404,
            detail=f"Version '{runner_version}' is not registered in project '{project_id}'. Seed the demo first.",
        )
    return runner_version


@app.post("/api/evaluate-and-save")
def evaluate_and_save(request: ReplayRequest):
    """
    Execute the repository's local runner and persist the result to MongoDB.

    This executes local A/B/C manifests, not the agentConfig stored in Atlas.
    Runs are saved under the canonical demo project so analysis and fix
    verification read exactly what was executed.
    """
    project_id = PROJECT_ALIASES.get(request.projectId)
    if project_id is None:
        raise HTTPException(status_code=400, detail=f"Only the {DEMO_PROJECT_ID} demo project can be executed by this endpoint.")
    client = None
    try:
        client = get_client()
        db = get_db(client)
        runner_version = _resolve_runner_target(db, project_id, request.versionId)
        saved = _execute_and_persist(db, project_id, runner_version)
        if saved["eventRejections"]:
            return {
                "success": False,
                "persisted": False,
                **saved,
                "message": "Some events were rejected by MongoDB. Inspect the database validator and logs.",
            }
        return {
            "success": True,
            "persisted": True,
            "source": "mongodb",
            **saved,
            "historyUrl": f"/api/history?project_id={project_id}&version_id={runner_version}",
            "note": "Results were generated by local repository manifests, then saved to MongoDB. Atlas agentConfig was not executed.",
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Evaluation or MongoDB persistence failed. Check backend logs and collection validators.") from exc
    finally:
        if client is not None:
            client.close()


@app.post("/api/verify")
def verify(request: VerifyRequest):
    """Fix Verification Gatekeeper.

    Optionally executes the fix version first (execute=true), then compares the
    stored fix runs against the regressed version and the baseline. Every
    verification is saved to the verifications collection.
    """
    project_id = PROJECT_ALIASES.get(request.projectId, request.projectId)
    client = None
    try:
        client = get_client()
        db = get_db(client)
        aliases = VERSION_MAP if project_id == DEMO_PROJECT_ID else {}
        requested = {
            "badVersionId": aliases.get(request.badVersionId, request.badVersionId),
            "fixVersionId": aliases.get(request.fixVersionId, request.fixVersionId),
            "baselineVersionId": aliases.get(request.baselineVersionId, request.baselineVersionId),
        }
        for field, version_id in requested.items():
            if version_id is not None and _find_version(db, project_id, version_id) is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"{field} '{version_id}' is not registered in project '{project_id}'.",
                )

        execution = None
        if request.execute:
            if project_id != DEMO_PROJECT_ID:
                raise HTTPException(status_code=400, detail=f"execute=true is only supported for the {DEMO_PROJECT_ID} demo project.")
            runner_version = _resolve_runner_target(db, project_id, requested["fixVersionId"])
            execution = _execute_and_persist(db, project_id, runner_version)
            if execution["eventRejections"]:
                raise HTTPException(status_code=503, detail="Verification runs were rejected by MongoDB validators.")

        outcome = verify_fix(
            db,
            project_id,
            bad_version_id=requested["badVersionId"],
            fix_version_id=requested["fixVersionId"],
            baseline_version_id=requested["baselineVersionId"],
            min_runs=request.minRuns,
        )
        record = {
            "_id": f"ver_{uuid4().hex[:12]}",
            "projectId": project_id,
            **requested,
            "executed": execution is not None,
            "evaluationId": execution["evaluationId"] if execution else None,
            "createdAt": datetime.now(timezone.utc),
            **outcome,
        }
        db["verifications"].insert_one(record)
        return {
            "success": True,
            "source": "mongodb",
            "verificationId": record["_id"],
            "execution": execution,
            **_json_safe({k: v for k, v in record.items() if k != "_id"}),
        }
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Fix verification unavailable. Check the database connection and API logs.") from exc
    finally:
        if client is not None:
            client.close()


@app.post("/api/replay")
def replay(request: ReplayRequest):
    """Run a local replay without database writes."""
    runner_version = VERSION_MAP.get(request.versionId)
    if runner_version is None:
        raise HTTPException(status_code=400, detail="Unknown versionId. Expected version-a, version-b, version-c, A, B, or C.")
    if request.projectId not in PROJECT_ALIASES:
        raise HTTPException(status_code=400, detail="Unsupported projectId.")
    baseline_version = VERSION_MAP.get(request.baselineVersionId) if request.baselineVersionId else None
    if request.baselineVersionId and baseline_version is None:
        raise HTTPException(status_code=400, detail="Unknown baselineVersionId.")
    try:
        baseline_report = None
        if baseline_version:
            from runner.evaluator import evaluate_all_versions
            baseline_report = evaluate_all_versions(project_id="orderbot", version_ids=(baseline_version,))
        result = replay_version(
            version_id=runner_version,
            baseline=baseline_report,
            project_id="orderbot",
            baseline_version_id=baseline_version,
        )
        return {
            "success": True,
            "persisted": False,
            "source": "local-runner",
            "requestedProjectId": request.projectId,
            "requestedVersionId": request.versionId,
            "requestedBaselineVersionId": request.baselineVersionId,
            "result": result,
            "note": "Local runner replay only; no Atlas records were written.",
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Replay execution failed. Check backend logs.") from exc
