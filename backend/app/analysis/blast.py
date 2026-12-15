"""Blast-radius analysis from a project's declared dependencyMap."""

from collections import deque
from typing import Any, Dict, List, Optional, Set

from pymongo.database import Database


def _dependents(dependency_map: Dict[str, List[str]], root: str) -> List[Dict[str, Any]]:
    """Breadth-first walk of everything that depends on root, with its distance."""
    seen: Set[str] = {root}
    found: List[Dict[str, Any]] = []
    queue = deque([(root, 0)])
    while queue:
        node, depth = queue.popleft()
        for child in dependency_map.get(node) or []:
            if child not in seen:
                seen.add(child)
                found.append({"name": child, "depth": depth + 1, "via": node})
                queue.append((child, depth + 1))
    return found


def _failed_cases_calling(db: Database, project_id: str, version_id: str, tools: List[str]) -> Dict[str, Set[str]]:
    """For each tool, the cases with a failed run in which that tool was called or errored."""
    pipeline: List[Dict[str, Any]] = [
        {
            "$match": {
                "projectId": project_id,
                "versionId": version_id,
                "type": {"$in": ["tool_call", "error"]},
                "payload.tool": {"$in": tools},
            }
        },
        {"$lookup": {"from": "runs", "localField": "runId", "foreignField": "_id", "as": "run"}},
        {"$unwind": "$run"},
        {"$match": {"run.status": "fail"}},
        {"$group": {"_id": "$payload.tool", "cases": {"$addToSet": "$run.caseId"}}},
    ]
    return {row["_id"]: set(row["cases"]) for row in db["events"].aggregate(pipeline)}


def blast_radius(
    db: Database, project_id: str, component_or_tool: str, version_id: Optional[str] = None
) -> Dict[str, Any]:
    """Declared and observed impact of a broken tool or component.

    Dependencies come only from projects.dependencyMap; none are inferred. When
    version_id is given, each declared dependent is matched against failed runs
    of that version so declared risk and observed damage are reported separately.
    """
    project = db["projects"].find_one({"$or": [{"_id": project_id}, {"projectId": project_id}]})
    if project is None:
        return {"status": "project_not_found", "projectId": project_id}
    dependency_map = project.get("dependencyMap") or {}
    if not dependency_map:
        return {
            "status": "no_dependency_map",
            "projectId": project_id,
            "target": component_or_tool,
            "reason": "The project has no dependencyMap, so downstream impact cannot be determined.",
        }

    dependents = _dependents(dependency_map, component_or_tool)
    known = set(dependency_map) | {d for deps in dependency_map.values() for d in deps or []}
    result: Dict[str, Any] = {
        "status": "ok",
        "projectId": project_id,
        "target": component_or_tool,
        "inDependencyMap": component_or_tool in known,
        "declaredDependents": dependents,
        "limits": "Declared dependencies come from projects.dependencyMap; none are inferred.",
    }
    if version_id is None:
        return result

    names = [component_or_tool] + [d["name"] for d in dependents]
    failed_by_tool = _failed_cases_calling(db, project_id, version_id, names)
    total_cases = len(db["runs"].distinct("caseId", {"projectId": project_id, "versionId": version_id}))
    if not total_cases:
        result.update({
            "status": "no_runs",
            "versionId": version_id,
            "reason": f"Version {version_id} has no stored runs, so observed impact cannot be measured.",
        })
        return result
    affected: Set[str] = set().union(*failed_by_tool.values()) if failed_by_tool else set()
    result.update({
        "versionId": version_id,
        "observed": [
            {
                "name": name,
                "failedCases": sorted(failed_by_tool.get(name, set())),
                "evidence": "failed runs observed" if failed_by_tool.get(name) else "declared only; no failed runs observed",
            }
            for name in names
        ],
        "affectedCases": sorted(affected),
        "totalCases": total_cases,
        "impactRate": round(len(affected) / total_cases, 4),
    })
    return result
