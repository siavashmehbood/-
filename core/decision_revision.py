"""Typed, read-only revision of the immediately preceding documented decision.

Recognition does not call a solver, select a dossier, or authorize actions.
A patch names only parameters; it cannot modify source identity or facts.
"""
from dataclasses import dataclass, replace
import re
from core.inspection_goal import InspectionIntent, classify_inspection
from core.persian_numbers import DIGITS, WORD, parse_word_number
from core.persian_text import ambiguous_action_text, hidden_numeric_boundary, normalize_prose, literal_spans

KEY = "document_decision_context"
ACADEMIC_PREVIEW_KEY = "academic_tracking_preview"
DOMAINS = {
    "document_quote_decision": ("quantity", "budget", "deadline", "allocation_mode"),
    "document_grade_target": ("grade_target", "grade_step", "grade_fixed_component", "grade_fixed_score"),
    "document_schedule": ("workers", "deadline"),
}
DOMAINS["document_academic_plan"]=DOMAINS["document_grade_target"]+DOMAINS["document_schedule"]
N = rf"(?:[0-9]{{1,10}}(?:\.[0-9]{{1,3}})?|{WORD}(?: و {WORD}){{0,2}})"
LABELS = {"quantity":"تعداد (عدد)", "budget":"بودجه (تومان)", "deadline":"مهلت",
          "allocation_mode":"روش", "workers":"تعداد نفر", "grade_target":"هدف نمره",
          "grade_step":"گام نمره", "grade_fixed_component":"بخش فرضی", "grade_fixed_score":"نمره فرضی"}


@dataclass(frozen=True)
class DecisionPatch:
    domain: str
    changes: tuple[tuple[str, str | int], ...]


def numeric(token):
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", token):
        return token if "." in token else int(token)
    return parse_word_number(token)


def classify_patch(raw, *, active=False):
    if (len(raw)>240 or ambiguous_action_text(raw) or hidden_numeric_boundary(raw)
            or literal_spans(raw) or any(c in raw for c in ("؛", ";", "\n", "\r"))):
        return None
    q=normalize_prose(raw,joiners="space").translate(DIGITS).replace("٫",".")
    # A hypothetical cue or explicit revision command is needed. Bare claims
    # about budgets, marks, or deadlines never mutate a decision.
    m=re.fullmatch(r"(?:حالا )?(?:اگر|اگه) (.+?)(?: (?:باشه|باشد|بشه|بشود))? (?:چی|چطور|چه می شود|چه میشود)[؟?]?",q)
    hypothetical=bool(m)
    if m: body=m[1]
    else:
        m=re.fullmatch(r"(?:حالا )?(.+?) (?:رو|را) (.+?) کن[؟?]?",q)
        if m:body=m[1]+" "+m[2]
        else:
            m=re.fullmatch(r"(?:حالا )?با (.+?) (?:چطور|چی)[؟?]?",q)
            if not m:return None
            body=m[1]
            hypothetical=True
    # Full grammar, not substring scanning. Units bind the field to a domain;
    # one linked pair or one value is allowed, not arbitrary mixed clauses.
    patterns=(
        ("document_quote_decision", rf"بودجه ({N}) تومان و مهلت ({N}) روز", ("budget","deadline")),
        ("document_quote_decision", rf"بودجه ({N}) تومان", ("budget",)),
        ("document_quote_decision", rf"مهلت ({N}) روز", ("deadline",)),
        ("document_quote_decision", rf"تعداد ({N}) عدد", ("quantity",)),
        ("document_schedule", rf"({N}) نفر و (?:مهلت )?({N}) دقیقه", ("workers","deadline")),
        ("document_schedule", rf"(?:تعداد )?({N}) نفر", ("workers",)),
        ("document_schedule", rf"مهلت ({N}) دقیقه", ("deadline",)),
        ("document_grade_target", rf"هدف نمره ({N})(?: از 20)?", ("grade_target",)),
        ("document_grade_target", rf"گام نمره ({N})", ("grade_step",)),
    )
    for domain,pattern,fields in patterns:
        match=re.fullmatch(pattern,body)
        if not match:continue
        values=tuple(numeric(x) for x in match.groups())
        if any(v is None for v in values):return None
        if domain=="document_grade_target":values=tuple(str(v) for v in values)
        elif any(type(v) is not int for v in values):return None
        return DecisionPatch(domain,tuple(zip(fields,values)))
    m=re.fullmatch(r"روش (ترکیبی|تک فروشنده)",body)
    if m:return DecisionPatch("document_quote_decision",(("allocation_mode","split" if m[1]=="ترکیبی" else "single"),))
    m=re.fullmatch(rf"(?:فرض )?نمره بخش (.+?) ({N}) از 20",body)
    if m and hypothetical:
        v=numeric(m[2])
        if v is not None:
            return DecisionPatch("document_grade_target",(("grade_fixed_component",m[1]),("grade_fixed_score",str(v))))
    if body=="بدون فرض نمره" and hypothetical:
        return DecisionPatch("document_grade_target",(("grade_fixed_component",""),("grade_fixed_score","")))
    # With an active decision, an explicitly hypothetical bare number or a
    # known parameter lacking its required unit is ambiguous, not permission
    # to infer whether it means budget, deadline, quantity, or marks.
    if active and re.fullmatch(rf"(?:(?:بودجه|مهلت|تعداد|هدف|گام) )?{N}(?: (?:تومان|ریال|روز|ساعت|دقیقه|نفر|عدد|درصد))?",body):
        return DecisionPatch("ambiguous",())
    return None


def canonical_query(i):
    """Round-trip through the existing exact full-decision grammar."""
    keys="، ".join(i.keys)
    if i.action=="document_quote_decision":
        mode={"single":"تک فروشنده","split":"ترکیبی"}[i.allocation_mode]
        return f"انتخاب مستند خرید از پرونده {i.goal_id} پیشنهادهای {keys} برای کالای {i.subject} تعداد {i.quantity} عدد با بودجه {i.budget} تومان و مهلت {i.deadline} روز روش {mode}"
    if i.action=="document_schedule":
        return f"برنامه کارها از پرونده {i.goal_id} کارهای {keys} با {i.workers} نفر و مهلت {i.deadline} دقیقه"
    if i.action in {"document_grade_target","document_academic_plan"}:
        prefix="سنجش هدف مطالعه" if i.action=="document_academic_plan" else "برنامه مستند نمره"
        q=f"{prefix} از پرونده {i.goal_id} درس {i.subject} بخش های {keys} با هدف {i.grade_target} از 20 و گام {i.grade_step}"
        if i.grade_fixed_component or i.grade_fixed_score:
            q+=f" با فرض نمره بخش {i.grade_fixed_component} {i.grade_fixed_score} از 20"
        if i.action=="document_academic_plan":
            q+=f" و از پرونده کارها {i.second_goal_id} کارهای {'، '.join(i.task_keys)} با {i.workers} نفر و مهلت {i.deadline} دقیقه"
        return q
    raise ValueError("unsupported decision")


def apply_patch(intent,patch):
    if patch.domain=="ambiguous":
        raise ValueError("مشخص کن کدام پارامتر و با چه واحدی تغییر می‌کند؛ مقدار را حدس نمی‌زنم.")
    fields=dict(patch.changes)
    compatible=(intent.action==patch.domain or
                intent.action=="document_academic_plan" and patch.domain in {"document_schedule","document_grade_target"})
    if (not compatible or not fields or len(fields)!=len(patch.changes)
            or not set(fields)<=set(DOMAINS[patch.domain])):
        raise ValueError("تغییر با نوع تصمیم قبلی سازگار نیست.")
    new=replace(intent,**fields)
    # Round trip enforces the exact existing domain grammar and named source.
    if classify_inspection(canonical_query(new))!=new:
        raise ValueError("مقدار یا واحد تغییر در محدودهٔ معتبر این تصمیم نیست.")
    return new


def describe_changes(old,new,patch):
    def label(k,v):
        if k=="allocation_mode":return {"single":"تک فروشنده","split":"ترکیبی"}[v]
        return str(v) if v!="" else "بدون فرض"
    def field_label(k):
        if k=="deadline":return "مهلت (روز)" if old.action=="document_quote_decision" else "مهلت (دقیقه)"
        return LABELS[k]
    return "؛ ".join(f"{field_label(k)}: {label(k,getattr(old,k))} به {label(k,getattr(new,k))}" for k,_ in patch.changes)
