"""Exact, educational grade-target planning over historical local evidence.

Only explicit scale 0..20, assessed component weights summing to 100%,
minimum component requirements, numeric recorded score or explicit ungraded
state. A user-specified mark grid constrains future hypothetical scores; no
institutional rounding, passing rules, predicted marks or edits are inferred.
"""
from dataclasses import dataclass
from fractions import Fraction
from math import ceil
import re

from core.document_reasoning import norm_key,norm_value
from core.inspection_goal import valid_text_query
from core.persian_text import ambiguous_action_text,hidden_numeric_boundary
from persistence import StateCorruptionError
from runtime.document_dossier import DossierReport,report_dossier,MAX_REPORT_CHARS,format_field_sources

GOOD={"SUPPORTED","AGREEMENT"}
STEPS={Fraction("0.1"),Fraction("0.25"),Fraction("0.5"),Fraction(1)}
NUM=r"(?:0|[1-9][0-9]{0,2})(?:\.[0-9]{1,3})?"

@dataclass(frozen=True)
class Component:
    name:str
    weight:Fraction   # fraction of whole course, not percent
    minimum:Fraction
    score:Fraction|None

@dataclass(frozen=True)
class Problem:
    components:tuple[Component,...]
    target:Fraction
    step:Fraction
    fixed:tuple[str,Fraction]|None=None

@dataclass(frozen=True)
class Plan:
    status:str
    contribution:Fraction
    raw_low:Fraction
    raw_high:Fraction
    admissible_low:Fraction|None
    required_average:Fraction|None
    cap:Fraction|None
    scores:tuple[tuple[str,Fraction],...]
    total:Fraction|None
    failed_minima:tuple[str,...]
    conditional_thresholds:tuple[tuple[str,Fraction],...] = ()

def fmt(value):
    """Exact finite decimal where possible, otherwise a rational number."""
    v=Fraction(value);d=v.denominator
    for p in (2,5):
        while d%p==0:d//=p
    if d!=1:return f"{v.numerator}/{v.denominator}"
    if v.denominator==1:return str(v.numerator)
    sign="-" if v<0 else "";v=abs(v);power=1
    while power%v.denominator:power*=10
    integer=v.numerator*(power//v.denominator)
    return f"{sign}{integer//power}.{integer%power:0{len(str(power))-1}d}".rstrip("0")

def _bound(text,maximum,unit=""):
    s=norm_value(text).replace("٫",".")
    m=re.fullmatch(rf"({NUM})"+(r" "+unit if unit else ""),s)
    if not m:raise ValueError("عدد دقیق و واحد صریح لازم است")
    value=Fraction(m[1])
    if not 0<=value<=maximum:raise ValueError("مقدار خارج از دامنه است")
    return value

def fields(course,names):
    return ("مقیاس نمره "+course,)+tuple(f"{p} بخش {n} {course}" for n in names for p in ("وزن","حداقل","نمره"))

def _claim_sources(result):
    return {(c.goal_id,c.scope,c.digest) for c in result.claims}

def evidence_components(report,course,names):
    values=[];issues=[]
    expected=fields(course,names)
    if tuple(k for k,_ in report.fields)!=expected:raise ArithmeticError("grade field count mismatch")
    for key,result in report.fields:
        if result.status not in GOOD:
            issues.append(f"{key} ({result.status})");values.append(None)
        elif any(ambiguous_action_text(c.value) or hidden_numeric_boundary(c.value) for c in result.claims):
            issues.append(f"{key}: نشانهٔ نامرئی یا چندخطی");values.append(None)
        else:values.append(result.claims[0].value)
    if values[0] is not None and norm_value(values[0])!="0 تا 20":
        issues.append("مقیاس نمره باید صریحاً 0 تا 20 باشد")
    result=[]
    for i,name in enumerate(names):
        first=1+3*i;keys=expected[first:first+3];v=values[first:first+3]
        if any(x is None for x in v):continue
        # The weight and required minimum are rubric fields. Do not
        # synthesize a rubric from incompatible partial versions; the
        # separate recorded score may legitimately be in a grade sheet.
        if not (_claim_sources(report.fields[first][1])&_claim_sources(report.fields[first+1][1])):
            issues.append(f"بخش {name}: وزن و حداقل باید در یک رسید ضابطهٔ واحد ثبت شده باشند")
            continue
        try:
            weight=_bound(v[0],100,"درصد")
            if weight<=0:raise ValueError("وزن باید مثبت باشد")
        except ValueError as exc:issues.append(keys[0]+": "+str(exc));continue
        try:minimum=_bound(v[1],20,"از 20")
        except ValueError as exc:issues.append(keys[1]+": "+str(exc));continue
        try:score=None if norm_value(v[2])=="ثبت نشده" else _bound(v[2],20,"از 20")
        except ValueError as exc:issues.append(keys[2]+": "+str(exc));continue
        result.append(Component(name,weight/100,minimum,score))
    if len(result)==len(names) and sum(c.weight for c in result)!=1:
        issues.append("مجموع وزن بخش‌های انتخابی باید دقیقاً 100 درصد باشد")
    return tuple(result),issues

def valid_problem(p):
    if not isinstance(p,Problem) or not isinstance(p.components,tuple) or not 2<=len(p.components)<=4:return False
    if not isinstance(p.target,Fraction) or not 0<=p.target<=20 or not isinstance(p.step,Fraction) or p.step not in STEPS:return False
    if not all(isinstance(c,Component) and valid_text_query(c.name)
           and isinstance(c.weight,Fraction) and 0<c.weight<=1
           and isinstance(c.minimum,Fraction) and 0<=c.minimum<=20
           and (c.score is None or isinstance(c.score,Fraction) and 0<=c.score<=20) for c in p.components):return False
    if sum(c.weight for c in p.components)!=1 or len({norm_key(c.name) for c in p.components})!=len(p.components):return False
    if p.fixed is not None:
        if not isinstance(p.fixed,tuple) or len(p.fixed)!=2:return False
        name,score=p.fixed
        if not isinstance(score,Fraction) or not 0<=score<=20 or score%p.step:return False
        if not any(c.name==name and c.score is None for c in p.components):return False
    return True

def _fixed_and_variables(p):
    fixed={c.name:c.score for c in p.components if c.score is not None}
    if p.fixed is not None:fixed[p.fixed[0]]=p.fixed[1]
    variables=tuple(c for c in p.components if c.name not in fixed)
    contribution=sum((c.weight*fixed[c.name] for c in p.components if c.name in fixed),Fraction())
    weight=sum((c.weight for c in variables),Fraction())
    failures=tuple(c.name for c in p.components if c.name in fixed and fixed[c.name]<c.minimum)
    return fixed,variables,contribution,weight,failures

def _ceil_grid(value,step):return ceil(value/step)*step

def optimize(p):
    """Closed algebraic optimum: smallest maximum mark among open components."""
    if not valid_problem(p):raise ValueError("invalid grade target problem")
    fixed,variables,contribution,weight,failures=_fixed_and_variables(p)
    high=contribution+20*weight
    average=max(Fraction(),(p.target-contribution)/weight) if weight else None
    minima={c.name:_ceil_grid(c.minimum,p.step) for c in variables}
    minimum_total=None if failures else contribution+sum((c.weight*minima[c.name] for c in variables),Fraction())
    status="MINIMUM_FAILED" if failures else "TARGET_UNREACHABLE" if high<p.target else "FEASIBLE"
    if status!="FEASIBLE":return Plan(status,contribution,contribution,high,minimum_total,average,None,(),None,failures)
    if not variables:return Plan(status,contribution,contribution,high,minimum_total,None,None,(),contribution,())
    cap=max(max(minima.values()),_ceil_grid(average,p.step))
    # If mandatory minimums suffice, don't artificially increase lower
    # requirements; otherwise a common cap is a concrete feasible plan.
    scores=tuple((c.name,minima[c.name] if minimum_total>=p.target else cap) for c in variables)
    total=contribution+sum(c.weight*s for c,(_,s) in zip(variables,scores))
    # Lower bound for each component conditional on all others getting 20;
    # intentionally not represented as a simultaneous achievable plan.
    thresholds=tuple((c.name,max(minima[c.name],_ceil_grid((p.target-contribution-(weight-c.weight)*20)/c.weight,p.step))) for c in variables)
    return Plan(status,contribution,contribution,high,minimum_total,average,cap,scores,total,(),thresholds)

def independent_reference(p):
    """Independent exact verification by enumerating the candidate cap grid.

    For any bound b on all unknown scores, choosing all of them equal b
    maximizes the weighted result (all weights positive). It is feasible iff
    b meets every remaining minimum and that maximum reaches the target.
    This enumerates at most 201 caps, not an exponential assignment search.
    """
    fixed={c.name:c.score for c in p.components};given=dict([p.fixed]) if p.fixed else {}
    def candidate(m):
        return tuple((c.name,given.get(c.name, fixed[c.name] if fixed[c.name] is not None else m)) for c in p.components)
    def total(row):
        return sum((mark*c.weight for (_,mark),c in zip(row,p.components)),Fraction())
    lo=total(candidate(Fraction()));hi=total(candidate(Fraction(20)))
    remaining=[c for c in p.components if c.score is None and c.name not in given]
    fails=tuple(c.name for c,(_,mark) in zip(p.components,candidate(Fraction(20))) if mark<c.minimum)
    average=None if not remaining else max(Fraction(),(p.target-lo)/sum(c.weight for c in remaining))
    status="MINIMUM_FAILED" if fails else "TARGET_UNREACHABLE" if hi<p.target else "FEASIBLE"
    grid=tuple(i*p.step for i in range(int(20/p.step)+1))
    minimum_row=tuple((c.name,given[c.name] if c.name in given else c.score if c.score is not None
                       else next(mark for mark in grid if mark>=c.minimum)) for c in p.components)
    admissible=None if fails else total(minimum_row)
    if status!="FEASIBLE":return status,lo,hi,admissible,average,None,fails,()
    if not remaining:return status,lo,hi,admissible,None,None,(),()
    thresholds=[]
    for c in remaining:
        for mark in grid:
            row=tuple((name,mark if name==c.name else value) for name,value in candidate(Fraction(20)))
            if mark>=c.minimum and total(row)>=p.target:
                thresholds.append((c.name,mark));break
        else:raise ArithmeticError("no independently feasible conditional grade")
    for cap in grid:
        row=candidate(cap)
        if total(row)>=p.target and all(mark>=c.minimum for (_,mark),c in zip(row,p.components)):
            return status,lo,hi,admissible,average,cap,(),tuple(thresholds)
    raise ArithmeticError("no feasible cap despite feasible range")

def checked_plan(p):
    if not valid_problem(p):raise ValueError("invalid grade target problem")
    result=optimize(p);ref=independent_reference(p)
    if (result.status,result.raw_low,result.raw_high,result.admissible_low,result.required_average,result.cap,result.failed_minima,result.conditional_thresholds)!=ref or result.contribution!=ref[1]:
        raise ArithmeticError("unverified grade plan")
    if result.status!="FEASIBLE":
        if result.total is not None or result.scores:raise ArithmeticError("unexpected impossible plan")
        return result
    fixed={c.name:c.score for c in p.components if c.score is not None}
    if p.fixed:fixed[p.fixed[0]]=p.fixed[1]
    remain=tuple(c for c in p.components if c.name not in fixed)
    if tuple(n for n,_ in result.scores)!=tuple(c.name for c in remain):raise ArithmeticError("wrong open grade set")
    want=dict(result.scores)
    if any(not isinstance(s,Fraction) or not c.minimum<=s<=20 or s%p.step for c in remain for s in (want[c.name],)):
        raise ArithmeticError("invalid future grade")
    if (max(want.values()) if want else None)!=result.cap:raise ArithmeticError("wrong actual cap")
    total=sum(c.weight*(fixed[c.name] if c.name in fixed else want[c.name]) for c in p.components)
    if total!=result.total or total<p.target:raise ArithmeticError("unverified grade total")
    return result

def plan_text(p,result):
    lines=[f"هدف نمره کل: {fmt(p.target)} از 20؛ گام فرضی برای نمره‌های آینده: {fmt(p.step)}",
        "وزن‌ها و شرط حداقل هر بخش، فقط طبق پروندهٔ انتخابی؛ نمره‌های ثبت نشده را صفر قطعی فرض نمی‌کنم."]
    for c in p.components:
        known=f"{fmt(c.score)} از 20 (ثبت تاریخی)" if c.score is not None else ("ثبت نشده؛ فرض کاربر "+fmt(p.fixed[1])+" از 20" if p.fixed and p.fixed[0]==c.name else "ثبت نشده")
        lines.append(f"• {c.name}: وزن {fmt(100*c.weight)} درصد، حداقل {fmt(c.minimum)}، نمره {known}")
    lines+= [f"سهم ثابت = {fmt(result.contribution)}",
             f"بازه نمره کل با تغییر نمره‌های نامعلوم بین 0 و 20 (پیش از شرط حداقل): {fmt(result.raw_low)} تا {fmt(result.raw_high)}",
             f"بیشینه نمره کل = {fmt(result.raw_high)}"]
    if result.admissible_low is not None:
        lines.append(f"بازه نمره کل با رعایت حداقل‌ها و گام فرضی: {fmt(result.admissible_low)} تا {fmt(result.raw_high)}")
    if result.required_average is not None:
        lines.append(f"میانگین لازم = {fmt(result.required_average)} (میانگین وزنی بخش‌های هنوز نامعلوم)")
    if result.status=="MINIMUM_FAILED":
        lines.append("هدف شدنی نیست همراه با شرط حداقل صریح پرونده؛ بخش‌های زیر حداقل: "+ "، ".join(result.failed_minima))
    elif result.status=="TARGET_UNREACHABLE":
        lines.append(f"هدف شدنی نیست؛ حتی نمره 20 در بخش‌های باقیمانده، کسری {fmt(p.target-result.raw_high)} دارد.")
    elif result.scores:
        lines.append(f"هدف شدنی است. یک برنامه که بیشترین نمره لازم در بخش‌های هنوز نامعلوم بعد از فرض‌ها را کمینه می‌کند (با گام انتخابی): {fmt(result.cap)}")
        lines.extend(f"• {name}: {fmt(score)} از 20" for name,score in result.scores)
        lines.append(f"نمره کل پیشنهادی = {fmt(result.total)}")
        if len(result.conditional_thresholds)>1:
            lines.append("حد پایین هر بخش فقط به شرط 20 شدن تمام بخش‌های نامعلوم دیگر (این اعداد برنامهٔ همزمان نیستند):")
            lines.extend(f"• {name}: {fmt(mark)}" for name,mark in result.conditional_thresholds)
    else:
        lines.append(f"نمره کل = {fmt(result.total)}؛ هدف شدنی است؛ بخش نامعلوم دیگری در سناریو باقی نمانده.")
    lines.append("وارسی مستقل: حدود نمره، کوچک‌ترین سقف شدنی در صورت امکان و مجموع وزن‌ها بررسی شدند. این هدف محاسباتی است، نه پیش‌بینی یا تغییر نمره.")
    return "\n".join(lines)

@dataclass(frozen=True)
class GradeAssessment:
    report:DossierReport
    problem:Problem|None
    result:Plan|None
    issues:tuple[str,...]


def assess_grade(runtime,gid,course,names,target,step,fixed_name="",fixed_score=""):
    keys=fields(course,names)
    if (not valid_text_query(course) or not 2<=len(names)<=4 or len({norm_key(n) for n in names})!=len(names)
            or not all(valid_text_query(n) for n in names) or not all(valid_text_query(k) for k in keys)):
        raise ValueError("نام درس و ۲ تا ۴ بخش متمایز و دقیق لازم است")
    target=_bound(target,20);step=_bound(step,1)
    if step not in STEPS:raise ValueError("گام فرضی باید 0.1، 0.25، 0.5 یا 1 باشد")
    report=report_dossier(runtime,gid,keys,internal_grade=True)
    components,issues=evidence_components(report,course,names)
    if issues:
        return GradeAssessment(report,None,None,tuple(issues))
    else:
        fixed=None
        if fixed_name or fixed_score:
            match=[c for c in components if norm_key(c.name)==norm_key(fixed_name)]
            if len(match)!=1 or match[0].score is not None:
                raise ValueError("فرض نمره فقط برای یک بخش صریحاً ثبت نشده و انتخابی مجاز است")
            fixed=(match[0].name,_bound(fixed_score,20))
            if fixed[1]%step:raise ValueError("نمرهٔ فرضی باید روی گام انتخابی باشد")
        p=Problem(components,target,step,fixed)
        result=checked_plan(p)
        return GradeAssessment(report,p,result,())


def grade_assessment_text(assessment):
    if assessment.issues:
        return "داده قطعی کافی نیست؛ برنامه نمره نمی‌سازم:\n"+"\n".join(assessment.issues)
    return plan_text(assessment.problem,assessment.result)


def plan_grade(runtime,gid,course,names,target,step,fixed_name="",fixed_score=""):
    assessment=assess_grade(runtime,gid,course,names,target,step,fixed_name,fixed_score)
    headline=grade_assessment_text(assessment)
    status="PASS" if assessment.result is not None else "UNKNOWN"
    report=assessment.report
    output=(f"برنامه مستند نمره از پرونده {gid} | درس {course}\n"+headline+
        "\nفقط شواهد تاریخی انتخاب‌شده؛ حقیقت، تازه‌بودن نمرات یا مقررات آموزشی تأیید نشده است. هیچ نمره یا فایلی تغییر نکرد.\n\nمنشأ مقادیر:\n"+format_field_sources(report))
    if len(output)>MAX_REPORT_CHARS:raise ValueError("گزارش بیش از حد طولانی است؛ بخش‌های دقیق‌تری انتخاب کن تا منشأها حذف نشوند")
    return output,status

def handle_document_grade_target(runtime,intent):
    if intent.action=="document_grade_invalid":
        return ("مانند «برنامه مستند نمره از پرونده ۳ درس آمار بخش های میانترم، تمرین، پایانترم با هدف ۱۷ از ۲۰ و گام 0.25» بنویس؛ هدف و گام فرضی را صریح مشخص کن.","NOT_EXECUTED")
    if intent.action!="document_grade_target":return None
    try:return plan_grade(runtime,intent.goal_id,intent.subject,intent.keys,intent.grade_target,intent.grade_step,intent.grade_fixed_component,intent.grade_fixed_score)
    except ValueError as exc:return str(exc),"NOT_EXECUTED"
    except (ArithmeticError,TypeError,KeyError,StateCorruptionError):
        return "برنامه نمره قابل تأیید نیست؛ نتیجه‌ای اعلام نمی‌کنم.","UNKNOWN"
