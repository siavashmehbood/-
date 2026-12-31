"""Bounded Persian interrogative form, shared by read and fact boundaries.

A question mark is optional in spoken transcripts. Whole interrogative words
(not substrings such as بچه) and protected literal spans supply evidence.
This is not a full Persian parser or authority to infer facts.
"""
from dataclasses import dataclass
import re
from core.persian_text import normalize_prose, mask_literals


@dataclass(frozen=True)
class QuestionForm:
    kind: str = "statement"
    question_type: str = "general"
    marker: str = ""
    scope: str = "direct"


# Ordered by semantic specificity. «چه کسی» is not an arbitrary «چه».
_MARKERS = (
    ("why", r"چرا"), ("how", r"چطور|چگونه|چجوری|چه جوری"),
    ("where", r"کجا(?:ست|ستند|یی)?|چه مکانی"),
    ("when", r"چه وقت|چه زمانی|چه موقع|کی(?:\s+(?:بود|است|شد|می))"),
    ("who", r"چه کسی|کیست|کیه|کی(?=\s*(?:ام|هستم|م)\b)"),
    ("which", r"کدام|کدوم"),
    ("amount", r"چقدر(?:ه)?|چه قدر|چه مقدار|چنده|چندتا|چندمه"),
    ("what", r"چیست|چیه|چی|چه چیزی|چه"),
    ("yes_no", r"آیا"),
)



@dataclass(frozen=True)
class QuestionFrame:
    """The matrix speech act, not the interrogative inside its complement."""
    role: str
    body: str

_WANT = r"می\s*(?:خواهم|خوام|خواستم)"
_DONT_WANT = r"نمی\s*(?:خواهم|خوام|خواستم)"
_KNOW = r"(?:بدانم|بدونم|بفهمم)"
_REPORT = re.compile(r"^(?:(?P<subject>[\wآ-ی]+(?:\s+[\wآ-ی]+){0,3}?)\s+)?(?P<verb>پرسید(?:م|ی|یم|ید|ند)?|گفت(?:م|ی|یم|ید|ند)?)\s*(?:[:：،,]\s*)?(?P<body>.+)$")
_DECLINE = re.compile(rf"^(?:من\s+)?{_DONT_WANT}\s+{_KNOW}\s+(?:که\s+)?(.+)$")
_REQUEST = re.compile(rf"^(?:(?:من|خودم)\s+)?(?:{_WANT}\s+{_KNOW}|دلم\s+می\s*(?:خواد|خواهد)\s+{_KNOW}|نمی\s*(?:دانم|دونم))\s+(?:که\s+)?(.+)$")
_RESET = re.compile(r"^(?:(?:اما|ولی)\s+)?(?:حالا|الان|این بار)\s+(?:(?:خودم|من)\s+)?(?:بگو\s+)?")
_QUESTION_WORD = re.compile(r"(?<!\w)(?:چرا|چطور|چگونه|چجوری|کجا(?:ست)?|کیست|کیه|کدام|کدوم|چقدر(?:ه)?|چند(?:ه|تا)?|چی(?:ست|ه)?|چه|آیا)(?!\w)")


def explicit_question_reset(text):
    """A clear new speaker request ends a reported/declined scope."""
    s = normalize_prose(text, joiners="space")
    m = _RESET.match(s)
    if m:
        return s[m.end():]
    m = re.match(r"^(?:اما|ولی)\s+خودم\s+(?=می\s*(?:خواهم|خوام))", s)
    return s[m.end():] if m else None


def question_frame(text):
    """Bounded leading desire/report grammar. Quotes remain data.

    Explicit desire to know and acknowledged lack of knowledge may ask a
    question; negated desire and another speaker's question do not.
    """
    s = normalize_prose(text, joiners="space").strip()
    masked = mask_literals(s)
    if not s:
        return None
    # The matrix prefix must itself be outside a literal.
    decline = _DECLINE.fullmatch(s)
    if decline and _DECLINE.match(masked):
        return QuestionFrame("declined", decline[1])
    negative = re.fullmatch(r"(?:اما |ولی )?(?P<object>[^؟?؛;،,.]+?) (?:را|رو) (?:نگو|نپرس|پاسخ نده|جواب نده)[.!؟?]*", masked)
    if negative and not re.search(r"(?<!\w)(?:و|اما|ولی|بده|کن|بگو|بزن|بپرس|اگر|چون)(?!\w)",negative["object"]):
        return QuestionFrame("declined",s)
    request = _REQUEST.fullmatch(s)
    if request and _REQUEST.match(masked) and (_QUESTION_WORD.search(mask_literals(request[1])) or re.search(r"[؟?]", mask_literals(request[1]))):
        return QuestionFrame("requested", request[1])
    report = _REPORT.fullmatch(s)
    if report and _REPORT.match(masked):
        subject = report["subject"] or ""
        if _QUESTION_WORD.search(subject) or re.search(r"(?:می\s|نمی\s|اگر|چون|(?:^|\s)که(?:\s|$)|آخرین|چیزی)",subject):
            return None
        content = report["body"]
        # A report of a question, including a literal question. Preserve
        # earlier explicit personal-statement recall behavior outside this
        # bounded speech-act grammar.
        if (report["verb"].startswith("پرسید") or _QUESTION_WORD.search(mask_literals(content))
                or re.search(r"[؟?]",content)):
            return QuestionFrame("reported", content)
    return None


def recognize_question(text, *, calculation=None, _projected=False):
    raw=normalize_prose(text,joiners="space")
    frame = question_frame(raw) if not _projected else None
    if frame is not None and frame.role in {"reported","declined"}:
        return QuestionForm("statement","general","scope",frame.role)
    if frame is not None and frame.role == "requested":
        base = recognize_question(frame.body, _projected=True)
        return QuestionForm(base.kind, base.question_type, base.marker, "requested")
    prose=mask_literals(raw).strip()
    from core.calculation_intent import classify_calculation
    calculation = calculation if calculation is not None else classify_calculation(text)
    if calculation.kind == "request":
        return QuestionForm("question","amount","arithmetic")
    if re.search(r"(?:[،,] *| +)(?:درسته|درست است|صحیحه|صحیح است|مگه نه|درست می گم|درست میگم)[؟?!.]*$",prose):
        return QuestionForm("question","yes_no","confirmation_tag")
    # Indefinite «چند کتاب دارم» may be a statement, but measured
    # attribute questions and marked questions are unambiguously requests.
    for kind,patterns in _MARKERS:
        m=re.search(r"(?<!\w)(?:"+patterns+r")(?!\w)",prose)
        if m:
            if m.group()=="چه" and re.search(r"(?:هر|آن|این)\s+$",prose[:m.start()]):
                continue
            return QuestionForm("question",kind,m.group())
    m=re.search(r"(?<!\w)چند(?!\w)",prose)
    if m and (re.search(r"[؟?]",prose) or not prose[:m.start()].strip()
              or re.search(r"(?:وزن|قیمت|سن|ظرفیت|اندازه|تعداد|مقدار|زمان|ساعت|مدت|ارتفاع|طول|عرض|رم|باتری)\b",prose[:m.start()])
              or re.match(r"\s+(?:است|هست|می شه|میشه|می شود|میشود)\b",prose[m.end():])):
        return QuestionForm("question","amount","چند")
    if re.search(r"[؟?]",prose):
        return QuestionForm("question","yes_no","punctuation")
    return QuestionForm()
