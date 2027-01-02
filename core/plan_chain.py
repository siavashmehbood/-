"""Exact two-step lexical/numeric criterion workflow; no arbitrary actions."""
import re
from core.persian_numbers import DIGITS
from core.persian_text import ambiguous_action_text, hidden_numeric_boundary
from core.inspection_goal import valid_text_query,valid_text_scope,valid_csv_scope,valid_column

KEY="plan_chain_preview"
PREVIEW=("پیش نمایش زنجیره تکمیل برنامه ","پیش‌نمایش زنجیره تکمیل برنامه ")
CONFIRM=("تایید زنجیره تکمیل ","تأیید زنجیره تکمیل ")


def classify_chain(raw):
    from core.inspection_goal import InspectionIntent
    if not raw.startswith(PREVIEW+CONFIRM):return None
    bad=InspectionIntent("plan_chain_invalid")
    if (len(raw)>650 or ambiguous_action_text(raw) or hidden_numeric_boundary(raw)
            or any(c in raw for c in ("؟","?","«","»",'"',"'",'\r','\n'))):
        return bad
    if raw.startswith(CONFIRM):
        m=re.fullmatch(r"ت(?:ا|أ)یید زنجیره تکمیل ([0-9a-f]{32})",raw)
        return InspectionIntent("plan_chain_confirm",query=m[1]) if m else bad
    parts=raw.split("؛")
    if len(parts)!=3:return bad
    m=re.fullmatch(r"پیش[ ‌]نمایش زنجیره تکمیل برنامه ([0-9۰-۹٠-٩]{1,9})",parts[0].strip())
    if not m or m[1].translate(DIGITS).startswith("0"):return bad
    steps=[]
    for part in parts[1:]:
        item=re.fullmatch(r"کار (.+?)\s*: جستجوی واژه(?:‌| )?های (.+?) در فایل (.+)",part.strip())
        if item and valid_text_query(item[1]) and valid_text_query(item[2]) and valid_text_scope(item[3]):
            steps.append((item[1],item[2],item[3]));continue
        csv=re.fullmatch(r"کار (.+?)\s*: تحلیل فایل (.+?) ستون (.+?)، (بدون گروه بندی|گروه بندی ستون (.+))",part.strip())
        if (not csv or not valid_text_query(csv[1]) or not valid_csv_scope(csv[2]) or not valid_column(csv[3])
                or (csv[5] is not None and not valid_column(csv[5])) or csv[3]==csv[5]):return bad
        steps.append((csv[1],csv[2],csv[3],csv[5] or ""))
    return InspectionIntent("plan_chain_preview",goal_id=int(m[1].translate(DIGITS)),batch_steps=tuple(steps))
