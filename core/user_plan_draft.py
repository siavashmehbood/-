"""A typed, bounded incomplete user plan. Only the current draft field is inferred."""
from dataclasses import dataclass, replace
import re

from core.persian_numbers import DIGITS, NUMBER, parse_quantity_integer
from core.persian_text import ambiguous_action_text, hidden_numeric_boundary, literal_spans, normalize_prose
from core.user_plan import DeclaredPlan, _label, canonical_plan

KEY = "user_plan_draft"
OPENINGS = ("پیش نویس برنامه هدف", "پیش‌نویس برنامه هدف")


@dataclass(frozen=True)
class Draft:
    goal: str
    tasks: tuple[tuple[str,int|None,tuple[str,...]|None],...]
    workers: int|None
    deadline: int|None


@dataclass(frozen=True)
class Patch:
    field: str
    name: str = ""
    value: object = None


def clean(raw):
    if (len(raw)>850 or ambiguous_action_text(raw) or hidden_numeric_boundary(raw) or literal_spans(raw)
            or any(c in raw for c in ("؟","?","\r","\n","«","»","!"))):
        raise ValueError("فقط پیام روشن و جداگانه، بدون نقل‌قول یا دستور آمیخته.")
    return normalize_prose(raw,joiners="space").translate(DIGITS)


def number(text):
    n=parse_quantity_integer(text)
    if type(n) is not int:raise ValueError("مقدار صحیح و دقیق لازم است.")
    return n


def dependency(text):
    if text in {"بدون پیشنیاز","بدون پیش نیاز"}:return ()
    if text.startswith("بعد از "):
        return tuple(_label(p.strip()) for p in re.split(r"[،,]",text[len("بعد از "):]))
    raise ValueError("پیشنیاز را صریح بنویس: «بدون پیشنیاز» یا «بعد از نام کار»؛ چند نام با «،».")


def canonical(draft):
    if not isinstance(draft,Draft):raise ValueError("پیش‌نویس معتبر نیست.")
    goal=_label(draft.goal)
    for v,limit,label in ((draft.workers,4,"تعداد نفر"),(draft.deadline,1440,"مهلت")):
        if v is not None and (type(v) is not int or not 1<=v<=limit):
            raise ValueError(f"{label} باید ۱ تا {limit} باشد.")
    if not isinstance(draft.tasks,tuple) or not 2<=len(draft.tasks)<=4:
        raise ValueError("۲ تا ۴ نام کار دقیق لازم است.")
    tasks={}
    for item in draft.tasks:
        if not isinstance(item,tuple) or len(item)!=3:raise ValueError("کار پیش‌نویس معتبر نیست.")
        n,d,pre=item;n=_label(n)
        if n in tasks:raise ValueError(f"نام کار «{n}» تکراری است.")
        if d is not None and (type(d) is not int or not 1<=d<=120):
            raise ValueError(f"مدت کار «{n}» باید ۱ تا ۱۲۰ دقیقه باشد.")
        if pre is not None:
            if not isinstance(pre,tuple) or len(pre)>3:raise ValueError("پیشنیازها معتبر نیستند.")
            pre=tuple(sorted(_label(p) for p in pre))
            if len(pre)!=len(set(pre)):raise ValueError("پیشنیاز تکراری است.")
        tasks[n]=(d,pre)
    for n,(_,pre) in tasks.items():
        if pre is not None and any(p not in tasks for p in pre):
            raise ValueError(f"پیشنیاز کار «{n}» باید یکی از همین کارها باشد.")
    return Draft(goal,tuple((n,*tasks[n]) for n in sorted(tasks)),draft.workers,draft.deadline)


def to_payload(draft):
    d=canonical(draft)
    return {"goal":d.goal,"workers":d.workers,"deadline":d.deadline,
            "tasks":[{"name":n,"duration":m,"prerequisites":None if p is None else list(p)} for n,m,p in d.tasks]}


def restore_draft(value):
    if not isinstance(value,dict) or set(value)!={"goal","workers","deadline","tasks"} or not isinstance(value["tasks"],list):
        raise ValueError("رسید پیش‌نویس معتبر نیست.")
    items=[]
    for t in value["tasks"]:
        if not isinstance(t,dict) or set(t)!={"name","duration","prerequisites"} or (t["prerequisites"] is not None and not isinstance(t["prerequisites"],list)):
            raise ValueError("رسید کار ناقص معتبر نیست.")
        items.append((t["name"],t["duration"],None if t["prerequisites"] is None else tuple(t["prerequisites"])))
    return canonical(Draft(value["goal"],tuple(items),value["workers"],value["deadline"]))


def missing(draft):
    d=canonical(draft)
    fields=[]
    if d.workers is None:fields.append(("workers",""))
    if d.deadline is None:fields.append(("deadline",""))
    for n,m,p in d.tasks:
        if m is None:fields.append(("duration",n))
        if p is None:fields.append(("prerequisites",n))
    return tuple(fields)


def complete(draft):
    if missing(draft):raise ValueError("اطلاعات برنامه کامل نیست.")
    return canonical_plan(DeclaredPlan(draft.goal,draft.tasks,draft.workers,draft.deadline))


def parse_partial(raw):
    q=clean(raw)
    head,sep,body=q.partition(":")
    if not sep:raise ValueError("نام هدف و دست‌کم دو کار را مشخص کن.")
    prefix=r"(?:برنامه ریزی هدف|پیش نویس برنامه هدف) "
    # Prefer the explicit variants; an incomplete/malformed constraint is
    # not silently folded into the goal label.
    patterns=[
        (rf"{prefix}(.+?) با ({NUMBER}) نفر و مهلت ({NUMBER}) دقیقه",True,True),
        (rf"{prefix}(.+?) با ({NUMBER}) نفر",True,False),
        (rf"{prefix}(.+?) (?:با )?مهلت ({NUMBER}) دقیقه",False,True),
        (rf"{prefix}(.+)",False,False)]
    for pattern,wflag,dflag in patterns:
        m=re.fullmatch(pattern,head.strip())
        if m:
            goal=_label(m[1])
            if re.search(r"\b(?:با|مهلت|نفر|دقیقه)\b",goal):raise ValueError("قیود ناقص یا نام هدف مبهم است.")
            workers=number(m[2]) if wflag else None
            deadline=number(m[3] if wflag else m[2]) if dflag else None
            break
    else:raise ValueError("نام هدف را دقیق مشخص کن.")
    rows=[p.strip() for p in re.split(r"[؛;]",body)]
    if not 2<=len(rows)<=4 or not all(rows):raise ValueError("۲ تا ۴ کار را با «؛» جدا کن.")
    tasks=[]
    for part in rows:
        m=re.fullmatch(r"کار (.+?):\s*(.*)",part)
        if not m:raise ValueError("نام هر کار را به شکل «کار نام:» بنویس.")
        name=_label(m[1]);tail=m[2].strip();duration=pre=None
        dm=re.fullmatch(rf"({NUMBER}) دقیقه(?: (.+))?",tail)
        if dm:
            duration=number(dm[1]);tail=dm[2] or ""
        if tail:pre=dependency(tail)
        tasks.append((name,duration,pre))
    return canonical(Draft(goal,tuple(tasks),workers,deadline))


def patch_reply(raw, *, active, explicit_only=False):
    """Recognize exact, full messages; naked replies require active context."""
    if not active or any(c in raw for c in ("؛",";")):return None
    try:q=clean(raw)
    except ValueError:return None
    if len(q)>180:return None
    if q in {"لغو پیش نویس برنامه","لغو پیش نویس"}:return Patch("cancel")
    m=re.fullmatch(rf"(?:اصلاح )?(?:تعداد نفر|ظرفیت)(?::? | (?:را|رو) )({NUMBER}) نفر(?: کن)?",q)
    if m:
        try:return Patch("workers",value=number(m[1]))
        except ValueError:return Patch("invalid")
    m=re.fullmatch(rf"(?:اصلاح )?مهلت(?::? | (?:را|رو) )({NUMBER}) دقیقه(?: کن)?",q)
    if m:
        try:return Patch("deadline",value=number(m[1]))
        except ValueError:return Patch("invalid")
    m=re.fullmatch(rf"(?:اصلاح )?مدت کار (.+?)(?::\s*| (?:را|رو) )({NUMBER}) دقیقه(?: کن)?",q)
    if m:
        try:return Patch("duration",_label(m[1]),number(m[2]))
        except ValueError:return Patch("invalid")
    m=re.fullmatch(r"(?:اصلاح )?پیشنیاز کار (.+?):\s*(.+)",q)
    if m:
        try:return Patch("prerequisites",_label(m[1]),dependency(m[2]))
        except ValueError:return Patch("invalid")
    if explicit_only:return None
    m=re.fullmatch(rf"({NUMBER})(?: (دقیقه|نفر))?",q)
    if m:
        try:return Patch({"دقیقه":"minutes","نفر":"people",None:"number"}[m[2]],value=number(m[1]))
        except ValueError:return Patch("invalid")
    if q in {"بدون پیشنیاز","بدون پیش نیاز"} or q.startswith("بعد از "):
        try:return Patch("dependency",value=dependency(q))
        except ValueError:return Patch("invalid")
    return None


def apply_patch(draft,patch):
    d=canonical(draft)
    if not isinstance(patch,Patch):raise ValueError("پاسخ پیش‌نویس معتبر نیست.")
    field,name,value=patch.field,patch.name,patch.value
    if field=="invalid":raise ValueError("پاسخ روشن و مطابق پرسش لازم است.")
    pending=missing(d)
    if field in {"number","minutes","people","dependency"}:
        if not pending:raise ValueError("برای اصلاح برنامهٔ کامل، نام دقیق فیلد را بنویس.")
        intended,name=pending[0]
        allowed={"number":{"workers","deadline","duration"},"minutes":{"deadline","duration"},
                 "people":{"workers"},"dependency":{"prerequisites"}}[field]
        if intended not in allowed:raise ValueError("این پاسخ با پرسش فعلی سازگار نیست.")
        field=intended
    if field in {"workers","deadline"}:
        return canonical(replace(d,**{field:value}))
    if field not in {"duration","prerequisites"} or name not in {n for n,_,_ in d.tasks}:
        raise ValueError("نام کار یا فیلد در همین پیش‌نویس وجود ندارد.")
    tasks=tuple((n,value if n==name and field=="duration" else m,
                  value if n==name and field=="prerequisites" else p) for n,m,p in d.tasks)
    return canonical(replace(d,tasks=tasks))
