from typing import Dict, Any, List

def calculate_release_verdict(
    base_metrics: Dict[str, Any],
    target_metrics: Dict[str, Any],
    culprits: List[Dict[str, Any]],
    blast_radius: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Computes an evidence-based release verdict (GO, NO-GO, REVIEW_REQUIRED)
    with explicit reasoning for CI/CD gates.
    """
    base_pass_rate = base_metrics.get("passRate", 100.0)
    target_pass_rate = target_metrics.get("passRate", 100.0)
    pass_delta = target_pass_rate - base_pass_rate

    reasons = []
    has_critical_culprit = any(c.get("confidence", 0) >= 0.8 and c.get("changeType") == "TOOL_SCHEMA_MISMATCH" for c in culprits)

    if pass_delta <= -15.0 or has_critical_culprit:
        status = "NO_GO"
        if pass_delta < 0:
            reasons.append(f"Pass rate regressed by {abs(round(pass_delta, 1))}% (from {base_pass_rate}% to {target_pass_rate}%).")
        if has_critical_culprit:
            top_culprit = next((c for c in culprits if c.get("confidence", 0) >= 0.8), None)
            if top_culprit:
                reasons.append(f"High-confidence culprit identified: {top_culprit.get('title')}.")
        if blast_radius.get("severity") in ("CRITICAL", "HIGH"):
            reasons.append(f"Blast radius severity is {blast_radius.get('severity')} affecting {blast_radius.get('affectedTestCasesCount')} scenarios.")

    elif pass_delta < 0 or target_metrics.get("p95LatencyMs", 0) > (base_metrics.get("p95LatencyMs", 0) * 1.5):
        status = "REVIEW_REQUIRED"
        if pass_delta < 0:
            reasons.append(f"Moderate pass rate drop of {abs(round(pass_delta, 1))}%.")
        if target_metrics.get("p95LatencyMs", 0) > (base_metrics.get("p95LatencyMs", 0) * 1.5):
            reasons.append(f"P95 latency increased significantly.")
    else:
        status = "GO"
        reasons.append(f"Pass rate maintained or improved ({target_pass_rate}% vs {base_pass_rate}%).")
        if not culprits:
            reasons.append("Zero breaking schema or prompt discrepancies detected.")

    return {
        "verdict": status,
        "passRateDelta": round(pass_delta, 1),
        "reasons": reasons,
        "recommendation": (
            "BLOCK RELEASE: Critical regression detected. Resolve culprit schema or prompt mismatch before deploying."
            if status == "NO_GO" else
            "MANUAL AUDIT: Latency or minor discrepancy requires developer review."
            if status == "REVIEW_REQUIRED" else
            "READY FOR DEPLOYMENT: Release meets performance and reliability thresholds."
        )
    }
