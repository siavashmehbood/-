"""Existing GoalStore-backed interactive study feedback, no autonomous actions."""
import hashlib
import json
from planning.evidence_recovery import problem_from_comparison,feedback_plan,format_feedback
from core.goal_workflows import workflow_for

KIND="study_recovery_session"

def _source(runtime,source_id,budget):
    rows=[g for g in runtime.goals.list() if g.get("id")==source_id and g.get("kind")=="csv_comparison"]
    if len(rows)!=1 or rows[0].get("status")!="completed":
        raise ValueError("مقایسهٔ تکمیل‌شده و معتبر لازم است.")
    goal=rows[0];spec=workflow_for(goal)
    if spec is None:raise ValueError("مقایسهٔ معتبر نیست.")
    state=runtime.autonomous_supervisor.goal_runner.advance_scoped(goal,spec.plan(runtime.orchestrator.planner,goal),advance=False)
    if state.get("status")!="completed" or state.get("step")!=len(spec.stages):
        raise ValueError("شواهد مقایسه قابل تأیید نیست.")
    evidence=state["evidence"]
    first,second=(evidence[str(i)]["observation"] for i in (5,6))
    proof=hashlib.sha256(json.dumps([source_id,state["plan_identity"],evidence],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    return goal,problem_from_comparison(first,second,budget),proof

def handle_study_session(runtime,intent):
    action=intent.action;gid=intent.goal_id
    if action=="study_invalid":
        return "شناسه و مجموع دقیقه را دقیق بنویس: «پیشرفت هدف ۲ درس ریاضی مجموع ۲۰ دقیقه».", "NOT_EXECUTED"
    if action=="study_start":
        try:
            source,base,proof=_source(runtime,gid,intent.budget)
            result=feedback_plan(base,{})
        except ValueError as exc:return str(exc),"NOT_EXECUTED"
        except (ArithmeticError,TypeError,KeyError):return "برنامهٔ جلسه قابل تأیید نیست.","UNKNOWN"
        # A repeated start returns the same open session; another source/budget
        # is an independent session with its own explicit goal ID.
        params={"comparison":gid,"budget":intent.budget,"proof":proof,"reported":{}}
        prior=[g for g in runtime.goals.list(status="interactive") if g.get("kind")==KIND
               and isinstance(g.get("parameters"),dict)
               and all(g["parameters"].get(k)==params[k] for k in ("comparison","budget","proof"))]
        if len(prior)>1:return "چند جلسهٔ باز مشابه وجود دارد؛ شناسه را مشخص کن.","NOT_EXECUTED"
        if prior:
            # Validate stored progress before returning an existing session.
            return _handle_existing(runtime,prior[0],intent,"status")
        session=runtime.goals.add(f"جلسه جبرانی از مقایسه {gid}",status="interactive",
                                  scope=source["scope"],kind=KIND,parameters=params)
        return format_feedback(session,source,base,result)+"\nبرای گزارش مجموع: «پیشرفت هدف "+str(session["id"])+" درس نام‌درس مجموع ۲۰ دقیقه».","NOT_VERIFIED"
    if action not in {"study_progress","status","cancel","run","step"}:
        return None
    rows=[g for g in runtime.goals.list() if g.get("id")==gid and g.get("kind")==KIND]
    if not rows:
        return ("جلسه‌ای با این شناسه ندارم؛ ابتدا جلسه جبرانی ایجاد کن.","NOT_EXECUTED") if action=="study_progress" else None
    if len(rows)!=1:return "شناسهٔ جلسه یکتا نیست.","UNKNOWN"
    return _handle_existing(runtime,rows[0],intent,action)

def _handle_existing(runtime,session,intent,action):
    if session.get("status")=="cancelled":return f"جلسه {session['id']} لغو شده است؛ تغییری ثبت نشد.","NOT_EXECUTED"
    if session.get("status")!="interactive":return "جلسه فعال نیست.","NOT_EXECUTED"
    if action=="cancel":
        runtime.goals.update(session["id"],status="cancelled")
        return f"جلسه {session['id']} لغو شد؛ گزارش‌های قبلی حفظ شدند.","NOT_EXECUTED"
    if action in {"run","step"}:
        return "ایران مطالعه را انجام نمی‌دهد؛ مجموع دقیقهٔ واقعی خودت را گزارش کن.","NOT_EXECUTED"
    try:
        params=session["parameters"]
        if not isinstance(params,dict) or set(params)!={"comparison","budget","proof","reported"} or type(params["comparison"]) is not int:
            raise ValueError("شاهد جلسه معتبر نیست.")
        source,base,proof=_source(runtime,params["comparison"],params["budget"])
        if proof!=params["proof"] or session.get("scope")!=source["scope"]:
            raise ValueError("شاهد اولیهٔ جلسه تغییر کرده است؛ جلسهٔ جدید لازم است.")
        result=feedback_plan(base,params["reported"])
        if action=="study_progress":
            updated={**params["reported"],intent.subject:intent.minutes}
            # Verify the whole revised recommendation before saving any change.
            result=feedback_plan(base,updated)
            saved=runtime.goals.replace_study_report(session["id"],params,updated)
            if saved is None:return "جلسه در این فاصله تغییر کرد؛ دوباره وضعیت را بررسی کن.","UNKNOWN"
            session=saved
        return format_feedback(session,source,base,result),"NOT_VERIFIED"
    except ValueError as exc:return str(exc),"NOT_EXECUTED"
    except (ArithmeticError,TypeError,KeyError):return "پیشرفت یا برنامهٔ جلسه قابل تأیید نیست؛ تغییری ثبت نشد.","UNKNOWN"
