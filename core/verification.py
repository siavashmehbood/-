from dataclasses import dataclass, asdict
from datetime import datetime


@dataclass
class VerificationResult:
    action_id: str
    success: bool
    reason: str
    evidence: list
    checked_at: str


class VerificationEngine:
    """Determines success from observed evidence, not from execution alone."""
    def __init__(self, events):
        self.events = events

    def verify(self, observation, predicate=None):
        if predicate is None:
            success = bool(observation.evidence) and observation.actual is not None
            reason = 'evidence-backed observation' if success else 'insufficient evidence'
        else:
            success = bool(predicate(observation))
            reason = 'predicate accepted' if success else 'predicate rejected'
        result = VerificationResult(observation.action_id, success, reason,
                                    list(observation.evidence),
                                    datetime.now().isoformat(timespec='seconds'))
        self.events.emit('verification_completed', asdict(result))
        return result


# Read-only autonomy contracts. A receipt, exception or arbitrary object is
# never proof that the requested observation succeeded.
READ_ONLY_ACTIONS = {"project_summary", "project_files", "memory_search"}


def verify_read_result(action, value):
    if isinstance(value, dict) and (value.get("ok") is False or value.get("success") is False
                                    or value.get("error") or str(value.get("status", "")).lower() in
                                    {"error", "failed", "denied", "blocked"}):
        return False, "explicit_failure"
    if action == "project_summary":
        if not isinstance(value, dict) or type(value.get("files")) is not int:
            return False, "invalid_summary"
        counts = value.get("by_extension")
        if (not isinstance(counts, dict) or not all(isinstance(k, str) and type(n) is int and n >= 0
                                                 for k, n in counts.items())
                or value["files"] < 0 or sum(counts.values()) != value["files"]):
            return False, "inconsistent_summary"
    elif action == "project_files":
        from pathlib import PurePosixPath
        if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
            return False, "invalid_file_inventory"
        normalized = [x.replace("\\", "/") for x in value]
        if len(set(normalized)) != len(normalized) or any(
            not PurePosixPath(x).parts or PurePosixPath(x).is_absolute() or ".." in PurePosixPath(x).parts
            or ":" in x.split("/")[0] for x in normalized
        ):
            return False, "invalid_relative_inventory"
    elif action == "memory_search":
        if not isinstance(value, list) or not all(
            isinstance(row, (tuple, list)) and len(row) == 3
            and all(isinstance(item, str) for item in row) for row in value
        ):
            return False, "invalid_memory_result"
    else:
        return False, "unsupported_read_action"
    return True, "validated_observation_shape"


def run_verified_read(runtime, action, query=""):
    """Keep all autonomous observations within the existing read permission."""
    if action not in READ_ONLY_ACTIONS:
        return {"verified": False, "reason": "unsupported_read_action", "result": None, "action": action}
    policy = getattr(runtime, "policy", None)
    if policy is not None and not policy.allows("read"):
        return {"verified": False, "reason": "read_permission_denied", "result": None, "action": action}
    try:
        get = getattr(runtime.registry, "get", None)
        if get is not None:
            tool = get(action)
            if tool is None or tool.permission != "read" or not tool.safe:
                return {"verified": False, "reason": "not_safe_read_tool", "result": None, "action": action}
        kwargs = {"query": str(query)[:500], "limit": 8} if action == "memory_search" else {}
        value = runtime.registry.run(action, **kwargs)
        verified, reason = verify_read_result(action, value)
        return {"verified": verified, "reason": reason, "result": value, "action": action}
    except Exception as exc:
        return {"verified": False, "reason": "read_exception:" + type(exc).__name__, "result": None, "action": action}
