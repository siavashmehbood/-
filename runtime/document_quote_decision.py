"""Read-only delivered-cost allocation from selected, verified quote receipts.

Quantities share an explicitly identical item, specified final unit prices and
fixed final delivery charges. Users specify whether splitting is allowed,
exact quantity, budget and delivery deadline. No purchase, live prices,
currency conversions, unquoted fees, or automatic action is inferred.
"""
from dataclasses import dataclass
from itertools import product
import re

from core.document_reasoning import norm_key,norm_value,format_answer
from core.inspection_goal import valid_text_query
from core.persian_text import ambiguous_action_text,hidden_numeric_boundary
from persistence import StateCorruptionError
from runtime.document_dossier import report_dossier,MAX_REPORT_CHARS

FIELDS=("کالای پیشنهاد","قیمت نهایی واحد پیشنهاد","هزینه نهایی ارسال پیشنهاد","موجودی پیشنهاد","زمان تحویل پیشنهاد")
GOOD={"SUPPORTED","AGREEMENT"}

@dataclass(frozen=True)
class Quote:
    name:str
    unit:int
    shipping:int
    stock:int
    days:int

@dataclass(frozen=True)
class Decision:
    capacity:int
    cost:int|None
    allocation:tuple[int,...]|None
    ties:int


def _integer(value,unit,minimum,maximum):
    m=re.fullmatch(rf"(0|[1-9][0-9]{{0,9}}) {unit}",norm_value(value))
    if m and minimum<=int(m[1])<=maximum:return int(m[1])
    raise ValueError(f"عدد صحیح {minimum} تا {maximum} {unit} لازم است")


def evidence_quotes(report,names,item):
    """Every field must be exact, and one coherent source proves each offer.

    A price from one incomplete quotation and a shipping term from another
    cannot silently be combined into a made-up quote. Cross-source conflict
    also blocks the recommendation even if a coherent version exists.
    """
    quotes=[];issues=[]
    for i,name in enumerate(names):
        fields=report.fields[i*len(FIELDS):(i+1)*len(FIELDS)]
        if len(fields)!=len(FIELDS):raise ArithmeticError("quote field count mismatch")
        claim_sources=[];values=[]
        for key,result in fields:
            if result.status not in GOOD:
                issues.append(f"{key} ({result.status})")
                continue
            if any(ambiguous_action_text(c.value) or hidden_numeric_boundary(c.value) for c in result.claims):
                issues.append(f"{key}: نشانهٔ نامرئی یا چندخطی")
                continue
            claim_sources.append({(c.goal_id,c.scope,c.digest) for c in result.claims})
            values.append(result.claims[0].value)
        if len(values)!=len(FIELDS):continue
        if not set.intersection(*claim_sources):
            issues.append(f"پیشنهاد {name}: پنج فیلد کامل باید در یک رسید واحد هم وجود داشته باشند")
            continue
        if norm_key(values[0])!=norm_key(item):
            issues.append(f"کالای پیشنهاد {name}: با کالای درخواستی {item} یکسان نیست")
            continue
        data=[];invalid=False
        bounds=(("تومان",1,100_000_000),("تومان",0,100_000_000),("عدد",0,1_000_000),("روز",0,365))
        for (key,_),value,(unit,lo,hi) in zip(fields[1:],values[1:],bounds):
            try:data.append(_integer(value,unit,lo,hi))
            except ValueError as exc:
                issues.append(f"{key}: {exc}");invalid=True
        if not invalid:quotes.append(Quote(name,*data))
    return tuple(quotes),issues


def valid_problem(quotes,quantity,deadline,mode):
    return (isinstance(quotes,tuple) and 2<=len(quotes)<=3
            and all(isinstance(q,Quote) and valid_text_query(q.name)
                    and all(type(v) is int for v in (q.unit,q.shipping,q.stock,q.days))
                    and 1<=q.unit<=100_000_000 and 0<=q.shipping<=100_000_000
                    and 0<=q.stock<=1_000_000 and 0<=q.days<=365 for q in quotes)
            and len({norm_key(q.name) for q in quotes})==len(quotes)
            and type(quantity) is int and 1<=quantity<=60
            and type(deadline) is int and 0<=deadline<=365
            and mode in {"single","split"})


def optimize(quotes,quantity,deadline,mode):
    """DP on quantity and number of selected suppliers; count optimal ties.

    Every selected supplier charges its fixed delivery cost exactly once.
    A state retains the optimal cost and a deterministic representative plus
    the number of equally priced allocations, not a tie silently discarded.
    """
    if not valid_problem(quotes,quantity,deadline,mode):raise ValueError("invalid quote optimization")
    eligible=[q.stock if q.days<=deadline else 0 for q in quotes]
    capacity=max(eligible) if mode=="single" else sum(eligible)
    if capacity<quantity:return Decision(capacity,None,None,0)
    states={(0,0):(0,(),1)}
    for q,stock in zip(quotes,eligible):
        next_states={}
        for (filled,used),(cost,allocation,count) in states.items():
            for n in range(min(stock,quantity-filled)+1):
                new_used=used+int(n>0)
                if mode=="single" and new_used>1:continue
                key=filled+n,new_used
                candidate=(cost+(q.unit*n+q.shipping if n else 0),allocation+(n,),count)
                prior=next_states.get(key)
                if prior is None or candidate[0]<prior[0]:
                    next_states[key]=candidate
                elif candidate[0]==prior[0]:
                    next_states[key]=(prior[0],min(prior[1],candidate[1]),prior[2]+count)
        states=next_states
    solved=[v for (filled,_),v in states.items() if filled==quantity]
    if not solved:raise ArithmeticError("capacity feasible but no solution")
    cost=min(v[0] for v in solved)
    best=[v for v in solved if v[0]==cost]
    return Decision(capacity,cost,min(v[1] for v in best),sum(v[2] for v in best))


def independent_decision(quotes,quantity,deadline,mode):
    """Separate complete enumeration, bounded by at most 61³ choices."""
    all_caps=tuple(q.stock if q.days<=deadline else 0 for q in quotes)
    capacity=max(all_caps) if mode=="single" else sum(all_caps)
    best=None;allocation=None;ties=0
    for row in product(*(range(min(cap,quantity)+1) for cap in all_caps)):
        if sum(row)!=quantity or (mode=="single" and row.count(0)!=len(row)-1):continue
        price=sum(n*q.unit for n,q in zip(row,quotes))+sum(q.shipping for n,q in zip(row,quotes) if n>0)
        if best is None or price<best:
            best=price;allocation=row;ties=1
        elif price==best:
            ties+=1
            if row<allocation:allocation=row
    return Decision(capacity,best,allocation,ties)


def checked_decision(quotes,quantity,deadline,mode):
    if not valid_problem(quotes,quantity,deadline,mode):raise ValueError("invalid quote optimization")
    primary=optimize(quotes,quantity,deadline,mode)
    reference=independent_decision(quotes,quantity,deadline,mode)
    if primary!=reference:raise ArithmeticError("unverified quote allocation")
    if primary.cost is None:
        if primary.capacity>=quantity:raise ArithmeticError("invalid capacity")
    else:
        row=primary.allocation
        if (not isinstance(row,tuple) or len(row)!=len(quotes) or sum(row)!=quantity
                or any(type(n) is not int or n<0 or n>q.stock or (n and q.days>deadline) for n,q in zip(row,quotes))
                or (mode=="single" and sum(n>0 for n in row)!=1) or primary.ties<1
                or sum(q.unit*n+q.shipping for q,n in zip(quotes,row) if n)!=primary.cost):
            raise ArithmeticError("invalid quote allocation")
    return primary


def decision_text(quotes,quantity,budget,deadline,mode,result):
    lines=[f"هدف: {quantity} عدد، سقف بودجه {budget} تومان، حداکثر {deadline} روز، روش {'تک فروشنده' if mode=='single' else 'ترکیبی'}.",
           "مقایسه بر اساس قیمت نهایی هر واحد و هزینه ثابت ارسال برای هر پیشنهاد انتخاب‌شده؛ هزینهٔ ثبت‌نشده یا تخفیف تازه فرض نمی‌شود.",
           "پیشنهادهای ثبت‌شده:"]
    for q in quotes:
        lines.append(f"• {q.name}: واحد {q.unit} تومان، ارسال {q.shipping} تومان، موجودی {q.stock} عدد، تحویل {q.days} روز"
                     + ("؛ خارج از مهلت" if q.days>deadline else ""))
    lines.append(f"حداکثر قابل تأمین = {result.capacity} عدد")
    if result.cost is None:
        lines.append(f"تعداد خواسته‌شده با مهلت و روش انتخابی قابل تأمین نیست؛ کمبود تعداد = {quantity-result.capacity} عدد.")
    else:
        cost=result.cost
        if cost>budget:
            lines.append(f"بودجه کافی نیست؛ کمبود بودجه = {cost-budget} تومان. ارزان‌ترین حالت محاسباتی خارج از بودجه:")
        else:
            lines.append(f"پیشنهاد شدنی با کمترین هزینه؛ مانده بودجه = {budget-cost} تومان.")
        lines.append(f"کمترین هزینه = {cost} تومان")
        for q,n in zip(quotes,result.allocation):
            if n:lines.append(f"• {q.name}: {n} عدد × {q.unit} + {q.shipping} ارسال = {n*q.unit+q.shipping} تومان؛ تحویل {q.days} روز")
        if result.ties>1:lines.append(f"{result.ties} ترکیب هم‌هزینه وجود دارد؛ یکی از ترکیب‌های بهینه نمایش داده شده و برتری انحصاری ادعا نمی‌شود.")
        lines.append("وارسی مستقل: مقدار، هزینه هر سفارش، سقف موجودی، مهلت و کمینهٔ هزینهٔ همهٔ ترکیب‌های مجاز بررسی شدند.")
    return "\n".join(lines)


def quote_sources(report):
    # Avoid drowning a usable decision in fifteen copies of the same
    # disclaimer. Keep every distinct accepted field receipt, including
    # conflicting alternatives and all missing/incomplete-source notices.
    lines=[]
    for key,result in report.fields:
        if result.status not in GOOD:
            lines.append(format_answer(key,report.snapshots,result))
            continue
        seen=set()
        for c in result.claims:
            identity=(c.scope,c.digest,c.line,c.key,c.value)
            if identity in seen:continue
            seen.add(identity)
            lines.append(f"• {c.scope}، سطر {c.line} (هدف {c.goal_id}؛ شاهد {c.digest[:16]}): {c.key}: {c.value}")
    return "\n".join(lines)


def plan_quotes(runtime,gid,names,item,quantity,budget,deadline,mode):
    if (not 2<=len(names)<=3 or not all(valid_text_query(n) and all(valid_text_query(f+" "+n) for f in FIELDS) for n in names)
            or len({norm_key(n) for n in names})!=len(names) or not valid_text_query(item)
            or type(quantity) is not int or not 1<=quantity<=60
            or type(budget) is not int or not 0<=budget<=1_000_000_000
            or type(deadline) is not int or not 0<=deadline<=365 or mode not in {"single","split"}):
        raise ValueError("۲ تا ۳ پیشنهاد متمایز، کالای دقیق، ۱ تا ۶۰ عدد، بودجهٔ صحیح و مهلت ۰ تا ۳۶۵ روز با روش صریح لازم است.")
    keys=tuple(f+" "+name for name in names for f in FIELDS)
    report=report_dossier(runtime,gid,keys,internal_quote=True)
    quotes,issues=evidence_quotes(report,names,item)
    if issues:
        headline="داده قطعی کافی نیست؛ تصمیم کامل نمی‌گیرم:\n"+"\n".join(issues)
        status="UNKNOWN"
    else:
        result=checked_decision(quotes,quantity,deadline,mode)
        headline=decision_text(quotes,quantity,budget,deadline,mode,result)
        status="PASS"
    sources=quote_sources(report)
    output=(f"تصمیم مستند از پرونده {gid} برای کالای {item}\n"+headline
        +"\nاین توصیه فقط بر پایهٔ ثبت تاریخی است؛ تازگی، موجودی واقعی و شرایط فروش تأیید نشده‌اند. هیچ خریدی انجام نشد.\n"
        +"\nمنشأ همهٔ مقادیر:\n"+sources)
    if len(output)>MAX_REPORT_CHARS:raise ValueError("گزارش بیش از حد طولانی است؛ پیشنهادهای کمتری انتخاب کن تا منشأها حذف نشوند.")
    return output,status


def handle_document_quote_decision(runtime,intent):
    if intent.action=="document_quote_invalid":
        return ("مانند «انتخاب مستند خرید از پرونده ۴ پیشنهادهای سپهر، باران برای کالای دفتر تعداد ۸ عدد با بودجه ۶۰۰ تومان و مهلت ۳ روز روش ترکیبی» بنویس؛ "
                "روش ترکیبی یا تک فروشنده را مشخص کن. این فقط بررسی شواهد است، نه خرید.","NOT_EXECUTED")
    if intent.action!="document_quote_decision":return None
    try:return plan_quotes(runtime,intent.goal_id,intent.keys,intent.subject,intent.quantity,intent.budget,intent.deadline,intent.allocation_mode)
    except ValueError as exc:return str(exc),"NOT_EXECUTED"
    except (ArithmeticError,TypeError,KeyError,StateCorruptionError):
        return "تصمیم مستند قابل تأیید نیست؛ نتیجه‌ای اعلام نمی‌کنم.","UNKNOWN"
