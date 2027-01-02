"""Persistent evidence dossier: references only, no new file reads or learning.

Each selected prior observation is independently replay-validated and bound
to the original identity and exact matched lines. The existing GoalStore is
the only persistent record; the shared document reasoner owns field answers.
"""
from dataclasses import dataclass
import hashlib
import json

from core.document_reasoning import (DocumentAnswer, DocumentSnapshot,
                                     MAX_DOCUMENT_SOURCES, answer, format_answer,
                                     norm_key, verify_answer)
from core.inspection_goal import valid_text_query
from persistence import StateCorruptionError
from runtime.document_answers import completed_snapshot

KIND="text_evidence_dossier"
SCOPE="historical_text_collection"
VERSION=1
MAX_KEYS=5
MAX_REPORT_CHARS=24000


@dataclass(frozen=True)
class DossierReport:
    goal_id: int
    snapshots: tuple[DocumentSnapshot,...]
    fields: tuple[tuple[str,DocumentAnswer],...]


def _digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
                                     separators=(",",":")).encode("utf-8")).hexdigest()


def _member(snapshot):
    return {"goal_id":snapshot.goal_id,"scope":snapshot.scope,"query":snapshot.query,
            "digest":snapshot.digest,"count":snapshot.count,"lines_digest":_digest(snapshot.lines)}


def _parameters(snapshots):
    members=[_member(s) for s in snapshots]
    return {"version":VERSION,"members":members,"proof":_digest(members)}


def _title(ids):
    return "پرونده مستند از هدف‌های "+ "، ".join(map(str,ids))


def _valid_ids(ids):
    return (2<=len(ids)<=MAX_DOCUMENT_SOURCES and all(type(gid) is int and 1<=gid<=999999999 for gid in ids)
            and len(set(ids))==len(ids))


def load_dossier(runtime,gid):
    if type(gid) is not int or gid<1:
        raise ValueError("شناسهٔ پرونده معتبر نیست.")
    rows=[g for g in runtime.goals.list() if g.get("id")==gid]
    if len(rows)!=1 or rows[0].get("kind")!=KIND or rows[0].get("status")!="completed" or rows[0].get("scope")!=SCOPE:
        raise ValueError(f"پروندهٔ مستند معتبر با شناسهٔ {gid} وجود ندارد.")
    p=rows[0].get("parameters")
    if not isinstance(p,dict) or set(p)!={"version","members","proof"} or type(p["version"]) is not int or p["version"]!=VERSION:
        raise ValueError("رسید پروندهٔ مستند معتبر نیست.")
    members=p["members"]
    if not isinstance(members,list) or not all(isinstance(m,dict) for m in members):
        raise ValueError("رسید پروندهٔ مستند معتبر نیست.")
    ids=tuple(m.get("goal_id") for m in members)
    if not _valid_ids(ids) or ids!=tuple(sorted(ids)):
        raise ValueError("شناسه‌های شواهد پرونده معتبر نیستند.")
    if p["proof"]!=_digest(members) or rows[0].get("title")!=_title(ids):
        raise ValueError("رسید پروندهٔ مستند معتبر نیست.")
    snapshots=tuple(completed_snapshot(runtime,source_id) for source_id in ids)
    if p!=_parameters(snapshots):
        raise ValueError("شاهد اولیهٔ پرونده تغییر کرده یا معتبر نیست؛ پروندهٔ تازه لازم است.")
    return rows[0],snapshots


def create_dossier(runtime,ids):
    if not _valid_ids(ids):
        raise ValueError("۲ تا ۸ شناسهٔ هدف متفاوت لازم است.")
    ids=tuple(sorted(ids))
    snapshots=tuple(completed_snapshot(runtime,gid) for gid in ids)
    params=_parameters(snapshots)
    # The same set of historical receipts is idempotent, independent of order.
    # Never silently replace or reuse a corrupted prior collection.
    prior=[]
    for row in runtime.goals.list():
        if row.get("kind")!=KIND:continue
        if row.get("title")==_title(ids):
            prior.append(row)
            continue
        other=row.get("parameters") or {}
        if not isinstance(other,dict):continue
        members=other.get("members")
        if isinstance(members,list) and all(isinstance(m,dict) for m in members):
            existing=tuple(m.get("goal_id") for m in members)
            if len(existing)==len(ids) and all(type(x) is int for x in existing) and tuple(sorted(existing))==ids:
                prior.append(row)
    if len(prior)>1:
        raise ValueError("چند پرونده برای این شواهد ثبت شده؛ شناسهٔ مشخص لازم است.")
    if prior:
        row,observed=load_dossier(runtime,prior[0]["id"])
        if _parameters(observed)!=params:
            raise ValueError("رسید پروندهٔ مستند معتبر نیست.")
        return row,observed
    row=runtime.goals.add(_title(ids),
                          status="completed",scope=SCOPE,kind=KIND,parameters=params)
    return row,snapshots


def report_dossier(runtime,gid,keys,*,internal_schedule=False,internal_quote=False,internal_grade=False):
    limit=15 if internal_quote else 13 if internal_grade else 8 if internal_schedule else MAX_KEYS
    if (not 1<=len(keys)<=limit or not all(valid_text_query(k) for k in keys)
            or len({norm_key(k) for k in keys})!=len(keys)):
        raise ValueError("کلیدهای برنامه باید معتبر و متفاوت باشند." if internal_schedule or internal_quote or internal_grade else "۱ تا ۵ کلید معتبر و متفاوت لازم است.")
    _,snapshots=load_dossier(runtime,gid)
    fields=[]
    for key in keys:
        result=answer(key,snapshots)
        if not verify_answer(key,snapshots,result):
            raise ArithmeticError("unverified_dossier_field")
        fields.append((key,result))
    return DossierReport(gid,snapshots,tuple(fields))


def _format_dossier(row,snapshots):
    lines=[f"پرونده مستند {row['id']} | {len(snapshots)} شاهد تاریخی ثبت‌شده:"]
    for s in snapshots:
        note="؛ شاهد محدود" if s.count!=len(s.lines) else ""
        lines.append(f"• هدف {s.goal_id}: {s.scope}، واژه‌های «{s.query}»، {len(s.lines)} از {s.count} سطر، شاهد {s.digest[:16]}{note}")
    lines.append("پرونده به همین شواهد تاریخی محدود است؛ فایل تازه خوانده نشده و حقیقت یا تازگی مطالب تأیید نشده.")
    lines.append(f"برای پرسیدن بنویس: «پاسخ مستند پرونده {row['id']} کلیدهای نام کلید اول، نام کلید دوم».")
    return "\n".join(lines)


def format_field_sources(report):
    # Avoid drowning a usable decision in repeated copies of the same
    # disclaimer. Keep every distinct accepted field receipt, including
    # conflicting alternatives and all missing/incomplete-source notices.
    lines=[]
    for key,result in report.fields:
        if result.status not in {"SUPPORTED","AGREEMENT"}:
            lines.append(format_answer(key,report.snapshots,result))
            continue
        seen=set()
        for c in result.claims:
            identity=(c.scope,c.digest,c.line,c.key,c.value)
            if identity in seen:continue
            seen.add(identity)
            lines.append(f"• {c.scope}، سطر {c.line} (هدف {c.goal_id}؛ شاهد {c.digest[:16]}): {c.key}: {c.value}")
    return "\n".join(lines)


def format_report(report):
    good=[];unresolved=[]
    for key,result in report.fields:
        if result.status in {"AGREEMENT","SUPPORTED"}:
            good.append(f"• {key}: {result.claims[0].value}")
        else:
            reason={"CONFLICT":"تعارض","INCOMPLETE":"شاهد ناقص","MISSING":"بدون شاهد"}[result.status]
            unresolved.append(f"• {key}: {reason}؛ نیاز به بررسی")
    lines=[f"پرونده مستند {report.goal_id} | جمع‌بندی {len(report.fields)} کلید انتخابی",
           "موارد دارای مقدار ثبت‌شده (نه تأیید حقیقت):",*(good or ["هیچ موردی."]),
           "موارد حل‌نشده:",*(unresolved or ["هیچ موردی در شواهد انتخابی."]),
           "برای موارد حل‌نشده حدس نمی‌زنم؛ هیچ اقدام یا یادگیری انجام نشد.","جزئیات هر کلید و منشأ:"]
    lines.extend(format_answer(key,report.snapshots,result) for key,result in report.fields)
    output="\n\n".join(lines)
    if len(output)>MAX_REPORT_CHARS:
        raise ValueError("گزارش بیش از حد طولانی است؛ کلیدهای کمتری انتخاب کن تا منشأها حذف نشوند.")
    return output


def handle_document_dossier(runtime,intent):
    action=intent.action
    if action=="document_dossier_invalid":
        return "۲ تا ۸ شناسهٔ هدف متفاوت یا ۱ تا ۵ کلید با جداکنندهٔ «،» بنویس؛ مانند «ساخت پرونده مستند از هدف ۱ و ۲ و ۳».","NOT_EXECUTED"
    if action in {"status","run","step","cancel"}:
        matches=[g for g in runtime.goals.list() if g.get("id")==intent.goal_id and g.get("kind")==KIND]
        if not matches:return None
        if action!="status":
            return "پرونده تاریخی است؛ اجرا یا خواندن تازه ندارد و شواهد آن حفظ می‌شوند.","NOT_EXECUTED"
        action="document_dossier_status"
    try:
        if action=="document_dossier_create":
            row,snapshots=create_dossier(runtime,intent.goal_ids)
            return _format_dossier(row,snapshots),"PASS"
        if action=="document_dossier_status":
            row,snapshots=load_dossier(runtime,intent.goal_id)
            return _format_dossier(row,snapshots),"PASS"
        if action=="document_dossier_query":
            report=report_dossier(runtime,intent.goal_id,intent.keys)
            status="PASS" if all(r.status in {"AGREEMENT","SUPPORTED"} for _,r in report.fields) else "UNKNOWN"
            return format_report(report),status
        return None
    except ValueError as exc:return str(exc),"NOT_EXECUTED"
    except (ArithmeticError,TypeError,KeyError,StateCorruptionError):
        return "پاسخ پرونده قابل تأیید نیست؛ نتیجه‌ای اعلام نمی‌کنم.","UNKNOWN"
