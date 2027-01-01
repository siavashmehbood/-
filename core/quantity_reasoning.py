"""Bounded grounded integer quantities and sequential time budgets.

Parse explicit Persian clauses into typed quantities and signed events, check
unit/owner consistency and verify the resulting arithmetic. This is a local
reasoning capability, not a general natural-language maths model or personal
fact store. No external actions or learning approvals are performed.
"""
from dataclasses import dataclass
import re
from core.constraint_planning import verify_schedule, recognizes as recognizes_schedule

from core.persian_numbers import DIGITS, NUMBER, NUMBER_TOKEN, MAX_QUANTITY, parse_quantity_integer as number

MAX_EVENTS = 12
LABEL = r'[آ-ی]+(?:[ -][آ-ی]+){0,3}'

# Exact event frames: sign, grammatical owner (first/third person), and tense.
# Generic objects don't need a dictionary. Ambiguous transfers have no frame.
OPERATIONS = {
    'خریدم': (1,'first'), 'گرفتم': (1,'first'), 'هدیه گرفتم': (1,'first'),
    'قرض گرفتم': (1,'first'), 'اضافه کردم': (1,'first'), 'پیدا کردم': (1,'first'),
    'فروختم': (-1,'first'), 'دادم': (-1,'first'), 'قرض دادم': (-1,'first'),
    'هدیه دادم': (-1,'first'), 'بخشیدم': (-1,'first'), 'گم کردم': (-1,'first'),
    'مصرف کردم': (-1,'first'), 'خرج کردم': (-1,'first'), 'خوردم': (-1,'first'),
    'خرید': (1,'third'), 'گرفت': (1,'third'), 'قرض گرفت': (1,'third'),
    'هدیه گرفت': (1,'third'), 'اضافه کرد': (1,'third'), 'پیدا کرد': (1,'third'),
    'فروخت': (-1,'third'), 'داد': (-1,'third'), 'قرض داد': (-1,'third'),
    'هدیه داد': (-1,'third'), 'بخشید': (-1,'third'), 'گم کرد': (-1,'third'),
    'مصرف کرد': (-1,'third'), 'خرج کرد': (-1,'third'), 'خورد': (-1,'third'),
    'بخرم': (1,'first'), 'بگیرم': (1,'first'), 'قرض بگیرم': (1,'first'),
    'اضافه کنم': (1,'first'), 'بفروشم': (-1,'first'), 'بدم': (-1,'first'),
    'بدهم': (-1,'first'), 'قرض بدم': (-1,'first'), 'قرض بدهم': (-1,'first'),
    'ببخشم': (-1,'first'), 'مصرف کنم': (-1,'first'), 'بخورم': (-1,'first'),
    'بخرد': (1,'third'), 'بگیرد': (1,'third'), 'بفروشد': (-1,'third'),
    'بدهد': (-1,'third'), 'قرض بدهد': (-1,'third'), 'اضافه کند': (1,'third'),
}
# Parse the verb from the end first, using longest exact phrase. Then find the
# first full number phrase: a greedy owner or object pattern must never eat
# part of «بیست و پنج» or the «قرض» in «قرض دادم».


def _frame(clause, verbs):
    endings=sorted(verbs,key=len,reverse=True)
    verb=next((v for v in endings if clause.endswith(' '+v)),None)
    if verb is None: return None
    body=clause[:-(len(verb)+1)].strip()
    m=NUMBER_TOKEN.search(body)
    if not m: return None
    owner=body[:m.start()].strip(); item=body[m.end():].strip()
    if owner and (not re.fullmatch(LABEL,owner) or NUMBER_TOKEN.search(owner)): return None
    if item and (not re.fullmatch(LABEL,item) or NUMBER_TOKEN.search(item)): return None
    return {'owner':owner,'n':m[0],'item':item,'verb':verb}


QUESTION = re.compile(r'^(?:الان |حالا |پس |در نتیجه )?چند(?:\s+(?P<item>.*?))?\s+(?P<verb>برام مونده|برای من مانده|مونده|باقی مونده|دارم|دارد|مانده(?: است)?|باقی مانده(?: است)?|باقی می ماند|باقی می مونه|می ماند|میماند|می مونه|میمونه|می شود|می شه|میشه|خواهد داشت|خواهم داشت|است)$')

@dataclass(frozen=True)
class QuantityResult:
    status: str
    answer: str
    state: dict | None = None
    proof: dict | None = None


def normalize(text):
    text = str(text or '').translate(DIGITS).replace('ي','ی').replace('ك','ک').replace('\u200c',' ')
    return re.sub(r'\s+', ' ', text).strip().rstrip('؟?!.').strip().replace('چه قدر','چقدر')


def label(text):
    text = re.sub(r'^(?:تا|عدد|جلد|دانه|قطعه|شاخه)(?:\s+|$)', '', str(text or '').strip())
    text = re.sub(r'(?:^|\s+)(?:دیگه|دیگر|اضافی)$','',text).strip()
    if text in ('از آن ها','از آنها','از این ها','از اینها','ازشون','ازشان'): return ''
    return re.sub(r'\s+ها(?:ی)?$', '', text).strip() if text else ''


def _unknown(reason):
    return QuantityResult('CLARIFY', 'UNKNOWN: '+reason)


def _pieces(text):
    # Only split conjunctions after a completed event, never inside «بیست و پنج».
    verbs = '|'.join(map(re.escape,sorted((*OPERATIONS,'دارم','داشتم','دارد','داشت'),key=len,reverse=True)))
    text = re.sub(rf'({verbs})\s+و\s+',r'\1 ؛ ',text)
    # A relative clause after an explicit initial possession introduces the
    # first event, independently of conjunctions within cardinal numbers.
    text = re.sub(r'(دارم|داشتم|دارد|داشت)\s+که\s+', r'\1 ؛ ', text, count=1)
    return [s.strip() for s in re.split(r'[،,؛;.]',text) if s.strip()]


# Only temporal adjuncts at the start of a possession clause are removed;
# they are never interpreted as an owner or removed from arbitrary labels.
INITIAL_TIME = re.compile(r"^(?:دیروز|امروز|صبح|دیشب|امشب|پریروز) ")
# Colloquial partitive refers to the already bound object, not an inferred
# new object. Optional source is allowed only for a receiving verb.
PARTITIVE = re.compile(r"(?:تاشو|تاش رو|تاش را|تای دیگه|تای دیگر|تا ازشون|تا ازشان)")
SOURCE = re.compile(r"(?P<object>.*?) +از (?P<source>دوستم|دوست من|برادرم|خواهرم|مادرم|پدرم|همکارم)$")

def _event_label(raw, verb):
    raw = raw.strip()
    source = SOURCE.fullmatch(raw)
    if source and verb in ("گرفتم", "هدیه گرفتم", "قرض گرفتم", "بگیرم", "قرض بگیرم"):
        raw = source["object"].strip()
    if PARTITIVE.fullmatch(raw):
        return ""
    return label(raw)


def _query_owner(owner,verb):
    first = verb in ('دارم','داشتم') or OPERATIONS.get(verb,(0,''))[1]=='first'
    if first:
        return 'من' if not owner or owner=='من' else None
    return owner or None


def _count_answer(state):
    n=state.get('balance'); item=state.get('item'); steps=state.get('steps'); owner=state.get('owner')
    if type(n) is not int or not isinstance(item,str) or not item or not isinstance(owner,str) or not owner or not isinstance(steps,list) or len(steps)>MAX_EVENTS+1: return _unknown('زمینه محاسبه معتبر نیست.')
    if not steps: return _unknown('مقدار آغازین یا تغییرات مشخص نیست.')
    # Independent invariant check: chronological balances and signed total.
    current = steps[0]
    if type(current) is not int or not 0 <= current <= MAX_QUANTITY: return _unknown('مقدار اولیه معتبر نیست.')
    for event in steps[1:]:
        if type(event) is not int: return _unknown('تغییر مقدار معتبر نیست.')
        current += event
        if current < 0 or current > MAX_QUANTITY: return _unknown('تعداد با داده های مسئله سازگار نیست؛ مقدارها را دوباره بررسی کن.')
    if current != n or sum(steps) != n: return _unknown('محاسبه با کنترل مستقل سازگار نبود.')
    expression = str(steps[0])+''.join(f' {"+" if x>=0 else "−"} {abs(x)}' for x in steps[1:])+f' = {n}'
    who = 'شما' if owner=='من' else owner
    prefix = 'در این حالت فرضی، ' if state.get('hypothetical') else ''
    answer = f'{prefix}{who} {n} {item} دارید.' if owner=='من' else f'{prefix}{who} {n} {item} دارد.'
    return QuantityResult('SOLVED',answer+'\nمحاسبه: '+expression,state,{'kind':'count','item':item,'steps':steps,'result':n})


def count_text(text, prior):
    q = re.search(r'(?<!\w)(?:(?:الان|حالا|پس|در نتیجه)\s+)?چند\s+',text)
    if not q: return None
    question = QUESTION.fullmatch(text[q.start():])
    if not question: return None
    parts = _pieces(text[:q.start()].strip(' ،؛.'))
    if not parts: return None
    conditional = parts[0].startswith('اگر ')
    if conditional: parts[0] = parts[0][len('اگر '):].strip()
    first = _frame(INITIAL_TIME.sub('', parts[0], count=1), ('دارم','داشتم','دارد','داشت'))
    if first:
        n = number(first['n']); item = label(first['item']); owner = _query_owner(first['owner'],first['verb'])
        if n is None or not item or not owner: return _unknown('مقدار اولیه، دارنده یا نوع شیء مشخص نیست.')
        steps = [n]; changes = parts[1:]
    elif conditional and _frame(parts[0], OPERATIONS):
        if not isinstance(prior,dict) or prior.get('kind')!='count': return _unknown('برای حالت فرضی ابتدا بگو چند تا از چه چیزی داریم.')
        owner, item = prior.get('owner'),prior.get('item')
        prior_steps=prior.get('steps')
        if not isinstance(prior_steps,list) or not prior_steps or any(type(x) is not int for x in prior_steps): return _unknown('زمینه محاسبه معتبر نیست.')
        steps=list(prior_steps); changes=parts
        if not owner or not item or not steps: return _unknown('زمینه محاسبه معتبر نیست.')
    else:
        return None
    if len(steps)+len(changes)>MAX_EVENTS+1: return _unknown('تعداد تغییرات بیشتر از محدوده محاسبه است.')
    qitem = label(question['item'])
    if qitem and qitem!=item: return _unknown(f'سؤال درباره «{qitem}» است اما داده ها درباره «{item}» هستند.')
    qverb = question['verb']
    if (qverb in ('دارم','خواهم داشت','برام مونده','برای من مانده') and owner!='من') or (qverb in ('دارد','خواهد داشت') and owner=='من'):
        return _unknown('دارنده مورد پرسش با دارنده مقدار اولیه یکسان نیست.')
    for part in changes:
        m = _frame(part, OPERATIONS)
        if not m: return _unknown(f'تغییر «{part}» را نتوانستم بدون حدس به مقدار تبدیل کنم.')
        amount = number(m['n']); sign, person = OPERATIONS[m['verb']]
        if amount is None: return _unknown('عدد تغییر معتبر نیست.')
        if (person=='first')!=(owner=='من') or m['owner'] and m['owner']!=owner:
            return _unknown('دارنده در تغییرات یکسان نیست.')
        if _event_label(m['item'], m['verb']) not in ('',item): return _unknown('نوع اشیا در تغییرها یکسان نیست؛ آن‌ها را جداگانه حساب می‌کنم اگر مقادیر اولیه را بگویی.')
        steps.append(sign*amount)
    if not steps or any(type(x) is not int for x in steps): return _unknown('زمینه محاسبه معتبر نیست.')
    state={'kind':'count','item':item,'owner':owner,'steps':steps,'balance':sum(steps),'hypothetical':conditional or bool(prior and prior.get('hypothetical') and not first)}
    return _count_answer(state)


TIME_UNIT = r'(?:ساعت|دقیقه)'
TIME_AMOUNT = rf'{NUMBER}\s*{TIME_UNIT}(?:\s+و\s+{NUMBER}\s*دقیقه|\s+و نیم)?'
AMOUNT_RE = re.compile(rf'(?<!\w){TIME_AMOUNT}(?!\w)')
TIME_PART = re.compile(rf'({NUMBER})\s*({TIME_UNIT})')
TIME_BUDGET = re.compile(rf'(?:\b(?:در|ظرف|حداکثر|فقط|مهلت|بودجه زمانی|بودجه|کل زمان|کل وقت)\s+(?P<a>{TIME_AMOUNT})|(?P<b>{TIME_AMOUNT})\s+(?:وقت|زمان)\s+(?:دارم|داریم|دارید))')
TIME_QUESTION = re.compile(r'(?:چقدر|چند\s+(?:دقیقه|ساعت))(?:\s+(?:وقت|زمان))?\s+(?:خالی|آزاد|اضافه|باقی|کم می|کمتر)')
TIME_ORDER = re.compile(r'^(?:اول|ابتدا)\s+(.+?)\s+(?:و\s+)?(?:بعد|سپس)\s+(.+?)(?:[،؛,.]|$)')


def minutes(text):
    total=0; parts=list(TIME_PART.finditer(text))
    if not parts: return None
    for p in parts:
        n=number(p[1]);
        if n is None: return None
        total += n*(60 if p[2]=='ساعت' else 1)
    if text.endswith(' و نیم'):
        if parts[-1][2]!='ساعت': return None
        total+=30
    return total if 0<total<=1440 else None


def _duration_label(text):
    text = re.sub(r'^[\s،؛,.]+|[\s،؛,.]+$','',text)
    text = re.sub(r'^(?:و |برای |کار |مدت )+', '', text)
    return text if re.fullmatch(LABEL,text) and not NUMBER_TOKEN.search(text) else ''


def time_text(text, prior):
    if re.search(r'(?:برنامه\s+زمانی|زمان بندی|زمانبندی)\s+(?:بده|بچین|کن)',text) and TIME_ORDER.match(text):
        if not isinstance(prior,dict) or prior.get('kind')!='time':
            return _unknown('مدت کارها و کل وقت را مشخص کن تا برنامه زمانی بدهم.')
        m=TIME_ORDER.match(text); tasks=prior.get('tasks',{}); order=[]
        if not isinstance(tasks,dict) or not tasks or any(not isinstance(k,str) or not k for k in tasks): return _unknown('زمینه زمانی معتبر نیست.')
        for phrase in (m[1],m[2]):
            found=[name for name in tasks if re.search(rf'(?<!\w){re.escape(name)}(?!\w)',phrase)]
            if len(found)!=1 or found[0] in order: return _unknown('ترتیب دو کار را دقیق‌تر مشخص کن.')
            order.append(found[0])
        order += [name for name in tasks if name not in order]
        return _time_answer(prior,order)
    question=TIME_QUESTION.search(text)
    if not question: return None
    m=TIME_BUDGET.search(text[:question.start()])
    if not m: return None
    budget=minutes(m['a'] or m['b'])
    if budget is None: return _unknown('کل وقت باید مثبت و حداکثر یک روز باشد.')
    body=text[m.end():question.start()]
    # Skip introductory scope after the budget only if it ends in a delimiter
    # before the first task amount. Never drop a numeric clause.
    first=AMOUNT_RE.search(body)
    if first is None: return _unknown('مدت هر کار را جداگانه بنویس.')
    cut=max(body.rfind(c,0,first.start()) for c in '.؛;،,')
    if cut>=0:
        preamble=body[:cut]
        if NUMBER_TOKEN.search(preamble): return _unknown('در بخش آغازین عدد اضافه‌ای وجود دارد؛ مدت کارها را جداگانه مشخص کن.')
        body=body[cut+1:]
    tasks={}; matches=list(AMOUNT_RE.finditer(body))
    predicate=r'(?:طول\s+می\s*(?:کشد|کشه)|زمان\s+می\s*(?:برد|بره)|است|هست|طول\s+دارد)'
    # Support either "درس 45 دقیقه، خرید 20 دقیقه" or
    # "45 دقیقه درس و 20 دقیقه خرید". Never silently mix conventions.
    postfix=bool(matches and not body[:matches[0].start()].strip(' .،,؛;'))
    previous=0
    for i,amount in enumerate(matches):
        if postfix:
            end=matches[i+1].start() if i+1<len(matches) else len(body)
            raw=body[amount.end():end].strip(' .،,؛;')
            raw=re.sub(r'\s+و$','',raw).strip(' .،,؛;')
            raw=re.sub(r'\s+'+predicate+r'$','',raw).strip()
        else:
            raw=body[previous:amount.start()]
        name=_duration_label(raw); duration=minutes(amount[0])
        if not name or duration is None or name in tasks: return _unknown('نام و مدت هر کار باید یک بار و بدون ابهام مشخص شود.')
        tasks[name]=duration; previous=amount.end()
    if not postfix:
        tail=body[previous:].strip(' .،,؛;')
        if tail and not re.fullmatch(predicate,tail):
            return _unknown('بخش پایانی مدت کارها روشن نیست؛ یک مدت برای هر کار بنویس.')
    if not 1<=len(tasks)<=MAX_EVENTS: return _unknown('تعداد کارها باید بین یک و دوازده باشد.')
    return _time_answer({'kind':'time','budget':budget,'tasks':tasks})


def _time_answer(state,order=None):
    budget=state.get('budget');tasks=state.get('tasks',{})
    if type(budget) is not int or not 1<=budget<=1440 or not isinstance(tasks,dict) or not tasks or any(type(v) is not int or not 1<=v<=1440 for v in tasks.values()): return _unknown('بودجه و مدت کارها معتبر نیست.')
    spent=sum(tasks.values());remaining=budget-spent
    expression=str(budget)+' − ('+' + '.join(map(str,tasks.values()))+') = '+str(remaining)
    answer=(f'با مدت‌های داده‌شده، {remaining} دقیقه وقت آزاد می‌ماند.' if remaining>=0 else f'با مدت‌های داده‌شده، {-remaining} دقیقه کمبود زمان داری.')
    answer+='\nمحاسبه بر حسب دقیقه: '+expression
    schedule=[]
    if order is not None:
        elapsed=0
        for name in order:
            schedule.append((name,1,elapsed,elapsed+tasks[name]));elapsed+=tasks[name]
        problem={'tasks':tasks,'workers':1,'dependencies':list(zip(order,order[1:]))}
        if elapsed!=spent or not verify_schedule(problem,schedule): return _unknown('برنامه با مدت‌ها و ترتیب خواسته شده سازگار نیست.')
        answer+='\nبرنامه پیشنهادی از شروع (دقیقه):\n'+'\n'.join(f'{name}: {start} تا {end}' for name,_,start,end in schedule)
    return QuantityResult('SOLVED',answer,state,{'kind':'time','budget':budget,'tasks':tasks,'result':remaining,'schedule':schedule})


def reason(text,prior=None):
    text=normalize(text)
    if len(text)>2000 or recognizes_schedule(text): return None
    from core.price_reasoning import reason_price, result as price_result
    if text in ('چرا','چطور حساب کردی','چجوری حساب کردی','محاسبه را توضیح بده') and isinstance(prior,dict):
        result = _count_answer(prior) if prior.get('kind')=='count' else _time_answer(prior) if prior.get('kind')=='time' else price_result(prior) if prior.get('kind')=='price' else None
        if result is not None and result.status=='SOLVED':
            explanation = ('از تعداد اولیه شروع کردم؛ خرید و دریافت را جمع، فروش و واگذاری را کم کردم.' if prior.get('kind')=='count' else 'همهٔ مدت‌ها را به دقیقه تبدیل کردم، مدت کارها را جمع کردم و از کل وقت کم کردم.' if prior.get('kind')=='time' else 'با داده‌های مسئله، درصد یا نرخ واحد را محاسبه کردم؛ قیمت واقعی بازار را حدس نزدم.')
            return QuantityResult(result.status, explanation+'\n'+result.answer, result.state, result.proof)
        return result
    return reason_price(text,prior) or time_text(text,prior) or count_text(text,prior)
