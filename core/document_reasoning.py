"""Exact key:value claims from selected historical, source-bound observations.

This is a bounded evidence operation in the existing brain, not world
knowledge. No similarity weighting, date preference, external lookup or
learning. Source disagreement remains visible even if one value repeats.
"""
from dataclasses import dataclass
from itertools import combinations
import re
from core.inspection_goal import valid_text_query
from core.answer_provenance import normalize
from tools.scoped_text import tokens,query_terms

MAX_DOCUMENT_SOURCES=8

@dataclass(frozen=True)
class DocumentSnapshot:
    goal_id:int
    scope:str
    query:str
    digest:str
    count:int
    lines:tuple[tuple[int,str],...]

@dataclass(frozen=True)
class DocumentClaim:
    goal_id:int
    scope:str
    digest:str
    line:int
    key:str
    value:str

@dataclass(frozen=True)
class DocumentAnswer:
    status:str
    claims:tuple[DocumentClaim,...]
    incomplete:tuple[int,...]
    missing:tuple[int,...]

def norm_key(key):
    return normalize(key).casefold()

def norm_value(value):
    # Orthographic and digit view, not interpretation of quantities or dates.
    # Case-sensitive values (e.g. exact names) are not folded.
    return normalize(value)

def _adequate(key,snapshot):
    return (snapshot.count==len(snapshot.lines)
            and set(query_terms(snapshot.query))<=set(tokens(key)))

def answer(key,snapshots):
    if not valid_text_query(key) or not 1<=len(snapshots)<=MAX_DOCUMENT_SOURCES:
        raise ValueError("invalid_document_question")
    target=norm_key(key);claims=[];incomplete=[];missing=[]
    for s in snapshots:
        bad=not _adequate(key,s);found=False
        for n,text in s.lines:
            label,sep,value=text.partition(":")
            label=label.strip();value=value.strip()
            if not sep or norm_key(label)!=target:continue
            if not value or not norm_value(value) or len(value)>512:bad=True;continue
            found=True
            claims.append(DocumentClaim(s.goal_id,s.scope,s.digest,n,label,value))
        if bad:incomplete.append(s.goal_id)
        elif not found:missing.append(s.goal_id)
    distinct={norm_value(c.value) for c in claims}
    if len(distinct)>1:status="CONFLICT"
    elif incomplete:status="INCOMPLETE"
    elif not claims:status="MISSING"
    elif any(a.scope.casefold()!=b.scope.casefold() and a.digest!=b.digest
             for a,b in combinations(claims,2)):status="AGREEMENT"
    else:status="SUPPORTED"
    return DocumentAnswer(status,tuple(claims),tuple(incomplete),tuple(missing))

def verify_answer(key,snapshots,result):
    """Independent whole-line parser checks exact output, omissions and status."""
    if not isinstance(result,DocumentAnswer) or not valid_text_query(key) or not 1<=len(snapshots)<=MAX_DOCUMENT_SOURCES:return False
    expected=[];uncertain=[];absent=[]
    for snap in snapshots:
        enough=(len(snap.lines)==snap.count and all(t in tokens(key) for t in query_terms(snap.query)))
        hits=[]
        for number,line in snap.lines:
            m=re.fullmatch(r"([^:]*):(.*)",line)
            if m is None or norm_key(m[1].strip())!=norm_key(key):continue
            v=m[2].strip()
            if not v or len(v)>512 or not norm_value(v):
                enough=False;continue
            hits.append((snap.goal_id,snap.scope,snap.digest,number,m[1].strip(),v))
        expected+=hits
        if not enough:uncertain.append(snap.goal_id)
        elif not hits:absent.append(snap.goal_id)
    got=[(c.goal_id,c.scope,c.digest,c.line,c.key,c.value) for c in result.claims]
    if got!=expected or tuple(uncertain)!=result.incomplete or tuple(absent)!=result.missing:return False
    values=[norm_value(x[5]) for x in expected]
    if values and any(v!=values[0] for v in values):return result.status=="CONFLICT"
    if uncertain:return result.status=="INCOMPLETE"
    if not values:return result.status=="MISSING"
    # A separate set-based check: at least two distinct paths AND byte
    # digests are required. Copies or multiple versions of one path alone
    # aren't corroboration, even when their key values agree.
    paths={x[1].casefold() for x in expected}
    digests={x[2] for x in expected}
    return result.status==("AGREEMENT" if len(paths)>1 and len(digests)>1 else "SUPPORTED")

def format_answer(key,snapshots,result):
    lines=[f"کلید: {key} | شواهد تاریخیِ هدف‌های "+ "، ".join(str(s.goal_id) for s in snapshots)]
    if result.status=="CONFLICT":
        lines.append("اطلاعات ناسازگار است؛ مقادیر متفاوت ثبت شده‌اند. هیچ‌کدام را به‌عنوان پاسخ قطعی انتخاب نمی‌کنم.")
    elif result.status=="INCOMPLETE":
        lines.append("شواهد کافی یا کامل نیست؛ پاسخ قطعی نمی‌دهم.")
    elif result.status=="MISSING":
        lines.append("شاهد ساختاریافته‌ای نیافتم؛ نبود شاهد به معنی نادرست بودن ادعا نیست.")
    else:
        lines.append(f"مقدار ثبت‌شده: {result.claims[0].value}")
        if result.status=="AGREEMENT":
            if len(snapshots)==2:lines.append("دو منبع انتخاب‌شده هم‌خوان‌اند؛ این تأیید مستقل حقیقت نیست.")
            else:lines.append("دست‌کم دو فایل با مسیر و محتوای متفاوت هم‌خوان‌اند؛ این تأیید مستقل حقیقت نیست.")
        elif len(snapshots)>1:lines.append("هم‌خوانی دو فایل مستقل تأیید نشده است.")
    # Quotes retain original values, even if they normalized to the same form.
    seen=set()
    for c in result.claims:
        identity=(c.scope,c.digest,c.line,c.key,c.value)
        if identity in seen:continue
        seen.add(identity)
        lines.append(f"• {c.scope}، سطر {c.line} (هدف {c.goal_id}؛ شاهد {c.digest[:16]}): {c.key}: {c.value}")
    if result.incomplete:
        lines.append("شاهد ناقص یا عبارت جستجو نامناسب برای کلید: هدف "+ "، ".join(map(str,result.incomplete))+"؛ جستجوی صریح و محدودتری لازم است.")
    if result.missing:
        lines.append("کلید در شاهد کامل انتخاب‌شدهٔ هدف "+ "، ".join(map(str,result.missing))+" ثبت نشده.")
    if len(snapshots)==2 and snapshots[0].scope.casefold()==snapshots[1].scope.casefold():
        lines.append("هر دو شاهد از یک مسیرند، نه دو منبع مستقل؛ ممکن است نسخه‌های زمانی متفاوت باشند.")
    elif len({s.scope.casefold() for s in snapshots})<len(snapshots):
        lines.append("شاهدهای تکراری از یک مسیر، منبع مستقل محسوب نمی‌شوند.")
    if any(a.digest==b.digest and a.scope.casefold()!=b.scope.casefold() for a,b in combinations(snapshots,2)):
        lines.append("فایل‌های دارای محتوای یکسان، شاهد مستقل اضافه محسوب نمی‌شوند.")
    lines.append("فقط سطرهای ساختاریافتهٔ کلید: مقدار از شواهد ثبت‌شده بررسی شدند؛ فایل تازه خوانده نشد و حقیقت ادعا یا تازگی آن اثبات نشده.")
    return "\n".join(lines)
