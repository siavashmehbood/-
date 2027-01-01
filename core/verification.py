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
SCOPED_READ_ACTIONS = {"scoped_project_inventory", "scoped_project_summary"}
CSV_READ_ACTIONS = {"scoped_csv_rows","scoped_csv_summary"}
TEXT_READ_ACTIONS = {"scoped_text_lines","scoped_text_evidence"}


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
    elif action == "scoped_project_inventory":
        from pathlib import PurePosixPath
        from tools.scoped_inventory import MAX_FILES
        if not isinstance(value,list) or len(value)>MAX_FILES:
            return False,"invalid_metadata"
        paths=[]
        for row in value:
            if (not isinstance(row,dict) or set(row)!={"path","bytes"} or not isinstance(row["path"],str)
                    or not row["path"] or "\\" in row["path"] or ":" in row["path"]
                    or PurePosixPath(row["path"]).is_absolute() or not PurePosixPath(row["path"]).parts
                    or PurePosixPath(row["path"]).as_posix()!=row["path"]
                    or any(x==".." or x.startswith(".") for x in PurePosixPath(row["path"]).parts)
                    or type(row["bytes"]) is not int or row["bytes"]<0):
                return False,"invalid_metadata"
            paths.append(row["path"])
        if paths!=sorted(set(paths)):return False,"invalid_metadata_order"
    elif action == "scoped_project_summary":
        if (not isinstance(value,dict) or set(value)!={"files","bytes","by_extension","digest","largest"}
                or type(value["bytes"]) is not int or value["bytes"]<0
                or not verify_read_result("project_summary",value)[0]
                or not isinstance(value["digest"],str) or len(value["digest"])!=64
                or any(c not in "0123456789abcdef" for c in value["digest"])
                or not isinstance(value["largest"],list) or len(value["largest"])!=min(5,value["files"])):
            return False,"invalid_scoped_summary"
        largest=value["largest"]
        if (not all(isinstance(row,dict) for row in largest) or
                not verify_read_result("scoped_project_inventory",sorted(largest,key=lambda x:str(x.get("path",""))))[0]
                or largest!=sorted(largest,key=lambda x:(-x["bytes"],x["path"]))
                or sum(x["bytes"] for x in largest)>value["bytes"]):
            return False,"invalid_largest_files"
    elif action in CSV_READ_ACTIONS:
        from tools.scoped_csv import validate_rows,validate_summary
        if not (validate_rows(value) if action=="scoped_csv_rows" else validate_summary(value)):
            return False,"invalid_csv_evidence"
    elif action in TEXT_READ_ACTIONS:
        from tools.scoped_text import validate_lines,validate_evidence
        if not (validate_lines(value) if action=="scoped_text_lines" else validate_evidence(value)):
            return False,"invalid_text_evidence"
    elif action == "memory_search":
        if not isinstance(value, list) or not all(
            isinstance(row, (tuple, list)) and len(row) == 3
            and all(isinstance(item, str) for item in row) for row in value
        ):
            return False, "invalid_memory_result"
    else:
        return False, "unsupported_read_action"
    return True, "validated_observation_shape"


def run_verified_read(runtime, action, query="", *, scope=None, column="", group="", bind_scope=False):
    """Keep all autonomous observations within the existing read permission."""
    if action in CSV_READ_ACTIONS:
        from core.inspection_goal import valid_csv_scope,valid_column
        if not valid_csv_scope(scope) or not valid_column(column) or (group and not valid_column(group)) or column==group:
            return {"verified":False,"reason":"invalid_csv_scope","result":None,"action":action}
    elif action in TEXT_READ_ACTIONS:
        from core.inspection_goal import valid_text_scope,valid_text_query
        if not valid_text_scope(scope) or not valid_text_query(query) or not bind_scope:
            return {"verified":False,"reason":"invalid_text_scope","result":None,"action":action}
    elif action in SCOPED_READ_ACTIONS:
        from core.inspection_goal import valid_scope
        if not valid_scope(scope):
            return {"verified":False,"reason":"invalid_scope","result":None,"action":action}
    elif action not in READ_ONLY_ACTIONS:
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
        kwargs = ({"scope":scope,"column":column,"group":group} if action in CSV_READ_ACTIONS else
                  {"scope":scope,"query":query} if action in TEXT_READ_ACTIONS else
                  {"scope":scope} if action in SCOPED_READ_ACTIONS else
                  {"query":str(query)[:500],"limit":8} if action=="memory_search" else {})
        if bind_scope and action in CSV_READ_ACTIONS:
            kwargs["bind_scope"]=True
        value = runtime.registry.run(action, **kwargs)
        if bind_scope:
            if (action not in CSV_READ_ACTIONS|TEXT_READ_ACTIONS or not isinstance(value,dict)
                    or set(value)!={"scope","observation"} or value["scope"]!=scope):
                return {"verified":False,"reason":"invalid_source_binding","result":None,"action":action}
            verified,reason=verify_read_result(action,value["observation"])
        else:
            verified, reason = verify_read_result(action, value)
        return {"verified": verified, "reason": reason, "result": value, "action": action}
    except Exception as exc:
        return {"verified": False, "reason": "read_exception:" + type(exc).__name__, "result": None, "action": action}
