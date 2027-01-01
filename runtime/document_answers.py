"""Bridge selected verified goal receipts to bounded document reasoning."""
from core.goal_workflows import workflow_for
from core.document_reasoning import DocumentSnapshot,answer,verify_answer,format_answer

def completed_snapshot(runtime,gid):
    matches=[g for g in runtime.goals.list() if g.get("id")==gid and g.get("kind")=="text_evidence"]
    if len(matches)!=1 or matches[0].get("status")!="completed":
        raise ValueError(f"هدف {gid} جستجوی متنی تکمیل‌شده نیست.")
    g=matches[0];spec=workflow_for(g)
    if spec is None:raise ValueError(f"شاهد هدف {gid} معتبر نیست.")
    state=runtime.autonomous_supervisor.goal_runner.advance_scoped(g,spec.plan(runtime.orchestrator.planner,g),advance=False)
    if state.get("status")!="completed" or state.get("step")!=len(spec.stages):
        raise ValueError(f"شاهد هدف {gid} قابل تأیید نیست.")
    ev=state["evidence"][str(len(spec.stages))]["observation"]
    return DocumentSnapshot(gid,g["scope"],ev["query"],ev["digest"],ev["match_count"],
                            tuple((m["line"],m["text"]) for m in ev["matches"]))

def handle_document_answer(runtime,intent):
    if intent.action=="document_answer_invalid":
        return "کلید و شناسهٔ یک یا دو هدف را مشخص کن؛ مانند «پاسخ مستند کلید زمان آزمون آمار از هدف ۱ و ۲».","NOT_EXECUTED"
    if intent.action!="document_answer":return None
    ids=(intent.goal_id,intent.second_goal_id) if intent.second_goal_id else (intent.goal_id,)
    if len(set(ids))!=len(ids):return "دو شناسه باید متفاوت باشند؛ یک هدف را تکرار نکن.","NOT_EXECUTED"
    try:
        snapshots=tuple(completed_snapshot(runtime,gid) for gid in ids)
        result=answer(intent.query,snapshots)
        if not verify_answer(intent.query,snapshots,result):
            return "پاسخ مستند قابل تأیید نیست؛ نتیجه‌ای اعلام نمی‌کنم.","UNKNOWN"
        return format_answer(intent.query,snapshots,result),("PASS" if result.status in {"SUPPORTED","AGREEMENT"} else "UNKNOWN")
    except ValueError as exc:return str(exc),"NOT_EXECUTED"
    except (ArithmeticError,TypeError,KeyError):return "شواهد یا پاسخ مستند قابل تأیید نیست.","UNKNOWN"
