from typing import Dict, Any, List
import statistics
from app.engine.failure_grouper import group_failure_patterns
from app.engine.culprit_ranker import rank_culprits
from app.engine.flaky_detector import detect_flaky_failures
from app.engine.blast_radius import analyze_blast_radius
from app.engine.verdict import calculate_release_verdict
from app.engine.plain_english import generate_plain_english_diagnosis

def compute_version_metrics(runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Calculates aggregate performance, latency, and token metrics for a set of runs."""
    total = len(runs)
    if total == 0:
        return {
            "totalRuns": 0,
            "passedRuns": 0,
            "failedRuns": 0,
            "passRate": 0.0,
            "avgLatencyMs": 0.0,
            "p50LatencyMs": 0.0,
            "p95LatencyMs": 0.0,
            "totalTokens": 0,
            "avgTokens": 0.0,
            "totalCost": 0.0
        }

    passed = [r for r in runs if r.get("status") == "PASSED"]
    failed = [r for r in runs if r.get("status") in ("FAILED", "ERROR")]
    latencies = [float(r.get("latencyMs", 0.0)) for r in runs]
    latencies.sort()
    tokens = [int(r.get("tokensUsed", 0)) for r in runs]
    costs = [float(r.get("cost", 0.0)) for r in runs]

    p50_idx = int(0.50 * (len(latencies) - 1))
    p95_idx = int(0.95 * (len(latencies) - 1))

    return {
        "totalRuns": total,
        "passedRuns": len(passed),
        "failedRuns": len(failed),
        "passRate": round((len(passed) / total) * 100, 1),
        "avgLatencyMs": round(statistics.mean(latencies), 1) if latencies else 0.0,
        "p50LatencyMs": round(latencies[p50_idx], 1) if latencies else 0.0,
        "p95LatencyMs": round(latencies[p95_idx], 1) if latencies else 0.0,
        "totalTokens": sum(tokens),
        "avgTokens": round(statistics.mean(tokens), 1) if tokens else 0.0,
        "totalCost": round(sum(costs), 4)
    }

def compare_versions(
    base_version_doc: Dict[str, Any],
    target_version_doc: Dict[str, Any],
    base_runs: List[Dict[str, Any]],
    target_runs: List[Dict[str, Any]],
    target_events: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Executes full DIRELY deterministic comparison workflow:
    Detect -> Diagnose -> Formulate Evidence.
    """
    base_metrics = compute_version_metrics(base_runs)
    target_metrics = compute_version_metrics(target_runs)

    # Filter target failed items
    failed_target_runs = [r for r in target_runs if r.get("status") in ("FAILED", "ERROR")]
    failed_target_events = [e for e in target_events if e.get("status") in ("FAILURE", "ERROR")]

    # Feature 2: Group failures
    failure_patterns = group_failure_patterns(failed_target_events, failed_target_runs)

    # Feature 3: Rank culprits
    culprits = rank_culprits(base_version_doc, target_version_doc, failure_patterns, failed_target_events)

    # Feature 4: Flaky failure detection
    flaky_cases = detect_flaky_failures(target_runs)

    # Feature 5: Blast radius analysis
    blast_radius = analyze_blast_radius(target_runs, failed_target_runs, failed_target_events)

    # Feature 8: Release verdict
    verdict_report = calculate_release_verdict(base_metrics, target_metrics, culprits, blast_radius)

    # Feature 12: Plain English diagnosis
    plain_english = generate_plain_english_diagnosis(
        base_version_doc.get("name", base_version_doc.get("versionId")),
        target_version_doc.get("name", target_version_doc.get("versionId")),
        base_metrics,
        target_metrics,
        culprits,
        failure_patterns,
        blast_radius
    )

    metrics_delta = {
        "passRateDelta": round(target_metrics["passRate"] - base_metrics["passRate"], 1),
        "avgLatencyDeltaMs": round(target_metrics["avgLatencyMs"] - base_metrics["avgLatencyMs"], 1),
        "p95LatencyDeltaMs": round(target_metrics["p95LatencyMs"] - base_metrics["p95LatencyMs"], 1),
        "tokenDelta": target_metrics["totalTokens"] - base_metrics["totalTokens"],
        "costDelta": round(target_metrics["totalCost"] - base_metrics["totalCost"], 4)
    }

    return {
        "baseVersion": {
            "versionId": base_version_doc.get("versionId"),
            "name": base_version_doc.get("name"),
            "metrics": base_metrics
        },
        "targetVersion": {
            "versionId": target_version_doc.get("versionId"),
            "name": target_version_doc.get("name"),
            "metrics": target_metrics
        },
        "metricsDelta": metrics_delta,
        "verdict": verdict_report,
        "plainEnglishDiagnosis": plain_english,
        "culprits": culprits,
        "failurePatterns": failure_patterns,
        "blastRadius": blast_radius,
        "flakyCases": flaky_cases
    }
