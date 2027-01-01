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
    if (type(problem.budget) is not int or not 0<=problem.budget<=MAX_BUDGET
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


@dataclass(frozen=True)
class StudyFeedback:
    reported: tuple[tuple[str,int],...]
    spent: int
    available: int
    overrun: int
    adjusted: RecoveryProblem
    recommendation: RecoveryPlan

def feedback_plan(base,reported):
    if not isinstance(reported,dict) or any(type(v) is not int or not 0<=v<=MAX_BUDGET for v in reported.values()):
        raise ValueError("مجموع گزارش هر درس باید عدد صحیح نامنفی باشد.")
    p,a=dict(base.planned),dict(base.actual)
    if not set(reported)<=p.keys()|a.keys():
        raise ValueError("درس باید دقیقاً در مقایسهٔ اولیه وجود داشته باشد.")
    spent=sum(reported.values())
    if spent>MAX_BUDGET:raise ValueError("مجموع زمان گزارش‌شدهٔ جلسه نباید از ۱۴۴۰ دقیقه بیشتر شود.")
    # Unknown earlier actual remains unknown even after new reported work.
    adjusted=RecoveryProblem(max(0,base.budget-spent),base.planned,
                            tuple(sorted((k,v+reported.get(k,0)) for k,v in a.items())))
    result=StudyFeedback(tuple(sorted(reported.items())),spent,adjusted.budget,max(0,spent-base.budget),adjusted,allocate(adjusted))
    if not verify_feedback(base,reported,result):
        raise ArithmeticError("unverified_feedback")
    return result

def verify_feedback(base,reported,result):
    p,a=dict(base.planned),dict(base.actual)
    return (type(base.budget) is int and 1<=base.budget<=MAX_BUDGET
            and isinstance(reported,dict) and set(reported)<=p.keys()|a.keys()
            and all(type(v) is int and 0<=v<=MAX_BUDGET for v in reported.values())
            and sum(reported.values())<=MAX_BUDGET
            and isinstance(result,StudyFeedback)
            and dict(result.reported)==reported and len(result.reported)==len(reported)
            and result.spent==sum(reported.values())
            and result.available==max(base.budget-result.spent,0)
            and result.overrun==max(result.spent-base.budget,0)
            and result.adjusted.budget==result.available and result.adjusted.planned==base.planned
            and dict(result.adjusted.actual)=={k:v+reported.get(k,0) for k,v in a.items()}
            and len(result.adjusted.actual)==len(a)
            and result.spent+result.available==base.budget+result.overrun
            and verify_recovery(result.adjusted,result.recommendation))

def format_feedback(session,source,base,result):
    reported=dict(result.reported);plan=result.recommendation;p,a=dict(base.planned),dict(base.actual)
    lines=[f"جلسه {session['id']} | مقایسه {source['id']} | بودجه اولیه: {base.budget} دقیقه",
           f"زمان گزارش‌شده: {result.spent} دقیقه | زمان باقی‌مانده: {result.available} دقیقه",
           "گزارش کاربر است، نه مشاهدهٔ مستقل؛ هر مقدار مجموع همین جلسه است، نه افزایش روی گزارش قبلی."]
    lines.extend(f"• {k}: {v} دقیقه" for k,v in result.reported)
    if result.overrun:lines.append(f"از بودجه {result.overrun} دقیقه بیشتر گزارش شده؛ زمان پیشنهادی جدید صفر است.")
    currently=sum(max(Fraction(),p[k]-a[k]-reported.get(k,0)) for k in p.keys()&a.keys())
    lines.append(f"کسری معلوم فعلی (با فرض صحت گزارش): {currently} دقیقه")
    lines.append("پیشنهاد اصلاح‌شده از همین لحظه:")
    lines.extend(f"• {s.subject}: دقیقه {s.start} تا {s.end} ({s.end-s.start} دقیقه)" for s in plan.slots)
    if not plan.slots:lines.append("بازهٔ جدیدی پیشنهاد نمی‌شود.")
    lines.append(f"کسری معلوم پس از انجام پیشنهاد: {sum((v for _,v in plan.remaining),Fraction())} دقیقه | زمان تخصیص‌نیافته: {plan.unused}")
    lines.extend(f"• {k}: عملکرد قبلی نامعلوم؛ گزارش جدید {reported.get(k,0)} دقیقه، کسری کل هنوز نامعلوم." for k in plan.unknown)
    lines.extend(f"• {k}: هدف مقایسه‌ای ندارد." for k in plan.unplanned)
    lines.append("شاهد مقایسه تاریخی دست‌نخورده است؛ هیچ مطالعه‌ای اجرا یا فایلی بازخوانی نشده.")
    return "\n".join(lines)
