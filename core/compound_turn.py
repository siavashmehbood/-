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
    question_scoped:bool=False



@dataclass(frozen=True)
class SocialPreamble:
    """Bounded leading discourse marker, distinct from the substantive clause.

    A greeting/polite marker is not a speech-act permission. Callers retain
    the original input for action/learning authority and observation.
    """
    text: str
    body: str
    kind: str

    @property
    def acknowledgement(self):
        return "سلام! " if self.kind == "greeting" else "خواهش می‌کنم! " if self.kind == "gratitude" else ""


# A finite discourse grammar, not a list of task/answer pairs. Require an
# actual boundary. Never strip a negation, condition, quote, or report marker.
_GREETING = re.compile(r"^(?:سلام|درود)(?:\s+ایران)?(?=[\s،,؛;.!؟?]|$)")
_THANKS = re.compile(r"^(?:خیلی\s+)?(?:ممنونم?|مرسی|متشکرم|سپاس)(?=[\s،,؛;.!؟?]|$)")
_POLITE = re.compile(r"^(?:لطفا|لطفاً|خواهش می کنم|خواهش می‌کنم)(?=[\s،,؛;.!؟?]|$)")
_PHATIC = re.compile(r"^(?:خوبی|حالت چطوره|حالت چطور است|هستی)\s*[؟?]")
_BOUNDARY = " \t\r\n،,؛;.!؟?"
_PURE_SOCIAL = re.compile(r"^(?:خوبی|هستی|حالت چطوره|حالت چطور است|(?:و )?(?:درود|سلام)(?: ایران)?)[؟?!.، ]*$")


def _after_preamble(value):
    # A separator dot may be sentence punctuation, but a leading decimal
    # point is part of the new clause (e.g. «سلام، .5+1»).
    i = 0
    while i < len(value) and value[i] in _BOUNDARY:
        if value[i] == "." and i + 1 < len(value) and value[i + 1].isdigit():
            break
        i += 1
    return value[i:]


def standalone_greeting(text):
    from core.persian_text import normalize_prose
    raw = normalize_prose(text, collapse=False).strip()
    match = _GREETING.match(raw)
    if not match:
        return False
    body = _after_preamble(raw[match.end():])
    return not body or bool(_PURE_SOCIAL.fullmatch(body))


def split_social_preamble(text):
    from core.persian_text import normalize_prose
    raw = normalize_prose(text, collapse=False).strip()
    match = _GREETING.match(raw)
    kind = "greeting" if match else ""
    if not match:
        match = _THANKS.match(raw)
        kind = "gratitude" if match else ""
    if not match:
        match = _POLITE.match(raw)
        kind = "polite" if match else ""
    if not match:
        return None
    end = match.end()
    body = _after_preamble(raw[end:])
    # A bounded conventional greeting question may precede a separate task.
    if kind == "greeting":
        phatic = _PHATIC.match(body)
        if phatic and body[phatic.end():].strip(_BOUNDARY):
            body = _after_preamble(body[phatic.end():])
        body = re.sub(r"^و\s+", "", body, count=1)
    if kind != "polite":
        polite = _POLITE.match(body)
        if polite:
            body = _after_preamble(body[polite.end():])
    if not body or _PURE_SOCIAL.fullmatch(body) or (kind == "gratitude" and re.match(r"^از(?!\w)", body)):
        return None
    # Text is a recognition view; original literals and input metadata are
    # retained by TurnInput. Do not recursively peel arbitrary clauses.
    return SocialPreamble(raw[:len(raw)-len(body)].strip(), body, kind)


def social_acknowledgement(text):
    return "خواهش می‌کنم!" if _THANKS.match(norm(text)) else "سلام!"


def norm(text):
    from core.persian_text import normalize_prose
    return normalize_prose(text,joiners='space')


def _top_parts(text, conjunction=False, hard_only=False):
    """Split at top-level punctuation/conjunction; protect quotes and decimals."""
    from core.persian_text import literal_spans
    protected=dict(literal_spans(text))
    from core.statistics_reasoning import numeric_list_spans
    for start,end in numeric_list_spans(text):
        if not any(a<=start<b for a,b in protected.items()):protected[start]=end
    from core.probability_reasoning import setup_span
    setup=setup_span(text)
    if setup and not any(a<setup[1] and b>setup[0] for a,b in protected.items()):protected[setup[0]]=setup[1]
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
    from core.statistics_reasoning import recognizes_request
    if recognizes_request(text):return True
    from core.algebra_reasoning import recognizes_request as recognizes_algebra
    if recognizes_algebra(text):return True
    from core.probability_reasoning import recognizes_request as recognizes_probability
    if recognizes_probability(text):return True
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


def _analyze_independent(text, *, calculation=None):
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



def _question_scope_plan(text):
    """Carry a matrix report/decline over coordinated complements.

    Only an explicit new request boundary releases that scope. No nested
    dispatch, no fact writes or action authority from a projected question.
    """
    from core.question_form import question_frame, explicit_question_reset
    from core.read_intent import classify_read
    from core.persian_text import ambiguous_action_text
    # Preserve punctuation/quote boundaries using the original uncollapsed view.
    from core.persian_text import normalize_prose
    raw = normalize_prose(text, collapse=False)
    if not re.search(r"گفت|پرسید|خواهم|خوام|خواستم|خواد|خواهد|دانم|دونم|نگو|نپرس|پاسخ نده|جواب نده", raw):
        return None
    segments = [(seg, i==0) for hard in _top_parts(raw,hard_only=True)
                for i,seg in enumerate(_top_parts(hard))]
    if not segments:
        return None
    # No modification of ordinary compound parsing when no matrix frame exists.
    def frame_of(value):
        return question_frame(explicit_question_reset(value) or value)
    if not any(frame_of(seg) or any(frame_of(p) for p in _top_parts(seg,conjunction=True)) for seg,_hard_start in segments):
        return None
    units = []
    held = ""
    def add_body(body):
        for part in _conjoined(body):
            kind = _kind(part)
            # Knowing something is not permission to write a fact, create a
            # learning mission or run a desktop operation.
            if kind == "fact": kind = "other"
            if ambiguous_action_text(text) and classify_read(part).kind in {"request","clarify"}:
                kind = "mention"
            units.append(Clause(part,kind))
    for seg, hard_start in segments:
        direct = []
        def flush():
            if direct:
                add_body(" و ".join(direct))
                direct.clear()
        pieces = _top_parts(seg,conjunction=True)
        whole = frame_of(seg)
        for index,piece in enumerate(pieces):
            reset = explicit_question_reset(piece)
            if held and (index > 0 or not hard_start) and reset and not re.match(
                    r"^(?:(?:اما|ولی)\s+)?(?:(?:حالا|الان|این بار)\s+)?(?:خودم|من|بگو)\b", norm(piece)):
                reset = None
            local = reset or piece
            if reset:
                flush()
                held = ""
            if held:
                # Punctuation alone (including a question mark in a report)
                # does not establish a new request from the user.
                previous = units[-1]
                units[-1] = Clause(previous.text + " و " + piece, previous.kind)
                continue
            frame = question_frame(local)
            if frame is None and index == 0 and whole is not None:
                if whole.role == "reported":
                    frame = whole
                elif whole.role == "requested":
                    # The question marker may be shared by coordinated
                    # slots, e.g. «می‌خواهم بدانم اسمم و هدفم چیست».
                    first_body = _top_parts(whole.body, conjunction=True)
                    if first_body:
                        direct.append(first_body[0])
                        continue
            if frame is not None and frame.role in {"reported","declined"}:
                flush()
                held = frame.role
                units.append(Clause(local, held))
            elif frame is not None and frame.role == "requested":
                flush()
                # If the complement is itself a report, do not strip
                # another speech-act boundary to manufacture a question.
                nested=question_frame(frame.body)
                if nested is not None:
                    units.append(Clause(local,"reported" if nested.role=="reported" else "other"))
                else:
                    direct.append(frame.body)
            else:
                direct.append(local)
        flush()
    if not any(u.kind in {"question","reported","declined","mention","action"} for u in units):
        # A recognized wrapper whose content is unclear still needs a reply.
        units = [Clause(raw,"other")]
    if len(units) > MAX_UNITS:
        return CompoundPlan(tuple(units[:MAX_UNITS]), True, question_scoped=True)
    return CompoundPlan(tuple(units),question_scoped=True)


_UNPARSED_PREAMBLE = object()

def analyze_compound(text, *, calculation=None, preamble=_UNPARSED_PREAMBLE):
    """Compose a social preface with independent content, once per turn.

    A single substantive question can use the same evidence-scoped resolver
    as multiple questions. Domain-specific full-clause solvers retain priority
    in TurnPreflight. Never decompose a quoted or conditional action into an
    executable side route.
    """
    frame = split_social_preamble(text) if preamble is _UNPARSED_PREAMBLE else preamble
    scoped = _question_scope_plan(frame.body if frame is not None else text)
    if scoped is not None:
        from core.persian_text import ambiguous_action_text, hidden_numeric_boundary
        from core.read_intent import classify_read
        if hidden_numeric_boundary(text) and any(u.kind=="question" for u in scoped.units):
            return CompoundPlan((),blocked_reason="بین رقم‌های عبارت نشانهٔ نامرئی هست؛ عددها را روشن و جداگانه بنویس.",question_scoped=True)
        if len(str(text)) > MAX_TEXT:
            return CompoundPlan((),overflow=True,question_scoped=True)
        if ambiguous_action_text(text):
            scoped = CompoundPlan(tuple(Clause(u.text,"mention") if classify_read(u.text).kind in {"request","clarify"} and u.kind=="question" else u
                                        for u in scoped.units), scoped.overflow, scoped.blocked_reason, True)
        if frame is not None and frame.kind != "polite" and not scoped.overflow:
            units = (Clause(frame.text,"social"), *scoped.units)
            return CompoundPlan(units[:MAX_UNITS], len(units)>MAX_UNITS, question_scoped=True)
        return scoped
    if frame is None and standalone_greeting(text):
        return None
    if frame is None or frame.kind == "polite" or len(str(text)) > MAX_TEXT:
        return _analyze_independent(text, calculation=calculation)
    from core.persian_text import hidden_numeric_boundary
    if hidden_numeric_boundary(frame.body):
        return CompoundPlan((), blocked_reason="بین رقم‌های عبارت نشانهٔ نامرئی هست؛ لطفاً عددها را روشن و جداگانه بنویس.")
    body_plan = _analyze_independent(frame.body)
    if body_plan is not None and (body_plan.overflow or body_plan.blocked_reason):
        return body_plan
    if body_plan is None:
        kind = _kind(frame.body)
        from core.calculation_intent import reported_calculation_scope
        from core.tool_router import classify_action
        if reported_calculation_scope(frame.body) or (
                kind in {"other", "action"} and classify_action(frame.body).kind == "mention"):
            kind = "mention"
        if kind == "other":
            # A bare greeting plus ordinary statement isn't an invented
            # question; the usual dialogue path still sees the original turn.
            return _analyze_independent(text, calculation=calculation)
        units = (Clause(frame.body, kind),)
    else:
        units = body_plan.units
    # Stripping a preamble must not turn ambiguous raw text into permission
    # to inspect local data. Read-only observations still require a request.
    from core.persian_text import ambiguous_action_text
    from core.read_intent import classify_read
    if ambiguous_action_text(text):
        units = tuple(Clause(unit.text, "mention")
                      if classify_read(unit.text).kind in {"request", "clarify"}
                      else unit for unit in units)
    combined = (Clause(frame.text, "social"), *units)
    return CompoundPlan(combined[:MAX_UNITS], len(combined) > MAX_UNITS)
