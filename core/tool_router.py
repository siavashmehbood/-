import re
from dataclasses import dataclass

from core.semantic_intelligence import normalize_fa
from core.persian_text import normalize_prose, ambiguous_action_text, hidden_numeric_boundary, mask_literals, literal_spans


@dataclass(frozen=True)
class ActionIntent:
    """A mention is not permission. Only a complete request is actionable."""
    kind: str
    tool: str = ""
    arguments: tuple = ()

    def candidate(self):
        return (self.tool, dict(self.arguments)) if self.kind == "request" else (None, {})


# Registry of the *existing* constrained computer actions. Request grammar is
# tested over the full utterance rather than a substring in a quote/question.
_APP_NAMES = {
    "ماشین حساب": "calculator", "نوت پد": "notepad",
    "وی اس کد": "vscode", "calculator": "calculator", "notepad": "notepad",
    "vscode": "vscode", "vs code": "vscode",
}
_APP_PATTERN = "|".join(map(re.escape, _APP_NAMES))
_POLITE = r"(?:لطفا|لطفاً|خواهش می کنم|please)"
_REQUEST_PREFIX = r"(?:می تونی|میتونی|می توانی|میتوانی|می شه|میشه|can you|could you)"
# Lexical mentions are only useful for *blocking/defer* and must never
# become tool candidates by themselves. Keep condition detection conservative.
_ACTION_MENTION = re.compile(
    r"(?:ماشین حساب|نوت پد|وی اس کد) (?:را|رو) باز|"
    r"(?:اسکرین شات|screenshot)|صدا (?:را|رو) (?:کمتر|بیشتر|قطع)|"
    r"\b(?:open (?:calculator|notepad|vscode|vs code)|volume (?:up|down)|mute|"
    r"(?:create|make) (?:a )?(?:test )?folder)\b", re.I)


def classify_action(text):
    raw = str(text or "").strip()
    norm = normalize_fa(raw).lower()
    if ambiguous_action_text(raw):
        looks_like_action = _ACTION_MENTION.search(norm) or re.match(r"^(?:open|create|make|volume|mute|screenshot)\b",norm)
        return ActionIntent("mention" if looks_like_action else "none")
    # Folder names are literal arguments, not prose to normalize. Keep
    # original casing and reject ambiguous punctuation/path traversal.
    folder = re.fullmatch(
        r"(?:please )?(?:create|make) (?:a )?(?:test )?folder(?: named)?[ :]+"
        r"([A-Za-z0-9_][A-Za-z0-9_.-]{0,63})(?: please)?", raw, re.I)
    if (folder and not folder[1].endswith(".")
            and not re.fullmatch(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", folder[1], re.I)):
        return ActionIntent("request","create_folder",(("path",folder[1]),))
    # Real raw quotation marks, compound punctuation and instructions outside
    # an explicitly supported request frame are never stripped for matching.
    s=norm.rstrip("!.؟?").strip()
    s=re.sub(rf"^{_POLITE} +", "", s)
    s=re.sub(rf" +{_POLITE}$", "", s)
    request=re.match(rf"^{_REQUEST_PREFIX} +",s)
    if request:s=s[request.end():]
    if request:
        # Capability questions such as "می‌تونی ماشین حساب را باز کنی؟"
        # are accepted as conventional requests; first-person and 'how'
        # questions are not. Require the correct second-person predicate.
        app=re.fullmatch(rf"({_APP_PATTERN}) (?:را|رو) باز (?:کنی|بکنی)",s)
        if app:return ActionIntent("request","open_application",(("name",_APP_NAMES[app[1]]),))
        if re.fullmatch(r"(?:اسکرین شات) (?:بگیری|بندازی)",s):
            return ActionIntent("request","screenshot")
        vol=re.fullmatch(r"صدا (?:را|رو) (کمتر|بیشتر|قطع) (?:کنی|بکنی)",s)
    else:
        app=re.fullmatch(rf"({_APP_PATTERN}) (?:را|رو) باز(?: کن)?",s)
        if app:return ActionIntent("request","open_application",(("name",_APP_NAMES[app[1]]),))
        if re.fullmatch(r"اسکرین شات(?: بگیر| بنداز)?",s):
            return ActionIntent("request","screenshot")
        vol=re.fullmatch(r"صدا (?:را|رو) (کمتر|بیشتر|قطع)(?: کن)?",s)
    if vol:
        direction={"کمتر":"down","بیشتر":"up","قطع":"mute"}[vol[1]]
        return ActionIntent("request","set_volume",(("direction",direction),("steps",1 if direction=="mute" else 2)))
    english=re.fullmatch(r"open (calculator|notepad|vscode|vs code)",s)
    if english:return ActionIntent("request","open_application",(("name",_APP_NAMES[english[1]]),))
    if re.fullmatch(r"(?:take (?:a )?)?screenshot",s):return ActionIntent("request","screenshot")
    if s in {"volume down","volume up","mute"}:
        direction=s.split()[-1]
        return ActionIntent("request","set_volume",(("direction",direction),("steps",1 if direction=="mute" else 2)))
    return ActionIntent("mention" if _ACTION_MENTION.search(norm) else "none")


def is_clock_query(text):
    """Clock/calendar observations are not inferred from a duration word."""
    t = normalize_prose(text,joiners='space').lower().rstrip('؟?!.')
    t = re.sub(r'^(?:لطفا|لطفاً)\s+', '', t)
    # Retain explicit clock/date-form requests (including old literal time/date
    # queries), not arbitrary sentences which happen to mention hours or time.
    if re.fullmatch(r'(?:ساعت|زمان|تاریخ)(?: (?:الان|فعلی|سیستم|امروز|امشب|دقیق))?(?: (?:چنده|چند است|چند هست|چند شده|چیست|چیه|را بگو|رو بگو))?',t): return True
    if re.fullmatch(r'(?:الان|همین الان|امروز) (?:ساعت|زمان|تاریخ)(?: (?:چنده|چند است|چند هست|چیست|چیه|چندمه|را بگو|رو بگو))?',t): return True
    if re.fullmatch(r'(?:ساعت|تاریخ)\s+[0-9۰-۹٠-٩][0-9۰-۹٠-٩ +\-:/]*(?:\s+(?:چیست|چیه|را بگو|رو بگو))?',t): return True
    return bool(re.fullmatch(r'(?:امروز چندمه|امروز چه تاریخی است|الان ساعت چند(?:ه| است)?|ساعت چنده الان|الان چندمه)',t))


class ToolRouter:
    """Maps natural language to the safest available tool without substring collisions."""
    @staticmethod
    def _has_token(text, token):
        return re.search(rf'(?<![\wآ-ی]){re.escape(token)}(?![\wآ-ی])', text) is not None

    @staticmethod
    def _word_arithmetic(text):
        from core.persian_numbers import parse_word_expression
        return parse_word_expression(text)

    def choose(self, text):
        t = normalize_prose(text,joiners="space").lower()
        action = classify_action(text)
        if action.kind == "request":
            return action.candidate()
        if is_clock_query(t):
            return 'time_now', {}
        if hidden_numeric_boundary(text):
            return None, {}
        # Numbers inside names, paths, quotes or code are data, not a
        # calculation request. Allow a quoted symbolic expression only when
        # the *entire* surrounding sentence explicitly asks to calculate it.
        calculation_text=mask_literals(t)
        spans=literal_spans(t)
        if len(spans)==1:
            start,end=spans[0]
            literal=t[start:end]
            prefix=t[:start].strip(); suffix=t[end:].strip().rstrip("؟?!.").strip()
            opening={"«":"»",'"':'"',"“":"”"}
            if (literal[0] in opening and literal[-1]==opening[literal[0]]
                    and re.fullmatch(r"[+*/().%\d٫×÷−\-\s]+",literal[1:-1])
                    and ((re.fullmatch(r"(?:لطفا[، ]+)?(?:حاصل|نتیجه|مقدار)(?: عبارت)?",prefix)
                          and re.fullmatch(r"چند(?:ه| است| میشه| می شه| می شود)?|چیست|چیه",suffix))
                         or (prefix in {"","لطفا"} and suffix in {"را حساب کن","رو حساب کن"}))):
                calculation_text=literal[1:-1]
        word_expression = self._word_arithmetic(calculation_text)
        if word_expression:
            return 'calculate', {'expression': word_expression}
        digits = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫−', '01234567890123456789.-')
        arithmetic = calculation_text.translate(digits)
        words = {
            'به توان': '**', 'ضربدر': '*', 'ضرب در': '*', '×': '*',
            'تقسیم بر': '/', 'تقسیم': '/', '÷': '/',
            'بعلاوه': '+', 'به علاوه': '+', 'منهای': '-',
        }
        for source, target in words.items():
            arithmetic = arithmetic.replace(source, target)
        # Keep the entire contiguous expression, including parentheses and
        # invalid trailing operators. Never calculate a valid-looking fragment.
        candidates = []
        for chunk in re.findall(r'[0-9+*/().%\-\s]+', arithmetic):
            expression = re.sub(r'\s+', ' ', chunk).strip()
            if not re.search(r'[0-9)]\s*[+*/%\-]', expression):
                continue
            # Preserve invalid spaces between digits so the calculator rejects
            # "2 3+4" instead of silently interpreting it as "23+4".
            expression = re.sub(r'(?<![0-9]) | (?![0-9])', '', expression)
            candidates.append(expression)
        if len(candidates) == 1:
            return 'calculate', {'expression': candidates[0]}
        t = mask_literals(t)
        if any(x in t for x in ('مشخصات سیستم','مشخصات کامپیوتر','سیستم من')):
            return 'system_info', {}
        if any(x in t for x in ('ساختار پروژه','فایل های پروژه','فایل‌های پروژه','چه فایل هایی','چه فایل‌هایی')):
            return 'project_summary', {}
        if any(x in t for x in ('لیست فایل','فهرست فایل','فایل‌ها را لیست','فایل ها را لیست')):
            return 'project_files', {}
        if any(x in t for x in ('حافظه را جستجو','حافظه را پیدا','در حافظه جستجو','حافظه پروژه را نشان','memory search')):
            return 'memory_search', {'query': str(text), 'limit': 8}
        if any(self._has_token(t, x) for x in ('cpu','ram','رم','پردازنده')):
            return 'system_info', {}
        if any(x in t for x in ('باتری چقدره','وضعیت باتری','battery')):
            return 'get_battery', {}
        return None, {}
