import re
import hashlib
from typing import List, Dict, Any
from app.engine.redaction import redact_sensitive_data

# Patterns to normalize dynamic tokens in error messages
UUID_RE = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', re.I)
ORDER_ID_RE = re.compile(r'(ord|order|usr|user|item|txn)[-_]?[0-9a-zA-Z]+', re.I)
NUM_RE = re.compile(r'\b\d+\b')
TIMESTAMP_RE = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?')

def normalize_error_message(msg: str) -> str:
    """Normalizes dynamic tokens so similar errors cluster into the same signature."""
    if not msg:
        return "Unknown failure"
    s = str(msg)
    s = TIMESTAMP_RE.sub("<TIMESTAMP>", s)
    s = UUID_RE.sub("<UUID>", s)
    s = ORDER_ID_RE.sub("<ENTITY_ID>", s)
    s = NUM_RE.sub("<NUM>", s)
    # Collapse multiple whitespaces
    s = re.sub(r'\s+', ' ', s).strip()
    return s

def group_failure_patterns(failed_events: List[Dict[str, Any]], failed_runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Groups errors deterministically into clusters.
    Returns ranked failure patterns with counts, percentages, and supporting event IDs.
    """
    groups = {}

    # 1. Group failed events
    for ev in failed_events:
        err = ev.get("error")
        err_msg = ""
        err_type = "AgentError"
        if isinstance(err, dict):
            err_msg = err.get("message") or err.get("detail") or str(err)
            err_type = err.get("type") or "ToolExecutionError"
        elif isinstance(err, str):
            err_msg = err
            if "validation" in err.lower() or "schema" in err.lower():
                err_type = "SchemaValidationError"
            elif "missing" in err.lower():
                err_type = "MissingParameterError"
            elif "timeout" in err.lower():
                err_type = "TimeoutError"
        else:
            err_msg = str(err or ev.get("status", "FAILURE"))

        normalized = normalize_error_message(err_msg)
        tool_name = ev.get("name") or "core_agent"
        key = f"{tool_name}::{err_type}::{normalized}"

        if key not in groups:
            pattern_id = "pat_" + hashlib.md5(key.encode()).hexdigest()[:8]
            groups[key] = {
                "patternId": pattern_id,
                "errorType": err_type,
                "toolName": tool_name,
                "signature": normalized,
                "rawSample": err_msg,
                "count": 0,
                "affectedTestCases": set(),
                "supportingEventIds": [],
                "sampleInput": redact_sensitive_data(ev.get("inputPayload") or {})
            }

        groups[key]["count"] += 1
        groups[key]["affectedTestCases"].add(ev.get("testCaseId"))
        if ev.get("eventId") and ev.get("eventId") not in groups[key]["supportingEventIds"]:
            groups[key]["supportingEventIds"].append(ev.get("eventId"))

    # 2. Also incorporate failed runs that didn't generate explicit error events
    for r in failed_runs:
        t_id = r.get("testCaseId")
        # Check if already covered by an event
        covered = any(t_id in g["affectedTestCases"] for g in groups.values())
        if not covered and r.get("errorMessage"):
            err_msg = r.get("errorMessage")
            normalized = normalize_error_message(err_msg)
            key = f"runner::RunError::{normalized}"
            if key not in groups:
                pattern_id = "pat_" + hashlib.md5(key.encode()).hexdigest()[:8]
                groups[key] = {
                    "patternId": pattern_id,
                    "errorType": "RunExecutionError",
                    "toolName": "agent_runner",
                    "signature": normalized,
                    "rawSample": err_msg,
                    "count": 0,
                    "affectedTestCases": set(),
                    "supportingEventIds": [],
                    "sampleInput": {}
                }
            groups[key]["count"] += 1
            groups[key]["affectedTestCases"].add(t_id)

    total_failures = sum(g["count"] for g in groups.values()) or 1
    result = []
    for g in groups.values():
        g_dict = dict(g)
        g_dict["affectedTestCases"] = sorted(list(g["affectedTestCases"]))
        g_dict["percentage"] = round((g["count"] / total_failures) * 100, 1)
        result.append(g_dict)

    # Sort descending by count
    result.sort(key=lambda x: x["count"], reverse=True)
    return result
