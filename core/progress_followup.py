"""Bounded typed requests relative to an explicitly selected tracked plan.

The recognizer cannot resolve a task or select a plan, and cannot execute
or mutate anything. Full-turn speech act and explicit fields only.
"""
from dataclasses import dataclass
import re
from core.persian_text import normalize_prose, ambiguous_action_text, hidden_numeric_boundary, literal_spans
from core.persian_numbers import DIGITS, NUMBER, parse_quantity_integer
from core.inspection_goal import valid_text_query

KEY="document_progress_context"

@dataclass(frozen=True)
class ProgressFollowup:
    kind:str
    task:str=""
    minutes:int=0
    workers:int=0
    priority_mode:str=""
    priorities:tuple[tuple[str,int],...]=()

    @property
    def read_only(self):
        return self.kind in {"status","next","replan","clarify","clarify_time","priority","priority_missing"}


def classify_progress(text,*,active=False):
    raw=str(text or "").strip()
    if (len(raw)>400 or ambiguous_action_text(raw) or hidden_numeric_boundary(raw)
            or literal_spans(raw) or any(c in raw for c in ("؛",";","\r","\n"))):
        return None
    q=normalize_prose(raw,joiners="space").translate(DIGITS)
    # Avoid taking over ordinary tutoring/task talk without a plan scope.
    specific=bool(re.match(r"^(?:در همین برنامه |کار |گزارش تکمیل )",q)
                  or "همین برنامه" in q or "کارهای برنامه" in q)
    if not active and not specific:return None
    q=re.sub(r"^در همین برنامه ","",q)
    from core.priority_request import parse_priority_request
    choice=parse_priority_request(q,natural=True)
    if choice is not None:
        return ProgressFollowup("priority_missing" if choice.mode not in {"equal","weighted"} else "priority",
                                minutes=choice.minutes,workers=choice.workers,
                                priority_mode=choice.mode,priorities=choice.weights)
    # This longer bounded grammar is exclusive to priority selection.
    if len(raw)>200:return None
    question=q.rstrip("؟?").strip()
    if active and question in {"بهترین کارها چیه","بهترین کارها چی","بهترین کارها رو پیشنهاد بده"}:
        return ProgressFollowup("priority_missing")
    if re.match(r"^(?:اگر|اگه|آیا|نه|گفت|گفتم|نگفتم|او گفت|من نگفتم|فکر می کنم)(?:[ ،]|$)",question):
        return None
    pronouns={"اون","اون کار","اون یکی","این","این کار","این یکی","همون","همون کار","همان کار"}
    if active and question in {"اون رو انجام دادم","اون کار رو انجام دادم","انجامش دادم","تمومش کردم","تمامش کردم","اون یکی چی","اون یکی چطور"}:
        return ProgressFollowup("clarify")
    def exact_label(value):
        return (valid_text_query(value) and value not in pronouns
                and not re.search(r" (?:رو|را) (?:انجام دادم|تموم کردم|تمام کردم|تکمیل کردم|باز کن|پس گرفتم)",value))

    if question in {"چی مونده","چی باقی مونده","چی باقی مانده","چه کارایی مونده","چه کارهایی مونده",
                    "چه کارهایی باقی مانده","کارهای برنامه چی مونده","وضعیت همین برنامه","وضعیت همین برنامه چطوره"}:
        return ProgressFollowup("status")
    if question in {"قدم بعدی چیه","قدم بعدی چیست","کار بعدی چیه","کار بعدی چیست","قدم بعدی همین برنامه چیه",
                    "کدوم کار آماده ست","کدام کار آماده است"}:
        return ProgressFollowup("next")
    if question in {"چقدر وقت مونده","چقدر زمان مونده","چقدر وقت باقی مانده","چقدر زمان باقی مانده"}:
        return ProgressFollowup("clarify_time")
    # A completed event is a first-person report, not a request to execute.
    # Never accept a question ending, imperative, quote or negation as a report.
    if not q.endswith(("؟","?")):
        m=re.fullmatch(r"(?:من )?(?:کار )?(.+?) (?:رو|را) (?:انجام دادم|تموم کردم|تمام کردم|تکمیل کردم)[.!]?",q)
        if m and m[1] in pronouns:return ProgressFollowup("clarify")
        if m and exact_label(m[1]):
            return ProgressFollowup("done",task=m[1])
        m=re.fullmatch(r"گزارش تکمیل (.+?) (?:رو|را) (?:پس گرفتم|پس می گیرم|پس میگیرم|لغو کن)[.!]?",q)
        if m and exact_label(m[1]):
            return ProgressFollowup("undo",task=m[1])
        m=re.fullmatch(rf"(?:برای|از) (?:کار )?(.+?) ({NUMBER}) دقیقه (?:زمان )?(?:مونده|باقی مونده|باقی مانده)[.!]?",q)
        if m and exact_label(m[1]):
            n=parse_quantity_integer(m[2])
            if n is not None:return ProgressFollowup("estimate",task=m[1],minutes=n)
        m=re.fullmatch(r"برآورد زمان (.+?) (?:رو|را) پاک کن[.!]?",q)
        if m and exact_label(m[1]):return ProgressFollowup("reset",task=m[1])
    m=re.fullmatch(rf"با ({NUMBER}) نفر و ({NUMBER}) دقیقه (?:زمان |وقت )?(?:باقی مانده|باقی مونده|مونده) (?:چطور|چی|دوباره برنامه ریزی کن)[؟?]?",q)
    if m:
        w,n=(parse_quantity_integer(m[1]),parse_quantity_integer(m[2]))
        if w is not None and n is not None:return ProgressFollowup("replan",workers=w,minutes=n)
    return None
