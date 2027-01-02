"""Build a bounded, independently checked recommendation from a historical dossier.

Only explicit task labels, capacity and deadline are supplied by the user.
Every duration and dependency comes from a verified selected source field.
No execution, new file reads, learning, or truth/freshness guarantee.
"""
from copy import deepcopy
from dataclasses import dataclass
from itertools import permutations, product
import re

from core.constraint_planning import ScheduleResult, solve, verify_schedule
from core.document_reasoning import norm_key, norm_value, format_answer
from core.inspection_goal import valid_text_query
from persistence import StateCorruptionError
from runtime.document_dossier import DossierReport, report_dossier, MAX_REPORT_CHARS

GOOD = {"SUPPORTED", "AGREEMENT"}
NO_PREREQUISITE = {norm_key(v) for v in ("بدون پیشنیاز", "بدون پیش نیاز", "بدون پیش‌نیاز")}


def independent_minimum(problem):
    """Enumerate topological orders and capacity assignments for <=4 tasks.

    For any feasible schedule, a topological order consistent with each
    worker's order exists. Earliest starts on that assignment cannot increase
    its duration. This checks optimality separately from the event-DP solver.
    """
    tasks = problem["tasks"]
    deps = problem["dependencies"]
    workers = problem["workers"]
    best = None
    for order in permutations(tasks):
        position = {name: i for i, name in enumerate(order)}
        if any(position[a] >= position[b] for a, b in deps):
            continue
        for assignment in product(range(workers), repeat=len(order)):
            free = [0] * workers
            ends = {}
            for name, w in zip(order, assignment):
                start = max([free[w]] + [ends[a] for a, b in deps if b == name])
                ends[name] = free[w] = start + tasks[name]
            cost = max(free)
            if best is None or cost < best:
                best = cost
    return best


def evidence_problem(report, names, workers, deadline):
    """Do not default missing fields or infer dependencies from prose."""
    labels = {norm_key(name): name for name in names}
    tasks, deps, issues = {}, [], []
    for (duration_key, duration), (dependency_key, dependency), name in zip(
            report.fields[::2], report.fields[1::2], names):
        if duration.status not in GOOD:
            issues.append(duration_key)
        else:
            value = norm_value(duration.claims[0].value)
            match = re.fullmatch(r"([1-9][0-9]{0,2}) دقیقه", value)
            if match and int(match[1]) <= 120:
                tasks[name] = int(match[1])
            else:
                issues.append(duration_key + " (مدت صحیح ۱ تا ۱۲۰ دقیقه لازم است)")
        if dependency.status not in GOOD:
            issues.append(dependency_key)
            continue
        value = norm_value(dependency.claims[0].value)
        if norm_key(value) in NO_PREREQUISITE:
            continue
        prerequisites = [norm_key(v.strip()) for v in re.split(r"[،,]", value)]
        if (not prerequisites or len(set(prerequisites)) != len(prerequisites)
                or any(pre not in labels for pre in prerequisites)):
            issues.append(dependency_key + " (نام دقیق کارهای انتخابی یا بدون پیشنیاز لازم است)")
            continue
        deps.extend((labels[pre], name) for pre in prerequisites)
    return {"tasks": tasks, "dependencies": deps, "workers": workers, "deadline": deadline}, issues


def dossier_problem(runtime, gid, names, workers, deadline):
    if (not 2 <= len(names) <= 4 or len({norm_key(n) for n in names}) != len(names)
            or not all(valid_text_query(n) and norm_key(n) not in NO_PREREQUISITE for n in names)
            or type(workers) is not int or not 1 <= workers <= 4
            or type(deadline) is not int or not 1 <= deadline <= 1440):
        raise ValueError("۲ تا ۴ کار متفاوت، ۱ تا ۴ نفر و مهلت ۱ تا ۱۴۴۰ دقیقه لازم است.")
    keys = tuple(key for name in names for key in ("مدت کار "+name, "پیشنیاز کار "+name))
    report = report_dossier(runtime, gid, keys, internal_schedule=True)
    problem, issues = evidence_problem(report, names, workers, deadline)
    return report, problem, issues


def checked_schedule(problem):
    """Return solver result only after independent verification."""
    minimum = independent_minimum(problem)
    result = solve(deepcopy(problem))
    if result.status == "LIMIT" and not result.schedule and result.makespan is None:
        return result
    if minimum is None and result.status == "CYCLE" and not result.schedule and result.makespan is None:
        return result
    if (minimum is not None and type(result.makespan) is int and result.makespan == minimum
            and result.status == ("FEASIBLE" if minimum <= problem["deadline"] else "INFEASIBLE")
            and result.problem == problem
            and isinstance(result.schedule, tuple)
            and all(isinstance(row,tuple) and len(row)==4 and all(type(v) is int for v in row[1:]) for row in result.schedule)
            and verify_schedule(problem, result.schedule)
            and max(row[3] for row in result.schedule) == minimum):
        return result
    raise ArithmeticError("unverified_document_schedule")


def schedule_text(problem,result):
    workers,deadline=problem["workers"],problem["deadline"]
    if result.status=="LIMIT":return "سقف جستجو؛ برنامه قطعی اعلام نمی‌کنم."
    if result.status=="CYCLE":return "برنامه شدنی نیست: پیش‌نیازها چرخه دارند."
    minimum=result.makespan
    if result.status == "FEASIBLE":
        headline = f"برنامه پیشنهادی با {workers} نفر: حداقل زمان {minimum} دقیقه؛ مهلت {deadline} دقیقه شدنی است."
    else:
        headline = f"با {workers} نفر، مهلت {deadline} دقیقه شدنی نیست؛ حداقل زمان {minimum} دقیقه است."
    return headline + "\n" + "\n".join(f"کار {name}: دقیقه {start} تا {end} (نفر {worker})" for name,worker,start,end in result.schedule)


@dataclass(frozen=True)
class ScheduleAssessment:
    report:DossierReport
    problem:dict
    result:ScheduleResult|None
    issues:tuple[str,...]


def assess_schedule(runtime,gid,names,workers,deadline):
    report,problem,issues=dossier_problem(runtime,gid,names,workers,deadline)
    result=None if issues else checked_schedule(problem)
    return ScheduleAssessment(report,problem,result,tuple(issues))


def schedule_assessment_text(assessment):
    if assessment.issues:
        return "برنامه کامل نمی‌سازم؛ اطلاعات معتبر یا دقیق برای این کلیدها لازم است:\n"+"\n".join(assessment.issues)
    return schedule_text(assessment.problem,assessment.result)


def plan_dossier(runtime, gid, names, workers, deadline):
    assessment=assess_schedule(runtime,gid,names,workers,deadline)
    report=assessment.report
    sources = "\n\n".join(format_answer(key, report.snapshots, result) for key,result in report.fields)
    headline=schedule_assessment_text(assessment)
    status="PASS" if assessment.result is not None and assessment.result.status!="LIMIT" else "UNKNOWN"
    output = (f"برنامه از پرونده مستند {gid} | فقط بر اساس مقادیر تاریخی انتخابی\n"
              + headline + "\nاین برنامه یا مانع محاسبه‌شده توصیه است، نه اجرای کار؛ حقیقت و تازگی منابع تأیید نشده.\n"
              + "\nمنشأ مدت‌ها و پیش‌نیازها:\n" + sources)
    if len(output) > MAX_REPORT_CHARS:
        raise ValueError("گزارش بیش از حد طولانی است؛ کارهای کمتری انتخاب کن تا منشأها حذف نشوند.")
    return output, status


def handle_document_schedule(runtime, intent):
    if intent.action == "document_schedule_invalid":
        return "مانند «برنامه کارها از پرونده ۴ کارهای ریاضی، آمار، فیزیک با ۲ نفر و مهلت ۶۰ دقیقه» بنویس؛ ۲ تا ۴ کار متفاوت، تعداد نفر و مهلت دقیق لازم است.", "NOT_EXECUTED"
    if intent.action != "document_schedule":
        return None
    try:
        return plan_dossier(runtime, intent.goal_id, intent.keys, intent.workers, intent.deadline)
    except ValueError as exc:
        return str(exc), "NOT_EXECUTED"
    except (ArithmeticError, TypeError, KeyError, StateCorruptionError):
        return "برنامه مستند قابل تأیید نیست؛ نتیجه‌ای اعلام نمی‌کنم.", "UNKNOWN"
