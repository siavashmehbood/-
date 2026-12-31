"""Conservative decomposition of independent Persian clauses.

Only explicit independent questions, a shared personal-slot interrogative,
explicit personal declarations, and mixed question/action requests enter the
compound path. Do not split a number phrase, quoted text, a premise, or a
single question containing a conjunction within its subject.
"""
from dataclasses import dataclass
import re
from core.constraint_planning import recognizes as recognizes_schedule

MAX_UNITS=6
MAX_TEXT=2400
QWORD = re.compile(r'(?<!\w)(?:چیست|چیه|چی|کجاست|کجا|کیست|کیه|چند(?:ه|مه)?|چقدر(?:ه)?|چه قدر|چرا|چطور|چگونه|چجوری|آیا|کدام|کدوم|چه)(?!\w)')
SLOT_END = re.compile(r'\s+(چی(?:\s+بود|\s+است|\s+شد)?|چیه|چیست|چه(?:\s+بود|\s+است)?|کدوم|کدام|چقدر(?:\s+است)?|چند(?:\s+است)?)\s*[؟?]*$')
ACTION = re.compile(r'(?:^/|(?<!\w)(?:باز کن|بازش کن|بساز|ایجاد کن|حذف کن|پاک کن|ارسال کن|اجرا کن|نصب کن|جابجا کن|منتقل کن|کپی کن|تأیید کن|تایید کن|رد کن|یاد بگیر|صدا (?:را|رو) (?:زیاد|کمتر|بیشتر|قطع|کم)|اسکرین شات|screenshot|open calculator|open notepad|open vscode|open vs code|volume down|volume up|mute|(?:create|make) (?:a )?(?:test )?folder)(?!\w))',re.I)

SLOT = re.compile(r'(?:اسم|نام)\s+پروژه|هدفش|(?:اسم|نام)\s*م|(?:اسم|نام)\s+من|(?:اسم|نام)\s+[\w-]+(?:\s+من|\s*ام|م)|هدفم|هدف\s+پروژه(?:\s+(?:من|ام|م|[\w-]+)|ام|م)|(?:رنگ|مدل|جنس|وزن|اندازه|ظرفیت|محل|مکان|شهر|سن|قیمت)\s+[\w-]+(?:\s+من|\s*ام|م)')
# Statements use an explicit subject/relation and copula. No inference from
# a first-person adjective, a conditional, a quote, or a yes/no question.
DECL = re.compile(r'^(?:اسم|نام)\s+(?:من|[\w-]+(?:\s+من|\s*ام|م))\s+[^؟?]+\s+(?:است|هست)$|^(?:رنگ|مدل|جنس|وزن|اندازه|ظرفیت|محل|مکان|شهر|سن|قیمت)\s+[^؟?]+(?:\s+من|\s*ام|م)\s+[^؟?]+\s+(?:است|هست)$')

@dataclass(frozen=True)
class Clause:
    text:str
    kind:str

@dataclass(frozen=True)
class CompoundPlan:
    units:tuple
    overflow:bool=False
    blocked_reason:str=""


def norm(text):
    from core.persian_text import normalize_prose
    return normalize_prose(text,joiners='space')


def _top_parts(text, conjunction=False, hard_only=False):
    """Split at top-level punctuation/conjunction; protect quotes and decimals."""
    from core.persian_text import literal_spans
    protected=dict(literal_spans(text))
    parts=[]; start=0; stack=[]; i=0
    pairs={'«':'»','(' : ')','[':']','{':'}','"':'"','“':'”'}
    while i<len(text):
        if i in protected:
            i=protected[i];continue
        ch=text[i]
        if stack and ch==stack[-1]: stack.pop();i+=1;continue
        if stack:
            if stack[-1] not in ('»','"','”') and ch in pairs: stack.append(pairs[ch])
            i+=1;continue
        if ch in pairs: stack.append(pairs[ch]);i+=1;continue
        if conjunction:
            # Whole, whitespace-bounded conjunction (never «بیست و پنج»
            # on its own: the caller must validate independent clauses).
            if ch=='و' and i>0 and i+1<len(text) and text[i-1].isspace() and text[i+1].isspace():
                parts.append(text[start:i].strip());start=i+1
        elif ch in ('؟?\n.!' if hard_only else '؟?؛;،,\n.') and not (ch in '.,' and i>0 and i+1<len(text) and text[i-1].isdigit() and text[i+1].isdigit()):
            end=i+1 if ch in '؟?' else i
            parts.append(text[start:end].strip());start=i+1
        i+=1
    if stack: return [text]  # unclear quoting: do not decompose
    parts.append(text[start:].strip());return [p for p in parts if p]


def _outside_quotes(text):
    # For operator detection only: quoted strings are data, not commands.
    return re.sub(r'«[^»]*»|"[^"]*"|“[^”]*”', ' نقل قول ',text)


def explicit_declaration(text):
    q=norm(text).rstrip('.!').strip()
    return bool(DECL.fullmatch(q) and not QWORD.search(_outside_quotes(q)) and not re.search(r'(?<!\w)(?:اگر|شاید|احتمالا|احتمالاً|فرض)(?!\w)',q))


def _question(text, punct=True):
    q=norm(text); outside=_outside_quotes(q)
    if QWORD.search(re.sub(r"(?<!\w)هر\s+کدام(?!\w)", "", outside)):
        # «آیا X و Y ...؟» should stay a single question; a bare marker
        # before conjunction is not an independently answerable clause.
        if outside.startswith('آیا ') and len(outside.split())<4 and not outside.endswith(('؟','?')): return False
        return True
    from core.calculation_intent import classify_calculation
    if classify_calculation(text).kind == "request": return True
    return punct and q.endswith(('؟','?'))


def _kind(text):
    if explicit_declaration(text): return 'fact'
    if re.fullmatch(r'(?:سلام|درود|سلام ایران|درود ایران)[.!؟?]*',norm(text)): return 'social'
    unquoted = _outside_quotes(norm(text)).rstrip('؟?')
    if ACTION.search(unquoted): return 'action'
    from core.tool_router import ToolRouter
    if ToolRouter().choose(unquoted)[0] in {'open_application','screenshot','set_volume','create_folder'}:
        return 'action'
    from core.read_intent import classify_read
    if classify_read(text).kind=="request":return "question"
    if _question(text): return 'question'
    return 'other'


def _shared_slots(parts):
    if len(parts)<2: return None
    last=norm(parts[-1]); ending=SLOT_END.search(last)
    if not ending: return None
    ending_text=ending[1]; core=last[:ending.start()].strip()
    if not SLOT.fullmatch(core) or not all(SLOT.fullmatch(norm(x)) for x in parts[:-1]): return None
    return [x+' '+ending_text+'؟' for x in parts[:-1]]+[parts[-1]]


def _conjoined(text):
    parts=_top_parts(text,conjunction=True)
    if len(parts)<=1: return [text]
    # An explicitly reported/negated question may have several coordinated
    # objects; a conjunction does not grant the second object a new request.
    from core.calculation_intent import reported_calculation_scope
    if reported_calculation_scope(text):return [text]
    shared=_shared_slots(parts)
    if shared: return shared
    combined=[]; current=parts[0]
    for idx,part in enumerate(parts[1:],1):
        # Right must actually be independent, not merely contain the final
        # punctuation of a question with a conjoined object or premise.
        right=part
        leftkind=_kind(current); rightkind=_kind(right)
        right_explicit=(_question(right,punct=False) or rightkind=='action' or explicit_declaration(right))
        if leftkind in ('question','action','fact') and rightkind in ('question','action','fact') and right_explicit:
            combined.append(current);current=part
        else:
            current+=' و '+part
    combined.append(current)
    return combined


def analyze_compound(text, *, calculation=None):
    from core.persian_text import normalize_prose
    raw=normalize_prose(text,collapse=False)
    if not raw or recognizes_schedule(raw): return None
    from core.question_form import recognize_question
    from core.calculation_intent import classify_calculation
    calculation = calculation if calculation is not None else classify_calculation(raw)
    if calculation.kind=="request" or recognize_question(raw, calculation=calculation).marker=="confirmation_tag":return None
    if len(raw)>MAX_TEXT:
        if raw.count("؟")+raw.count("?")>1 or (" و " in raw and QWORD.search(raw)): return CompoundPlan((),True)
        return None
    # Explicit hypotheses / rule chains belong to the proof and quantity
    # engines, not independent subquestion routing.
    from core.premise_reasoning import parse_premise
    first = re.split(r"\s*(?:[.؛;،,]|\s+و\s+)\s*", raw, maxsplit=1)[0]
    first_rule = parse_premise(first)
    if (first_rule and first_rule[0] == "rule") or re.match(r'^(?:اگر|فرض کن|با همین فرض|طبق همین فرض|با دانش تأییدشده|با دانش تاییدشده|هر |هیچ )',norm(raw)):
        from core.tool_router import classify_action
        # A mention in a hypothetical is not an action candidate, but still
        # warrants explicitly deferring it rather than running a tool.
        if classify_action(_outside_quotes(norm(raw))).kind != "none":
            return CompoundPlan((),blocked_reason='شرط یا فرض را از درخواست اجرای ابزار جدا کن؛ اقدام اجرا نشد.')
        return None
    from core.price_reasoning import reason_price
    from core.quantity_reasoning import normalize as normalize_quantity
    if reason_price(normalize_quantity(raw)) is not None:
        return None
    parts=[]
    for segment in _top_parts(raw): parts.extend(_conjoined(re.sub(r'^و\s+', '', segment)))
    if len(parts)<2: return None
    # A word problem can have multiple factual clauses before its actual
    # question. Rejoin only when the existing quantity parser recognizes the
    # complete scoped problem; do not detach the premises or invent values.
    from core.quantity_reasoning import reason as quantity_reason
    grouped=[]; waiting=[]
    for part in parts:
        kind=_kind(part)
        if kind=='other': waiting.append(part);continue
        if waiting and kind=='question':
            candidate='، '.join((*waiting,part))
            if quantity_reason(candidate) is not None:
                grouped.append(Clause(candidate,'question'));waiting=[];continue
        grouped.extend(Clause(x,'other') for x in waiting);waiting=[]
        grouped.append(Clause(part,kind))
    grouped.extend(Clause(x,'other') for x in waiting)
    units=tuple(grouped)
    questions=sum(u.kind=='question' for u in units)
    facts=sum(u.kind=='fact' for u in units)
    actions=sum(u.kind=='action' for u in units)
    socials=sum(u.kind=='social' for u in units)
    # Subjectless explanatory and project-application follow-ups remain
    # attached to their preceding topic in the established dialogue route.
    # Independent clauses with a complete subject use this route.
    if questions==len(units) and all(re.match(r"^(?:چرا\s+محبوب|برای\s+پروژه)",norm(u.text)) for u in units[1:]):
        return None
    if not (questions>=2 or (questions and (actions or facts or socials)) or facts==len(units) or (actions and facts) or actions>=2):
        return None
    if len(units)>MAX_UNITS: return CompoundPlan(units[:MAX_UNITS],True)
    return CompoundPlan(units)
