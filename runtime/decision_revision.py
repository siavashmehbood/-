"""Validated scoped continuation of historical, read-only decision receipts."""
import hashlib
import json
from core.decision_revision import DOMAINS, canonical_query, apply_patch, describe_changes
from core.inspection_goal import classify_inspection
from runtime.document_dossier import load_dossier
from persistence import StateCorruptionError

def retain_context(runtime,intent):
    if intent.action not in DOMAINS:return None
    try:
        query=canonical_query(intent)
        if classify_inspection(query)!=intent:return None
        row,_=load_dossier(runtime,intent.goal_id)
        proof=row["parameters"]["proof"]
        if intent.action=="document_academic_plan":
            other,_=load_dossier(runtime,intent.second_goal_id)
            # Ordered pair: the two explicit roles cannot be swapped or
            # silently retargeted across revisions, even if they overlap.
            proof=hashlib.sha256(json.dumps([[intent.goal_id,proof],
                [intent.second_goal_id,other["parameters"]["proof"]]],separators=(",",":")).encode()).hexdigest()
        context={"version":1,"query":query,"proof":proof}
        context["digest"]=hashlib.sha256(json.dumps(context,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
        return context
    except (ValueError,ArithmeticError,KeyError,TypeError,StateCorruptionError):
        return None

def restore_context(runtime,context):
    if (not isinstance(context,dict) or set(context)!={"version","query","proof","digest"}
            or type(context["version"]) is not int or context["version"]!=1
            or not isinstance(context["query"],str) or len(context["query"])>600):
        raise ValueError("تصمیم مستند قبلی مشخص نیست؛ ابتدا تصمیم کامل را دوباره درخواست کن.")
    old=classify_inspection(context["query"])
    if old is None or old.action not in DOMAINS or retain_context(runtime,old)!=context:
        raise ValueError("شواهد یا زمینهٔ تصمیم قبلی قابل تأیید نیست؛ تصمیم کامل از پرونده معتبر لازم است.")
    return old

def comparison_line(intent,text):
    # Presentation only, never used as evidence or decision authority.
    if intent.action=="document_schedule":
        lines=text.splitlines()
        if len(lines)<2:raise ValueError("خلاصهٔ نتیجه قبلی معتبر نیست.")
        return lines[1]
    if intent.action=="document_academic_plan":
        prefixes=("جمع‌بندی هدف:", "زمان:", "نمره:")
    elif intent.action=="document_grade_target":
        prefixes=("هدف شدنی نیست", "هدف شدنی است", "نمره کل پیشنهادی =", "نمره کل =")
    else:
        prefixes=("بودجه کافی نیست", "پیشنهاد شدنی", "تعداد خواسته", "کمترین هزینه =")
    summary=" | ".join(line for line in text.splitlines() if line.startswith(prefixes))
    if not summary:raise ValueError("خلاصهٔ نتیجه قبلی معتبر نیست.")
    return summary

def revise(runtime,patch,context):
    try:
        old=restore_context(runtime,context)
        if patch.domain=="ambiguous":
            # Coherent source scope remains available for a specific answer
            # to the clarification. No new scenario, change, or action.
            return ("مشخص کن کدام پارامتر و با چه واحدی تغییر می‌کند؛ مقدار را حدس نمی‌زنم. "
                    "تصمیم قبلی بدون تغییر باقی ماند.","NOT_EXECUTED",context,old)
        new=apply_patch(old,patch)
        # Recheck the previous solution using the same historical proof before
        # comparing; nothing is re-read from disk, executed or learned.
        before,status=runtime.handle_inspection_goal(old)
        if status!="PASS":
            return "نتیجهٔ قبلی دوباره تأیید نشد؛ مقایسه‌ای نمی‌سازم.", "UNKNOWN", None, None
        after,status=runtime.handle_inspection_goal(new)
        if status!="PASS":return after,status,None,new
        retained=retain_context(runtime,new)
        if retained is None or retained["proof"]!=context["proof"]:
            return "رسید شواهد در اصلاح تصمیم قابل تأیید نیست.", "UNKNOWN", None,new
        scope=f"همان پرونده {old.goal_id}" if old.action!="document_academic_plan" else f"همان پرونده نمره {old.goal_id} و پرونده کارها {old.second_goal_id}"
        header=(f"{scope}؛ فقط تغییر در سناریو: {describe_changes(old,new,patch)}\n"
                f"نتیجه قبلی: {comparison_line(old,before)}\nنتیجه با تغییر:\n")
        return header+after,"PASS",retained,new
    except ValueError as exc:return str(exc),"NOT_EXECUTED",None,None
    except (ArithmeticError,KeyError,TypeError,StateCorruptionError):
        return "اصلاح تصمیم قابل تأیید نیست؛ پرونده را دوباره مشخص کن.","UNKNOWN",None,None
