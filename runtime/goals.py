import json
from pathlib import Path
from datetime import datetime
from persistence import atomic_write_json, load_json_with_backup


class GoalStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text('[]', encoding='utf-8')

    def _load(self):
        return load_json_with_backup(self.path, [])

    def _save(self, items):
        atomic_write_json(self.path, items)

    def add(self, title, *, status='active', scope=None, kind='scoped_inventory', parameters=None):
        items = self._load()
        next_id = max((int(item.get('id', 0)) for item in items), default=0) + 1
        item = {'id': next_id, 'title': title, 'status': status,
                'created_at': datetime.now().isoformat(timespec='seconds')}
        if scope is not None:
            item.update(kind=kind, scope=scope)
            if parameters is not None:item['parameters']=dict(parameters)
        items.append(item)
        self._save(items)
        return item

    def list(self, status=None):
        items = self._load()
        if status is None:
            return items
        return [item for item in items if item.get('status') == status]

    def update(self, goal_id, **changes):
        items = self._load()
        allowed = {'title', 'status'}
        for item in items:
            if item['id'] == int(goal_id):
                for key, value in changes.items():
                    if key in allowed and value is not None:
                        item[key] = value
                item['updated_at'] = datetime.now().isoformat(timespec='seconds')
                self._save(items)
                return item
        return None

    def replace_study_report(self, goal_id, expected, reported):
        """One atomic row replacement; comparison parameters are immutable."""
        items=self._load()
        for item in items:
            if (item.get("id")==goal_id and item.get("kind")=="study_recovery_session"
                    and item.get("status")=="interactive" and item.get("parameters")==expected):
                if expected["reported"]==reported:return item
                item["parameters"]={**expected,"reported":dict(reported)}
                item["updated_at"]=datetime.now().isoformat(timespec="seconds")
                self._save(items)
                return item
        return None

    def replace_document_progress(self, goal_id, expected, reported, estimates, progress_proof, *,replacement=None):
        """Compare-and-replace only the user report, never the plan receipt."""
        items=self._load()
        declared=expected.get("receipt",{}).get("source")=="user_declared"
        kind,scope=(("user_declared_schedule","user_declared_schedule_tracking") if declared
                    else ("historical_document_schedule","historical_schedule_tracking"))
        for item in items:
            if (item.get("id")==goal_id and item.get("kind")==kind and item.get("scope")==scope
                    and item.get("status")=="interactive" and item.get("parameters")==expected):
                if replacement is None:
                    if expected["reported"]==reported and expected.get("estimates",{})==estimates:return item
                    replacement={**expected,"reported":list(reported),"estimates":dict(estimates),"progress_proof":progress_proof}
                if replacement==expected:return item
                if replacement.get("receipt")!=expected["receipt"] or replacement.get("proof")!=expected["proof"]:return None
                item["parameters"]=replacement
                item["updated_at"]=datetime.now().isoformat(timespec="seconds")
                self._save(items)
                return item
        return None

    def complete_linked_observation(self,goal_id,expected,parent,completion,*,parent_replacement=None):
        """Atomic final receipt, only for the exact linked row/current parent."""
        items=self._load()
        parents=[i for i in items if i.get("id")==parent.get("id")]
        children=[i for i in items if i.get("id")==goal_id]
        if len(parents)!=1 or parents[0]!=parent or len(children)!=1:return None
        row=children[0]
        if (row.get("kind") not in {"plan_task_text_evidence","plan_task_csv_evidence"} or row.get("status")!="interactive"
                or row.get("parameters")!=expected or expected.get("completion") is not None):
            return None
        if parent_replacement is not None:
            old=parent["parameters"]
            if (parent_replacement.get("receipt")!=old["receipt"] or parent_replacement.get("proof")!=old["proof"]
                    or parent_replacement.get("reported")!=old["reported"]):
                return None
            parents[0]["parameters"]=parent_replacement
            parents[0]["updated_at"]=datetime.now().isoformat(timespec="seconds")
        row["parameters"]={**expected,"completion":completion}
        row["status"]="completed"
        row["updated_at"]=datetime.now().isoformat(timespec="seconds")
        self._save(items)
        return row

    def add_completed_report(self,parent,child,parent_replacement):
        """One atomic insertion and progress CAS after verified publication.
        No row is created by a preview; a crash before this commit leaves
        only the exact no-clobber file, which may be reverified on fresh consent.
        """
        items=self._load()
        parents=[i for i in items if i.get("id")==parent.get("id")]
        next_id=max((int(i.get("id",0)) for i in items),default=0)+1
        if (len(parents)!=1 or parents[0]!=parent or child.get("id")!=next_id
                or child.get("kind")!="plan_task_report_evidence" or child.get("status")!="completed"):
            return None
        old=parent["parameters"]
        if (parent_replacement.get("receipt")!=old["receipt"] or parent_replacement.get("proof")!=old["proof"]
                or parent_replacement.get("reported")!=old["reported"]):
            return None
        now=datetime.now().isoformat(timespec="seconds")
        row={**child,"created_at":now,"updated_at":now}
        parents[0]["parameters"]=parent_replacement
        parents[0]["updated_at"]=now
        items.append(row)
        self._save(items)
        return row

    def complete(self, goal_id):
        return self.update(goal_id, status='completed')
