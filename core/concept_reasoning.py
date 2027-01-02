"""Compose comparisons and explicit mechanism sequences over local evidence.

No fuzzy retrieval, unbounded causal chaining or inferred superiority.
Curated seed provenance is checked against the exact live graph tuple;
optional double-approved claims use a small typed fact grammar. No new facts
are written by answering.
"""
from dataclasses import dataclass
import re
from core.answer_provenance import normalize
from core.approved_reasoning import verified_bundle_claims
from core.concept_seeds import SEEDS,ALIASES,seed_reference
from core.verified_relations import nominal

DIMENSIONS=("نوع","کاربرد","زبان پایه","ویژگی","جهت تغییر","محل تغییر","شرط وقوع")
MECHANISM=("سازوکار ۱","سازوکار ۲","سازوکار ۳","عامل موثر")
ALL=DIMENSIONS+MECHANISM


def norm(text):
    return normalize(text).strip(" ؟?!.،").casefold()


def canonical(name):
    k=norm(name)
    for label,aliases in ALIASES.items():
        if k in {norm(a) for a in aliases}:return label
    return k


@dataclass(frozen=True)
class Fact:
    subject:str
    dimension:str
    value:str
    source:str
    positive:bool=True
    quote:str=""
    reference:str=""
    blocked:bool=False

    def evidence(self):
        return {"subject":self.subject,"predicate":"concept:"+self.dimension,
                "object":self.quote or self.value,"source":self.source,"resolved":True,
                **({"concept_reference":self.reference} if self.reference else {})}


def _approved(row):
    # Literal explicit typed assertions only. Preserve exact source claim;
    # do not treat a prose mention as a definition or a causal edge.
    raw=row["claim"].strip().rstrip(".؛")
    fields="|".join(re.escape(norm(d)) for d in ALL)
    m=re.fullmatch(rf"({fields}) (.+?)\s*:\s*(.+?) (است|هست|نیست)",norm(raw))
    if not m or not nominal(m[2]) or len(m[3])>140:return None
    if any(c in m[3] for c in (";","؛","«","»","؟","?","\n",":")):return None
    if re.search(r"\b(?:اگر|شاید|احتمالا|فرض|دستور|اجرا کن)\b",m[3]):return None
    dim=next(d for d in ALL if norm(d)==m[1])
    return Fact(canonical(m[2]),dim,m[3],"trusted_knowledge:"+row["bundle_id"],m[4]!="نیست",raw)


def _facts(runtime):
    # Exact allowlisted seed rows only; conflicting active graph values
    # cannot upgrade to evidence by merely reusing the seed's source label.
    rows=runtime.knowledge.facts
    for seed in SEEDS:
        found=[f for f in rows if f.get("subject")==seed.subject and f.get("predicate")==seed.predicate
               and not f.get("superseded")]
        exact=next((f for f in found if seed_reference(f) and f.get("object")==seed.value),None)
        if exact is None:continue
        blocked=bool(exact.get("contradicted_by") or any(f.get("object")!=seed.value for f in found))
        yield Fact(seed.subject,seed.dimension,seed.value,seed.source,
                   reference=seed_reference(exact),blocked=blocked)
    for row in verified_bundle_claims(runtime):
        fact=_approved(row)
        if fact:yield fact


def select(facts,subject,dimension):
    found=[f for f in facts if f.subject==subject and f.dimension==dimension]
    positives={norm(f.value):f for f in found if f.positive and not f.blocked}
    negatives={norm(f.value) for f in found if not f.positive}
    if any(f.blocked for f in found) or len(positives)>1 or positives.keys()&negatives:
        return "conflict",None
    if not positives:return "missing",None
    # Prefer exact curated citation when duplicates are normalized equal.
    value=next(iter(positives))
    best=next((f for f in found if f.positive and f.reference and norm(f.value)==value),positives[value])
    return "ok",best


def _parse(text):
    s=norm(text)
    if len(s)>240 or any(c in s for c in ("؛",";","«","»",'"',":","\n")):return None
    m=re.fullmatch(r"(?:فرق|تفاوت)(?: بین)? (.+?) و (.+?) (?:چیه|چیست|چه فرقی دارند|چه تفاوتی دارند)",s)
    if m and nominal(m[1]) and nominal(m[2]):return "compare",canonical(m[1]),canonical(m[2])
    m=re.fullmatch(r"مقایسه مفهومی (.+?) و (.+?)",s)
    if m and nominal(m[1]) and nominal(m[2]):return "explicit_compare",canonical(m[1]),canonical(m[2])
    m=re.fullmatch(r"چرا (.+)",s)
    if m:
        name=canonical(m[1])
        if name in ALIASES:return "explain",name,None
    m=re.fullmatch(r"(سازوکار|مکانیسم|علت) (.+?) (?:چیه|چیست|چگونه است)",s)
    if m:
        name=canonical(m[2])
        if m[1]=="علت" and name not in ALIASES:return None
        return "explicit_explain",name,None
    return None


def _sources(facts):
    lines=[]
    refs=list(dict.fromkeys(f.reference for f in facts if f.reference))
    quotes=list(dict.fromkeys(f.quote for f in facts if f.quote))
    if refs:lines.append("منابع آموزشی ثبت‌شده (خواندن اینترنتی تازه انجام نشد): "+"، ".join(refs))
    if quotes:lines.append("ادعاهای تأییدشدهٔ مرتبط: "+"؛ ".join(quotes))
    return "\n".join(lines)


def answer_concept(runtime,text):
    parsed=_parse(text)
    if parsed is None:return None
    mode,a,b=parsed
    facts=list(_facts(runtime))
    known={f.subject for f in facts}|set(ALIASES)
    if mode=="compare" and not ({a,b}&known):return None
    if mode=="explain" and a not in known:return None
    chosen=[]
    if mode.endswith("compare"):
        if a==b:
            return "UNKNOWN: دو نام به یک مفهوم اشاره می‌کنند؛ دو مفهوم متفاوت مشخص کن.",[]
        if a not in known or b not in known:
            return "UNKNOWN: برای مقایسهٔ هر دو مفهوم شاهد ساختاریافته کافی ندارم.",[]
        lines=[f"مقایسهٔ {a} و {b} بر اساس ابعاد ثبت‌شده:"]
        shared=0;conflict=False
        for dim in DIMENSIONS:
            sa,fa=select(facts,a,dim);sb,fb=select(facts,b,dim)
            if sa==sb=="missing":continue
            if "conflict" in (sa,sb):
                conflict=True;lines.append(f"• {dim}: شواهد متعارض‌اند؛ نتیجه قطعی نمی‌دهم.");continue
            if sa==sb=="ok":
                shared+=1;chosen.extend((fa,fb))
                if norm(fa.value)==norm(fb.value):lines.append(f"• {dim}: هر دو، {fa.value}.")
                else:lines.append(f"• {dim}: {a}، {fa.value}؛ {b}، {fb.value}.")
            else:
                fact=fa or fb;chosen.append(fact)
                other=b if fa else a
                if dim=="زبان پایه" and canonical(fact.value)==other:
                    lines.append(f"• ارتباط ثبت‌شده: {fact.subject} از {fact.value} به عنوان زبان پایه استفاده می‌کند.")
                else:lines.append(f"• {dim}: {fact.subject}، {fact.value}؛ برای مفهوم دیگر شاهدی ندارم.")
        if not shared:return "UNKNOWN: بُعد مشترکِ دارای شاهد سازگار برای مقایسه ندارم."+(" شواهد متعارض‌اند." if conflict else ""),[]
        lines.append("این مقایسه فقط دربارهٔ همین ابعاد ثبت‌شده است؛ برتری کلی یا ویژگی‌های ثبت‌نشده را نتیجه نمی‌گیرم.")
    else:
        lines=[f"سازوکار ثبت‌شدهٔ {a}:"]
        # Mechanism fields are deliberately ordered source-backed premises;
        # never bridge missing links or treat associative graph paths as causes.
        stages=[]
        for dim in MECHANISM[:3]:
            status,fact=select(facts,a,dim);stages.append((status,fact))
        if any(s=="conflict" for s,_ in stages):
            return "UNKNOWN: شواهد سازوکار متعارض‌اند.",[]
        # At least two consecutive steps and no interior gap.
        requires_third=any(seed.subject==a and seed.dimension==MECHANISM[2] for seed in SEEDS)
        if stages[0][0]!="ok" or stages[1][0]!="ok" or (requires_third and stages[2][0]!="ok"):
            return "UNKNOWN: برای توضیح سازوکار، مراحل مستند کافی ندارم.",[]
        for _,fact in stages:
            if fact:chosen.append(fact);lines.append(f"• {fact.value}.")
        for dim in ("جهت تغییر","شرط وقوع","عامل موثر"):
            status,fact=select(facts,a,dim)
            if status=="ok":chosen.append(fact);lines.append(f"• {dim}: {fact.value}.")
            elif status=="conflict":lines.append(f"• {dim}: شواهد متعارض‌اند؛ نتیجه قطعی نمی‌دهم.")
        lines.append("این توضیح به مراحل ثبت‌شده محدود است، نه اثبات علت‌های دیگر.")
    sources=_sources(chosen)
    if sources:lines.append(sources)
    return "\n".join(lines),[f.evidence() for f in chosen]
