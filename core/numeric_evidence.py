"""Finite, typed comparisons over explicitly selected historical CSV evidence.

Recognition grants no permission and does not infer units, group or source.
All calculations are exact rational arithmetic; role/period assumptions remain
user assertions, never facts learned from the selected columns.
"""
from dataclasses import dataclass
from fractions import Fraction
import re
from core.persian_numbers import DIGITS
from core.persian_text import ambiguous_action_text, hidden_numeric_boundary

PREFIX="سنجش شواهد عددی "
METRICS={"جمع":"total","میانگین":"mean","کمینه":"min","بیشینه":"max","تعداد":"count"}
UNITS={"تومان","ریال","دلار","یورو","عدد","ردیف","کیلوگرم","گرم","لیتر","متر","دقیقه","ساعت"}
MONEY={"تومان","ریال","دلار","یورو"}
NUMBER=r"[0-9]{1,12}(?:\.[0-9]{1,6})?"

@dataclass(frozen=True)
class Operand:
    observation_id:int
    column:str
    group_column:str
    group_label:str
    unit:str

@dataclass(frozen=True)
class Question:
    first:Operand
    second:Operand
    operation:str
    metric:str
    threshold:str=""
    cost_increase:str=""


def _operand(text):
    from core.inspection_goal import valid_column
    match=re.fullmatch(r"مشاهده ([0-9۰-۹٠-٩]{1,9}) ستون (.+?) دامنه (کل|گروه (.+?) مقدار (.+?)) واحد (.+)",text)
    if not match or not valid_column(match[2]) or match[6] not in UNITS:return None
    gid=match[1].translate(DIGITS)
    if gid.startswith("0"):return None
    if match[3]!="کل" and not (valid_column(match[4]) and valid_column(match[5])):return None
    return Operand(int(gid),match[2],match[4] or "",match[5] or "",match[6])


def classify_numeric_evidence(raw):
    from core.inspection_goal import InspectionIntent
    if not raw.startswith(PREFIX):return None
    bad=InspectionIntent("numeric_evidence_invalid")
    if (len(raw)>650 or ambiguous_action_text(raw) or hidden_numeric_boundary(raw)
            or any(c in raw for c in ("؟","?","«","»",'"',"'",'\r','\n'))):return bad
    parts=raw[len(PREFIX):].split("؛")
    if len(parts) not in (3,4):return bad
    a,b=(_operand(x.strip()) for x in parts[:2])
    if a is None or b is None:return bad
    op=parts[2].strip().translate(DIGITS).replace("٫",".")
    simple=re.fullmatch(r"(اختلاف|نسبت|مقایسه) (جمع|میانگین|کمینه|بیشینه|تعداد)",op)
    if simple and len(parts)==3:
        q=Question(a,b,{"اختلاف":"difference","نسبت":"ratio","مقایسه":"compare"}[simple[1]],METRICS[simple[2]])
        return InspectionIntent("numeric_evidence",goal_id=a.observation_id,second_goal_id=b.observation_id,numeric_question=q)
    decision=re.fullmatch(rf"فرض اول درآمد و دوم هزینه هم دوره و هم دامنه، حداقل مازاد ({NUMBER})",op)
    if decision:
        increase=""
        if len(parts)==4:
            m=re.fullmatch(rf"افزایش فرضی هزینه ({NUMBER}) درصد",parts[3].strip().translate(DIGITS).replace("٫","."))
            if not m or Fraction(m[1])>1000:return bad
            increase=str(Fraction(m[1]))
        q=Question(a,b,"net_threshold","total",str(Fraction(decision[1])),increase)
        return InspectionIntent("numeric_evidence",goal_id=a.observation_id,second_goal_id=b.observation_id,numeric_question=q)
    return bad


def decimal_text(value):
    """Canonical exact finite decimal accepted by the full question grammar."""
    f=Fraction(value)
    if f<0:raise ValueError("مقدار باید نامنفی باشد.")
    scale=1
    for places in range(7):
        n=f*scale
        if n.denominator==1:
            digits=str(n.numerator).zfill(places+1)
            out=digits[:-places]+"."+digits[-places:] if places else digits
            if not re.fullmatch(NUMBER,out):raise ValueError("مقدار از دامنه معتبر خارج است.")
            return out
        scale*=10
    raise ValueError("مقدار اعشاری دقیق از دامنه معتبر خارج است.")


def canonical_question(q):
    if not isinstance(q,Question):raise ValueError("پرسش عددی معتبر نیست.")
    def operand(o):
        group=f"گروه {o.group_column} مقدار {o.group_label}" if o.group_column else "کل"
        return f"مشاهده {o.observation_id} ستون {o.column} دامنه {group} واحد {o.unit}"
    prefix=PREFIX+operand(q.first)+"؛ "+operand(q.second)+"؛ "
    if q.operation=="net_threshold":
        text=prefix+"فرض اول درآمد و دوم هزینه هم دوره و هم دامنه، حداقل مازاد "+decimal_text(q.threshold)
        if q.cost_increase:text+="؛ افزایش فرضی هزینه "+decimal_text(q.cost_increase)+" درصد"
        return text
    op={"difference":"اختلاف","ratio":"نسبت","compare":"مقایسه"}[q.operation]
    metric=next(k for k,v in METRICS.items() if v==q.metric)
    return prefix+op+" "+metric


def _scenario(revenue,cost,threshold):
    diff=revenue-cost
    slack=diff-threshold
    return {"cost":str(cost),"net":str(diff),"margin_percent":str(100*diff/revenue),
            "threshold":str(threshold),"slack":str(slack),"meets":slack>=0,
            "additional_cost_capacity":str(max(Fraction(),slack)),
            "required_cost_reduction_or_revenue_increase":str(max(Fraction(),-slack))}


def solve(q,a,b):
    if not isinstance(q,Question) or not isinstance(a,Fraction) or not isinstance(b,Fraction):
        raise ValueError("داده عددی معتبر نیست.")
    if q.first.unit!=q.second.unit:raise ValueError("واحد دو شاهد یکسان نیست؛ تبدیل یا هم‌ارزی را حدس نمی‌زنم.")
    if (q.metric=="count")!=(q.first.unit=="ردیف"):
        raise ValueError("برای تعداد، واحد ردیف لازم است؛ برای مقدار عددی واحد همان ستون را مشخص کن.")
    if q.operation=="difference":return {"difference":str(a-b)}
    if q.operation=="compare":return {"difference":str(a-b),"relation":">" if a>b else "<" if a<b else "="}
    if q.operation=="ratio":
        if b==0:raise ValueError("مقدار دوم صفر است؛ نسبت تعریف نشده.")
        return {"ratio":str(a/b)}
    if q.operation!="net_threshold" or q.metric!="total" or q.first.unit not in MONEY:
        raise ValueError("برای سنجش درآمد و هزینه، واحد پولی یکسان و جمع لازم است.")
    if a<=0 or b<0:raise ValueError("برای این سناریو درآمد مثبت و هزینه نامنفی لازم است؛ نقش داده یا علامت را حدس نمی‌زنم.")
    t=Fraction(q.threshold)
    if t<0:raise ValueError("حداقل مازاد باید نامنفی باشد.")
    result={"base":_scenario(a,b,t)}
    if q.cost_increase:
        p=Fraction(q.cost_increase)
        if not 0<=p<=1000:raise ValueError("درصد فرضی خارج از دامنه است.")
        result["scenario"]={"cost_increase_percent":str(p),**_scenario(a,b*(1+p/100),t)}
    return result


def verify(q,a,b,result):
    """Independently check exact identities rather than trust formatted text."""
    try:
        if q.operation=="ratio":return set(result)=={"ratio"} and b!=0 and Fraction(result["ratio"])*b==a
        if q.operation in {"difference","compare"}:
            d=Fraction(result["difference"])
            if d+b!=a:return False
            if q.operation=="difference":return set(result)=={"difference"}
            return set(result)=={"difference","relation"} and {"<":d<0,"=":d==0,">":d>0}[result["relation"]]
        if q.operation!="net_threshold":return False
        t=Fraction(q.threshold)
        def checked(r,cost):
            if set(r)!={"cost","net","margin_percent","threshold","slack","meets","additional_cost_capacity","required_cost_reduction_or_revenue_increase"}:return False
            c,n,m,th,s,x,y=(Fraction(r[k]) for k in ("cost","net","margin_percent","threshold","slack","additional_cost_capacity","required_cost_reduction_or_revenue_increase"))
            return (a>0 and c==cost and c>=0 and n+c==a and m*a==100*n and th==t and s+th==n
                    and type(r["meets"]) is bool and r["meets"]==(s>=0) and x>=0 and y>=0 and x-y==s and x*y==0)
        if not checked(result["base"],b):return False
        if not q.cost_increase:return set(result)=={"base"}
        p=Fraction(q.cost_increase);s=result["scenario"]
        return (set(result)=={"base","scenario"} and Fraction(s["cost_increase_percent"])==p
                and checked({k:v for k,v in s.items() if k!="cost_increase_percent"},b+b*p/100))
    except (ArithmeticError,ValueError,KeyError,TypeError):return False
