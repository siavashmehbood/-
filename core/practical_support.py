"""Bounded ordinary conversation and study planning; not medical advice.

This is a pure request-to-plan adapter for the canonical dialogue path. It
does not execute actions, infer diagnoses, learn facts or guess a syllabus.
"""
from dataclasses import dataclass
import re
from core.persian_numbers import DIGITS, NUMBER, parse_quantity_integer

KEY = "study_plan_context"

@dataclass(frozen=True)
class Reply:
    answer: str
    state: dict | None
    status: str


def normalize(text):
    return re.sub(r"\s+", " ", str(text or "").translate(DIGITS)
                  .replace("‌", " ").replace("ي", "ی").replace("ك", "ک")).strip(" ؟?!.،")


# A bounded noun phrase, not an arbitrary quoted clause or instruction.
SUBJECT = r"[آ-یA-Za-z]+(?: [آ-یA-Za-z]+){0,4}?"
TIME = rf"(?P<amount>{NUMBER}) (?P<unit>دقیقه|ساعت)"
SEP = r"(?:[،.؛]? )"
ASK = r"(?:چطور|چجوری|چگونه|چه طور) (?:درس بخونم|درس بخوانم|مطالعه کنم|آماده بشم|آماده شوم|شروع کنم)"
FEELING = r"(?:استرس دارم|نگرانم|نگران هستم|مضطربم)"
_STUDY_AFFECT = re.compile(rf"(?:من )?برای امتحان (?P<subject>{SUBJECT}) {FEELING}{SEP}(?:(?:فقط )?{TIME} وقت دارم{SEP})?{ASK}")
_STUDY_TIME = re.compile(rf"برای (?:امتحان|مطالعه) (?P<subject>{SUBJECT}) (?:فقط )?{TIME} وقت دارم{SEP}{ASK}")
_STUDY_PLAIN = re.compile(rf"برای امتحان (?P<subject>{SUBJECT}) {ASK}")
_TIME_FOLLOWUP = re.compile(rf"(?:(?:نه|خب|ولی|الان) )?(?:فقط )?{TIME} وقت دارم")
# Avoid assigning the study scope to clauses, sensitive requests or commands.
_BAD_SUBJECT = re.compile(r"\b(?:و|یا|نه|فقط|کن|بده|بگیر|باز|حذف|ببند|بزن|من|تو|است|هست|دارم|می|خودکشی|خودم|بمیرم|مرگ|خودت)\b")
_HARD_DAY = r"(?:امروز |دیروز )?(?:من )?(?:روز (?:خیلی )?(?:سختی|بدی) داشتم|خیلی خسته ام|خیلی خسته هستم|ناراحتم|حوصله ندارم|حالم خوب نیست|حالم گرفته)"
_SUPPORT = re.compile(rf"{_HARD_DAY}{SEP}(?:می تونی|میتونی|می توانی|میتوانی|لطفا|لطفاً)? ?(?:کمکم کن(?:ی)?|کمک(?:م)? کن(?:ی)?|کمک کنی) (?:یه کم |یکم |کمی |یه ذره |یک کم )?(?:آروم بشم|آرام بشم|آرام شوم|حالم بهتر بشه|حالم بهتر شود)")
_LISTEN = re.compile(rf"{_HARD_DAY}{SEP}(?:فقط )?(?:می خوام|می خواهم|میخوام|میخواهم) (?:حرف بزنم|با تو حرف بزنم)(?:[، ]+نصیحت نمی خوام)?")

def _valid_subject(s):
    return isinstance(s, str) and bool(re.fullmatch(SUBJECT,s)) and not _BAD_SUBJECT.search(s)


def _minutes(match):
    n=parse_quantity_integer(match["amount"])
    if n is None: return None
    return n*(60 if match["unit"]=="ساعت" else 1)


def allocation(minutes):
    """Allocate actual available minutes; no invented time or syllabus."""
    if type(minutes) is not int or not 1 <= minutes <= 720:
        raise ValueError("unsupported duration")
    if minutes < 5:
        return [("مرور نکته‌های دشوار", minutes)]
    review=max(1, minutes//5)
    example=max(1, minutes//4)
    mistakes=max(1, minutes//5)
    practice=minutes-review-example-mistakes
    return [("مرور نکته‌های دشوار", review), ("حل یک مثال", example),
            ("تمرین مستقل", practice), ("مرور اشتباه‌ها", mistakes)]


def _plan(subject, minutes, greeted=False, stressed=False):
    prefix="سلام! " if greeted else ""
    if stressed:
        prefix+="نگرانی قبل امتحان قابل درکه؛ لازم نیست همه چیز را یک‌جا بخونی. "
    prefix+=f"برای «{subject}»، "
    state={"subject":subject}
    if minutes is None:
        return Reply(prefix+"اول فهرست مباحث امتحان را مرور کن و یک مبحث دشوار انتخاب کن؛ یک مثال حل‌شده ببین، بعد یک تمرین را بدون نگاه به جواب حل کن و اشتباه‌هایت را مرور کن. چقدر وقت داری تا برنامه را دقیق‌تر تقسیم کنیم؟",state,"STUDY")
    if not 1<=minutes<=720:
        return Reply(prefix+"برای یک نوبت مطالعه، بین ۱ تا ۷۲۰ دقیقه زمان مشخص کن تا برنامهٔ قابل اجرا تنظیم کنیم.",state,"CLARIFY")
    stages=allocation(minutes)
    lines="\n".join(f"{i}. {duration} دقیقه: {task}" for i,(task,duration) in enumerate(stages,1))
    return Reply(prefix+f"این برنامهٔ {minutes} دقیقه‌ای را از مباحث واقعی امتحانت شروع کن:\n"+lines,state,"STUDY")


def respond(text, prior=None):
    s=normalize(text)
    greeting=re.match(r"^(?:سلام|درود)[،!]? ",s)
    greeted=greeting is not None
    if greeted: s=s[greeting.end():]
    for pattern in (_STUDY_AFFECT,_STUDY_TIME,_STUDY_PLAIN):
        m=pattern.fullmatch(s)
        if m and _valid_subject(m["subject"]):
            minutes=_minutes(m) if m.groupdict().get("amount") else None
            if m.groupdict().get("amount") and minutes is None: return None
            return _plan(m["subject"], minutes, greeted, pattern is _STUDY_AFFECT)
    if isinstance(prior,dict) and _valid_subject(prior.get("subject")):
        m=_TIME_FOLLOWUP.fullmatch(s)
        if m:
            minutes=_minutes(m)
            if minutes is not None: return _plan(prior["subject"],minutes,greeted)
    prefix="سلام! " if greeted else ""
    if _LISTEN.fullmatch(s):
        return Reply(prefix+"به نظر می‌رسه روز راحتی نبوده. لازم نیست الان راه‌حلی پیدا کنیم؛ اگر دوست داری بگو چه اتفاقی افتاد. من گوش می‌دم.",None,"LISTEN")
    if _SUPPORT.fullmatch(s):
        if "خسته" in s:
            detail = "اگر خسته‌ای، فعلاً یک کار غیرضروری را کنار بگذار و چند دقیقه استراحت کن. بعد ببین کدام کار واقعاً باید امروز انجام شود."
            question = "خستگی بیشتر از کار زیاد بوده یا کمبود فرصت استراحت؟"
        elif "ناراحت" in s or "گرفته" in s:
            detail = "اگر دوست داری، چند دقیقه چیزهایی را که اذیتت می‌کنند برای خودت بنویس؛ لازم نیست همین الان تصمیمی بگیری."
            question = "دوست داری درباره اتفاقی که ناراحتت کرده حرف بزنی؟"
        else:
            detail = "اگر می‌تونی چند دقیقه استراحت کن، در جای راحتی بنشین و کمی آب بخور."
            question = "بعد اگر دوست داری بگو چه چیزی بیشترین فشار را بهت وارد کرد؛ قدم بعدی را با هم مشخص می‌کنیم."
        return Reply(prefix+"متأسفم که این‌طور گذشت. "+detail+" "+question,None,"SUPPORT")
    return None
