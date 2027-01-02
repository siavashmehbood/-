"""Optional v2 progress ledger: observed criterion completion is not a user report.

The immutable schedule receipt is unchanged. A chronological union is validated
against prerequisites and separately validated child observations. Legacy report
proofs remain byte-identical until the first independently completed criterion.
"""
from tools.scoped_csv import valid_digest

BASE={"receipt","proof","reported","estimates","progress_proof"}
EXTRA={"verified","completion_order","revision"}
EXPANDED=BASE|EXTRA


def effective(params):
    return list(params["completion_order"] if "verified" in params else params["reported"])


def proof(params):
    from runtime.document_progress import _digest,_progress_proof
    if "verified" not in params:
        return _progress_proof(params["proof"],params["reported"],params.get("estimates",{}))
    return _digest({"receipt":params["proof"],"reported":params["reported"],"estimates":params["estimates"],
                    "verified":params["verified"],"completion_order":params["completion_order"],"revision":params["revision"]})


def validate(runtime,row,params,problem):
    from runtime.document_progress import _validate_reports,_validate_estimates
    if "verified" not in params:
        _validate_reports(problem,params["reported"])
        _validate_estimates(problem,params["reported"],params.get("estimates",{}))
    else:
        verified=params["verified"];order=params["completion_order"];reported=params["reported"]
        if (set(params)!=EXPANDED or type(row.get("id")) is not int or row["id"]<1 or type(params["revision"]) is not int or params["revision"]<1
                or not isinstance(verified,dict) or not isinstance(reported,list)
                or any(not isinstance(n,str) for n in reported)
                or not isinstance(order,list) or any(not isinstance(n,str) for n in order)
                or set(verified)&set(reported) or set(order)!=set(verified)|set(reported)
                or [n for n in order if n not in verified]!=reported):
            raise ValueError("رسید ترتیب تکمیل مستقل و گزارش کاربر معتبر نیست.")
        _validate_reports(problem,order)
        _validate_estimates(problem,order,params["estimates"])
        from runtime.plan_observation import verify_for_progress
        for name,entry in verified.items():
            if (not isinstance(entry,dict) or set(entry)!={"observation_id","proof"}
                    or type(entry["observation_id"]) is not int or entry["observation_id"]<1
                    or not valid_digest(entry["proof"])):
                raise ValueError("رسید تکمیل مستقل معتبر نیست.")
            verify_for_progress(runtime,row["id"],params["proof"],name,entry)
    if "estimates" in params and params["progress_proof"]!=proof(params):
        raise ValueError("رسید گزارش پیشرفت معتبر نیست.")


def updated(params,reported,estimates,verified,order,*,force=False):
    # Unchanged status/idempotent reports do not consume a revision.
    if (not force and reported==params["reported"] and estimates==params.get("estimates",{})
            and verified==params.get("verified",{}) and order==effective(params)):
        return params
    out={**params,"reported":list(reported),"estimates":dict(estimates)}
    if "verified" in params or force:
        out.update(verified=dict(verified),completion_order=list(order),revision=params.get("revision",0)+1)
    out["progress_proof"]=proof(out)
    return out


def register(params,problem,binding,observation_id,completion):
    """Prepare parent update for the same CAS as the child receipt; no save."""
    from runtime.document_progress import _validate_reports,_validate_estimates
    if binding["plan_proof"]!=params["proof"] or binding["progress_proof"]!=proof(params):
        raise ValueError("رسید پیشرفت برنامه تغییر کرده است.")
    name=binding["task"];order=effective(params)
    if name not in problem["tasks"] or name in order or any(a not in order for a,b in problem["dependencies"] if b==name):
        raise ValueError("کار یا پیشنیاز تکمیل مستقل تغییر کرده است.")
    order.append(name)
    verified={**params.get("verified",{}),name:{"observation_id":observation_id,"proof":completion["proof"]}}
    estimates=dict(params.get("estimates",{}));estimates.pop(name,None)
    _validate_reports(problem,order);_validate_estimates(problem,order,estimates)
    return updated(params,params["reported"],estimates,verified,order,force=True)
