import re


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
        if any(x in t for x in ('اسکرین شات','اسکرین‌شات','screenshot')):
            return 'screenshot', {}
        if any(x in t for x in ('ماشین حساب رو باز','ماشین حساب را باز','open calculator')):
            return 'open_application', {'name':'calculator'}
        if any(x in t for x in ('نوت پد رو باز','نوت پد را باز','open notepad')):
            return 'open_application', {'name':'notepad'}
        if any(x in t for x in ('وی اس کد رو باز','وی‌اس‌کد رو باز','open vscode','open vs code')):
            return 'open_application', {'name':'vscode'}
        if any(x in t for x in ('صدا رو کمتر','صدا را کمتر','volume down')):
            return 'set_volume', {'direction':'down','steps':2}
        if any(x in t for x in ('صدا رو بیشتر','صدا را بیشتر','volume up')):
            return 'set_volume', {'direction':'up','steps':2}
        if any(x in t for x in ('صدا رو قطع','صدا را قطع','mute')):
            return 'set_volume', {'direction':'mute','steps':1}
        if any(x in t for x in ('باتری چقدره','وضعیت باتری','battery')):
            return 'get_battery', {}
        m=re.search(r'(?:create|make) (?:a )?(?:test )?folder(?: named)?[ :]+([\w.-]+)',t)
        if m:return 'create_folder', {'path':m.group(1)}
        return None, {}
