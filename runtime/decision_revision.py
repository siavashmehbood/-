"""Validated scoped continuation of historical, read-only decision receipts."""
import hashlib
import json
from dataclasses import asdict
from fractions import Fraction
from core.decision_revision import DOMAINS, canonical_query, apply_patch, describe_changes
from core.inspection_goal import classify_inspection
from runtime.document_dossier import load_dossier
from persistence import StateCorruptionError

def _numeric_context(intent,receipt):
    """Version 2 reuses the same conversation scope, with ordered source proof
    and the exact prior calculation proof. It is not a durable fact or action.
    """
    from core.numeric_evidence import Question,verify
    from runtime.document_progress import _digest
    q=intent.numeric_question
    if not isinstance(q,Question) or q.operation!="net_threshold" or not isinstance(receipt,dict):return None
    query=canonical_query(intent)
    if classify_inspection(query)!=intent:return None
    if (set(receipt)!={"version","question","sources","result","unit_authority","freshness","proof"}
            or type(receipt["version"]) is not int or receipt["version"]!=1 or receipt["question"]!=asdict(q)
            or receipt["unit_authority"]!="user_declared" or receipt["freshness"]!="historical_only"
            or receipt["proof"]!=_digest({k:v for k,v in receipt.items() if k!="proof"})
            or not isinstance(receipt["sources"],list) or len(receipt["sources"])!=2):return None
    for src,op in zip(receipt["sources"],(q.first,q.second)):
        if (src["observation_id"],src["column"],src["group_column"],src["group_label"],src["unit_declared"],src["metric"],src["historical"])!=(
                op.observation_id,op.column,op.group_column,op.group_label,op.unit,q.metric,True):return None
    if not verify(q,*(Fraction(s["value"]) for s in receipt["sources"]),receipt["result"]):return None
    # A complete calculation was already replay-validated by its solver.
    # Context proof is source-only so a hypothetical scenario can change.
    context={"version":2,"query":query,"proof":_digest(receipt["sources"]),"result_proof":receipt["proof"]}
    context["digest"]=hashlib.sha256(json.dumps(context,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    return context


def retain_context(runtime,intent,*,numeric_receipt=None):
    if intent.action not in DOMAINS:return None
    try:
        query=canonical_query(intent)
        if classify_inspection(query)!=intent:return None
        if intent.action=="numeric_evidence":
            from runtime.numeric_evidence import transition
            if intent.numeric_question.operation!="net_threshold":return None
            _,status,checked=transition(runtime,intent)
            if status!="PASS" or (numeric_receipt is not None and numeric_receipt!=checked):return None
            return _numeric_context(intent,checked)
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
    except (ValueError,ArithmeticError,KeyError,TypeError,AttributeError,StateCorruptionError):
        return None

def restore_context(runtime,context):
    common={"version","query","proof","digest"}
    if (not isinstance(context,dict) or type(context.get("version")) is not int
            or not ((context["version"]==1 and set(context)==common) or (context["version"]==2 and set(context)==common|{"result_proof"}))
            or not isinstance(context["query"],str) or len(context["query"])>(650 if context["version"]==2 else 600)):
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

def _numeric_summary(receipt):
    r=receipt["result"]
    unit=receipt["sources"][0]["unit_declared"]
    lines=[]
    for k in ("base","scenario"):
        if k not in r:continue
        v=r[k]
        label="پایه" if k=="base" else f"سناریوی افزایش {v['cost_increase_percent']} درصد"
        status=("شرط برقرار، ظرفیت "+v["additional_cost_capacity"] if v["meets"] else
                "شرط برقرار نیست، کمبود "+v["required_cost_reduction_or_revenue_increase"])
        lines.append(f"{label}: هزینه {v['cost']}، مازاد {v['net']}، هدف {v['threshold']}، {status} {unit}")
    return " | ".join(lines)


def _revise_numeric(runtime,old,patch,context):
    from runtime.numeric_evidence import transition
    # Restore_context already replayed the prior calculation, but a stale
    # or inconsistent result between calls still cannot authorize a revision.
    before,status,previous=transition(runtime,old)
    if status!="PASS" or _numeric_context(old,previous)!=context:
        return "نتیجهٔ قبلی دوباره تأیید نشد؛ مقایسه‌ای نمی‌سازم.","UNKNOWN",None,None,None
    try:new=apply_patch(old,patch)
    except ValueError as exc:
        # A clearly numeric but invalid unit/value can be repaired; unrelated
        # domains still invalidate scope just as in the original route.
        return str(exc),"NOT_EXECUTED",context if patch.domain=="numeric_evidence" else None,old,None
    after,status,receipt=transition(runtime,new)
    if status!="PASS":return after,status,None,new,None
    retained=_numeric_context(new,receipt)
    if retained is None or retained["proof"]!=context["proof"] or receipt["sources"]!=previous["sources"]:
        return "رسید شواهد در اصلاح تصمیم قابل تأیید نیست.","UNKNOWN",None,new,None
    q=new.numeric_question
    header=(f"همان مشاهده‌های {q.first.observation_id} و {q.second.observation_id}؛ فقط تغییر در سناریو: {describe_changes(old,new,patch)}\n"
            f"نتیجه قبلی: {_numeric_summary(previous)}\nنتیجه با تغییر:\n")
    return header+after,"PASS",retained,new,receipt


def revise_with_receipt(runtime,patch,context):
    try:
        old=restore_context(runtime,context)
        if patch.domain=="ambiguous":
            if old.action=="numeric_evidence":
                return ("مشخص کن کدام پارامتر و با چه واحدی تغییر می‌کند؛ مثلاً «اگه هزینه ۲۰ درصد بیشتر بشه چی؟» "
                        "یا «حداقل مازاد رو ۸۰ کن». تصمیم قبلی بدون تغییر باقی ماند.","NOT_EXECUTED",context,old,None)
            # Coherent source scope remains available for a specific answer
            # to the clarification. No new scenario, change, or action.
            return ("مشخص کن کدام پارامتر و با چه واحدی تغییر می‌کند؛ مقدار را حدس نمی‌زنم. "
                    "تصمیم قبلی بدون تغییر باقی ماند.","NOT_EXECUTED",context,old,None)
        if old.action=="numeric_evidence":return _revise_numeric(runtime,old,patch,context)
        new=apply_patch(old,patch)
        # Recheck the previous solution using the same historical proof before
        # comparing; nothing is re-read from disk, executed or learned.
        before,status=runtime.handle_inspection_goal(old)
        if status!="PASS":
            return "نتیجهٔ قبلی دوباره تأیید نشد؛ مقایسه‌ای نمی‌سازم.", "UNKNOWN", None, None, None
        after,status=runtime.handle_inspection_goal(new)
        if status!="PASS":return after,status,None,new,None
        retained=retain_context(runtime,new)
        if retained is None or retained["proof"]!=context["proof"]:
            return "رسید شواهد در اصلاح تصمیم قابل تأیید نیست.", "UNKNOWN", None,new,None
        scope=f"همان پرونده {old.goal_id}" if old.action!="document_academic_plan" else f"همان پرونده نمره {old.goal_id} و پرونده کارها {old.second_goal_id}"
        header=(f"{scope}؛ فقط تغییر در سناریو: {describe_changes(old,new,patch)}\n"
                f"نتیجه قبلی: {comparison_line(old,before)}\nنتیجه با تغییر:\n")
        return header+after,"PASS",retained,new,None
    except ValueError as exc:return str(exc),"NOT_EXECUTED",None,None,None
    except (ArithmeticError,KeyError,TypeError,StateCorruptionError):
        return "اصلاح تصمیم قابل تأیید نیست؛ پرونده را دوباره مشخص کن.","UNKNOWN",None,None,None


def revise(runtime,patch,context):
    return revise_with_receipt(runtime,patch,context)[:4]
