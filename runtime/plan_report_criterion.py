"""Explicit report-writing criterion, historical exact output and atomic ledger.

Only the report export route grants permission. The stored snapshot precedes
its own completion, avoiding self-reference; verification never rereads a file
or recurses into the parent ledger.
"""
from dataclasses import asdict
import hashlib
from core.document_reasoning import norm_key
from core.inspection_goal import valid_text_query
from core.report_export import valid_report_path
from tools.scoped_csv import valid_digest
from tools.scoped_report import MAX_BYTES, ExportReceipt
from runtime.verified_progress import effective, register

KIND="plan_task_report_evidence"
MODE="exact_report"
CRITERION="verified_exact_report_snapshot"
MAX_REPORTS=8


def ready(runtime,gid,task,scope):
    from runtime.plan_observation import _parent
    from runtime.document_progress import _context_from_row
    if type(gid) is not int or gid<1 or not valid_text_query(task) or not valid_report_path(scope):
        raise ValueError("نام دقیق کار و مسیر گزارش معتبر لازم است.")
    row,p,problem=_parent(runtime,gid)
    context=_context_from_row(runtime,row)
    if context is None:raise ValueError("برنامه فعال نیست.")
    names=[n for n in problem["tasks"] if norm_key(n)==norm_key(task)]
    if len(names)!=1:raise ValueError("نام دقیق کار در همین برنامه وجود ندارد.")
    name=names[0];done=effective(p)
    if name in done:raise ValueError("این کار قبلاً تکمیل شده است؛ گزارش تازه برای تکمیل آن نمی‌سازم.")
    if any(a not in done for a,b in problem["dependencies"] if b==name):
        raise ValueError("ابتدا تکمیل پیشنیازهای همین کار را ثبت کن.")
    related=[r for r in runtime.goals.list() if r.get("kind")==KIND and isinstance(r.get("parameters"),dict)
             and isinstance(r["parameters"].get("binding"),dict) and r["parameters"]["binding"].get("plan_id")==gid]
    if len(related)>=MAX_REPORTS:raise ValueError("سقف رسیدهای گزارش این برنامه پر شده است.")
    return row,p,problem,context,name


def evidence_text(runtime,row,params):
    """Verified historical metrics only: no reread, no inference of truth."""
    from runtime.plan_observation import verify_for_progress as verify
    lines=[]
    for name in effective(params):
        entry=params.get("verified",{}).get(name)
        if not entry:continue
        receipt=verify(runtime,row["id"],params["proof"],name,entry)
        label=f"• {name} | شاهد {entry['observation_id']} | فایل {receipt['scope']}"
        mode=receipt["completion_mode"]
        if mode=="exact_search":
            lines.extend((label,f"  واژه‌ها: {receipt['query']} | تطابق: {receipt['match_count']} از {receipt['line_count']} سطر",
                          f"  SHA-256 منبع تاریخی: {receipt['file_digest']}"))
        elif mode=="exact_csv":
            def metric(m):
                return f"تعداد {m['count']} | جمع {m['total']} | میانگین {m['mean']} | کمینه {m['min']} | بیشینه {m['max']}"
            lines.extend((label,f"  ستون {receipt['column']} | "+metric(receipt["overall"])))
            if receipt["group"]:
                lines.append(f"  گروه‌بندی ستون {receipt['group']}:")
                lines.extend("  "+g+": "+metric(m) for g,m in receipt["groups"].items())
            lines.append(f"  SHA-256 منبع تاریخی: {receipt['file_digest']}")
        elif mode==MODE:
            lines.extend((label,f"  گزارش تاریخی قبلی: {receipt['size']} بایت | SHA-256: {receipt['digest']}"))
        else:raise ValueError("نوع رسید تکمیل مستقل مشخص نیست.")
    return "\n".join(lines) or "هیچ معیار مستقل قبلی ثبت نشده است."


def binding(context,task,scope,data,directory):
    return {"version":1,"plan_id":context["goal_id"],"task":task,"scope":scope,
            "plan_proof":context["receipt_proof"],"progress_proof":context["progress_proof"],
            "criterion":CRITERION,"completion_mode":MODE,"directory":directory,
            "content_digest":hashlib.sha256(data).hexdigest(),"size":len(data)}


def _title(b):
    from runtime.document_progress import _digest
    return f"گزارش تکمیل برنامه {b['plan_id']} کار {b['task']} | {_digest(b)}"


def completion(b,receipt):
    from runtime.document_progress import _digest
    if not isinstance(receipt,ExportReceipt) or receipt.status not in {"CREATED_VERIFIED","EXISTING_UNCHANGED"}:
        raise ValueError("رسید خروجی معتبر نیست.")
    value=asdict(receipt)
    if (value["scope"]!=b["scope"] or value["digest"]!=b["content_digest"] or value["size"]!=b["size"]
            or type(value["size"]) is not int):
        raise ValueError("رسید خروجی با گزارش مجاز یکسان نیست.")
    value["readback"]="exact_bytes_independently_verified"
    return {**value,"proof":_digest({"binding":b,"completion":value})}


def validated(row):
    from runtime.document_progress import _digest
    p=row.get("parameters")
    if (row.get("kind")!=KIND or row.get("status")!="completed" or type(row.get("id")) is not int
            or row["id"]<1 or not isinstance(p,dict) or set(p)!={"binding","binding_proof","body","completion"}):
        raise ValueError("رسید گزارش تکمیل معتبر نیست.")
    b=p["binding"];body=p["body"];c=p["completion"]
    try:
        if (not isinstance(b,dict) or set(b)!={"version","plan_id","task","scope","plan_proof","progress_proof","criterion","completion_mode","directory","content_digest","size"}
                or type(b["version"]) is not int or b["version"]!=1 or type(b["plan_id"]) is not int or b["plan_id"]<1
                or not valid_text_query(b["task"]) or not valid_report_path(b["scope"])
                or b["criterion"]!=CRITERION or b["completion_mode"]!=MODE
                or not valid_digest(b["plan_proof"]) or not valid_digest(b["progress_proof"])
                or not valid_digest(b["content_digest"]) or type(b["size"]) is not int or not 1<=b["size"]<=MAX_BYTES
                or not isinstance(b["directory"],list) or len(b["directory"])!=2
                or any(not isinstance(x,list) or len(x)!=2 or any(type(n) is not int for n in x) or x[1]<=0 for x in b["directory"])
                or row["scope"]!=b["scope"] or row["title"]!=_title(b) or p["binding_proof"]!=_digest(b)
                or not isinstance(body,str) or len(body.encode("utf-8"))!=b["size"]
                or hashlib.sha256(body.encode("utf-8")).hexdigest()!=b["content_digest"]
                or f"رسید کامل برنامه: {b['plan_proof']}" not in body
                or f"رسید وضعیت گزارش‌شده: {b['progress_proof']}" not in body
                or not isinstance(c,dict) or c!=completion(b,ExportReceipt(c["status"],c["scope"],c["digest"],c["size"]))):
            raise ValueError("رسید گزارش یا محتوای تاریخی قابل تأیید نیست.")
    except (ValueError,KeyError,TypeError,UnicodeError,ArithmeticError) as exc:
        raise ValueError("رسید گزارش یا محتوای تاریخی قابل تأیید نیست.") from exc
    return {"observation_id":row["id"],"goal_id":b["plan_id"],"plan_id":b["plan_id"],"task":b["task"],
            "criterion":CRITERION,"completion_mode":MODE,"plan_proof":b["plan_proof"],
            "authorized_progress_proof":b["progress_proof"],**c}


def verify_for_progress(row,plan_id,plan_proof,name,entry):
    receipt=validated(row)
    if (receipt["plan_id"]!=plan_id or receipt["plan_proof"]!=plan_proof or receipt["task"]!=name
            or receipt["observation_id"]!=entry["observation_id"] or receipt["proof"]!=entry["proof"]):
        raise ValueError("رسید گزارش معیار تکمیل همین کار نیست.")
    return receipt


def commit(runtime,parent,params,problem,b,body,receipt):
    """Atomic child/parent commit; exact parent check after publication."""
    from runtime.document_progress import _digest,make_progress_context,_load
    result=completion(b,receipt)
    next_id=max((int(r["id"]) for r in runtime.goals.list()),default=0)+1
    child={"id":next_id,"kind":KIND,"status":"completed","scope":b["scope"],"title":_title(b),
            "parameters":{"binding":b,"binding_proof":_digest(b),"body":body,"completion":result}}
    expected=register(params,problem,b,next_id,result)
    saved=runtime.goals.add_completed_report(parent,child,expected)
    if saved is None:raise ValueError("فایل ممکن است ذخیره شده باشد؛ رسید تکمیل برنامه ثبت نشد.")
    rows=runtime.goals.list()
    actual=[r for r in rows if r.get("id")==parent["id"]]
    children=[r for r in rows if r.get("id")==next_id]
    if len(actual)!=1 or len(children)!=1 or children[0]!=saved or actual[0]["parameters"]!=expected:
        raise ValueError("ثبت اتمی رسید تکمیل قابل تأیید نیست.")
    checked,_,_=_load(runtime,actual[0])
    if checked!=expected:raise ValueError("رسید تکمیل دوباره تأیید نشد.")
    return {**verify_for_progress(saved,parent["id"],params["proof"],b["task"],expected["verified"][b["task"]]),
            "completion_active":True},make_progress_context(runtime,parent["id"])


def status(runtime,gid):
    from runtime.plan_observation import _parent
    rows=[r for r in runtime.goals.list() if r.get("id")==gid]
    if len(rows)!=1:raise ValueError("رسید گزارش تکمیل پیدا نشد.")
    receipt=validated(rows[0])
    _,p,problem=_parent(runtime,receipt["plan_id"])
    if p["proof"]!=receipt["plan_proof"] or receipt["task"] not in problem["tasks"]:
        raise ValueError("انتساب رسید گزارش قابل تأیید نیست.")
    active=p.get("verified",{}).get(receipt["task"])=={"observation_id":gid,"proof":receipt["proof"]}
    return {**receipt,"completion_active":active}


def report_summary(runtime,row,params,problem):
    lines=[]
    for child in runtime.goals.list():
        if child.get("kind")!=KIND:continue
        p=child.get("parameters");b=p.get("binding") if isinstance(p,dict) else None
        hint=isinstance(child.get("title"),str) and child["title"].startswith(f"گزارش تکمیل برنامه {row['id']} کار ")
        if not hint and (not isinstance(b,dict) or b.get("plan_id")!=row["id"]):continue
        try:
            r=validated(child)
            if r["plan_id"]!=row["id"] or r["plan_proof"]!=params["proof"] or r["task"] not in problem["tasks"]:
                raise ValueError("invalid report parent")
            active=params.get("verified",{}).get(r["task"])=={"observation_id":r["observation_id"],"proof":r["proof"]}
            lines.append(f"• {r['task']} | گزارش {r['observation_id']} تاریخی؛ {r['scope']} | {r['size']} بایت؛ "
                         +("معیار تکمیل مستقل فعال" if active else "معیار تاریخی، تکمیل فعال نیست")+f"؛ وضعیت گزارش تکمیل {r['observation_id']}")
        except (ValueError,TypeError,KeyError):
            lines.append(f"• گزارش {child.get('id','?')} قابل تأیید نیست.")
    return "خروجی‌های گزارش تأییدشده (تازگی فعلی فایل بررسی نشده):\n"+"\n".join(lines) if lines else ""
