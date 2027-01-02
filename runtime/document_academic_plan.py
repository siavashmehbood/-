"""One study goal, two independently verified constraints on explicitly selected dossiers.

Hours cannot predict marks. The work schedule and grade target are
independent necessary checks, not a model of learning effectiveness.
The typed result, not generated text, determines the joint assessment.
"""
from dataclasses import dataclass
from fractions import Fraction
from runtime.document_dossier import load_dossier,format_field_sources,MAX_REPORT_CHARS
from runtime.document_schedule import (ScheduleAssessment,assess_schedule,schedule_assessment_text)
from runtime.document_grade_target import (GradeAssessment,assess_grade,grade_assessment_text,fmt)
from persistence import StateCorruptionError


@dataclass(frozen=True)
class AcademicAssessment:
    time:ScheduleAssessment
    grade:GradeAssessment
    time_status:str
    grade_status:str
    joint_status:str
    extra_minutes:int|None
    grade_gap:Fraction|None


def combine(time,grade):
    """Conjunction of independently checked axes; unknown never means pass."""
    # A common dossier is allowed only if its complete selected sources
    # support both sets of keys. Never filter an inconvenient source out.
    if time.report.goal_id==grade.report.goal_id and time.report.snapshots!=grade.report.snapshots:
        raise ArithmeticError("different historical source identity")
    t=time.result;g=grade.result
    time_status="UNKNOWN" if t is None or t.status=="LIMIT" else t.status
    grade_status="UNKNOWN" if g is None else g.status
    if time_status not in {"UNKNOWN","FEASIBLE","INFEASIBLE","CYCLE"}:
        raise ArithmeticError("unexpected schedule status")
    if grade_status not in {"UNKNOWN","FEASIBLE","MINIMUM_FAILED","TARGET_UNREACHABLE"}:
        raise ArithmeticError("unexpected grade status")
    blocked_t=time_status in {"INFEASIBLE","CYCLE"}
    blocked_g=grade_status in {"TARGET_UNREACHABLE","MINIMUM_FAILED"}
    if blocked_t and blocked_g:joint="BOTH_BLOCKED"
    elif blocked_t:joint="TIME_BLOCKED"
    elif blocked_g:joint="GRADE_BLOCKED"
    elif "UNKNOWN" in (time_status,grade_status):joint="UNKNOWN"
    else:joint="BOTH_FEASIBLE"
    extra=t.makespan-time.problem["deadline"] if time_status=="INFEASIBLE" else None
    gap=grade.problem.target-g.raw_high if grade_status=="TARGET_UNREACHABLE" else None
    if (extra is not None and extra<=0) or (gap is not None and gap<=0):
        raise ArithmeticError("invalid verified gap")
    return AcademicAssessment(time,grade,time_status,grade_status,joint,extra,gap)


def assess_academic(runtime,intent):
    # Role-specific selection is essential: a grade-only search has not
    # exhausted task keys and cannot be treated as evidence of absence.
    # Use the exact user-selected dossier for each axis, with no automatic
    # filtering of unrelated/conflicting receipts.
    evidence={}
    for gid in (intent.goal_id,intent.second_goal_id):
        row,snapshots=load_dossier(runtime,gid)
        evidence[gid]=(row["parameters"]["proof"],snapshots)
    time=assess_schedule(runtime,intent.second_goal_id,intent.task_keys,intent.workers,intent.deadline)
    grade=assess_grade(runtime,intent.goal_id,intent.subject,intent.keys,intent.grade_target,
                       intent.grade_step,intent.grade_fixed_component,intent.grade_fixed_score)
    for gid,report in ((intent.goal_id,grade.report),(intent.second_goal_id,time.report)):
        last,observed=load_dossier(runtime,gid)
        if (report.goal_id!=gid or evidence[gid]!=(last["parameters"]["proof"],observed)
                or observed!=report.snapshots):
            raise ArithmeticError("dossier changed during joint assessment")
    return combine(time,grade)


def joint_text(result):
    statuses={
        "BOTH_FEASIBLE":"هر دو شرط محاسباتی شدنی‌اند.",
        "BOTH_BLOCKED":"مانع در هر دو شرط وجود دارد.",
        "TIME_BLOCKED":"مانع زمان‌بندی وجود دارد.",
        "GRADE_BLOCKED":"مانع هدف نمره وجود دارد.",
        "UNKNOWN":"داده یا وارسی کافی برای جمع‌بندی هر دو شرط ندارم.",
    }
    text="جمع‌بندی هدف: "+statuses[result.joint_status]
    if result.time_status=="UNKNOWN" and result.joint_status!="UNKNOWN":
        text+=" وضعیت زمان‌بندی هنوز نامعلوم است."
    if result.grade_status=="UNKNOWN" and result.joint_status!="UNKNOWN":
        text+=" وضعیت هدف نمره هنوز نامعلوم است."
    return text


def next_constraints(result):
    lines=[]
    if result.time_status=="FEASIBLE":
        margin=result.time.problem["deadline"]-result.time.result.makespan
        lines.append(f"زمان: حداقل {result.time.result.makespan} دقیقه؛ حاشیه زمان = {margin} دقیقه.")
    elif result.extra_minutes is not None:
        lines.append(f"زمان: کمبود زمان = {result.extra_minutes} دقیقه؛ با همین پیش‌نیازها و تعداد نفر، مهلت حداقل {result.time.result.makespan} دقیقه لازم است.")
    elif result.time_status=="CYCLE":
        lines.append("زمان: چرخهٔ پیش‌نیازها را در منبع روشن کن؛ افزایش زمان به‌تنهایی کافی نیست.")
    elif result.time.result is not None and result.time.result.status=="LIMIT":
        lines.append("زمان: سقف جستجو به پایان رسید؛ نتیجه قطعی ندارم.")
    else:
        lines.append("زمان: مدت‌ها یا پیش‌نیازهای نامعلوم را در رسید معتبر مشخص کن.")
    if result.grade_status=="FEASIBLE":
        lines.append("نمره: نمره‌های پیشنهادی فقط حد لازم در سناریوی انتخابی‌اند، نه نتیجهٔ مطالعه.")
    elif result.grade_gap is not None:
        lines.append(f"نمره: کسری هدف حتی در بهترین حالت = {fmt(result.grade_gap)} از 20؛ سقف محاسباتی {fmt(result.grade.result.raw_high)} است. هدف یا فرض انتخابی را بازبینی کن.")
    elif result.grade_status=="MINIMUM_FAILED":
        lines.append("نمره: شرط حداقل صریح نقض شده؛ اعتبار نمره و شرط ثبت‌شده را بررسی کن. کاهش هدف به‌تنهایی کافی نیست.")
    else:
        lines.append("نمره: داده‌های روبریک و نمره‌های نامعلوم/متعارض را با شواهد معتبر کامل کن.")
    if result.joint_status=="BOTH_BLOCKED":
        lines.append("رفع مانع زمان به‌تنهایی مانع نمره را برطرف نمی‌کند؛ هر دو شرط را جداگانه بازبینی کن.")
    return "\n".join(lines)


def plan_academic(runtime,intent):
    result=assess_academic(runtime,intent)
    text=(f"سنجش هدف مطالعه | درس {intent.subject} | پرونده نمره {intent.goal_id}؛ پرونده کارها {intent.second_goal_id}\n"
          +joint_text(result)+"\n"+next_constraints(result)
          +"\n\n۱. ظرفیت و مهلت کارهای انتخابی\n"+schedule_assessment_text(result.time)
          +"\n\n۲. شرط نمره درس\n"+grade_assessment_text(result.grade)
          +"\n\nاین دو شرط مستقل‌اند؛ انجام کارها در زمان مقرر هیچ نمره‌ای را تضمین یا پیش‌بینی نمی‌کند. "
          "تعداد نفر فقط ظرفیت فرضی برای کارهای واقعاً قابل تقسیم است؛ نمره همچنان شرط مستقل درس است. "
          "فقط توصیه و محاسبه بر پایهٔ شواهد تاریخی انتخابی است. هیچ کار، تغییر نمره، خواندن تازه یا یادگیری انجام نشد."
          +"\n\nمنشأ زمان و پیش‌نیازها:\n"+format_field_sources(result.time.report)
          +"\n\nمنشأ مقادیر نمره:\n"+format_field_sources(result.grade.report))
    if result.joint_status=="BOTH_FEASIBLE":
        text+="\nبرای پیش‌نمایش پیگیری همین هدف (بدون ثبت یا اجرا) بنویس: «آماده سازی پیگیری هدف مطالعه»."
    if len(text)>MAX_REPORT_CHARS:raise ValueError("گزارش مشترک بیش از حد طولانی است؛ بخش‌ها و کارهای دقیق‌تری انتخاب کن.")
    status="UNKNOWN" if "UNKNOWN" in (result.time_status,result.grade_status) else "PASS"
    return text,status


def handle_academic_plan(runtime,intent):
    if intent.action=="document_academic_invalid":
        return ("مانند «سنجش هدف مطالعه از پرونده ۵ درس آمار بخش های میانترم، پایانترم با هدف ۱۷ از ۲۰ و گام 0.25 و از پرونده کارها ۸ کارهای مرور، تمرین با ۱ نفر و مهلت ۶۰ دقیقه» بنویس؛ پروندهٔ هر شرط و قیود را صریح مشخص کن.","NOT_EXECUTED")
    if intent.action!="document_academic_plan":return None
    try:return plan_academic(runtime,intent)
    except ValueError as exc:return str(exc),"NOT_EXECUTED"
    except (ArithmeticError,TypeError,KeyError,StateCorruptionError):
        return "سنجش مشترک قابل تأیید نیست؛ نتیجه‌ای اعلام نمی‌کنم.","UNKNOWN"
