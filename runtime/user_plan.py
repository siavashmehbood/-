"""Compute, preview, and consent to a schedule from declared user inputs.

All computation uses the existing independently checked scheduler. Persisted
receipts bind exact typed inputs, not a fabricated historical document.
"""
import secrets

from core.user_plan import canonical_plan, payload, restore, problem_for, EXAMPLE
from persistence import StateCorruptionError
from runtime.document_schedule import checked_schedule, schedule_text

SOURCE = "user_declared"
KIND = "user_declared_schedule"
SCOPE = "user_declared_schedule_tracking"


def assess(plan):
    p=canonical_plan(plan)
    problem=problem_for(p)
    result=checked_schedule(problem)
    receipt={"version":2,"source":SOURCE,"declared":payload(p),
             "tasks":problem["tasks"],"dependencies":[list(e) for e in problem["dependencies"]],
             "workers":problem["workers"],"deadline":problem["deadline"],
             "schedule":[list(row) for row in result.schedule],"makespan":result.makespan}
    return receipt,problem,result


def restore_receipt(original):
    if (not isinstance(original,dict) or original.get("version")!=2 or original.get("source")!=SOURCE
            or set(original)!={"version","source","declared","tasks","dependencies","workers","deadline","schedule","makespan"}):
        raise ValueError("رسید برنامه اعلام‌شده معتبر نیست.")
    receipt,problem,result=assess(restore(original["declared"]))
    if result.status!="FEASIBLE":
        raise ValueError("برنامه اعلام‌شده دیگر قابل پیگیری نیست.")
    return receipt,problem,result


def _preview_proof(receipt,nonce):
    from runtime.document_progress import _digest
    proof=_digest(receipt)
    bound={"version":1,"declared":receipt["declared"],"receipt_proof":proof,"nonce":nonce}
    return {**bound,"token":_digest(bound)[:32]}


def _intake_text(receipt,problem,result):
    declared=receipt["declared"]
    lines=[f"هدف اعلام‌شده: {declared['goal']}",
           "مبنا فقط اطلاعاتی است که خودت گفتی؛ زمان و پیشنیازها مستقلاً بررسی نشده‌اند.",
           "کارها و محدودیت‌های اعلام‌شده:"]
    for task in declared["tasks"]:
        pre="، ".join(task["prerequisites"]) or "بدون پیشنیاز"
        lines.append(f"• {task['name']}: {task['duration']} دقیقه | پیشنیاز: {pre}")
    lines.append(schedule_text(problem,result))
    if result.status=="INFEASIBLE":
        lines.append(f"برای همین ظرفیت و کارها حداقل {result.makespan-problem['deadline']} دقیقه مهلت بیشتر لازم است؛ می‌توانی مهلت یا ظرفیت را تغییر بدهی و دوباره درخواست کنی.")
    return "\n".join(lines)


def transition(runtime,intent,preview):
    from runtime.document_progress import _load, _matching_rows, _start_receipt, _context_from_row
    try:
        if intent.action=="user_plan_invalid":
            return intent.query+"\nنمونه: «"+EXAMPLE+"».","NOT_EXECUTED",None,None
        if intent.action=="user_plan_preview":
            receipt,problem,result=assess(intent.declared_plan)
            text=_intake_text(receipt,problem,result)
            if result.status!="FEASIBLE":
                return text+"\nبرنامه‌ای ثبت نشد؛ هیچ کاری اجرا نشده است.","NOT_EXECUTED",None,None
            prior=_matching_rows(runtime,receipt)
            if prior:
                _load(runtime,prior[0])
                old=f"برنامه کاربر {prior[0]['id']} قبلاً ثبت شده؛ تأیید همان برنامه و گزارش قبلی را بازیابی می‌کند، آن را از نو ایجاد یا فعال نمی‌کند."
            else:old="هیچ برنامهٔ تازه‌ای هنوز ثبت نشده است."
            pending=_preview_proof(receipt,secrets.token_hex(16))
            answer=("پیش‌نمایش برنامه کاربر\n"+text+"\n"+old
                    +"\nاین پیشنهاد محاسبه‌شده است، نه اجرای کار. پس از تأیید فقط گزارش‌های صریح پیشرفت را پیگیری می‌کنم."
                    +f"\nبرای ثبت و پیگیری همین برنامه تایپ کن: «تایید شروع برنامه {pending['token']}».")
            return answer,"NOT_EXECUTED",pending,None
        if intent.action=="user_plan_confirm":
            if (not isinstance(preview,dict) or set(preview)!={"version","declared","receipt_proof","nonce","token"}
                    or type(preview["version"]) is not int or preview["version"]!=1
                    or not isinstance(preview["nonce"],str) or len(preview["nonce"])!=32
                    or any(c not in "0123456789abcdef" for c in preview["nonce"])
                    or intent.query!=preview["token"]):
                raise ValueError("پیش‌نمایش فعال یا کد تأیید معتبر نیست؛ دوباره برنامه را درخواست کن.")
            receipt,problem,result=assess(restore(preview["declared"]))
            if result.status!="FEASIBLE":raise ValueError("برنامه دیگر شدنی نیست؛ دوباره پیش‌نمایش بگیر.")
            if _preview_proof(receipt,preview["nonce"])!=preview:
                raise ValueError("اطلاعات یا رسید پیش‌نمایش تغییر کرده؛ دوباره برنامه را درخواست کن.")
            answer,verification,row=_start_receipt(runtime,receipt,problem,result)
            return answer,verification,None,_context_from_row(runtime,row)
        return "درخواست برنامه مشخص نیست.","NOT_EXECUTED",None,None
    except ValueError as exc:return str(exc),"NOT_EXECUTED",None,None
    except (ArithmeticError,TypeError,KeyError,StateCorruptionError):
        return "رسید یا محاسبه برنامه قابل تأیید نیست؛ برنامه‌ای ثبت نشد.","UNKNOWN",None,None
