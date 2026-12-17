"""Stable custom project snapshots and bounded execution evidence helpers."""

from datetime import datetime, timezone
import hashlib
import json
import math
import re
from typing import Any, Dict

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from backend.app.analysis.compare import compute_manifest_hashes


def custom_snapshot(project_id: str, staged_dir) -> Dict[str, Any]:
    """Build a deterministic, source-free custom version snapshot from staged files.

    Args:
        project_id: Owning project identifier.
        staged_dir: Directory containing the validated staged project files.

    Returns:
        Dict with components, hashes, manifestHash, and a project-scoped versionId.
    """
    files = {}
    for path in sorted(staged_dir.iterdir(), key=lambda item: item.name):
        if path.is_file() and not path.is_symlink():
            files[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()

    components = {
        "prompt": "",
        "tools": [],
        "model": {},
        "retrieval": {},
        "code": {"entrypoint": "main.py", "files": files},
    }
    manifest = compute_manifest_hashes(components)
    # Length-prefixing the literal project ID makes the project scope injective,
    # avoiding cross-project ID collisions while keeping snapshots deterministic.
    version_id = f"custom-{len(project_id)}-{project_id}-{manifest['manifestHash']}"
    return {
        "versionId": version_id,
        "components": components,
        "hashes": manifest["hashes"],
        "manifestHash": manifest["manifestHash"],
    }


def resolve_custom_version(db, project_id: str, staged_dir) -> Dict[str, Any]:
    """Reuse or create the stable custom version representing staged file contents.

    Args:
        db: Target MongoDB database.
        project_id: Owning project identifier.
        staged_dir: Directory containing validated staged project files.

    Returns:
        Dict with versionId, persisted, created, and manifestHash.
    """
    snapshot = custom_snapshot(project_id, staged_dir)
    existing = db["versions"].find_one({"_id": snapshot["versionId"], "projectId": project_id})
    if existing:
        return {
            "versionId": snapshot["versionId"],
            "persisted": True,
            "created": False,
            "manifestHash": snapshot["manifestHash"],
        }

    version_doc = {
        "_id": snapshot["versionId"],
        "projectId": project_id,
        "versionId": snapshot["versionId"],
        "label": f"Custom execution {snapshot['manifestHash'][:12]}",
        "source": "custom_execution",
        "createdAt": datetime.now(timezone.utc),
        "components": snapshot["components"],
        "hashes": snapshot["hashes"],
        "manifestHash": snapshot["manifestHash"],
    }
    try:
        db["versions"].insert_one(version_doc)
        created = True
    except DuplicateKeyError:
        if not db["versions"].find_one({"_id": snapshot["versionId"], "projectId": project_id}):
            raise
        created = False

    return {
        "versionId": snapshot["versionId"],
        "persisted": True,
        "created": created,
        "manifestHash": snapshot["manifestHash"],
    }


# Reserve space for insert_events_safe()'s error pattern and fingerprint fields.
MAX_EVENT_PAYLOAD_BYTES = 7_900
_SENSITIVE_NAME = (
    r"api[_-]?key|access[_-]?key|access[_-]?token|refresh[_-]?token|private[_-]?key|"
    r"client[_-]?(?:secret|key)|database[_-]?url|mongo(?:db)?[_-]?uri|"
    r"secret|token|password|passwd|credential|authorization"
)
_SENSITIVE_KEY = re.compile(_SENSITIVE_NAME, re.I)
_SENSITIVE_NAME_GROUP = rf"(?:{_SENSITIVE_NAME})"
_QUOTED_SECRET_PAIR = re.compile(
    rf"(?i)([\"']?{_SENSITIVE_NAME_GROUP}[\"']?\s*:\s*)([\"'])((?:\\.|(?!\2).)*)(\2)"
)
_ENV_SECRET_ASSIGNMENT = re.compile(
    r"(?i)(?<![A-Z0-9_-])([A-Z_][A-Z0-9_-]{0,100}\s*=\s*)([^\r\n,;]+)"
)
_AUTH_SCHEME = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9+/=_~.-]+(?:\s+[A-Za-z0-9+/=_~.-]+)?")
_URL_CREDENTIALS = re.compile(r"(?i)(https?://)[^/@:\s]+:[^/@\s]+@")
_MONGODB_URI_CREDENTIALS = re.compile(
    r"(?i)(mongodb(?:\+srv)?:(?:\\?/){2})[^/\s\"'\\]+@"
)


def _bounded_evidence(value: Any, depth: int = 0, budget: Dict[str, int] | None = None) -> Any:
    """Redact and bound arbitrary testcase evidence before storing it in events.

    Args:
        value: JSON-like input/output value.
        depth: Current recursion depth, used to cap nested structures.
        budget: Shared mutable traversal and text budget for this payload.

    Returns:
        Redacted JSON-compatible value with bounded nesting, item counts, and strings.
    """
    if budget is None:
        budget = {"nodes": 500, "characters": 12_000}
    if depth >= 6 or budget["nodes"] <= 0 or budget["characters"] <= 0:
        return "[truncated]"
    budget["nodes"] -= 1
    if isinstance(value, dict):
        bounded = {}
        for key, item in list(value.items())[:50]:
            if budget["nodes"] <= 0 or budget["characters"] <= 0:
                bounded["_truncated"] = True
                break
            raw_key = str(key)
            key_text = raw_key[:100]
            bounded[key_text] = (
                "[redacted]"
                if _SENSITIVE_KEY.search(raw_key)
                else _bounded_evidence(item, depth + 1, budget)
            )
        return bounded
    if isinstance(value, (list, tuple)):
        bounded = []
        for item in list(value)[:50]:
            if budget["nodes"] <= 0 or budget["characters"] <= 0:
                bounded.append("[truncated]")
                break
            bounded.append(_bounded_evidence(item, depth + 1, budget))
        return bounded
    if isinstance(value, str):
        raw = value[: min(2_000, budget["characters"])]
        budget["characters"] -= len(raw)
        if r'\"' in raw:
            try:
                decoded_json = json.loads(raw.replace(r'\"', '"'))
            except (json.JSONDecodeError, TypeError):
                decoded_json = None
            if isinstance(decoded_json, (dict, list)):
                return json.dumps(
                    _bounded_evidence(decoded_json, depth + 1, budget),
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )[:2000]
        redacted = _QUOTED_SECRET_PAIR.sub(r'\1\2[redacted]\4', raw)
        redacted = _ENV_SECRET_ASSIGNMENT.sub(_replace_environment_assignment, redacted)
        redacted = _AUTH_SCHEME.sub(lambda match: f"{match.group(1)} [redacted]", redacted)
        redacted = _URL_CREDENTIALS.sub(r"\1[redacted]@", redacted)
        # Redact MongoDB URI userinfo directly in the text. Applying this to
        # the original string also covers URIs inside JSON fragments, escaped
        # serialized JSON, and text surrounding those fragments.
        redacted = _MONGODB_URI_CREDENTIALS.sub(r"\1[redacted]@", redacted)
        return redacted[:2000]
    if isinstance(value, int) and not isinstance(value, bool):
        if value.bit_length() > 128:
            return f"[integer with {value.bit_length()} bits truncated]"
        return value
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if value is None or isinstance(value, (bool, float)):
        return value
    return str(value)[:2000]


def _replace_environment_assignment(match: re.Match) -> str:
    """Redact assignments whose variable name contains a sensitive marker."""
    variable = match.group(1).split("=", 1)[0]
    if not _SENSITIVE_KEY.search(variable):
        return match.group(0)
    return f"{match.group(1)}[redacted]"


def bounded_payload(value: Any) -> Any:
    """Return redacted evidence whose serialized representation is at most 8 KB.

    Args:
        value: JSON-like input/output value to include in an event.

    Returns:
        Redacted JSON-compatible value, or a bounded preview marker when oversized.
    """
    safe = _bounded_evidence(value)
    encoded = json.dumps(safe, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    if len(encoded.encode("utf-8")) <= MAX_EVENT_PAYLOAD_BYTES:
        return safe

    # Keep a valid JSON object and find the largest Unicode-safe preview that
    # fits after JSON string escaping and wrapper fields are included.
    lower, upper = 0, len(encoded)
    while lower < upper:
        middle = (lower + upper + 1) // 2
        candidate = {"truncated": True, "preview": encoded[:middle]}
        size = len(json.dumps(candidate, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        if size <= MAX_EVENT_PAYLOAD_BYTES:
            lower = middle
        else:
            upper = middle - 1
    return {"truncated": True, "preview": encoded[:lower]}


def mismatch_signature(expected: Any, actual: Any) -> str:
    """Hash bounded expected/actual evidence into a stable output mismatch signature.

    Args:
        expected: Expected testcase output.
        actual: Actual execution output.

    Returns:
        A fixed-width alphabetic encoding of SHA-256 over redacted bounded JSON.
    """
    evidence = bounded_payload({"expected": expected, "actual": actual})
    canonical = json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    number = int.from_bytes(hashlib.sha256(canonical.encode("utf-8")).digest(), "big")
    alphabet = "abcdefghijklmnopqrstuvwxyz"
    encoded = ""
    while number:
        number, remainder = divmod(number, len(alphabet))
        encoded = alphabet[remainder] + encoded
    # Hex digits would be normalized to <ID> by fingerprint_error. An
    # alphabetic representation preserves mismatch distinctions in the
    # existing normalization and fingerprint pipeline.
    return encoded.rjust(55, "a")


def execution_error_type(message: str) -> str:
    """Map custom executor timeout wording to the existing timeout taxonomy.

    Args:
        message: Error text from the isolated executor.

    Returns:
        ``timeout`` for recognized timeout messages, otherwise ``execution_error``.
    """
    normalized = (message or "").lower()
    timeout_markers = (
        "timeout",
        "timed out",
        "exceeded the 10-second limit",
        "deadline exceeded",
    )
    return "timeout" if any(marker in normalized for marker in timeout_markers) else "execution_error"


def text_diagnostic(value: Any) -> Dict[str, Any]:
    """Summarize stdout/stderr without persisting their raw, potentially secret text.

    Args:
        value: Raw stdout or stderr returned by the isolated executor.

    Returns:
        Dict with byteLength and SHA-256 digest; no original text is included.
    """
    raw = value if isinstance(value, str) else str(value or "")
    encoded = raw.encode("utf-8", errors="replace")
    return {"byteLength": len(encoded), "sha256": hashlib.sha256(encoded).hexdigest() if encoded else None}


def next_custom_attempt(db, project_id: str, version_id: str, case_id: str) -> int:
    """Atomically reserve a never-reused attempt number for a custom testcase run.

    Args:
        db: Target MongoDB database containing the private attempt counter collection.
        project_id: Owning project identifier.
        version_id: Stable custom version identifier.
        case_id: Testcase identifier.

    Returns:
        The next positive integer attempt number for this project/version/case tuple.
    """
    counter_key = json.dumps([project_id, version_id, case_id], separators=(",", ":"))
    counter_id = hashlib.sha256(counter_key.encode("utf-8")).hexdigest()
    highest_run = db["runs"].find_one(
        {"projectId": project_id, "versionId": version_id, "caseId": case_id},
        {"attempt": 1},
        sort=[("attempt", -1)],
    )
    highest_persisted_attempt = int((highest_run or {}).get("attempt", 0))

    current_attempt = {"$ifNull": ["$attempt", 0]}
    next_attempt = {
        "$add": [
            {
                "$cond": [
                    {"$gt": [current_attempt, highest_persisted_attempt]},
                    current_attempt,
                    highest_persisted_attempt,
                ]
            },
            1,
        ]
    }
    pipeline = [{"$set": {
        "attempt": next_attempt,
        "projectId": {"$literal": project_id},
        "versionId": {"$literal": version_id},
        "caseId": {"$literal": case_id},
    }}]
    counter_filter = {"_id": counter_id}
    counter_collection = db["custom_run_counters"]
    try:
        counter = counter_collection.find_one_and_update(
            counter_filter,
            pipeline,
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError:
        # Concurrent first-use upserts can race on _id. Re-run the same atomic
        # pipeline against the winner's counter instead of reusing a number.
        counter = counter_collection.find_one_and_update(
            counter_filter,
            pipeline,
            upsert=False,
            return_document=ReturnDocument.AFTER,
        )
        if counter is None:
            raise RuntimeError("Custom attempt counter disappeared during concurrent initialization.")
    return int(counter["attempt"])
