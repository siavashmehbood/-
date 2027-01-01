"""Conditional proof from explicitly selected document lines.

The existing categorical engine constructs the proof; a bounded exhaustive
finite-model check independently verifies its verdict and proof subset.
No imported world facts or inference from unattended document contents.
"""
from dataclasses import dataclass
from itertools import product
from core.premise_reasoning import parse_premise,is_explicit_categorical,solve_premises

MAX_CLASSES=10
MAX_PREMISES=8

@dataclass(frozen=True)
class CitedPremise:
    goal_id:int
    scope:str
    digest:str
    line:int
    text:str
    statement:str

def parse_selected(text):
    clause=text.strip()
    if clause.startswith("فرض:"):clause=clause[4:].strip()
    if clause.endswith("."):clause=clause[:-1].strip()
    if not is_explicit_categorical(clause) or parse_premise(clause) is None:
        raise ValueError("سطر باید یک فرض دسته‌ای صریح و قابل‌تفسیر باشد؛ متن آزاد را به فرض تبدیل نمی‌کنم.")
    return clause

def finite_verdict(rows,target):
    """Independent model oracle for the bounded categorical language.

    Universals constrain each individual separately; no existential claim
    follows from an empty class. The existing engine deliberately declines
    universal questions about an impossible subject class, rather than
    reporting a vacuous truth.
    """
    labels=sorted({b for _,_,b,_ in (*rows,target)}|{a for k,a,_,_ in (*rows,target) if k=="rule"})
    if len(labels)>MAX_CLASSES:raise ValueError("حداکثر ۱۰ دستهٔ منطقی در یک پرسش مجاز است.")
    rules=[(a,b,pos) for k,a,b,pos in rows if k=="rule"]
    facts={}
    for kind,a,b,pos in rows:
        if kind=="fact":facts.setdefault(a,[]).append((b,pos))
    valuations=[dict(zip(labels,bits)) for bits in product((False,True),repeat=len(labels))]
    admissible=[m for m in valuations if all(not m[a] or m[b]==pos for a,b,pos in rules)]
    # Reject inconsistent claims about ANY selected named individual,
    # not solely the one named in the requested conclusion.
    for name,assertions in sorted(facts.items()):
        if not any(all(m[b]==pos for b,pos in assertions) for m in admissible):
            return "CONFLICT",name
    kind,a,b,wants=target
    if kind=="rule":models=[m for m in admissible if m[a]]
    else:models=[m for m in admissible if all(m[c]==pos for c,pos in facts.get(a,[]))]
    if not models:return "CONFLICT",None
    values=[m[b]==wants for m in models]
    return ("ENTAILED" if all(values) else "REFUTED" if not any(values) else "UNKNOWN"),None

def reason_cited(premises,target_text):
    if not 1<=len(premises)<=MAX_PREMISES:raise ValueError("۱ تا ۸ فرض مشخص لازم است.")
    if not is_explicit_categorical(target_text) or (target:=parse_premise(target_text)) is None:
        raise ValueError("نتیجهٔ مورد پرسش باید گزارهٔ دسته‌ای صریح باشد.")
    statements=tuple(dict.fromkeys(p.statement for p in premises))
    parsed=tuple(parse_premise(s) for s in statements)
    if not all(parsed) or not any(p[0]=="rule" for p in parsed):
        raise ValueError("حداقل یک قاعدهٔ دسته‌ای صریح لازم است.")
    expected,witness=finite_verdict(parsed,target)
    # For an inconsistent named individual unrelated to the asked target,
    # ask the shared solver for an actual inconsistency proof for that name.
    proof_target=target
    if witness is not None:
        category=next(b for k,a,b,_ in parsed if k=="fact" and a==witness)
        proof_target=("fact",witness,category,True)
    result=solve_premises(statements,proof_target)
    if result is None or result.status!=expected:
        raise ArithmeticError("categorical_verdict_mismatch")
    if any(s not in statements for s in result.proof):
        raise ArithmeticError("unbound_proof_step")
    if expected!="UNKNOWN":
        proof_rows=tuple(parse_premise(s) for s in result.proof)
        verified,_=finite_verdict(proof_rows,target)
        if verified!=expected:
            raise ArithmeticError("insufficient_proof")
    elif result.proof:
        raise ArithmeticError("unexpected_unknown_proof")
    return result,witness

def format_cited(result,witness,premises,target):
    if witness is not None:
        header=f"فرض‌ها دربارهٔ «{witness}» متناقض‌اند؛ نتیجهٔ قطعی برای «{target}» نمی‌دهم."
        content=result.answer
    else:
        header="استنتاج مشروط به فرض‌های انتخابی، نه تأیید حقیقت آن‌ها."
        content=result.answer
    lines=[header,content,"منابع مقدمات انتخاب‌شده:"]
    for p in premises:
        role="در اثبات" if p.statement in result.proof else "فرض انتخابی"
        lines.append(f"• {p.scope}، سطر {p.line} (هدف {p.goal_id}، شاهد {p.digest[:16]}؛ {role}): {p.text}")
    lines.append("شواهد تاریخی‌اند؛ فایل‌ها دوباره خوانده نشدند و هیچ فرضی به دانش عمومی افزوده نشد.")
    if witness is not None:lines.insert(0,"استنتاج مشروط به فرض‌های انتخابی.")
    return "\n".join(lines)
