"""Collect missing facts in the active draft; no GoalStore mutation or action."""
from core.user_plan_draft import canonical, to_payload, restore_draft, missing, complete, apply_patch, Patch, Draft
from persistence import StateCorruptionError
from runtime.user_plan import assess, transition as plan_transition, _intake_text


def _scope(draft):
    from runtime.document_progress import _digest
    payload=to_payload(draft)
    fields=missing(draft)
    bound={"version":1,"draft":payload,"asked":list(fields[0]) if fields else None}
    return {**bound,"digest":_digest(bound)}


def _restore(scope):
    if (not isinstance(scope,dict) or set(scope)!={"version","draft","asked","digest"}
            or type(scope["version"]) is not int or scope["version"]!=1):
        raise ValueError("پیش‌نویس فعال مشخص یا معتبر نیست.")
    d=restore_draft(scope["draft"])
    if scope!=_scope(d):raise ValueError("رسید پیش‌نویس تغییر کرده یا قابل تأیید نیست.")
    return d


def _question(draft):
    fields=missing(draft)
    if not fields:return ""
    field,name=fields[0]
    if field=="workers":q="نام هدف، تعداد نفر و مهلت باید مشخص باشد؛ تعداد نفر چند نفر است؟ (۱ تا ۴)"
    elif field=="deadline":q="مهلت برنامه چند دقیقه است؟ (۱ تا ۱۴۴۰)"
    elif field=="duration":q=f"مدت یا نام یک کار مشخص نیست: مدت کار «{name}» چند دقیقه است؟ (۱ تا ۱۲۰)"
    else:q=f"پیشنیاز «{name}» معلوم نیست: بدون پیشنیاز است یا بعد از کدام کار؟ نام‌های دقیق را با «،» جدا کن."
    return f"{q}\n{len(fields)} فیلد هنوز نامعلوم است."


def _describe(draft):
    lines=[f"پیش‌نویس هدف «{draft.goal}»؛ هیچ برنامه‌ای در پیگیری ثبت نشده.",
           f"تعداد نفر: {draft.workers if draft.workers is not None else 'نامعلوم'} | مهلت: {draft.deadline if draft.deadline is not None else 'نامعلوم'} دقیقه"]
    for name,minutes,pre in draft.tasks:
        lines.append(f"• {name}: {minutes if minutes is not None else 'نامعلوم'} دقیقه | پیشنیاز: "
                     +("نامعلوم" if pre is None else "، ".join(pre) or "بدون پیشنیاز"))
    return "\n".join(lines)


def _advance(runtime,draft):
    if missing(draft):
        return _describe(draft)+"\n"+_question(draft),"NOT_EXECUTED",_scope(draft),None
    plan=complete(draft)
    receipt,problem,result=assess(plan)
    if result.status!="FEASIBLE":
        return (_describe(draft)+"\n"+_intake_text(receipt,problem,result)
                +"\nهنوز برنامه‌ای ثبت نشد. برای اصلاح دقیق مثلاً «مهلت: ۵۰ دقیقه» یا «پیشنیاز کار نام‌کار: بدون پیشنیاز» بنویس.",
                "NOT_EXECUTED",_scope(draft),None)
    from core.inspection_goal import InspectionIntent
    answer,verified,preview,_=plan_transition(runtime,InspectionIntent("user_plan_preview",declared_plan=plan),None)
    return answer,verified,None,preview


def _from_preview(preview):
    from core.user_plan import restore
    from runtime.user_plan import _preview_proof
    if (not isinstance(preview,dict) or set(preview)!={"version","declared","receipt_proof","nonce","token"}
            or type(preview["version"]) is not int or preview["version"]!=1
            or not isinstance(preview["nonce"],str) or len(preview["nonce"])!=32
            or any(c not in "0123456789abcdef" for c in preview["nonce"])):
        raise ValueError("پیش‌نمایش فعال معتبر نیست.")
    plan=restore(preview["declared"])
    receipt,_,result=assess(plan)
    if result.status!="FEASIBLE" or _preview_proof(receipt,preview["nonce"])!=preview:
        raise ValueError("رسید پیش‌نمایش تغییر کرده یا قابل تأیید نیست.")
    return Draft(plan.goal,plan.tasks,plan.workers,plan.deadline)


def transition(runtime,intent,scope,preview=None):
    try:
        if intent.action=="user_plan_preview":
            p=intent.declared_plan
            return _advance(runtime,canonical(Draft(p.goal,p.tasks,p.workers,p.deadline)))
        if intent.action=="user_plan_draft_start":
            return _advance(runtime,canonical(intent.declared_plan))
        if intent.action=="user_plan_draft_patch":
            draft=_restore(scope) if scope is not None else _from_preview(preview)
            patch=intent.declared_plan
            if isinstance(patch,Patch) and patch.field=="cancel":
                return "پیش‌نویس لغو شد؛ برنامهٔ تازه‌ای ثبت نشد و برنامه‌های قبلی تغییر نکردند.","NOT_EXECUTED",None,None
            try:updated=apply_patch(draft,patch)
            except ValueError as exc:
                return str(exc)+"\n"+_describe(draft)+"\n"+(_question(draft) or "فیلد اصلاح را دقیق نام ببر."),"NOT_EXECUTED",_scope(draft),None
            return _advance(runtime,updated)
        return "درخواست پیش‌نویس مشخص نیست.","NOT_EXECUTED",None,None
    except ValueError as exc:return str(exc),"NOT_EXECUTED",None,None
    except (ArithmeticError,TypeError,KeyError,StateCorruptionError):
        return "رسید پیش‌نویس یا برنامه قابل تأیید نیست؛ برنامه‌ای ثبت نشد.","UNKNOWN",None,None
