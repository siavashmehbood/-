"""Bounded descriptive-statistics reasoning on explicitly supplied numbers.

Exact Fraction arithmetic, independent identities/standard-library cross
checks, no eval, external reads or learned facts. A single scoped dataset can
be used for an explicit follow-up or clarification, never inferred from history.
"""
from dataclasses import dataclass
from fractions import Fraction
from math import isqrt
import re
import statistics

from core.answer_provenance import normalize
from core.persian_text import ambiguous_action_text, hidden_numeric_boundary

KEY="statistics_context"
METRICS=("میانگین","میانه","دامنه تغییرات","واریانس","واریانس نمونه","واریانس جامعه",
         "انحراف معیار","انحراف معیار نمونه","انحراف معیار جامعه")
KNOWN=tuple(sorted(METRICS,key=len,reverse=True))
PAT="(?:"+"|".join(map(re.escape,KNOWN))+")"
NUM=r"[+-]?[0-9]{1,7}(?:[.٫][0-9]{1,4})?"
LIST=rf"{NUM}(?:\s*(?:،|,)\s*{NUM}){{0,39}}"
END=r"(?:\s+(?:را|رو))?\s+(?:حساب کن|محاسبه کن|به دست بیار|چقدر است|چقدره|چنده|چند است|چند می شود|چند میشه|چیست|چیه)"
PREFIX=r"(?:(?:لطفا|لطفاً) )?"
DATA=r"(?:داده های|داده ها|داده|اعداد|مقادیر)"
MANY=rf"{PAT}(?: و {PAT}){{0,4}}"
WEIGHTED=re.compile(rf"{PREFIX}میانگین وزنی (?:مقادیر|داده های) ({LIST}) با وزن های ({LIST}){END}")
METRIC_FIRST=re.compile(rf"{PREFIX}({MANY}) {DATA}(?:\s*:)? ({LIST}){END}")
DATA_FIRST=re.compile(rf"{PREFIX}{DATA}(?:\s*:)? ({LIST})[،؛]?\s+({MANY}){END}")


def recognition_view(raw):
    s=normalize(raw).replace("−","-").strip(" ؟?!.،")
    return (s.replace("واریانس نمونه و جامعه","واریانس نمونه و واریانس جامعه")
            .replace("واریانس جامعه و نمونه","واریانس جامعه و واریانس نمونه")
            .replace("انحراف معیار نمونه و جامعه","انحراف معیار نمونه و انحراف معیار جامعه")
            .replace("انحراف معیار جامعه و نمونه","انحراف معیار جامعه و انحراف معیار نمونه"))


def recognizes_request(raw):
    if ambiguous_action_text(raw) or hidden_numeric_boundary(raw):return False
    s=recognition_view(raw)
    return bool(WEIGHTED.fullmatch(s) or METRIC_FIRST.fullmatch(s) or DATA_FIRST.fullmatch(s))



@dataclass(frozen=True)
class StatisticsReply:
    answer:str
    status:str
    state:dict|None=None
    evidence:tuple=()


def numeric_list_spans(text):
    # Only lists following explicit data/weight labels. No ordinary comma
    # or conjunction is shielded merely because a number appears nearby.
    literal=r"[+−-]?\d{1,7}(?:[.٫]\d{1,4})?"
    pattern=rf"(?:داده(?:[‌ ]های|[‌ ]ها)?|اعداد|مقادیر|وزن[‌ ]های)\s*:?\s*(?P<values>{literal}(?:\s*[،,]\s*{literal}){{1,39}})"
    return [(m.start("values"),m.end("values")) for m in re.finditer(pattern,str(text or ""))]


def fmt(x):
    x=Fraction(x)
    return str(x.numerator) if x.denominator==1 else f"{x.numerator}/{x.denominator}"


def _numbers(raw):
    # ASCII thousands groups without whitespace are ambiguous. Persian comma
    # or comma-space is explicit; group separators inside numbers are refused.
    if re.search(r"[0-9],[0-9]{3}(?![0-9])",raw):
        raise ValueError("برای جداکردن داده‌ها از «،» یا ویرگول و فاصله استفاده کن؛ جداکننده هزارگان مبهم است.")
    if not re.fullmatch(LIST,raw):
        raise ValueError("۱ تا ۴۰ عدد صحیح یا اعشاری با جداکنندهٔ «،» لازم است.")
    values=[Fraction(s.strip().replace("٫",".")) for s in re.split(r"[،,]",raw)]
    if any(abs(x)>1_000_000 for x in values):raise ValueError("مقدار باید بین منفی و مثبت یک میلیون باشد.")
    return values


def _metrics(raw):
    raw=raw.replace("واریانس نمونه و جامعه","واریانس نمونه و واریانس جامعه").replace("واریانس جامعه و نمونه","واریانس جامعه و واریانس نمونه")
    raw=raw.replace("انحراف معیار نمونه و جامعه","انحراف معیار نمونه و انحراف معیار جامعه")
    raw=raw.replace("انحراف معیار جامعه و نمونه","انحراف معیار جامعه و انحراف معیار نمونه")
    items=raw.split(" و ")
    if not 1<=len(items)<=5 or len(set(items))!=len(items) or any(x not in METRICS for x in items):
        raise ValueError("شاخص‌های آماری را به شکل روشن و بدون تکرار مشخص کن.")
    return items


def _state(values,metrics,weights=None):
    return {"values":[fmt(x) for x in values],"metrics":list(metrics),
            "weights":None if weights is None else [fmt(x) for x in weights]}


def _load(prior):
    if not isinstance(prior,dict) or set(prior)!={"values","metrics","weights"}:return None
    try:
        metrics=prior["metrics"]
        if not isinstance(metrics,list) or not 1<=len(metrics)<=5 or len(set(metrics))!=len(metrics):return None
        if any(m not in METRICS+("میانگین وزنی",) for m in metrics):return None
        def checked(raw):
            if not isinstance(raw,list) or not 1<=len(raw)<=40 or not all(isinstance(v,str) and re.fullmatch(r"-?[0-9]{1,12}(?:/[1-9][0-9]{0,4})?",v) for v in raw):
                raise ValueError("invalid dataset")
            vals=[Fraction(v) for v in raw]
            if any(abs(v)>1_000_000 for v in vals) or any(fmt(x)!=s or 10000%x.denominator for x,s in zip(vals,raw)):raise ValueError("invalid value")
            return vals
        values=checked(prior["values"]);weights=None if prior["weights"] is None else checked(prior["weights"])
        if weights is not None and (len(weights)!=len(values) or any(w<0 for w in weights) or not sum(weights)):return None
        if (weights is not None)!=(metrics==["میانگین وزنی"]):return None
        return values,metrics,weights
    except (ValueError,TypeError,ZeroDivisionError):return None


def _sqrt(v):
    """Exact radical or round to 4 places with integer comparisons."""
    a,b=isqrt(v.numerator),isqrt(v.denominator)
    if a*a==v.numerator and b*b==v.denominator:
        return fmt(Fraction(a,b))
    scale=10000
    floor=isqrt((v.numerator*scale*scale)//v.denominator)
    rounded=floor+int(4*v.numerator*scale*scale >= (2*floor+1)**2*v.denominator)
    lo=max(Fraction(0),Fraction(2*rounded-1,2*scale))
    hi=Fraction(2*rounded+1,2*scale)
    if not lo*lo<=v<hi*hi:raise ArithmeticError("unverified root rounding")
    return f"√({fmt(v)}) ≈ {rounded//scale}.{rounded%scale:04d}"


def solve(values,metrics,weights=None):
    if not values or len(values)>40:raise ValueError("داده کافی نیست.")
    if weights is not None and (len(weights)!=len(values) or any(w<0 for w in weights) or sum(weights)==0):
        raise ValueError("تعداد وزن‌ها و مقادیر باید برابر، وزن‌ها نامنفی و مجموع آن‌ها مثبت باشد.")
    if any(m.endswith("نمونه") for m in metrics) and len(values)<2:
        raise ValueError("برای واریانس یا انحراف معیار نمونه دست‌کم دو مشاهده لازم است.")
    n=len(values);total=sum(values);mean=total/n
    ordered=sorted(values)
    med=(ordered[(n-1)//2]+ordered[n//2])/2
    ss=sum((x-mean)**2 for x in values)
    independent=sum(x*x for x in values)-total*total/n
    # Reject an inconsistent calculation; standard library receives exact
    # Fractions, not rounded floats.
    if (mean!=statistics.mean(values) or med!=statistics.median(values)
            or ss!=independent or ss<0 or ss/n!=statistics.pvariance(values)
            or (n>1 and ss/(n-1)!=statistics.variance(values))):
        raise ArithmeticError("statistics verification failed")
    lines=["داده‌ها: "+ "، ".join(fmt(x) for x in values),f"تعداد داده‌ها = {n}"]
    results=[]
    if any(m in ("میانگین","واریانس نمونه","واریانس جامعه","انحراف معیار نمونه","انحراف معیار جامعه") for m in metrics):
        lines.append(f"جمع = {fmt(total)}؛ میانگین = {fmt(total)} ÷ {n} = {fmt(mean)}")
    if any(m.startswith(("واریانس ","انحراف معیار ")) for m in metrics):
        if n<=10:lines.append("مربع فاصله‌ها از میانگین: "+" + ".join(fmt((x-mean)**2) for x in values)+f" = {fmt(ss)}")
        else:lines.append(f"مجموع مربع فاصله‌ها از میانگین = {fmt(ss)}")
    for metric in metrics:
        if metric=="میانگین":
            result=fmt(mean)
        elif metric=="میانه":
            lines.append("داده‌های مرتب: "+"، ".join(fmt(x) for x in ordered))
            lines.append(f"دادهٔ وسط = {fmt(med)}" if n%2 else f"دو دادهٔ وسط: {fmt(ordered[n//2-1])} و {fmt(ordered[n//2])}؛ میانگین آن‌ها = {fmt(med)}")
            result=fmt(med)
        elif metric=="دامنه تغییرات":
            result=fmt(ordered[-1]-ordered[0])
            lines.append(f"بیشینه منهای کمینه: {fmt(ordered[-1])} − ({fmt(ordered[0])})")
        elif metric=="میانگین وزنی":
            numerator=sum(x*w for x,w in zip(values,weights));denominator=sum(weights)
            weighted=numerator/denominator
            if weighted!=sum(x*(w/denominator) for x,w in zip(values,weights)):
                raise ArithmeticError("unverified weighted mean")
            lines.append("حاصل‌ضرب داده‌ها در وزن‌ها: "+" + ".join(fmt(x*w) for x,w in zip(values,weights))+f" = {fmt(numerator)}")
            lines.append(f"مجموع وزن‌ها = {fmt(denominator)}")
            result=fmt(weighted)
        elif metric.startswith(("واریانس ","انحراف معیار ")):
            den=n-1 if metric.endswith("نمونه") else n
            variance=ss/den
            lines.append(f"مخرج برای {'نمونه n−1' if den==n-1 else 'جامعه n'} = {den}؛ واریانس = {fmt(ss)} ÷ {den} = {fmt(variance)}")
            result=_sqrt(variance) if metric.startswith("انحراف") else fmt(variance)
        else:raise ValueError("نوع واریانس/انحراف معیار باید مشخص شود.")
        lines.append(f"{metric} = {result}")
        results.append({"subject":"داده‌های آماری","predicate":metric,"object":result,
                        "source":"local_statistics_calculation","resolved":True})
    return "\n".join(lines),tuple(results)


def respond(text,prior=None):
    raw=str(text or "")
    if ambiguous_action_text(raw) or hidden_numeric_boundary(raw):
        if re.match(r"^(?:لطفا |لطفاً )?(?:میانگین|میانه|واریانس|انحراف معیار|دامنه تغییرات)",raw.strip()):
            return StatisticsReply("UNKNOWN: داده‌ها نشانه نامرئی یا چندخطی دارند؛ اعداد را روشن و یک‌جا بنویس.","CLARIFY")
        return None
    s=recognition_view(raw)
    previous=_load(prior)
    values=metrics=weights=None
    try:
        w=WEIGHTED.fullmatch(s)
        if w:
            values,weights=_numbers(w[1]),_numbers(w[2]);metrics=["میانگین وزنی"]
        else:
            m=METRIC_FIRST.fullmatch(s)
            if not m:
                m=DATA_FIRST.fullmatch(s)
                if m:values,metrics=_numbers(m[1]),_metrics(m[2])
            else:metrics,values=_metrics(m[1]),_numbers(m[2])
        if values is None and previous:
            old,old_metrics,old_weights=previous
            if s in {"نمونه","جامعه","واریانس نمونه","واریانس جامعه","انحراف معیار نمونه","انحراف معیار جامعه"} and any(m in ("واریانس","انحراف معیار") for m in old_metrics):
                mode=s.split()[-1]
                values=old;metrics=[m+" "+mode if m in ("واریانس","انحراف معیار") else m for m in old_metrics]
                metrics=list(dict.fromkeys(metrics))
            else:
                f=re.fullmatch(rf"(?:حالا )?({MANY}) (?:همین داده ها|همین داده های قبلی){END}",s)
                if f:values,metrics=old,_metrics(f[1])
        if values is None:
            # Own only a bounded stats/explicit-data request, not general
            # definitions, quoted claims or mixed natural-language tasks.
            if re.fullmatch(rf"{PREFIX}(?:{MANY}|میانگین وزنی) {DATA}(?:\s*:)?\s+[-+0-9۰-۹٫.,،٬ /]+(?: با وزن های [-+0-9۰-۹٫.,،٬ /]+)?{END}",s):
                return StatisticsReply("UNKNOWN: داده‌ها یا وزن‌ها روشن نیستند؛ اعداد را با «،» جدا کن و شاخص دقیق را بگو.","CLARIFY")
            return None
        context=_state(values,metrics,weights)
        if any(m in ("واریانس","انحراف معیار") for m in metrics):
            return StatisticsReply("واریانس یا انحراف معیارِ نمونه می‌خواهی یا جامعه؟ برای نمونه مخرج n−1 و برای جامعه n است؛ داده‌ها را حفظ کردم تا نوعش را مشخص کنی.","CLARIFY",context)
        out,evidence=solve(values,metrics,weights)
        return StatisticsReply(out,"SOLVED",context,evidence)
    except (ValueError,ZeroDivisionError) as exc:
        return StatisticsReply("UNKNOWN: "+str(exc),"CLARIFY")
    except ArithmeticError:
        return StatisticsReply("UNKNOWN: محاسبهٔ آماری وارسی مستقل را نگذرانده است.","UNKNOWN")
