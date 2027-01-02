"""Exact finite educational probability, using explicit experiment assumptions.

No inference about the chances of real events, betting or external actions.
A small sample space of equiprobable elementary outcomes is enumerated, and
the count is verified with an independent distribution formula. Only an
explicit follow-up can reuse a validated experiment from the current scope.
"""
from dataclasses import dataclass, asdict, replace
from fractions import Fraction
from itertools import product, permutations
from math import comb, perm
from collections import Counter
import re

from core.answer_provenance import normalize
from core.persian_text import ambiguous_action_text, hidden_numeric_boundary
from core.statistics_reasoning import fmt

KEY="probability_context"
NUM=r"(?:[0-9]{1,3}|یک|دو|سه|چهار)"
WORDS={"یک":1,"دو":2,"سه":3,"چهار":4}
COLORS="قرمز|آبی|سبز|زرد|سفید|سیاه|مشکی|بنفش|نارنجی"
END=r"(?:را حساب کن|را محاسبه کن|چقدر است|چقدره|چند است|چنده|چند می شود|چند میشه|چیست|چیه)"
DICE=re.compile(rf"({NUM}) (تاس|سکه)(?: (سالم|عادلانه))?(?: و (مستقل))? (?:می اندازیم|پرتاب می کنیم)")
BAG=re.compile(rf"در یک کیسه ([0-9]{{1,2}}) مهره ({COLORS}) و ([0-9]{{1,2}}) مهره ({COLORS}) (?:داریم|هست)[؛،.]\s*({NUM}) مهره(?: (با جایگذاری|بدون جایگذاری))?(?: (به تصادف|تصادفی))? (?:برمی داریم|بر می داریم|انتخاب می کنیم)")
QUESTION=re.compile(rf"(?:حالا )?احتمال (.+?) {END}")
FOLLOW=re.compile(rf"(?:حالا )?احتمال (.+?) در همین (تاس|سکه|آزمایش|کیسه) {END}")

def number(s):
    return WORDS[s] if s in WORDS else int(s)

class MissingAssumption(ValueError):
    def __init__(self,key,message):
        super().__init__(message)
        self.key=key

@dataclass(frozen=True)
class Experiment:
    kind:str
    draws:int
    fair:bool
    independent:bool
    replacement:bool|None=None
    groups:tuple=()

    def shape(self):
        if type(self.draws) is not int or type(self.fair) is not bool or type(self.independent) is not bool:
            raise ValueError("مشخصات آزمایش معتبر نیست.")
        if self.kind in ("تاس","سکه"):
            if not 1<=self.draws<=4 or self.groups or self.replacement is not None:
                raise ValueError("در این روش ۱ تا ۴ تاس یا سکه پشتیبانی می‌شود.")
        elif self.kind=="کیسه":
            if not 1<=self.draws<=3 or len(self.groups)!=2:
                raise ValueError("یک کیسه با دو رنگ و ۱ تا ۳ برداشت را مشخص کن.")
            if (any(type(n) is not int or not 1<=n<=20 or not re.fullmatch(COLORS,c) for c,n in self.groups)
                    or self.groups[0][0]==self.groups[1][0] or sum(n for _,n in self.groups)>20):
                raise ValueError("دو رنگ متمایز و مجموع حداکثر ۲۰ مهره لازم است.")
            if self.replacement is not None and type(self.replacement) is not bool:
                raise ValueError("روش برداشت معتبر نیست.")
            if self.draws>sum(n for _,n in self.groups) and self.replacement is False:
                raise ValueError("تعداد برداشت از تعداد مهره‌ها بیشتر است.")
        else:raise ValueError("آزمایش پشتیبانی نمی‌شود.")
        return self

    def validated(self):
        self.shape()
        if not self.fair:
            msg="آیا برداشت مهره‌ها تصادفی و هم‌شانس است؟" if self.kind=="کیسه" else "آیا تاس یا سکه سالم است؟"
            raise MissingAssumption("fair",msg)
        if self.kind in ("تاس","سکه") and self.draws>1 and not self.independent:
            raise MissingAssumption("independent","آیا پرتاب‌ها مستقل از هم هستند؟")
        if self.kind=="کیسه" and self.draws>1 and self.replacement is None:
            raise MissingAssumption("replacement","مهره‌ها با جایگذاری برداشته می‌شوند یا بدون جایگذاری؟")
        return self

@dataclass(frozen=True)
class Event:
    metric:str
    target:object
    connector:str
    tests:tuple

@dataclass(frozen=True)
class ProbabilityReply:
    answer:str
    status:str
    state:dict|None=None
    evidence:tuple=()

def _view(raw):
    return normalize(raw).strip(" ؟?!.،")

def _restore(p):
    if not isinstance(p,dict) or set(p)!={"kind","draws","fair","independent","replacement","groups"}:return None
    try:
        if not isinstance(p["groups"],(list,tuple)) or len(p["groups"])>2 or any(not isinstance(g,(list,tuple)) or len(g)!=2 for g in p["groups"]):return None
        return Experiment(**{**p,"groups":tuple(tuple(g) for g in p["groups"])}).shape()
    except (ValueError,TypeError,AttributeError):return None

def _load(prior):
    if not isinstance(prior,dict) or set(prior)!={"experiment"}:return None
    exp=_restore(prior["experiment"])
    if exp is None:return None
    try:return exp.validated()
    except ValueError:return None

def _resolve_pending(s,prior):
    if not isinstance(prior,dict) or set(prior)!={"experiment","pending_event","missing"}:return None
    exp=_restore(prior["experiment"]);expr=prior["pending_event"]
    if exp is None or not isinstance(expr,str) or len(expr)>250:return None
    try:
        _parse_event(exp,expr)
        exp.validated()
    except MissingAssumption as exc:
        if exc.key!=prior["missing"]:return None
        if exc.key=="fair":
            allowed=("تصادفی","تصادفی است","برداشت تصادفی است") if exp.kind=="کیسه" else ("سالم","سالم است","سالم هستند")
            if s in allowed:return replace(exp,fair=True),expr
        elif exc.key=="independent" and s in ("مستقل","مستقل است","مستقل هستند","پرتاب ها مستقل هستند"):
            return replace(exp,independent=True),expr
        elif exc.key=="replacement" and s in ("با جایگذاری","بدون جایگذاری"):
            return replace(exp,replacement=s=="با جایگذاری"),expr
    except (ValueError,TypeError):return None
    return None

def _parse_setup(s):
    m=DICE.fullmatch(s)
    if m:
        n=number(m[1]);return Experiment(m[2],n,bool(m[3]),n==1 or bool(m[4]))
    m=BAG.fullmatch(s)
    if m:
        return Experiment("کیسه",number(m[5]),bool(m[7]),False,
                        None if not m[6] else m[6]=="با جایگذاری",((m[2],int(m[1])),(m[4],int(m[3]))))
    return None

def _split(s):
    # Experiment clause(s) must precede an exact probability question.
    m=re.fullmatch(r"(.+?)[.;؛،]\s*((?:حالا )?احتمال .+)",s)
    if not m:return None
    exp=_parse_setup(m[1])
    q=QUESTION.fullmatch(m[2])
    return (exp,q[1]) if exp and q else None

def _atom(s):
    if s in ("زوج","فرد"):return (s,None)
    m=re.fullmatch(r"(برابر(?: با)?|بزرگ تر از|کوچک تر از|بیشتر از|کمتر از|حداقل|حداکثر|نابرابر با|به جز) (-?[0-9]{1,3})",s)
    if m:
        op={"برابر":"eq","برابر با":"eq","بزرگ تر از":"gt","بیشتر از":"gt",
            "کوچک تر از":"lt","کمتر از":"lt","حداقل":"ge","حداکثر":"le",
            "نابرابر با":"ne","به جز":"ne"}[m[1]]
        return op,int(m[2])
    m=re.fullmatch(r"(?:یکی از )?([({])(-?[0-9]{1,3}(?:\s*[,،]\s*-?[0-9]{1,3}){0,10})([})])",s)
    if m and (m[1],m[3]) in (("(",")"),("{","}")):return "in",tuple(map(int,re.split(r"[,،]",m[2])))
    if re.fullmatch(r"-?[0-9]{1,3}",s):return "eq",int(s)
    raise ValueError("رویداد را با برابری، مقایسه، زوج/فرد یا مجموعهٔ عددی مشخص کن.")

def _parse_event(exp,s):
    if exp.kind=="تاس" and exp.draws==1:
        m=re.fullmatch(r"عدد (.+)",s)
        if m:metric,target,expr="face",None,m[1]
        else:raise ValueError("برای یک تاس، رویدادِ عدد رو شده را مشخص کن.")
    elif exp.kind=="تاس":
        m=re.fullmatch(r"مجموع(?: (?:دو|سه|چهار|[234]) تاس)? (.+)",s)
        if m:
            stated=re.match(r"مجموع (دو|سه|چهار|[234]) تاس ",s)
            if stated and number(stated[1])!=exp.draws:raise ValueError("تعداد تاس‌ها در آزمایش و سؤال متفاوت است.")
            metric,target,expr="sum",None,m[1]
        else:
            m=re.fullmatch(r"تعداد (?:عدد )?([1-6])(?: ها)? (.+)",s)
            if not m:raise ValueError("برای چند تاس، مجموع یا تعدادِ یک عدد مشخص را بگو.")
            metric,target,expr="count",int(m[1]),m[2]
    else:
        targets="شیر|خط" if exp.kind=="سکه" else "|".join(re.escape(c) for c,_ in exp.groups)
        p=r"(?:تعداد (?:مهره های )?)"
        m=re.fullmatch(rf"{p}({targets}) (.+)",s)
        if m:metric,target,expr="count",m[1],m[2]
        else:
            m=re.fullmatch(rf"({targets})(?: آمدن| بودن)?",s)
            if not m or exp.draws!=1:raise ValueError("رنگ یا شیر/خط را برای یک برداشت، یا تعداد دقیق آن را برای چند بار مشخص کن.")
            metric,target,expr="count",m[1],"برابر 1"
    # No implicit precedence for mixed and/or. All predicates apply to the
    # same scalar metric, not multiple experiments or unstated observations.
    expr=expr.rstrip(" ").removesuffix(" باشد")
    if " و " in expr and " یا " in expr:raise ValueError("ترتیب و/یا مبهم است؛ رویداد را جداگانه مشخص کن.")
    connector="and" if " و " in expr else "or" if " یا " in expr else "single"
    parts=re.split(r" و | یا ",expr)
    if not 1<=len(parts)<=5:raise ValueError("حداکثر پنج شرط برای یک رویداد.")
    return Event(metric,target,connector,tuple(_atom(p) for p in parts))

def _matches(value,event):
    def check(op,arg):
        if op=="زوج":return value%2==0
        if op=="فرد":return value%2==1
        if op=="eq":return value==arg
        if op=="ne":return value!=arg
        if op=="lt":return value<arg
        if op=="gt":return value>arg
        if op=="le":return value<=arg
        if op=="ge":return value>=arg
        if op=="in":return value in arg
        raise ValueError("unknown event")
    checks=[check(op,arg) for op,arg in event.tests]
    return any(checks) if event.connector=="or" else all(checks)

def _oracle_set(domain,event):
    # Independent set construction (equivalence verified by comparing
    # distribution counts, not reusing the primary predicate).
    universe=set(domain);pieces=[]
    for op,k in event.tests:
        if op=="زوج":piece=set(range(min(universe)//2*2,max(universe)+1,2))
        elif op=="فرد":piece=universe-set(range(min(universe)//2*2,max(universe)+1,2))
        elif op=="eq":piece={k}
        elif op=="ne":piece=universe-{k}
        elif op=="lt":piece=set(range(min(universe),min(k,max(universe)+1)))
        elif op=="gt":piece=set(range(max(k+1,min(universe)),max(universe)+1))
        elif op=="le":piece=set(range(min(universe),min(k+1,max(universe)+1)))
        elif op=="ge":piece=set(range(max(k,min(universe)),max(universe)+1))
        elif op=="in":piece=set(k)
        else:raise ValueError("unknown event")
        pieces.append(piece & universe)
    return set.union(*pieces) if event.connector=="or" else set.intersection(*pieces)

def _distribution(exp,event):
    n=exp.draws
    if event.metric=="face":return {k:1 for k in range(1,7)}
    if event.metric=="sum":
        # Coefficients of (x+x²+...+x⁶)^n by convolution.
        d={0:1}
        for _ in range(n):
            d={s:sum(d.get(s-i,0) for i in range(1,7)) for s in range(min(d)+1,max(d)+7)}
        return d
    if exp.kind=="کیسه":
        hit=dict(exp.groups)[event.target];total=sum(v for _,v in exp.groups)
        miss=total-hit
        if not exp.replacement:
            # Ordered sample: n! possible orders per chosen subset.
            return {k:comb(hit,k)*comb(miss,n-k)*perm(n,n) for k in range(n+1)}
    else:hit=1;miss=5 if exp.kind=="تاس" else 1
    return {k:comb(n,k)*hit**k*miss**(n-k) for k in range(n+1)}

def solve(exp,event):
    exp.validated()
    if exp.kind=="کیسه":
        # Distinguish even same-colour balls by index; elementary ordered
        # selections have equal probability, including without replacement.
        labels=tuple(c for c,n in exp.groups for _ in range(n))
        physical=range(len(labels))
        choices=product(physical,repeat=exp.draws) if exp.replacement else permutations(physical,exp.draws)
        outcomes=(tuple(labels[i] for i in row) for row in choices)
    else:
        labels=tuple(range(1,7)) if exp.kind=="تاس" else ("شیر","خط")
        outcomes=product(labels,repeat=exp.draws)
    observed=Counter();good=total=0;examples=set()
    for row in outcomes:
        value=row[0] if event.metric=="face" else sum(row) if event.metric=="sum" else row.count(event.target)
        observed[value]+=1;total+=1
        if _matches(value,event):
            good+=1
            if len(examples)<12:examples.add(row)
    dist=_distribution(exp,event)
    accepted=_oracle_set(dist,event)
    expected=sum(dist[k] for k in accepted)
    if observed!=Counter({k:v for k,v in dist.items() if v}) or total!=sum(dist.values()) or good!=expected or not total or not 0<=good<=total:
        raise ArithmeticError("probability verification failed")
    # Check every predicate value as well, even if an equal count could
    # conceal a different accepted event.
    if any(_matches(k,event)!=(k in accepted) for k in dist):raise ArithmeticError("event verification failed")
    return Fraction(good,total),good,total,tuple(sorted(examples)),dist,accepted

def _answer(exp,event):
    p,good,total,examples,dist,accepted=solve(exp,event)
    if exp.kind=="کیسه":
        assumption=f"کیسه با {exp.groups[0][1]} مهره {exp.groups[0][0]} و {exp.groups[1][1]} مهره {exp.groups[1][0]}؛ {exp.draws} برداشت تصادفی"
        if exp.draws>1:assumption+=" با جایگذاری" if exp.replacement else " بدون جایگذاری"
    else:
        assumption=f"{exp.draws} {exp.kind} سالم"+(" و مستقل" if exp.draws>1 else "")
    label={"face":"عدد","sum":"مجموع","count":f"تعداد {event.target}"}[event.metric]
    lines=[f"فرض آزمایش: {assumption}.",f"تعداد کل حالت‌های هم‌شانس = {total}"]
    lines.append(f"حالت‌های ممکن {label} و تعدادشان: "+ "، ".join(f"{k}: {v}" for k,v in sorted(dist.items()) if v))
    values=sorted(k for k in accepted if dist[k])
    lines.append("مقادیر مطلوب "+label+": "+("، ".join(map(str,values)) if values else "مجموعه تهی"))
    lines.append(f"تعداد حالت‌های مطلوب = {good}")
    if examples and exp.kind!="کیسه" and good<=12:
        lines.append("حالت‌های مطلوب: "+"، ".join("("+ "،".join(map(str,row))+")" for row in examples))
    lines.append(f"احتمال = {good}/{total} = {fmt(p)}")
    lines.append("وارسی: شمارش حالت‌ها با محاسبهٔ مستقل توزیع نتیجه یکسان است.")
    evidence=({"subject":"آزمایش احتمال","predicate":"احتمال","object":fmt(p),"source":"local_probability_calculation","resolved":True},)
    return ProbabilityReply("\n".join(lines),"SOLVED",{"experiment":asdict(exp)},evidence)

def _request(s,prior=None):
    parsed=_split(s)
    if parsed:return parsed
    f=FOLLOW.fullmatch(s)
    if f:
        exp=_load(prior)
        if exp and f[2] in (exp.kind,"آزمایش"):return exp,f[1]
    return None

def recognizes_request(raw):
    if len(str(raw))>500 or ambiguous_action_text(raw) or hidden_numeric_boundary(raw):return False
    q=_split(_view(raw))
    if not q:return False
    try:_parse_event(q[0],q[1]);return True
    except ValueError:return False

def respond(raw,prior=None):
    raw=str(raw or "")
    if len(raw)>500 or ambiguous_action_text(raw) or hidden_numeric_boundary(raw):return None
    s=_view(raw)
    # Reject quoted, reported, multi-task or multi-line turns. Never take
    # an arbitrary suffix of a claim/question as the user's direct intent.
    if re.search(r'["«»“”\n\r]',raw):return None
    parsed=_request(s,prior) or _resolve_pending(s,prior)
    if parsed is None:
        if FOLLOW.fullmatch(s):
            return ProbabilityReply("UNKNOWN: آزمایش قبلی در محدودهٔ فعال نیست؛ نوع و شرایط آزمایش را دوباره بگو.","CLARIFY")
        return None
    exp,expr=parsed
    # Do not claim a mixed request with an extra task inside the question.
    if re.search(END,expr) or re.search(r"[؟?؛;.!]|(?:^|\s)(?:باز کن|اجرا کن|بگو|بپرس|کجاست|بنویس)(?:$|\s)",expr):return None
    try:
        exp.shape()
        event=_parse_event(exp,expr)
        exp.validated()
        return _answer(exp,event)
    except MissingAssumption as exc:
        return ProbabilityReply("UNKNOWN: "+str(exc),"CLARIFY",{"experiment":asdict(exp),"pending_event":expr,"missing":exc.key})
    except ValueError as exc:return ProbabilityReply("UNKNOWN: "+str(exc),"CLARIFY")
    except ArithmeticError:return ProbabilityReply("UNKNOWN: محاسبهٔ احتمال وارسی مستقل را نگذرانده است.","UNKNOWN")

def setup_span(raw):
    """Protect only an exact experiment prefix and its internal delimiters.

    This allows the shared compound parser to preserve the experiment when
    an independent question/request follows the probability question.
    """
    if len(raw)>500:return None
    for m in re.finditer(r"[.;؛،]\s*(?=(?:حالا\s+)?احتمال\s)",raw):
        if _parse_setup(_view(raw[:m.start()])) is not None:
            return (0,m.end())
    return None
