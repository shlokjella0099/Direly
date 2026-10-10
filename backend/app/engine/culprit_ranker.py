import hashlib
from typing import Dict, Any, List

def extract_schema_diffs(base_tools: List[Dict[str, Any]], target_tools: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compares tool schemas between versions to detect renamed, added, or removed parameters."""
    diffs = []
    base_map = {t.get("name"): t for t in base_tools if isinstance(t, dict) and t.get("name")}
    target_map = {t.get("name"): t for t in target_tools if isinstance(t, dict) and t.get("name")}

    for name, t_tool in target_map.items():
        if name in base_map:
            b_tool = base_map[name]
            b_params = b_tool.get("parameters", {}).get("properties", {})
            t_params = t_tool.get("parameters", {}).get("properties", {})

            b_keys = set(b_params.keys())
            t_keys = set(t_params.keys())

            # Detect renamed parameters (e.g., order_id -> orderId)
            removed_keys = b_keys - t_keys
            added_keys = t_keys - b_keys

            for r_k in removed_keys:
                for a_k in added_keys:
                    # Check camelCase vs snake_case similarity
                    norm_r = r_k.replace("_", "").lower()
                    norm_a = a_k.replace("_", "").lower()
                    if norm_r == norm_a:
                        diffs.append({
                            "type": "PARAM_RENAMED",
                            "tool": name,
                            "oldParam": r_k,
                            "newParam": a_k,
                            "description": f"Tool '{name}' renamed parameter '{r_k}' to '{a_k}'"
                        })
            
            # Detect added required parameters
            t_req = set(t_tool.get("parameters", {}).get("required", []))
            b_req = set(b_tool.get("parameters", {}).get("required", []))
            new_req = t_req - b_req
            for req_param in new_req:
                if not any(d.get("newParam") == req_param for d in diffs):
                    diffs.append({
                        "type": "NEW_REQUIRED_PARAM",
                        "tool": name,
                        "param": req_param,
                        "description": f"Tool '{name}' added new required parameter '{req_param}'"
                    })
        else:
            diffs.append({
                "type": "NEW_TOOL_ADDED",
                "tool": name,
                "description": f"New tool '{name}' introduced"
            })

    for name in base_map:
        if name not in target_map:
            diffs.append({
                "type": "TOOL_REMOVED",
                "tool": name,
                "description": f"Tool '{name}' was removed in target version"
            })

    return diffs

def extract_prompt_diffs(base_prompt: str, target_prompt: str) -> List[Dict[str, Any]]:
    diffs = []
    if base_prompt != target_prompt:
        diffs.append({
            "type": "PROMPT_CHANGED",
            "component": "system_prompt",
            "description": "System prompt modified between versions"
        })
    return diffs

def rank_culprits(
    base_version: Dict[str, Any],
    target_version: Dict[str, Any],
    failure_patterns: List[Dict[str, Any]],
    failed_events: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """
    Deterministically ranks likely culprits based on detected code/schema changes
    and structural correlation with observed failure patterns.
    """
    b_config = base_version.get("agentConfig", {})
    t_config = target_version.get("agentConfig", {})

    b_tools = b_config.get("toolSchemas", [])
    t_tools = t_config.get("toolSchemas", [])

    schema_diffs = extract_schema_diffs(b_tools, t_tools)
    prompt_diffs = extract_prompt_diffs(
        b_config.get("systemPrompt", ""),
        t_config.get("systemPrompt", "")
    )

    candidates = []

    # 1. Correlate Schema Diffs with Failures
    for diff in schema_diffs:
        tool_name = diff.get("tool")
        old_param = diff.get("oldParam")
        new_param = diff.get("newParam")

        matching_event_ids = []
        pattern_matches = 0

        # Scan events for actual invocations matching the diff
        for ev in failed_events:
            ev_tool = ev.get("name")
            ev_input = ev.get("inputPayload") or {}
            ev_err = str(ev.get("error") or "")
            ev_id = ev.get("eventId")

            if ev_tool == tool_name:
                has_old = old_param and old_param in ev_input
                lacks_new = new_param and new_param not in ev_input
                err_mentions = (new_param and new_param.lower() in ev_err.lower()) or (old_param and old_param.lower() in ev_err.lower())

                if (has_old and lacks_new) or err_mentions:
                    if ev_id and ev_id not in matching_event_ids:
                        matching_event_ids.append(ev_id)

        # Scan patterns
        for pat in failure_patterns:
            if pat.get("toolName") == tool_name:
                sig = pat.get("signature", "").lower()
                if (new_param and new_param.lower() in sig) or (old_param and old_param.lower() in sig) or "validation" in sig:
                    pattern_matches += pat.get("count", 1)
                    for eid in pat.get("supportingEventIds", []):
                        if eid not in matching_event_ids:
                            matching_event_ids.append(eid)

        # Calculate deterministic confidence
        confidence = 0.40
        if matching_event_ids:
            confidence = min(0.95, 0.70 + (0.05 * len(matching_event_ids)))
        elif pattern_matches > 0:
            confidence = 0.65

        candidates.append({
            "component": f"tools.{tool_name}.schema",
            "changeType": "TOOL_SCHEMA_MISMATCH",
            "title": f"Schema Mismatch in '{tool_name}' ({old_param} -> {new_param})" if old_param else f"Tool Schema Change in '{tool_name}'",
            "description": (
                f"Tool schema renamed parameter '{old_param}' to '{new_param}'. "
                f"However, the agent continues transmitting '{old_param}', triggering validation rejections."
                if old_param else diff.get("description")
            ),
            "confidence": round(confidence, 2),
            "confidenceLevel": "HIGH" if confidence >= 0.75 else ("MEDIUM" if confidence >= 0.5 else "LOW"),
            "supportingEventIds": matching_event_ids,
            "evidenceCount": len(matching_event_ids),
            "disclaimer": "Diagnostic findings reflect observed structural correlation and event traces; inspect diff to confirm root causation."
        })

    # 2. Correlate Prompt Diffs
    for p_diff in prompt_diffs:
        # If there are failures not explained by schema diffs
        unexplained_events = [ev.get("eventId") for ev in failed_events if ev.get("eventId") not in [e for c in candidates for e in c["supportingEventIds"]]]
        confidence = 0.35 if candidates else 0.60
        candidates.append({
            "component": "agent.system_prompt",
            "changeType": "SYSTEM_PROMPT_MUTATION",
            "title": "System Prompt Modification",
            "description": "Agent system instructions were updated. Changes in directive phrasing may affect tool decision flow.",
            "confidence": round(confidence, 2),
            "confidenceLevel": "MEDIUM" if confidence >= 0.5 else "LOW",
            "supportingEventIds": unexplained_events[:5],
            "evidenceCount": len(unexplained_events[:5]),
            "disclaimer": "Diagnostic findings reflect observed structural correlation; inspect diff to confirm root causation."
        })

    # Sort descending by confidence
    candidates.sort(key=lambda x: x["confidence"], reverse=True)

    # Assign rank numbers
    for idx, c in enumerate(candidates, 1):
        c["rank"] = idx
        c["culpritId"] = f"culprit_{idx}"

    return candidates
