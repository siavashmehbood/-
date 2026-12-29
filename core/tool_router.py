import re
from dataclasses import dataclass

from core.semantic_intelligence import normalize_fa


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
    t = re.sub(r'\s+', ' ', str(text).lower().replace('ي','ی').replace('ك','ک').replace('\u200c',' ')).strip().rstrip('؟?!.')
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
    def _persian_number(token):
        token = re.sub(r'\s+', ' ', str(token).strip())
        if re.fullmatch(r'[-+]?\d+(?:\.\d+)?', token):
            return float(token) if '.' in token else int(token)
        from core.persian_numbers import parse_word_number
        return parse_word_number(token)

    @classmethod
    def _word_arithmetic(cls, text):
        op_patterns = (
            ('به توان', '**'), ('ضربدر', '*'), ('ضرب در', '*'),
            ('تقسیم بر', '/'), ('به علاوه', '+'), ('بعلاوه', '+'), ('منهای', '-'),
        )
        clean = re.sub(r'[؟?!.،,]+', ' ', str(text).lower())
        for phrase in ('چند میشه', 'چند می‌شود', 'چند میشود', 'فقط جواب بده'):
            clean = clean.replace(phrase, ' ')
        clean = re.sub(r'\s+', ' ', clean).strip()
        for marker, op in op_patterns:
            if marker not in clean:
                continue
            left, right = clean.split(marker, 1)
            a, b = cls._persian_number(left.strip()), cls._persian_number(right.strip())
            if a is not None and b is not None:
                return f'{a}{op}{b}'
        return None

    def choose(self, text):
        t = str(text).lower().strip()
        action = classify_action(text)
        if action.kind == "request":
            return action.candidate()
        if is_clock_query(t):
            return 'time_now', {}
        word_expression = self._word_arithmetic(t)
        if word_expression:
            return 'calculate', {'expression': word_expression}
        digits = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫−', '01234567890123456789.-')
        arithmetic = t.translate(digits)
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
