"""Shared, strict Persian cardinal parsing for local deterministic reasoning."""
import re

DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')
UNITS = dict(zip('صفر یک دو سه چهار پنج شش هفت هشت نه'.split(), range(10)))
TEENS = dict(zip('ده یازده دوازده سیزده چهارده پانزده شانزده هفده هجده نوزده'.split(), range(10,20)))
TENS = dict(zip('بیست سی چهل پنجاه شصت هفتاد هشتاد نود'.split(), range(20,100,10)))
HUNDREDS = {'صد': 100, 'یکصد': 100, **dict(zip('دویست سیصد چهارصد پانصد ششصد هفتصد هشتصد نهصد'.split(), range(200,1000,100)))}
NUMBERS = {**UNITS, **TEENS, **TENS, **HUNDREDS}
WORD = '(?:' + '|'.join(sorted(NUMBERS, key=len, reverse=True)) + ')'
NUMBER = rf'(?:\d{{1,7}}|{WORD}(?:\s+و\s+{WORD}){{0,2}})'
NUMBER_TOKEN = re.compile(rf'(?<!\w){NUMBER}(?!\w)')
MAX_QUANTITY = 1_000_000


def parse_word_number(text):
    parts = text.split(' و ')
    if any(p not in NUMBERS for p in parts): return None
    values = [NUMBERS[p] for p in parts]
    # Reject malformed additive number phrases such as «سه و دو» (not 5).
    ranks = [3 if x>=100 else 2 if x>=20 else 1 for x in values]
    if any(a <= b for a,b in zip(ranks,ranks[1:])) or (len(values)>1 and values[-1]==0): return None
    if len(values)>1 and any(x in (TEENS.values()) for x in values[1:]) and values[-2]<100: return None
    return sum(values)


def parse_quantity_integer(text):
    if re.fullmatch(r'\d{1,7}',text):
        n = int(text)
        return n if n <= MAX_QUANTITY else None
    return parse_word_number(text)

def _expression_operand(token):
    from core.persian_text import normalize_prose
    token = normalize_prose(token,joiners="space").translate(DIGITS).replace("٫",".").replace("−","-")
    if re.fullmatch(r'[-+]?[0-9]+(?:\.[0-9]+)?', token):
        sign = token[0] if token[0] in '+-' else ''
        whole, dot, fraction = token[len(sign):].partition('.')
        return sign+(whole.lstrip('0') or '0')+dot+fraction
    return parse_word_number(token)



def parse_word_expression(text):
    """Closed single-operation grammar: expression text only, no execution."""
    from core.persian_text import normalize_prose
    op_patterns = (
        ('به توان', '**'), ('ضربدر', '*'), ('ضرب در', '*'),
        ('تقسیم بر', '/'), ('به علاوه', '+'), ('بعلاوه', '+'), ('منهای', '-'),
    )
    # Full expressions only. Keep decimal marks; remove only bounded
    # request suffixes, not punctuation/syllables inside numbers.
    clean = normalize_prose(text,joiners="space").lower().rstrip("؟?!،").strip()
    if re.search(r"[آ-ی]\.$",clean):clean=clean[:-1]
    clean = re.sub(r"^(?:فقط جواب بده)[،,]? +","",clean)
    clean = re.sub(r"(?:[؟?!.،,]+ *| +)فقط جواب بده$","",clean).rstrip("؟?!،").strip()
    clean = re.sub(r"(?:[،,]? +)(?:چند(?: میشه| می شه| می شود| میشود| است| هست)?|چنده)$","",clean)
    for marker, op in op_patterns:
        pieces=re.split(r"(?<!\w)"+re.escape(marker)+r"(?!\w)",clean)
        if len(pieces)!=2:continue
        a,b=(_expression_operand(x) for x in pieces)
        if a is not None and b is not None:
            return f'{a}{op}{b}'
    return None
