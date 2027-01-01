"""Bounded relational retrieval and composition over already approved evidence.

No new learned facts are written. A relation is extracted only from one
explicit claim, never from word overlap or a graph's provenance label.
Causal edges are reported as recorded causes, not transitive scientific laws.
"""
from dataclasses import dataclass
import re

from core.approved_reasoning import verified_bundle_claims
from core.answer_provenance import normalize

# Existing runtime seed tuples, kept here as one shared allowlist for both
# runtime seeding and exact seed verification. No new world facts are added.
LOCAL_SEED_FACTS = (("ایران", "پایتخت", "تهران", .99),
                    ("فرانسه", "پایتخت", "پاریس", .99),
                    ("ایران", "نام", "ایران", .99))

RELATIONS = ("کشور محل تولد", "کشور محل ساخت", "محل تولد", "محل ساخت", "پایتخت", "کشور", "جنس", "سازنده")
# Nominal entity values with exact word boundaries. Reject uncertainty,
# conditions, non-assertive speech and internal memory namespaces.
_RESERVED = {"اگر","فرض","شاید","احتمالا","احتمالاً","ممکن","ممکنه","معمولا","معمولاً","آیا","نیست","نبود",
             "و","یا","اما","ولی","هر","هیچ","همه","تمام","من","شما","خودم","خودت","است","هست",
             "را","که","نمی","نه","فقط","تنها","باید","نباید","می","به","در","از","با","برای",
             "بعضی","برخی","اکثر","اندکی","کلیه","تمامی","باز","کن","بده","بگیر","حذف","نصب","ارسال","اجرا"}
_WORD = re.compile(r"[\wآ-ی-]{1,45}",re.UNICODE)

def norm(text):
    return normalize(text).rstrip("؟?!؛.").strip().casefold()


def nominal(s):
    words=norm(s).split()
    return bool(1<=len(words)<=7 and all(_WORD.fullmatch(w) and w not in _RESERVED for w in words))


def event(s):
    # Event can be a nominal phrase or a bounded present-tense clause.
    if nominal(s): return True
    m=re.fullmatch(r"(.+?) (?:می شود|می کند)",norm(s))
    return bool(m and nominal(m[1]))


@dataclass(frozen=True)
class Edge:
    relation:str
    subject:str
    value:str
    positive:bool
    claim:str
    source:str


def parse_claim(claim,source):
    c=norm(claim)
    if not 2<=len(c)<=300: return None
    # Positive or explicitly negative claims use the same relation key.
    # Keep the copied source sentence for the proof, not a generated fact.
    relpat="|".join(RELATIONS)
    m=re.fullmatch(rf"({relpat}) (.+?)[،,:] (.+?) (است|هست|نیست)",c)
    if m and nominal(m[2]) and nominal(m[3]):
        return Edge(m[1],m[2],m[3],m[4]!="نیست",claim,source)
    m=re.fullmatch(r"(.+?) از (.+?) ساخته شده (است|نیست)",c)
    if m and nominal(m[1]) and nominal(m[2]):
        return Edge("جنس",m[1],m[2],m[3]=="است",claim,source)
    m=re.fullmatch(r"(.+?) در (.+?) متولد شده (است|نیست)",c)
    if m and nominal(m[1]) and nominal(m[2]):
        return Edge("محل تولد",m[1],m[2],m[3]=="است",claim,source)
    m=re.fullmatch(r"(.+?) در کشور (.+?) قرار (دارد|ندارد)",c)
    if m and nominal(m[1]) and nominal(m[2]):
        return Edge("کشور",m[1],m[2],m[3]=="دارد",claim,source)
    m=re.fullmatch(r"(.+?) در (.+?) ساخته شده (است|نیست)",c)
    if m and nominal(m[1]) and nominal(m[2]):
        return Edge("محل ساخت",m[1],m[2],m[3]=="است",claim,source)
    # A direct cause is represented in reverse lookup order: effect -> cause.
    m=re.fullmatch(r"(.+?) باعث (.+?) (می شود|میشود|نمی شود|نمیشود)",c)
    if m and nominal(m[1]) and event(m[2]):
        return Edge("علت",m[2],m[1],m[3] in {"می شود","میشود"},claim,source)
    m=re.fullmatch(r"علت (?:اینکه )?(.+?)[،,:] (.+?) (است|هست|نیست)",c)
    if m and event(m[1]) and nominal(m[2]):
        return Edge("علت",m[1],m[2],m[3]!="نیست",claim,source)
    return None


def _edges(runtime):
    for row in verified_bundle_claims(runtime):
        edge=parse_claim(row["claim"],"trusted_knowledge:"+row["bundle_id"])
        if edge: yield edge
    for subject,rel,value,_ in LOCAL_SEED_FACTS:
        # Exact seed tuple must still be live in the graph. A forged seed tag,
        # a missing tuple or a superseded/conflicting seed is not proof.
        if any(f.get("subject")==subject and f.get("predicate")==rel and f.get("object")==value
               and f.get("source")=="verified_local_seed" and not f.get("superseded")
               and not f.get("contradicted_by") for f in runtime.knowledge.facts):
            yield Edge(rel,norm(subject),norm(value),True,value,"verified_local_seed")


def _query(text):
    s=norm(text)
    explicit=re.match(r"^(?:با|طبق|بر اساس) دانش ت[اأ]یید ?شده[،,]? ",s)
    if explicit:s=s[explicit.end():]
    # Ask for exact direct causes, never infer causality from correlation.
    m=re.fullmatch(r"(?:علت|دلیل) (?:اینکه )?(.+?) (?:چیست|چیه|چه چیزی است|چه بود)",s)
    if m and event(m[1]): return ("cause",m[1],(),bool(explicit))
    m=re.fullmatch(r"چه چیزی باعث (.+?) (?:می شود|میشود)",s)
    if m and event(m[1]): return ("cause",m[1],(),bool(explicit))
    m=re.fullmatch(r"چرا (.+)",s)
    if m and event(m[1]): return ("why",m[1],(),bool(explicit))
    # The interrogative form denotes the capital relation, not a new
    # fact. Restrict this synonym to a complete country-capital question;
    # keep entity names exact and use only existing verified edges.
    m=re.fullmatch(r"(?:مرکز سیاسی(?: کشور)?|پایتخت(?: کشور)?) (.+?) (?:کدام شهر است|چه شهری است|کدام شهر هست|چه شهری هست)",s)
    if m and nominal(m[1]): return ("direct_paraphrase",m[1],("پایتخت",),bool(explicit))
    m=re.fullmatch(r"مرکز سیاسی(?: کشور)? (.+?) (?:کجاست|کجا است|چیست|چیه)",s)
    if m and nominal(m[1]): return ("direct_paraphrase",m[1],("پایتخت",),bool(explicit))
    # Explicit nested relation paths. All hops must be uniquely established.
    # E.g. birth town -> country -> capital; no geographic containment
    # inference or reverse edge is invented.
    m=re.fullmatch(r"(پایتخت کشور محل (?:تولد|ساخت)|کشور محل (?:تولد|ساخت)) (.+?) (?:کجاست|کجا است|چیست|چیه)",s)
    if m and nominal(m[2]):
        path=("محل تولد" if "تولد" in m[1] else "محل ساخت","کشور")
        if m[1].startswith("پایتخت"): path+=("پایتخت",)
        return ("path",m[2],path,bool(explicit))
    m=re.fullmatch(rf"({'|'.join(RELATIONS)}) (.+?) (?:کجاست|کجا است|چیست|چیه|چه چیزی است|کیست|کیه)",s)
    if m and nominal(m[2]): return ("direct",m[2],(m[1],),bool(explicit))
    m=re.fullmatch(r"(.+?) از چه چیزی ساخته شده (?:است|هست)",s)
    if m and nominal(m[1]): return ("direct",m[1],("جنس",),bool(explicit))
    m=re.fullmatch(r"(.+?) کجا متولد شده (?:است|هست)",s)
    if m and nominal(m[1]): return ("direct",m[1],("محل تولد",),bool(explicit))
    m=re.fullmatch(r"(.+?) در کدام کشور قرار دارد",s)
    if m and nominal(m[1]): return ("direct",m[1],("کشور",),bool(explicit))
    return None


def _event_forms(s):
    out={s}
    # Controlled nominalization: «دستگاه خاموش می‌شود» -> «خاموش شدن دستگاه».
    # We do not equate other synonyms, word order or ambiguous predicates.
    m=re.fullmatch(r"(.+?) ([\wآ-ی-]+) می (شود|کند)",s)
    if m and nominal(m[1]) and nominal(m[2]):
        out.add(f"{m[2]} {'شدن' if m[3]=='شود' else 'کردن'} {m[1]}")
    return out


def _choose(edges,rel,subject):
    found=[e for e in edges if e.relation==rel and e.subject==subject]
    positives={e.value:e for e in found if e.positive}
    negatives={e.value for e in found if not e.positive}
    if negatives & positives.keys() or len(positives)>1: return "conflict",None
    if not positives: return "missing",None
    return "ok",next(iter(positives.values()))


def answer_relation(runtime,text):
    parsed=_query(text)
    if parsed is None:return None
    mode,subject,path,explicit=parsed
    if not explicit and mode=="direct" and path==("پایتخت",) and subject.startswith("کشور "):
        # Preserve existing common direct capital question (not a path).
        subject=subject.removeprefix("کشور ")
    edges=list(_edges(runtime))
    if mode in {"cause","why"}:
        matches=[e for e in edges if e.relation=="علت" and e.subject in _event_forms(subject)]
        if not matches:
            if mode=="why" and not explicit:return None
            return "UNKNOWN: برای علت این رویداد شاهد تأییدشدهٔ کافی ندارم.",[]
        positives={e.value:e for e in matches if e.positive}
        negatives={e.value for e in matches if not e.positive}
        if positives.keys() & negatives:
            return "UNKNOWN: شواهد تأییدشده دربارهٔ علت این رویداد متعارض‌اند.",[]
        if not positives or len(positives)>5:
            return "UNKNOWN: علت مثبت و مشخصی از شواهد ثبت‌شده به دست نمی‌آید.",[]
        selected=list(positives.values())
        response="در دانش تأییدشده، علت ثبت‌شده برای این رویداد: "+ "، ".join(e.value for e in selected)+"."
    else:
        current=subject;selected=[]
        # A directly stated country of birth/construction can replace the
        # first two hops, but cannot override conflicting known town evidence.
        if mode=="path":
            direct_rel="کشور "+path[0]
            direct_status,direct=_choose(edges,direct_rel,subject)
            town_status,town=_choose(edges,path[0],subject)
            country_status,country=_choose(edges,"کشور",town.value) if town_status=="ok" else ("missing",None)
            if "conflict" in (direct_status,town_status,country_status) or (
                    direct_status==country_status=="ok" and direct.value!=country.value):
                return "UNKNOWN: شواهد تأییدشده دربارهٔ کشور مورد نظر متعارض‌اند.",[]
            if country_status=="ok":
                selected=[town,country];current=country.value;path=path[2:]
            elif direct_status=="ok":
                selected=[direct];current=direct.value;path=path[2:]
        for rel in path:
            status,e=_choose(edges,rel,current)
            if status=="conflict":
                return "UNKNOWN: شواهد تأییدشده برای «"+rel+" "+current+"» پاسخ یکتای سازگار ندارند.",[]
            if status!="ok":
                if mode=="direct" and not explicit and not any(x.relation==rel and x.subject==current for x in edges):
                    return None  # existing explicitly gated structured/local fact routes
                return "UNKNOWN: برای مرحلهٔ «"+rel+" "+current+"» شاهد تأییدشدهٔ کافی ندارم.",[]
            selected.append(e);current=e.value
        if mode=="direct" and not explicit and all(e.source=="verified_local_seed" for e in selected):
            return None  # existing direct seed response unchanged
        response=f"پاسخ بر اساس رابطه‌های ثبت‌شده: {current}."
    # Exact actual claim receipts survive final verification and restarts.
    lines=[];evidence=[]
    for e in selected:
        if e.source=="verified_local_seed":
            lines.append(f"{e.relation} {e.subject}: {e.value}")
        else:
            lines.append(e.claim.rstrip(".؛"))
        evidence.append({"subject":e.subject,"predicate":e.relation,
                         "object":e.claim,"source":e.source,"resolved":True})
    return response+"\nشواهد:\n"+"\n".join(lines),evidence
