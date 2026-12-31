"""Pure, bounded observation-request grammar for existing local tools.

A mention, question about a concept, reported command or negation is not an
instruction to inspect local data. No tool is executed by this module.
"""
from dataclasses import dataclass
import re
from core.persian_text import normalize_prose, mask_literals, ambiguous_action_text


@dataclass(frozen=True)
class ReadIntent:
    kind: str = "none"
    tool: str = ""
    arguments: tuple = ()
    slot: str = ""

    def candidate(self):
        return (self.tool,dict(self.arguments)) if self.kind=="request" else (None,{})


_POLITE=r"(?:لطفا|خواهش می کنم|please)"
_SHOW=r"(?:(?:را|رو) )?(?:بگو|نشان بده|نمایش بده|بخوان|بررسی کن|چک کن|بیار)"
_DEVICE=r"(?:سیستم|کامپیوتر|رایانه|لپ تاپ)(?:م| من| فعلی)?"
_AMOUNT=r"(?:چقدره|چقدر است|چقدر هست|چنده|چند(?: درصد| گیگ(?:ابایت)?| گیگابایت)?(?: است| هست| داره| دارد| دارم|ه)?)"
_WHAT=r"(?:چی|چیه|چیست|چه مدلی است|کدومه)"
_LOCAL_PROJECT=r"پروژه(?: ایران| فعلی| خودت)?"
_READ_MENTION=re.compile(r"(?<!\w)(?:رم|ram|cpu|پردازنده|باتری|battery|مشخصات سیستم|مشخصات کامپیوتر|سیستم من|کامپیوتر من|ساختار پروژه|فایل(?: های)? پروژه|فهرست فایل|لیست فایل|حافظه را جستجو|در حافظه جستجو|memory search|system information|ساعت|تاریخ)(?!\w)",re.I)


def classify_read(text):
    raw=str(text or "").strip()
    norm=normalize_prose(raw,joiners="space")
    low=norm.lower().rstrip("؟?!.").strip()
    masked=mask_literals(low)
    mentions=bool(_READ_MENTION.search(masked))
    if ambiguous_action_text(raw):
        return ReadIntent("mention" if mentions else "none")
    from core.tool_router import is_clock_query
    if is_clock_query(norm):
        return ReadIntent("request","time_now",slot="clock")
    def request(tool,slot="",**kwargs):
        return ReadIntent("request",tool,tuple(kwargs.items()),slot)
    s=re.sub(rf"^{_POLITE}[،, ]+","",low)
    if re.fullmatch(rf"مشخصات {_DEVICE}(?: {_SHOW}| {_WHAT})?",s) or re.fullmatch(r"(?:get |show )?system (?:info|information)",s):
        return request("system_info","system")
    # Capacity/model requests refer to a particular device, not the concept RAM/CPU.
    ram=r"(?:رم|ram)"
    if (re.fullmatch(rf"{ram}(?:م| من| {_DEVICE})? {_AMOUNT}",s)
            or re.fullmatch(rf"(?:چقدر|چند گیگ(?:ابایت)?) {ram}(?: دارم| {_DEVICE} (?:داره|دارد))",s)):
        return request("system_info","ram",section="ram")
    cpu=r"(?:پردازنده|cpu)"
    if re.fullmatch(rf"(?:مدل )?{cpu}(?:م| من| {_DEVICE}) {_WHAT}",s):
        return request("system_info","cpu",section="cpu")
    battery=rf"باتری(?: {_DEVICE})?"
    if (re.fullmatch(rf"وضعیت {battery}(?: {_SHOW}| {_WHAT}| {_AMOUNT})?",s)
            or re.fullmatch(rf"{battery} {_AMOUNT}",s)
            or re.fullmatch(r"(?:get |show )?battery status",s)):
        return request("get_battery","battery")
    # Inventory vs summary are different requested fields. Only this local
    # IRAN project is in the registry; never silently substitute it for another.
    if (re.fullmatch(rf"(?:لیست|فهرست) فایل(?: ها| های)?(?: {_LOCAL_PROJECT})?(?: {_SHOW})?",s)
            or re.fullmatch(rf"فایل(?: ها| های) {_LOCAL_PROJECT} {_SHOW}",s)
            or re.fullmatch(rf"چه فایل هایی (?:در|داخل) {_LOCAL_PROJECT} (?:هست|هستند|وجود دارد)",s)):
        return request("project_files","files")
    if (re.fullmatch(rf"ساختار {_LOCAL_PROJECT}(?: {_SHOW})?",s)
            or re.fullmatch(rf"خلاصه {_LOCAL_PROJECT}(?: {_SHOW})?",s)):
        return request("project_summary","summary")
    # Extract a bounded search term, not the entire instruction. Retain
    # exact quoted case/spacing, and require the outer request to match.
    search_norm=re.sub(rf"^{_POLITE}[،, ]+","",norm.rstrip("؟?!.").strip(),flags=re.I)
    m=re.fullmatch(r"در حافظه (?:درباره|برای) (.+?) (?:جستجو کن|پیدا کن)",search_norm,re.I)
    if not m:m=re.fullmatch(r"حافظه (?:را|رو) (?:برای|درباره) (.+?) (?:جستجو کن|بگرد)",search_norm,re.I)
    if not m:m=re.fullmatch(r"memory search\s*:\s*(.+)",search_norm,re.I)
    if m:
        query=m[1].strip()
        pairs={"«":"»",'"':'"',"“":"”","'":"'"}
        quoted=bool(query and query[0] in pairs and query[-1]==pairs[query[0]])
        if quoted:query=query[1:-1]
        if (0<len(query.strip())<=160 and (quoted or not re.search(r"[؟?؛;\n]|(?:^| )(?:اگر|اگه|نکن|نباید|نمی خوام|نمیخواهم)(?: |$)",query))):
            return request("memory_search","memory",query=query,limit=8)
        return ReadIntent("clarify",slot="memory")
    if re.fullmatch(r"(?:حافظه (?:را|رو) (?:جستجو کن|بگرد)|در حافظه جستجو کن|memory search)",s):
        return ReadIntent("clarify",slot="memory")
    return ReadIntent("mention" if mentions else "none")
