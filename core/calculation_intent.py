"""Full-turn arithmetic intent, not arbitrary numeric-fragment extraction.

Only a closed expression or a bounded evaluation request is a candidate.
The existing calculator validates/evaluates the entire expression; this layer
does not compute, infer missing operands, or grant any tool authority.
"""
from dataclasses import dataclass
import re
from core.persian_text import normalize_prose, hidden_numeric_boundary, literal_spans
from core.persian_numbers import DIGITS, parse_word_expression

@dataclass(frozen=True)
class CalculationIntent:
    kind: str = "none"
    expression: str = ""

    def candidate(self):
        return ("calculate", {"expression": self.expression}) if self.kind == "request" else (None, {})

_RESULT = r"(?:حاصل|نتیجه|مقدار)(?: (?:عبارت|محاسبه))?"
_QUESTION = r"(?:چند(?:ه| است| هست| میشه| می شه| می شود| میشود)?|چقدر(?:ه| است)?|چیست|چیه|میشه|می شه)"
_COMMAND = r"(?:(?:را|رو) )?(?:حساب|محاسبه) (?:کن|بکن)"
_CAP = r"(?:می تونی|میتونی|می توانی|میتوانی|می شه|میشه)"
_CAP_END = r"(?:(?:را|رو) )?(?:حساب|محاسبه) (?:کنی|بکنی)"
_OPS = (("به توان","**"),("ضربدر","*"),("ضرب در","*"),("تقسیم بر","/"),
        ("تقسیم","/"),("بعلاوه","+"),("به علاوه","+"),("منهای","-"))
_OPERATOR = re.compile(r"[+*/%×÷−-]|" + "|".join(re.escape(x) for x,_ in _OPS))

def _expression(text, *, explicit=False):
    text=text.strip()
    if not text:return None
    spans=literal_spans(text)
    if spans:
        quotes={"«":"»",'"':'"',"“":"”"}
        if not (explicit and spans==((0,len(text)),) and text[0] in quotes and text[-1]==quotes[text[0]]):
            return None
        text=text[1:-1].strip()
    word=parse_word_expression(text)
    if word is not None:return word
    t=text.translate(DIGITS).replace("٫",".").replace("−","-").replace("×","*").replace("÷","/")
    for marker,op in _OPS:
        t=re.sub(r"(?<!\w)"+re.escape(marker)+r"(?!\w)",op,t)
    # No extraction: reject identifiers, equations with RHS, labels,
    # date prefixes, and prose. Keep malformed numeric-only syntax intact
    # for the calculator's existing explicit error receipt.
    if not re.fullmatch(r"[0-9+*/().%\-\s]+",t) or not re.search(r"\d",t):
        return None
    if not re.search(r"\d[\d.()\s]*[+*/%\-]",t):
        return None
    return re.sub(r"(?<![0-9]) | (?![0-9])","",re.sub(r"\s+"," ",t).strip())

def classify_calculation(text):
    raw=str(text or "")
    if hidden_numeric_boundary(raw):return CalculationIntent()
    t=normalize_prose(raw,joiners="space").lower().strip().rstrip("؟?!،").strip()
    # A style instruction belongs to a calculation only when the remainder
    # is itself a complete evaluation request.
    t=re.sub(r"^فقط جواب بده[،,]? +","",t)
    t=re.sub(r"(?:[؟?!.،,]+ *| +)فقط جواب بده\.?$","",t).rstrip("؟?!،").strip()
    t=re.sub(r"^(?:لطفا|please)[،,]? +","",t)
    if re.search(r"[آ-ی]\.$",t):t=t[:-1]
    frames=(
        rf"{_RESULT} (.+?) {_QUESTION}",
        rf"{_CAP} (.+?) {_CAP_END}",
        rf"(?:عبارت )?(.+?) {_COMMAND}",
        rf"(.+?) {_QUESTION}",
        r"(?:calculate|evaluate) (.+)",
        r"(?:حساب کن|محاسبه کن) (.+)",
        r"(.+?)\s*=",
    )
    for frame in frames:
        m=re.fullmatch(frame,t)
        if m:
            expr=_expression(m[1],explicit=True)
            if expr is not None:return CalculationIntent("request",expr)
    expr=_expression(t)
    if expr is not None:return CalculationIntent("request",expr)
    return CalculationIntent("mention" if _OPERATOR.search(t) else "none")

def reported_calculation_scope(text):
    """Do not detach a coordinated expression from an indirect/negative ask.

    A subsequent independent sentence is still parsed by the compound
    planner. This is a limited scope guard, not general quotation semantics.
    """
    t=normalize_prose(text,joiners="space")
    if not _OPERATOR.search(t):return False
    # Check the prefix before the first operand/operator, not words inside
    # the arithmetic or later independent clauses.
    first=min((m.start() for m in re.finditer(r"\d|"+_OPERATOR.pattern,t)),default=len(t))
    prefix=t[:first]
    return bool(re.search(r"(?<!\w)(?:گفت(?:م|ی|ه|ند)?|پرسید(?:م|ی|ه|ند)?|نوشت(?:م|ی|ه|ند)?|نمی ?خوا(?:م|هم|ی)|نمی ?خوام|نمی ?خواهی|نمی ?خواهد|اگر)(?!\w)",prefix))
