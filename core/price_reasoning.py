"""Explicit Persian price, proportion, percent and purchase-budget frames.

This is a pure algebra component of quantity_reasoning, not an independent
dialogue route. All inputs and monetary units must be stated by the user.
No current prices, exchange rates, transactions or financial advice.
"""
from fractions import Fraction
import re
from core.persian_numbers import NUMBER, parse_quantity_integer

# Preserve grouped digits and decimal precision. Persian cardinal words
# use the same strict parser as existing count/time arithmetic.
NUM = r"(?:[0-9]{1,3}(?:[,٬][0-9]{3}){1,3}(?:[.٫][0-9]{1,4})?|[0-9]{1,12}(?:[.٫][0-9]{1,4})?|" + NUMBER + r")"
MONEY = rf"{NUM}(?: (?:هزار|میلیون))?"
CURRENCY = r"(?:تومان|تومن|ریال|دلار|یورو)"
ITEM = r"[آ-ی]+(?: [آ-ی]+){0,3}"
UNIT = r"(?:کیلوگرم|کیلو|گرم|لیتر|متر|عدد|جلد|بسته)"
SEP = r"(?:\s*[,،؛;.؟?]\s*| و )"
COP = r"(?:است|هست|می شود|می شه|میشه)"
ASK = r"(?:چقدر|چند(?: تومان| ریال| دلار| یورو| تومن)?)(?: (?:می شود|می شه|میشه|است|هست|خواهد شد|خواهد بود))?"
PCT = rf"({NUM})\s*(?:درصد|[%٪])"
# An explicit price subject or a singular nominal phrase binds the item to
# the amount. Colloquial copulas attach to the currency, not to arbitrary words.
PRICE = rf"(?:(?:قیمت|بهای) (?:(?:یک|یه) )?|(?:یک|یه) )({ITEM}) ({MONEY}) ({CURRENCY})(?:ه| {COP})?"
# Capture action only with an explicit percentage direction, never assume
# an unspecified percentage is a discount.
IF = r"(?:اگر|اگه)"
BECOME = r"(?:شود|بشود|بشه|شه)"
CHEAPER = r"(?:ارزان|ارزون) ?تر"
DEARER = r"(?:گران|گرون) ?تر"
DISCOUNT = rf"(?:با {PCT} تخفیف|{IF} {PCT} تخفیف (?:بخورد|بگیرد|داشته باشد)|{IF} تخفیف {PCT} باشد|{IF} {PCT} {CHEAPER} {BECOME}|{PCT} {CHEAPER} شده)"
INCREASE = rf"(?:با {PCT} افزایش(?: قیمت)?|{IF} {PCT} (?:گران شود|افزایش یابد|بیشتر شود|{DEARER} {BECOME})|{PCT} {DEARER} شده)"
# All forms ask for the final price, not the amount of discount or a
# command to buy. The existing currency consistency check sees explicit units.
PRICE_ASK = rf"(?:{ASK}|چنده|چقدره|(?:چقدر|چند(?: {CURRENCY})?) (?:باید بدم|باید بدهم|می ?دم|می ?دهم|در ?میاد|در ?می آید))"
END_PRICE = rf"(?:قیمت(?: نهایی| جدید)? |قیمتش )?{PRICE_ASK}"
PRICE_CHANGE = re.compile(rf"{PRICE}(?:{SEP}| )({DISCOUNT}|{INCREASE})[،,]? {END_PRICE}")
PCT_SHARE = re.compile(rf"{PCT} (?:از|ِ) ({MONEY})(?: ({CURRENCY}))? {ASK}")
EACH = re.compile(rf"(?:قیمت )?هر ({ITEM}) ({MONEY}) ({CURRENCY})(?: {COP})?{SEP}({NUM}) ({ITEM})(?: (?:بخرم|بخریم|بخرد))? {ASK}")
PROPORTION = re.compile(rf"({NUM}) ({UNIT}) ({ITEM}) ({MONEY}) ({CURRENCY})(?: {COP})?{SEP}({NUM}) ({UNIT})(?: ({ITEM}))? {ASK}")
BUDGET = re.compile(rf"({MONEY}) ({CURRENCY}) (?:پول )?دارم{SEP}({NUM}) ({ITEM}) (?:هر کدام|هرکدام|دانه ای|هر عدد) ({MONEY}) ({CURRENCY}) (?:می خرم|میخرم|بخرم|خریدم){SEP}(?:حالا |پس )?چقدر(?: پول)? (?:باقی می ماند|باقی می مونه|می ماند|می مونه|میماند|میمونه|باقی می ماند|مانده(?: است)?)")
FOLLOW_PERCENT = re.compile(rf"({DISCOUNT}|{INCREASE})[،,]? {END_PRICE}")
FOLLOW_COUNT = re.compile(rf"اگر ({NUM}) (?:تا )?({ITEM}) (?:بخرم|بخریم|بخرد)[،,]? {ASK}")
FOLLOW_UNIT = re.compile(rf"اگر ({NUM}) ({UNIT})(?: ({ITEM}))? (?:بخرم|بخریم|بخرد)[،,]? {ASK}")

MAX = 10**12


def numeric(text, money=False):
    if not text: return None
    scale=1
    if money:
        for suffix,factor in ((" هزار",1000),(" میلیون",1000000)):
            if text.endswith(suffix):
                text=text[:-len(suffix)];scale=factor;break
    if re.fullmatch(r"[0-9]{1,3}(?:[,٬][0-9]{3}){1,3}(?:[.٫][0-9]{1,4})?|[0-9]{1,12}(?:[.٫][0-9]{1,4})?",text):
        value=Fraction(text.replace(",","").replace("٬","").replace("٫","."))
    else:
        parsed=parse_quantity_integer(text)
        if parsed is None: return None
        value=Fraction(parsed)
    value*=scale
    return value if 0<=value<=MAX else None


def fmt(n):
    """Exact terminating decimal, otherwise a reduced rational."""
    n=Fraction(n)
    if n.denominator==1: return str(n.numerator)
    d=n.denominator
    for prime in (2,5):
        while d%prime==0: d//=prime
    if d!=1: return f"{n.numerator}/{n.denominator}"
    sign="-" if n<0 else "";n=abs(n)
    whole,rem=divmod(n.numerator,n.denominator);digits=[]
    while rem:
        digit,rem=divmod(rem*10,n.denominator);digits.append(str(digit))
    return sign+str(whole)+"."+"".join(digits)


def currency(s):
    return "تومان" if s=="تومن" else s


def item(s):
    if not s: return ""
    # Explicit classifiers/marked plural only; no guessed stem or synonym.
    return re.sub(r" ها(?:ی)?$","",re.sub(r"^(?:تا|عدد|جلد) ","",s)).strip()


def unit(s):
    return "کیلوگرم" if s=="کیلو" else s


def _valid_item(s):
    from core.persian_numbers import NUMBER_TOKEN
    return bool(isinstance(s,str) and re.fullmatch(ITEM,s) and not NUMBER_TOKEN.search(s)
                and not re.search(r"(?<!\w)(?:کن|بده|بگیر|حذف|نصب|باز|ارسال|و|یا|از|به|اگر|درصد)(?!\w)",s))


def _state(kind,name,cur,**values):
    return dict(kind="price",mode=kind,item=name,currency=currency(cur),**{k:str(v) if isinstance(v,Fraction) else v for k,v in values.items()})


def _read(st,key):
    s=st.get(key)
    if not isinstance(s,str) or not re.fullmatch(r"[0-9]{1,20}(?:/[1-9][0-9]{0,12})?",s): return None
    v=Fraction(s)
    return v if 0<=v<=MAX else None


def result(st):
    from core.quantity_reasoning import QuantityResult, _unknown
    if not isinstance(st,dict) or st.get("kind")!="price": return _unknown("زمینهٔ محاسبه قیمت معتبر نیست.")
    mode=st.get("mode");name=st.get("item");cur=st.get("currency")
    if cur not in {"تومان","ریال","دلار","یورو",None} or (mode!="share" and (not _valid_item(name) or cur is None)):
        return _unknown("نام کالا یا واحد پول مشخص نیست.")
    if mode in {"discount","increase","share"}:
        base,p=_read(st,"base"),_read(st,"percent")
        if base is None or p is None or p>10000 or (mode=="discount" and p>100):
            return _unknown("مبلغ یا درصد معتبر نیست؛ تخفیف نباید بیشتر از ۱۰۰ درصد باشد.")
        change=base*p/100
        final=base-change if mode=="discount" else base+change if mode=="increase" else change
        # Independently check the percentage relation and final balance.
        if change*100!=base*p or (mode=="discount" and final+change!=base) or (mode=="increase" and final-change!=base):
            return _unknown("کنترل مستقل محاسبه موفق نبود.")
        suffix=" "+cur if cur else ""
        if mode=="share":
            answer=f"{fmt(p)} درصد از {fmt(base)} برابر {fmt(final)}{suffix} است.\nمحاسبه: {fmt(base)} × {fmt(p)} ÷ 100 = {fmt(final)}"
        else:
            label="تخفیف" if mode=="discount" else "افزایش"
            op="−" if mode=="discount" else "+"
            answer=f"با {fmt(p)} درصد {label} نسبت به قیمت اولیهٔ {name}، قیمت جدید {fmt(final)}{suffix} است.\nمقدار {label}: {fmt(base)} × {fmt(p)} ÷ 100 = {fmt(change)}{suffix}\nقیمت نهایی: {fmt(base)} {op} {fmt(change)} = {fmt(final)}{suffix}"
    elif mode in {"unit","budget"}:
        cost,q,target=_read(st,"cost"),_read(st,"quantity"),_read(st,"target")
        units=st.get("unit","")
        if cost is None or q is None or target is None or q<=0 or (units and units not in {"کیلوگرم","گرم","لیتر","متر","عدد","جلد","بسته"}):
            return _unknown("مقدار پایه باید مثبت باشد و واحدها مشخص باشند.")
        if not units and (q.denominator!=1 or target.denominator!=1):
            return _unknown("تعداد کالای شمارشی باید عدد صحیح باشد.")
        total=cost*target/q
        if total*q!=cost*target: return _unknown("کنترل مستقل تناسب موفق نبود.")
        expression=f"{fmt(cost)} × {fmt(target)} ÷ {fmt(q)} = {fmt(total)}"
        if mode=="unit":
            final=total
            answer=f"با همان نرخ، قیمت {fmt(target)} {units+' ' if units else ''}{name} برابر {fmt(final)} {cur} است.\nمحاسبه تناسب: {expression} {cur}"
        else:
            budget=_read(st,"budget")
            if budget is None: return _unknown("بودجه مشخص نیست.")
            final=budget-total
            if final+total!=budget: return _unknown("کنترل مستقل بودجه موفق نبود.")
            balance=f"{fmt(final)} {cur} باقی می‌ماند" if final>=0 else f"{fmt(-final)} {cur} کمبود داری"
            answer=f"هزینهٔ خرید {fmt(target)} {name}: {fmt(total)} {cur}.\n{balance}.\nمحاسبه هزینه: {expression}\nبودجه − هزینه: {fmt(budget)} − {fmt(total)} = {fmt(final)} {cur}"
    else: return _unknown("نوع محاسبه قیمت معتبر نیست.")
    if abs(final)>MAX*MAX: return _unknown("نتیجه بیرون از محدودهٔ محاسبه است.")
    return QuantityResult("SOLVED",answer,st,{"kind":"price","item":name or "درصد","result":fmt(final),"currency":cur,"mode":mode})


def _change(text):
    d=re.fullmatch(DISCOUNT,text)
    if d: return "discount",numeric(next(x for x in d.groups() if x is not None))
    inc=re.fullmatch(INCREASE,text)
    if inc: return "increase",numeric(next(x for x in inc.groups() if x is not None))
    return None,None


def reason_price(text,prior=None):
    from core.quantity_reasoning import _unknown
    def solve(st):
        requested = re.search(rf"(?<!\w)چند ({CURRENCY})(?!\w)",text)
        if requested and currency(requested[1]) != st.get("currency"):
            return _unknown("واحد پول مورد پرسش با دادهٔ قیمت یکسان نیست؛ نرخ تبدیل مشخص نشده است.")
        return result(st)
    # No loose extraction: every input clause and question must match.
    m=PRICE_CHANGE.fullmatch(text)
    if m:
        name,base,cur,change=m.group(1,2,3,4)
        mode,p=_change(change);base=numeric(base,True)
        if base is None or p is None:return _unknown("مبلغ یا درصد معتبر نیست.")
        return solve(_state(mode,item(name),cur,base=base,percent=p))
    m=PCT_SHARE.fullmatch(text)
    if m:
        p,base=numeric(m[1]),numeric(m[2],True)
        if p is None or base is None:return _unknown("عدد یا درصد معتبر نیست.")
        return solve(_state("share","درصد",m[3],base=base,percent=p))
    m=BUDGET.fullmatch(text)
    if m:
        budget,cur,n,name,cost,curr=m.groups()
        if currency(cur)!=currency(curr): return _unknown("واحد پول بودجه و قیمت یکسان نیست؛ نرخ تبدیل مشخص نشده است.")
        b,t,c=numeric(budget,True),numeric(n),numeric(cost,True)
        if None in (b,t,c): return _unknown("مقدار بودجه، تعداد یا قیمت معتبر نیست.")
        return solve(_state("budget",item(name),cur,cost=c,quantity=Fraction(1),target=t,budget=b,unit=""))
    m=EACH.fullmatch(text)
    if m:
        name,cost,cur,n,target=m.groups()
        if item(name)!=item(target):return _unknown("کالاهای قیمت‌گذاری‌شده و مورد پرسش یکسان نیستند.")
        c,t=numeric(cost,True),numeric(n)
        if None in (c,t):return _unknown("تعداد یا قیمت معتبر نیست.")
        return solve(_state("unit",item(name),cur,cost=c,quantity=Fraction(1),target=t,unit=""))
    m=PROPORTION.fullmatch(text)
    if m:
        q,u,name,cost,cur,t,v,target=m.groups()
        if unit(u)!=unit(v) or (target and item(name)!=item(target)):
            return _unknown("کالا و واحد اندازه‌گیری باید یکسان باشند؛ تبدیل واحد را حدس نمی‌زنم.")
        q,c,t=numeric(q),numeric(cost,True),numeric(t)
        if None in (q,c,t):return _unknown("مقدار یا قیمت معتبر نیست.")
        return solve(_state("unit",item(name),cur,cost=c,quantity=q,target=t,unit=unit(u)))
    m=FOLLOW_PERCENT.fullmatch(text)
    if m:
        if not isinstance(prior,dict) or prior.get("kind")!="price" or prior.get("mode") not in {"discount","increase"}:
            return _unknown("برای محاسبهٔ درصد، قیمت اولیه و واحد پول را مشخص کن.")
        mode,p=_change(m[1]);base=_read(prior,"base")
        if p is None or base is None:return _unknown("زمینه یا درصد معتبر نیست.")
        return solve(_state(mode,prior.get("item"),prior.get("currency"),base=base,percent=p))
    if isinstance(prior,dict) and prior.get("kind")=="price" and prior.get("mode") in {"unit","budget"}:
        m=FOLLOW_UNIT.fullmatch(text) if prior.get("unit") else FOLLOW_COUNT.fullmatch(text)
        if m:
            if prior.get("unit"):
                if unit(m[2])!=prior["unit"] or (m[3] and item(m[3])!=prior.get("item")):
                    return _unknown("واحد یا کالا با مسئلهٔ قبلی یکسان نیست.")
            elif item(m[2])!=prior.get("item"):
                return _unknown("قیمت این کالا در مسئلهٔ قبلی مشخص نشده است.")
            t=numeric(m[1])
            if t is None: return _unknown("مقدار جدید معتبر نیست.")
            st=dict(prior,target=str(t))
            return solve(st)
    return None
