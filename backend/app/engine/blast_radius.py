from typing import List, Dict, Any, Set

def analyze_blast_radius(
    total_runs: List[Dict[str, Any]],
    failed_runs: List[Dict[str, Any]],
    failed_events: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Computes regression blast radius across test suites, tool domains, and functional areas.
    """
    total_test_ids: Set[str] = {r.get("testCaseId") for r in total_runs if r.get("testCaseId")}
    failed_test_ids: Set[str] = {r.get("testCaseId") for r in failed_runs if r.get("testCaseId")}
    
    total_count = max(len(total_test_ids), 1)
    failed_count = len(failed_test_ids)
    impact_rate = round((failed_count / total_count) * 100, 1)

    # Detect affected tools & domains
    affected_tools = set()
    for ev in failed_events:
        tool_name = ev.get("name")
        if tool_name:
            affected_tools.add(tool_name)

    # Infer domain categories from testCaseIds or tool names
    affected_domains = set()
    for t_id in failed_test_ids:
        parts = t_id.split("-")
        domain = parts[0].capitalize() if parts else "General"
        affected_domains.add(domain)

    # Determine severity
    if impact_rate >= 50:
        severity = "CRITICAL"
        risk_description = "Majority of test scenarios compromised. Immediate rollback recommended."
    elif impact_rate >= 25:
        severity = "HIGH"
        risk_description = "Substantial regression affecting core agent workflows."
    elif impact_rate > 0:
        severity = "MODERATE"
        risk_description = "Localized regression confined to specific sub-features."
    else:
        severity = "NONE"
        risk_description = "No regression detected."

    return {
        "severity": severity,
        "impactRate": impact_rate,
        "totalTestCases": len(total_test_ids),
        "affectedTestCasesCount": failed_count,
        "affectedTestCaseIds": sorted(list(failed_test_ids)),
        "affectedTools": sorted(list(affected_tools)),
        "affectedDomains": sorted(list(affected_domains)),
        "riskDescription": risk_description
    }
