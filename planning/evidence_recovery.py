"""Typed bounded recommendation based on a previously verified comparison.

No file reads, task execution, guessed missing values, or implicit unit conversion.
Allocations are interruptible study minutes, not the non-preemptive tasks of
constraint_planning. The caller must explicitly select the source goal and budget.
"""
from dataclasses import dataclass
from fractions import Fraction

MINUTE_COLUMNS={"دقیقه","minute","minutes"}
SUBJECT_COLUMNS={"درس","subject","subjects"}
MAX_BUDGET=1440

@dataclass(frozen=True)
class RecoveryProblem:
    budget: int
    planned: tuple[tuple[str,Fraction],...]
    actual: tuple[tuple[str,Fraction],...]

@dataclass(frozen=True)
class StudySlot:
    subject: str
    start: Fraction
    end: Fraction

@dataclass(frozen=True)
class RecoveryPlan:
    slots: tuple[StudySlot,...]
    remaining: tuple[tuple[str,Fraction],...]
    unknown: tuple[str,...]
    unplanned: tuple[str,...]
    unused: Fraction

def problem_from_comparison(first,second,budget):
    """Interpret only explicitly time/subject-labelled nonnegative summaries."""
    if type(budget) is not int or not 1<=budget<=MAX_BUDGET:
        raise ValueError("بودجه باید بین ۱ تا ۱۴۴۰ دقیقه باشد.")
    if (first["column"].casefold() not in MINUTE_COLUMNS or first["group"].casefold() not in SUBJECT_COLUMNS
            or first["column"]!=second["column"] or first["group"]!=second["group"]):
        raise ValueError("ستون زمان باید «دقیقه» یا minutes و ستون گروه «درس» یا subject باشد؛ واحد یا معنای داده را حدس نمی‌زنم.")
    for summary in (first,second):
        if Fraction(summary["overall"]["min"])<0 or not summary["groups"]:
            raise ValueError("مدت مطالعه باید نامنفی و درس‌ها مشخص باشند.")
    def totals(summary):
        return tuple(sorted((k,Fraction(v["total"])) for k,v in summary["groups"].items()))
    return RecoveryProblem(budget,totals(first),totals(second))

def allocate(problem):
    planned,actual=dict(problem.planned),dict(problem.actual)
    shortfalls={k:planned[k]-actual[k] for k in planned.keys()&actual.keys() if planned[k]>actual[k]}
    order=sorted(shortfalls,key=lambda k:(-shortfalls[k],k))
    remaining=dict(shortfalls);slots=[];cursor=Fraction()
    for label in order:
        duration=min(shortfalls[label],problem.budget-cursor)
        if duration<=0:break
        slots.append(StudySlot(label,cursor,cursor+duration))
        cursor+=duration;remaining[label]-=duration
    return RecoveryPlan(tuple(slots),tuple((k,remaining[k]) for k in order if remaining[k]),
                        tuple(sorted(planned.keys()-actual.keys())),tuple(sorted(actual.keys()-planned.keys())),
                        problem.budget-cursor)

def verify_recovery(problem,plan):
    """Independent prefix-bound oracle plus exact feasibility/accounting checks."""
    p,a=dict(problem.planned),dict(problem.actual)
    if (type(problem.budget) is not int or not 1<=problem.budget<=MAX_BUDGET
            or len(p)!=len(problem.planned) or len(a)!=len(problem.actual)
            or any(v<0 for v in (*p.values(),*a.values()))
            or not isinstance(plan,RecoveryPlan)):
        return False
    if (plan.unknown!=tuple(sorted(set(p)-set(a))) or plan.unplanned!=tuple(sorted(set(a)-set(p)))):
        return False
    # Positive known deficits only; an absent subject is never zero.
    needs=sorted(((p[k]-a[k],k) for k in p.keys()&a.keys() if p[k]>a[k]),key=lambda row:(-row[0],row[1]))
    expected=[];unfilled=[];prefix=Fraction()
    for need,label in needs:
        # Closed-form cumulative budget cap, independently of allocator cursor.
        start=min(prefix,problem.budget);end=min(prefix+need,problem.budget)
        if end>start:expected.append((label,start,end))
        if need>end-start:unfilled.append((label,need-(end-start)))
        prefix+=need
    actual_slots=[(s.subject,s.start,s.end) for s in plan.slots]
    return (actual_slots==expected and plan.remaining==tuple(unfilled)
            and plan.unused==max(Fraction(),problem.budget-prefix)
            and sum((s.end-s.start for s in plan.slots),Fraction())+plan.unused==problem.budget
            and sum((s.end-s.start for s in plan.slots),Fraction())+sum((v for _,v in plan.remaining),Fraction())==prefix)

def format_recovery(goal,first,second,problem,plan):
    p,a=dict(problem.planned),dict(problem.actual)
    lines=[f"برنامهٔ جبرانی مطالعه از مقایسه {goal['id']} | بودجه: {problem.budget} دقیقه",
           "فایل اول هدف مطالعه و فایل دوم عملکرد است؛ واحد هر دو دقیقه.",
           "اولویت: بیشترین کسری معلوم؛ در تساوی، ترتیب نام درس. هر بازه از آغاز جلسه حساب می‌شود.",
           f"زمان پیشنهادی: {problem.budget-plan.unused} دقیقه"]
    for s in plan.slots:
        lines.append(f"• {s.subject}: دقیقه {s.start} تا {s.end} ({s.end-s.start} دقیقه؛ کسری اولیه {p[s.subject]-a[s.subject]})")
    if not plan.slots:lines.append("هیچ کسری معلوم برای تخصیص زمان وجود ندارد.")
    lines.append(f"کسری معلوم باقی‌مانده: {sum((v for _,v in plan.remaining),Fraction())} دقیقه، اگر این برنامه را کامل انجام دهی.")
    lines.extend(f"• {k}: {v} دقیقه باقی می‌ماند" for k,v in plan.remaining)
    lines.extend(f"• {k}: عملکرد نامعلوم، هدف {p[k]} دقیقه؛ ابتدا مقدار انجام‌شده را مشخص کن." for k in plan.unknown)
    lines.extend(f"• {k}: فقط عملکرد {a[k]} دقیقه؛ هدف مقایسه‌ای ندارد." for k in plan.unplanned)
    lines.append(f"زمان تخصیص‌نیافته: {plan.unused} دقیقه؛ زمان درس‌های نامعلوم را حدس نزدم.")
    lines.extend(["این پیشنهاد بر پایهٔ داده‌های ثبت‌شدهٔ قبلی است؛ فایل‌ها دوباره خوانده نشدند و مطالعه‌ای اجرا نشده است.",
                  f"برنامه: {goal['scope']} ({first['digest'][:16]}) | عملکرد: {goal['parameters']['second_scope']} ({second['digest'][:16]})"])
    return "\n".join(lines)
