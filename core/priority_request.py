"""Exact typed request to choose feasible work under explicit priorities.

Only a bounded capacity, time budget, and equal or user-named weights.
No selection or task mutation happens in recognition.
"""
from dataclasses import dataclass
import re
from core.persian_numbers import NUMBER,parse_quantity_integer,DIGITS
from core.persian_text import normalize_prose,ambiguous_action_text,hidden_numeric_boundary,literal_spans

@dataclass(frozen=True)
class PriorityRequest:
    workers:int
    minutes:int
    mode:str
    weights:tuple[tuple[str,int],...]=()


def parse_priority_request(raw,*,natural=False):
    if (len(raw)>400 or ambiguous_action_text(raw) or hidden_numeric_boundary(raw)
            or literal_spans(raw) or any(c in raw for c in ("؛",";","\n","\r"))):
        return None
    q=normalize_prose(raw,joiners="space").translate(DIGITS).rstrip("؟?").strip()
    if "؟" in q or "?" in q:return None
    q=re.sub(r" (?:چیه|چی|چطور|پیشنهاد بده)$","",q)
    m=re.fullmatch(rf"با ({NUMBER}) نفر و (?:زمان باقی مانده )?({NUMBER}) دقیقه(?: (?:زمان |وقت )?(?:باقی مانده|باقی مونده|مونده))?[،,]? *(.*)",q)
    if not m:return None
    w,n=(parse_quantity_integer(m[1]),parse_quantity_integer(m[2]))
    if w is None or n is None:return None
    tail=m[3].strip()
    if natural:
        if not tail.startswith("بهترین کارها"):return None
        tail=re.sub(r"^بهترین کارها(?: (?:رو|را))?","",tail,count=1).strip()
    if not tail:return PriorityRequest(w,n,"missing")
    if tail=="با اولویت برابر":return PriorityRequest(w,n,"equal")
    if not tail.startswith("با امتیازهای "):return PriorityRequest(w,n,"invalid")
    from core.inspection_goal import valid_text_query
    pieces=re.split(r"[،,]",tail[len("با امتیازهای "):])
    weights=[]
    if not 1<=len(pieces)<=4:return PriorityRequest(w,n,"invalid")
    for piece in pieces:
        part=re.fullmatch(rf"(.+?) ({NUMBER})",piece.strip())
        if not part or not valid_text_query(part[1]):return PriorityRequest(w,n,"invalid")
        value=parse_quantity_integer(part[2])
        if value is None:return PriorityRequest(w,n,"invalid")
        weights.append((part[1],value))
    return PriorityRequest(w,n,"weighted",tuple(weights))
