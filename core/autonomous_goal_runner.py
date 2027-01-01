from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path, PurePosixPath

from core.verification import run_verified_read, verify_read_result
from persistence import atomic_write_json, load_critical_json


class AutonomousGoalRunner:
    """Progress an explicit read-only inspection with durable evidence.

    Generic task labels are not capabilities. Never mark an arbitrary goal
    completed merely because unrelated project reads returned objects.
    """
    VERSION = 2
    INSPECTION_GOALS = {
        "inspect project structure", "inspect project files", "project inventory", "project summary",
        "بررسی ساختار پروژه", "بررسی فایل‌های پروژه", "فهرست فایل‌های پروژه", "پایش پروژه",
        "خلاصه ساختار پروژه",
    }

    def __init__(self, runtime, path: Path):
        self.runtime = runtime
        self.path = Path(path)
        if not self.path.is_absolute():
            self.path = Path(runtime.root) / self.path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @classmethod
    def supports(cls, title):
        return str(title or "").strip().lower().rstrip(".؟?") in cls.INSPECTION_GOALS

    def _load(self):
        return load_critical_json(self.path, {})

    def _save(self, data):
        atomic_write_json(self.path, data)

    @staticmethod
    def _inventory(paths):
        normalized = sorted(x.replace("\\", "/") for x in paths)
        counts = Counter(PurePosixPath(x).suffix.lower() or "[no-extension]" for x in normalized)
        return {"files": len(normalized), "by_extension": dict(sorted(counts.items())),
                "inventory_digest": hashlib.sha256(json.dumps(normalized, ensure_ascii=False).encode()).hexdigest()}

    def _crosscheck(self):
        inventory = run_verified_read(self.runtime, "project_files")
        if not inventory["verified"]:
            return None, inventory["reason"]
        summary = run_verified_read(self.runtime, "project_summary")
        if not summary["verified"]:
            return None, summary["reason"]
        calculated = self._inventory(inventory["result"])
        actual = summary["result"]
        if calculated["files"] != actual["files"] or calculated["by_extension"] != actual["by_extension"]:
            return None, "inventory_summary_mismatch"
        return calculated, "inventory_and_summary_agree"

    @staticmethod
    def _valid_evidence(evidence, index):
        if not isinstance(evidence, dict):
            return False
        for i in range(1, index + 1):
            item = evidence.get(str(i))
            if not isinstance(item, dict) or not verify_read_result("project_summary", item)[0]:
                return False
            if i in (1, 3, 4, 5):
                digest = item.get("inventory_digest")
                if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                    return False
        if index == 5:
            report, latest = evidence["5"], evidence["4"]
            return (report.get("verified") is True and report.get("scope") == "read_only_project_inventory"
                    and all(report.get(k) == latest.get(k) for k in ("files", "by_extension", "inventory_digest"))
                    and report.get("changed_since_crosscheck") == (
                        latest["inventory_digest"] != evidence["3"]["inventory_digest"]))
        return True

    def _observe(self, index, state):
        if index == 0:
            receipt = run_verified_read(self.runtime, "project_files")
            return (self._inventory(receipt["result"]) if receipt["verified"] else None), receipt["reason"]
        if index == 1:
            receipt = run_verified_read(self.runtime, "project_summary")
            if not receipt["verified"]:
                return None, receipt["reason"]
            return {"files": receipt["result"]["files"], "by_extension": receipt["result"]["by_extension"]}, receipt["reason"]
        if index in (2, 3):
            return self._crosscheck()
        if index == 4:
            earlier = state["evidence"].get("3")
            latest = state["evidence"].get("4")
            if not earlier or not latest:
                return None, "missing_verified_inspection"
            return {
                "scope": "read_only_project_inventory",
                "files": latest["files"], "by_extension": latest["by_extension"],
                "inventory_digest": latest["inventory_digest"],
                "changed_since_crosscheck": latest["inventory_digest"] != earlier["inventory_digest"],
                "verified": True,
            }, "verified_inspection_report"
        return None, "unknown_inspection_step"

    def advance(self, goal: dict, plan):
        data = self._load()
        key = str(goal.get("id"))
        title = str(goal.get("title", ""))
        if not self.supports(title) or len(plan.steps) != 5 or plan.strategy != "verified-read-only-inspection":
            state = {"version": self.VERSION, "goal_id": goal.get("id"), "goal": title,
                     "step": 0, "history": [], "status": "unsupported",
                     "reason": "no_verified_read_only_procedure_for_goal"}
            if data.get(key) != state:
                self._save({**data, key: state})
            return state, None
        # Inspect-only plan has exactly five meaningful verified stages. Older
        # numeric counters had no evidence: never promote an active legacy goal
        # to completed on their basis.
        identity = hashlib.sha256(json.dumps(
            [title, [(s.id, s.title, list(s.depends_on)) for s in plan.steps]],
            ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        state = data.get(key, {})
        index = state.get("step", 0)
        evidence = state.get("evidence", {})
        valid = (state.get("version") == self.VERSION and state.get("plan_identity") == identity
                 and type(index) is int and 0 <= index <= 5 and isinstance(state.get("history"), list)
                 and self._valid_evidence(evidence, index))
        if not valid:
            state = {"version": self.VERSION, "goal_id": goal.get("id"), "goal": title,
                     "plan_identity": identity, "step": 0, "history": [], "evidence": {}}
            index = 0
        for i, step in enumerate(plan.steps):
            step.status = "done" if i < index else "pending"
        if index == 5:
            if state["evidence"]["5"].get("verified") is True:
                state["status"] = "completed"
                state["report"] = state["evidence"]["5"]
            else:
                state["status"] = "reassess"
            self._save({**data, key: state})
            return state, state.get("report")

        # Rehydrated plan has the actual durable receipts.
        step = plan.steps[index]
        if any(d not in {s.id for s in plan.steps[:index]} for d in step.depends_on):
            state["status"] = "reassess"
            state["reason"] = "prerequisite_not_verified"
            self._save({**data, key: state})
            return state, None
        try:
            observation, reason = self._observe(index, state)
        except Exception as exc:
            observation, reason = None, "inspection_exception:" + type(exc).__name__
        verified = observation is not None
        event = {"time": datetime.now().isoformat(timespec="seconds"), "step": step.id,
                 "title": step.title, "verified": verified, "reason": reason}
        state["history"].append(event)
        state["history"] = state["history"][-100:]
        if verified:
            state["evidence"][str(index + 1)] = observation
            step.status = "done"
            step.result = reason
            state["step"] = index + 1
            state["status"] = "completed" if index == 4 else "running"
            state["consecutive_failures"] = 0
            if index == 4:
                state["report"] = observation
        else:
            step.status = "failed"
            state["status"] = "reassess"
            state["consecutive_failures"] = int(state.get("consecutive_failures", 0)) + 1
        state["last"] = event
        self._save({**data, key: state})
        return state, observation

    def advance_scoped(self, goal, plan, *, advance=True):
        """One authorized stage of the same durable goal runner.

        A preview is never a read. Persist only summary evidence, not full
        file contents; two independently timed observations must agree.
        Interactive goals are not in the supervisor's active queue.
        """
        from core.goal_workflows import workflow_for
        scope=goal.get("scope");spec=workflow_for(goal)
        if (spec is None or plan.strategy!=spec.strategy or len(plan.steps)!=len(spec.stages)):
            return {"status":"unsupported","step":0,"reason":"invalid_goal"}
        data=self._load();key=str(goal["id"])
        identity_fields=[spec.identity_args(goal),plan.strategy,[(x.id,x.title,x.depends_on) for x in plan.steps]]
        # Do not change legacy single-source identities.
        if spec.bound_sources():
            identity_fields.append([(s.source,s.derive,s.baseline) for s in spec.stages])
        identity=hashlib.sha256(json.dumps(identity_fields,ensure_ascii=False).encode()).hexdigest()
        state=data.get(key,{})
        def valid(state):
            index=state.get("step");evidence=state.get("evidence")
            return (state.get("version")==self.VERSION and state.get("plan_identity")==identity
                    and state.get("goal_id")==goal["id"] and state.get("scope")==scope
                    and type(index) is int and 0<=index<=len(spec.stages) and isinstance(evidence,dict)
                    and isinstance(state.get("history"),list)
                    and ((state.get("status")=="completed")== (index==len(spec.stages)))
                    and spec.valid_evidence(evidence,goal,index))
        if not valid(state):
            state={"version":self.VERSION,"goal_id":goal["id"],"scope":scope,"plan_identity":identity,
                   "step":0,"status":"awaiting_confirmation","evidence":{},"history":[]}
        index=state["step"]
        if not advance or index==len(spec.stages):
            return state
        step=plan.steps[index]
        if any(d not in {x.id for x in plan.steps[:index]} for d in step.depends_on):
            return {**state,"status":"reassess","reason":"prerequisite_not_verified"}
        # Each source is observed and independently rechecked according to
        # its typed stage. Dependencies and evidence survive restart.
        stage=spec.stages[index]
        action=spec.first if stage.derive else spec.check
        receipt=run_verified_read(self.runtime,action,scope=spec.source_for(goal,index),bind_scope=spec.bound_sources(),**spec.params(goal))
        reason=receipt["reason"];observation=None
        if receipt["verified"]:
            try:
                observation=spec.aggregate(receipt["result"]) if stage.derive else receipt["result"]
                if not spec.valid_summary(observation,goal,index):
                    observation=None;reason="invalid_calculated_summary"
            except (ArithmeticError,ValueError,TypeError,KeyError):
                observation=None;reason="invalid_calculated_summary"
        success=observation is not None
        if success and not stage.derive and observation!=state["evidence"][str(stage.baseline)]:
            # Invalidate stale observations instead of publishing an old report.
            success=False;reason=spec.change_reason
            state["step"]=0;state["evidence"]={}
        if success:
            state["evidence"][str(index+1)]=observation
            state["step"]=index+1
            state["status"]="completed" if index==len(spec.stages)-1 else "running"
            reason="verified_metadata" if stage.derive else "independent_observations_agree"
        else:
            state["status"]="reassess"
        event={"step":step.id,"title":step.title,"verified":success,"reason":reason,
               "time":datetime.now().isoformat(timespec="seconds")}
        if spec.bound_sources():event["source"]=spec.source_for(goal,index)
        state["last"]=event;state["history"]=(state["history"]+[event])[-100:]
        self._save({**data,key:state})
        return state

    def snapshot(self):
        return self._load()
