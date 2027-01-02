"""Exact user-selected, read-only observation for a ready tracked task."""
import re
from core.persian_numbers import DIGITS
from core.persian_text import ambiguous_action_text, hidden_numeric_boundary
from core.inspection_goal import valid_text_query, valid_text_scope, valid_csv_scope, valid_column

KEY="plan_observation_preview"
PREVIEW=("پیش نمایش مشاهده برنامه ","پیش‌نمایش مشاهده برنامه ")
CONFIRM=("تایید مشاهده برنامه ","تأیید مشاهده برنامه ")
COMPLETION_SUFFIX="؛ معیار تکمیل همین کار: همین جستجو"


def classify_observation(raw):
    from core.inspection_goal import InspectionIntent
    if not raw.startswith(PREVIEW+CONFIRM+("وضعیت مشاهده ",)):return None
    bad=InspectionIntent("plan_observation_invalid")
    if len(raw)>450 or ambiguous_action_text(raw) or hidden_numeric_boundary(raw) or any(c in raw for c in ("؟","?","«","»",'"',"'",'\r','\n','\u200b')):
        return bad
    if raw.startswith(PREVIEW):
        # Translate only the numeric ID, never change the literal pathname.
        full=raw.endswith(COMPLETION_SUFFIX)
        query_text=raw[:-len(COMPLETION_SUFFIX)] if full else raw
        csv=re.fullmatch(r"پیش[ ‌]نمایش مشاهده برنامه ([0-9۰-۹٠-٩]{1,9}) کار (.+?)؛ تحلیل فایل (.+?) ستون (.+?)؛ (بدون گروه بندی|گروه بندی ستون (.+?))؛ معیار تکمیل همین کار: همین تحلیل",raw)
        if (csv and not csv[1].translate(DIGITS).startswith("0") and valid_text_query(csv[2])
                and valid_csv_scope(csv[3]) and valid_column(csv[4])
                and (csv[6] is None or valid_column(csv[6])) and csv[4]!=csv[6]):
            return InspectionIntent("plan_observation_preview",goal_id=int(csv[1].translate(DIGITS)),subject=csv[2],
                                    scope=csv[3],column=csv[4],group=csv[6] or "",kind="linked_csv_analysis",complete_observation=True)
        original=re.fullmatch(r"پیش[ ‌]نمایش مشاهده برنامه ([0-9۰-۹٠-٩]{1,9}) کار (.+?)؛ جستجوی واژه(?:‌| )?های (.+?) در فایل (.+)",query_text)
        if (original and not original[1].translate(DIGITS).startswith("0") and valid_text_query(original[2]) and valid_text_query(original[3])
                and valid_text_scope(original[4])):
            return InspectionIntent("plan_observation_preview",goal_id=int(original[1].translate(DIGITS)),subject=original[2],query=original[3],scope=original[4],complete_observation=full)
    elif raw.startswith(CONFIRM):
        m=re.fullmatch(r"ت(?:ا|أ)یید مشاهده برنامه ([0-9a-f]{32})",raw)
        if m:return InspectionIntent("plan_observation_confirm",query=m[1])
    else:
        m=re.fullmatch(r"وضعیت مشاهده ([1-9][0-9]{0,8})",raw.translate(DIGITS))
        if m:return InspectionIntent("plan_observation_status",goal_id=int(m[1]))
    return bad
