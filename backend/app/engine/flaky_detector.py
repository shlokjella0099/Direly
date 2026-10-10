from typing import List, Dict, Any
from collections import defaultdict

def detect_flaky_failures(runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Identifies test cases that exhibit non-deterministic pass/fail outcomes
    under the same version conditions.
    """
    case_history = defaultdict(lambda: {"passed": 0, "failed": 0, "runIds": []})

    for r in runs:
        t_id = r.get("testCaseId")
        if not t_id:
            continue
        status = r.get("status")
        case_history[t_id]["runIds"].append(r.get("runId"))
        if status == "PASSED":
            case_history[t_id]["passed"] += 1
        elif status in ("FAILED", "ERROR"):
            case_history[t_id]["failed"] += 1

    flaky_cases = []
    for test_id, stats in case_history.items():
        total = stats["passed"] + stats["failed"]
        if stats["passed"] > 0 and stats["failed"] > 0:
            flakiness_score = round(min(stats["passed"], stats["failed"]) / total, 2)
            flaky_cases.append({
                "testCaseId": test_id,
                "flakinessScore": flakiness_score,
                "passedRuns": stats["passed"],
                "failedRuns": stats["failed"],
                "totalRuns": total,
                "riskLevel": "HIGH" if flakiness_score >= 0.4 else "MODERATE",
                "sampleRunIds": stats["runIds"][:5]
            })

    flaky_cases.sort(key=lambda x: x["flakinessScore"], reverse=True)
    return flaky_cases
