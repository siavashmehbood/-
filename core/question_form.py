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


def recognize_question(text, *, calculation=None):
    raw=normalize_prose(text,joiners="space")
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
