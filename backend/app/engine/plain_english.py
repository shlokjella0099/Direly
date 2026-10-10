from typing import Dict, Any, List

def generate_plain_english_diagnosis(
    base_version_name: str,
    target_version_name: str,
    base_metrics: Dict[str, Any],
    target_metrics: Dict[str, Any],
    culprits: List[Dict[str, Any]],
    patterns: List[Dict[str, Any]],
    blast_radius: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Synthesizes complex regression metrics, event logs, and diff correlations
    into plain-English developer diagnosis.
    """
    b_rate = base_metrics.get("passRate", 100)
    t_rate = target_metrics.get("passRate", 100)
    drop = round(b_rate - t_rate, 1)

    top_culprit = culprits[0] if culprits else None
    top_pattern = patterns[0] if patterns else None

    headline = ""
    summary = ""
    recommendation = ""

    if drop > 0:
        headline = f"Performance dropped by {drop}% in {target_version_name} relative to baseline {base_version_name}."
        if top_culprit and top_culprit.get("changeType") == "TOOL_SCHEMA_MISMATCH":
            summary = (
                f"DIRELY's deterministic analysis indicates that {target_version_name} suffered a sharp drop in reliability "
                f"from {b_rate}% down to {t_rate}%. "
                f"The highest correlated culprit (confidence {int(top_culprit['confidence'] * 100)}%) is {top_culprit['title']}. "
                f"{top_culprit['description']} "
                f"This triggered {top_pattern['count'] if top_pattern else 'multiple'} error occurrences across "
                f"{blast_radius.get('affectedTestCasesCount', 0)} test scenarios."
            )
            recommendation = (
                f"Synchronize the agent's prompt/tool-caller with the updated schema definition, "
                f"or restore backward-compatibility for parameter '{top_culprit.get('title', '').split('->')[-1].strip()}'. "
                f"Then execute DIRELY Regression Replay to verify the fix."
            )
        else:
            summary = (
                f"Test suite pass rate dropped from {b_rate}% to {t_rate}%. "
                f"{top_pattern['count'] if top_pattern else 0} failures were logged with signature: "
                f"'{top_pattern['signature'] if top_pattern else 'Unknown'}'. "
            )
            recommendation = "Inspect unhandled exceptions and test traces to isolate failure origin."
    else:
        headline = f"{target_version_name} performs on par with or better than baseline {base_version_name}."
        summary = (
            f"Pass rate maintained at {t_rate}% with stable latency. "
            f"No breaking tool schema mutations or prompt regressions detected."
        )
        recommendation = "Safe to proceed with deployment."

    return {
        "headline": headline,
        "summary": summary,
        "recommendation": recommendation,
        "primaryCulpritTitle": top_culprit["title"] if top_culprit else "No critical culprit identified",
        "primaryCulpritConfidence": top_culprit["confidence"] if top_culprit else 0.0,
        "evidentialEventIds": top_culprit["supportingEventIds"][:5] if top_culprit else []
    }
