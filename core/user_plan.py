"""Full-turn, declared task plan intake; recognition never selects or executes a goal."""
from dataclasses import dataclass
import re

from core.document_reasoning import norm_key
from core.persian_numbers import DIGITS, NUMBER, parse_quantity_integer
from core.persian_text import ambiguous_action_text, hidden_numeric_boundary, literal_spans, normalize_prose

KEY = "user_plan_preview"
_OPENINGS = ("برنامه ریزی هدف", "برنامه‌ریزی هدف")
_CONFIRM = ("تایید شروع برنامه", "تأیید شروع برنامه")
EXAMPLE = ("برنامه ریزی هدف آماده سازی جزوه با ۱ نفر و مهلت ۴۵ دقیقه: "
           "کار مرور: ۱۵ دقیقه بدون پیشنیاز؛ کار خلاصه: ۲۰ دقیقه بعد از مرور؛ "
           "کار تمرین: ۱۰ دقیقه بدون پیشنیاز")


@dataclass(frozen=True)
class DeclaredPlan:
    goal: str
    tasks: tuple[tuple[str, int, tuple[str, ...]], ...]
    workers: int
    deadline: int


def _label(value):
    from core.inspection_goal import valid_text_query
    if (not valid_text_query(value) or not any(c.isalpha() for c in value)
            or norm_key(value) in {"بدون پیشنیاز", "بدون پیش نیاز", "هیچ", "این", "اون", "آن", "همان", "این کار", "کار"}):
        raise ValueError("نام روشن و دقیق هدف و هر کار را بنویس (حداکثر شش واژه).")
    return norm_key(value)


def canonical_plan(plan):
    if not isinstance(plan, DeclaredPlan):
        raise ValueError("اطلاعات هدف و کارها معتبر نیست.")
    goal = _label(plan.goal)
    if type(plan.workers) is not int or not 1 <= plan.workers <= 4:
        raise ValueError("تعداد نفر باید ۱ تا ۴ باشد؛ تعداد را حدس نمی‌زنم.")
    if type(plan.deadline) is not int or not 1 <= plan.deadline <= 1440:
        raise ValueError("مهلت باید ۱ تا ۱۴۴۰ دقیقه باشد؛ مهلت را حدس نمی‌زنم.")
    if not isinstance(plan.tasks, tuple) or not 2 <= len(plan.tasks) <= 4:
        raise ValueError("۲ تا ۴ کار با مدت و پیشنیاز صریح مشخص کن.")
    tasks = {}
    for item in plan.tasks:
        if not isinstance(item, tuple) or len(item) != 3:
            raise ValueError("ساختار کار معتبر نیست.")
        name, duration, prerequisites = item
        name = _label(name)
        if name in tasks:
            raise ValueError(f"نام کار «{name}» تکراری است؛ هر کار یک نام یکتا لازم دارد.")
        if type(duration) is not int or not 1 <= duration <= 120:
            raise ValueError(f"مدت کار «{name}» باید ۱ تا ۱۲۰ دقیقه باشد.")
        if not isinstance(prerequisites, tuple) or len(prerequisites) > 3:
            raise ValueError(f"پیشنیازهای کار «{name}» را دقیق مشخص کن.")
        deps = tuple(sorted(_label(d) for d in prerequisites))
        if len(set(deps)) != len(deps):
            raise ValueError(f"پیشنیاز کار «{name}» تکراری است.")
        tasks[name] = (duration, deps)
    for name, (_, deps) in tasks.items():
        for dep in deps:
            if dep not in tasks:
                raise ValueError(f"پیشنیاز «{dep}» برای «{name}» در فهرست کارهای مشخص‌شده وجود ندارد.")
    return DeclaredPlan(goal, tuple((n,*tasks[n]) for n in sorted(tasks)), plan.workers, plan.deadline)


def payload(plan):
    p = canonical_plan(plan)
    return {"goal":p.goal, "workers":p.workers, "deadline":p.deadline,
            "tasks":[{"name":n,"duration":d,"prerequisites":list(pre)} for n,d,pre in p.tasks]}


def restore(value):
    if (not isinstance(value,dict) or set(value)!={"goal","workers","deadline","tasks"}
            or not isinstance(value["tasks"],list) or not 2<=len(value["tasks"])<=4):
        raise ValueError("رسید اطلاعات اعلام‌شده معتبر نیست.")
    items=[]
    for t in value["tasks"]:
        if not isinstance(t,dict) or set(t)!={"name","duration","prerequisites"} or not isinstance(t["prerequisites"],list):
            raise ValueError("رسید کار اعلام‌شده معتبر نیست.")
        items.append((t["name"],t["duration"],tuple(t["prerequisites"])))
    return canonical_plan(DeclaredPlan(value["goal"],tuple(items),value["workers"],value["deadline"]))


def problem_for(plan):
    p=canonical_plan(plan)
    return {"tasks":{n:d for n,d,_ in p.tasks},
            "dependencies":[(dep,n) for n,_,pre in p.tasks for dep in pre],
            "workers":p.workers,"deadline":p.deadline}


def parse_request(raw):
    if (len(raw)>850 or ambiguous_action_text(raw) or hidden_numeric_boundary(raw) or literal_spans(raw)
            or any(c in raw for c in ("؟","?","\r","\n","«","»","!"))):
        raise ValueError("درخواست برنامه باید یک پیام روشن، بدون نقل‌قول یا دستور آمیخته باشد.")
    q=normalize_prose(raw,joiners="space").translate(DIGITS)
    heading,sep,body=q.partition(":")
    match=re.fullmatch(rf"برنامه ریزی هدف (.+?) با ({NUMBER}) نفر و مهلت ({NUMBER}) دقیقه",heading.strip())
    if not match or not sep:
        raise ValueError("نام هدف، تعداد نفر و مهلت را در ابتدای درخواست مشخص کن؛ سپس کارها را بنویس.")
    goal=_label(match[1])
    workers,deadline=(parse_quantity_integer(match[i]) for i in (2,3))
    parts=[p.strip() for p in re.split(r"[؛;]",body)]
    if not 2<=len(parts)<=4 or any(not p for p in parts):
        raise ValueError("۲ تا ۴ کار را با «؛» جدا کن؛ مدت و پیشنیاز هر کار لازم است.")
    tasks=[]
    for part in parts:
        match=re.fullmatch(rf"کار (.+?):\s*({NUMBER}) دقیقه(?: (.+))?",part)
        if not match:
            raise ValueError("مدت یا نام یک کار مشخص نیست؛ هر کار را به‌شکل «کار نام: ۱۵ دقیقه بدون پیشنیاز» بنویس.")
        name=_label(match[1])
        duration=parse_quantity_integer(match[2])
        dependency=match[3]
        if dependency in {"بدون پیشنیاز","بدون پیش نیاز"}:pre=()
        elif dependency and dependency.startswith("بعد از "):
            pre=tuple(p.strip() for p in re.split(r"[،,]",dependency[len("بعد از "):]))
        else:
            raise ValueError(f"پیشنیاز «{name}» معلوم نیست؛ «بدون پیشنیاز» یا «بعد از نام کار» را صریح بنویس؛ چند پیشنیاز را با «،» جدا کن.")
        tasks.append((name,duration,pre))
    return canonical_plan(DeclaredPlan(goal,tuple(tasks),workers,deadline))


def classify_user_plan(raw):
    from core.inspection_goal import InspectionIntent
    from core.user_plan_draft import OPENINGS, parse_partial, missing
    if raw.startswith(OPENINGS):
        try:return InspectionIntent("user_plan_draft_start",declared_plan=parse_partial(raw))
        except ValueError as exc:return InspectionIntent("user_plan_invalid",query=str(exc))
    if raw.startswith(_OPENINGS):
        try:plan=parse_request(raw)
        except ValueError as exc:
            # Retain only a structurally valid genuinely incomplete request.
            # Malformed/contradictory full input must not be reinterpreted.
            try:draft=parse_partial(raw)
            except ValueError:return InspectionIntent("user_plan_invalid",query=str(exc))
            if missing(draft):return InspectionIntent("user_plan_draft_start",declared_plan=draft)
            return InspectionIntent("user_plan_invalid",query=str(exc))
        return InspectionIntent("user_plan_preview",declared_plan=plan)
    if raw.startswith(_CONFIRM):
        if len(raw)<=100 and not ambiguous_action_text(raw) and not hidden_numeric_boundary(raw):
            match=re.fullmatch(r"ت(?:ا|أ)یید شروع برنامه ([0-9a-f]{32})",raw)
            if match:return InspectionIntent("user_plan_confirm",query=match[1])
        return InspectionIntent("user_plan_invalid",query="کد تأیید دقیق پیش‌نمایش را تایپ کن.")
    return None
