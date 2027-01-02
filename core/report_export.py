"""Explicit, finite preview/confirmation; never a generic file-write intent."""
import re
from core.persian_text import ambiguous_action_text, hidden_numeric_boundary
from core.persian_numbers import DIGITS

KEY = "document_report_export_preview"
_PREVIEW = ("پیش نمایش گزارش برنامه ", "پیش‌نمایش گزارش برنامه ")
_CONFIRM = ("تایید ذخیره گزارش ", "تأیید ذخیره گزارش ")
_PATH = re.compile(r"reports/([A-Za-z0-9][A-Za-z0-9_-]{0,63})\.md", re.ASCII)
_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", re.I)


def valid_report_path(path):
    """One dedicated existing project folder; portable literal filenames only."""
    m = _PATH.fullmatch(path) if isinstance(path, str) else None
    return bool(m and not _RESERVED.fullmatch(m[1]))


def classify_export(raw):
    from core.inspection_goal import InspectionIntent
    if not raw.startswith(_PREVIEW + _CONFIRM + ("وضعیت گزارش تکمیل ",)):
        return None
    bad = InspectionIntent("document_report_export_invalid")
    if len(raw) > 350 or ambiguous_action_text(raw) or hidden_numeric_boundary(raw):
        return bad
    if raw.startswith(_PREVIEW):
        from core.inspection_goal import valid_text_query
        linked = re.fullmatch(r"پیش[ ‌]نمایش گزارش برنامه ([0-9۰-۹٠-٩]{1,9}) کار (.+?) در فایل (.+?)؛ معیار تکمیل همین کار: همین گزارش",raw)
        if linked and valid_text_query(linked[2]) and valid_report_path(linked[3]):
            gid=linked[1].translate(DIGITS)
            if not gid.startswith("0"):
                return InspectionIntent("document_report_export_preview",scope=linked[3],goal_id=int(gid),
                                        subject=linked[2],complete_observation=True)
        match = re.fullmatch(r"پیش[ ‌]نمایش گزارش برنامه ([0-9۰-۹٠-٩]{1,9}) در فایل (.+)", raw)
        if match and valid_report_path(match[2]):
            gid = match[1].translate(DIGITS)
            if not gid.startswith("0"):
                return InspectionIntent("document_report_export_preview", scope=match[2], goal_id=int(gid))
    elif raw.startswith("وضعیت گزارش تکمیل "):
        match=re.fullmatch(r"وضعیت گزارش تکمیل ([1-9][0-9]{0,8})",raw.translate(DIGITS))
        if match:return InspectionIntent("document_report_export_status",goal_id=int(match[1]))
    else:
        match = re.fullmatch(r"ت(?:ا|أ)یید ذخیره گزارش ([0-9a-f]{32})", raw)
        if match:
            return InspectionIntent("document_report_export_confirm", query=match[1])
    return bad
