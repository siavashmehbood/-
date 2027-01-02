"""Associate a verified scoped lexical or numeric read with one explicit ready plan task.

The plan and its user reports are immutable here. A separate GoalStore row
holds consent-bound scope and the existing runner's evidence identity.
"""
from pathlib import Path
import re
import secrets
import stat

from core.document_reasoning import norm_key
from core.goal_workflows import workflow_for
from core.inspection_goal import valid_text_scope, valid_text_query, valid_csv_scope, valid_column
from persistence import StateCorruptionError
from tools.scoped_inventory import _safe_stat
from tools.scoped_text import MAX_BYTES
from tools.scoped_csv import valid_digest, MAX_BYTES as CSV_MAX_BYTES

KIND="plan_task_text_evidence"
CSV_KIND="plan_task_csv_evidence"
KINDS={KIND,CSV_KIND}
CRITERION="three_consistent_lexical_observations"
CSV_CRITERION="three_consistent_numeric_observations"
CSV_MODE="exact_csv"
FULL_MODES={CSV_MODE,"exact_search"}
MAX_PER_PLAN=8
COMPLETION_MODE="exact_search"


def _stamp(root,scope,*,csv=False):
    """Metadata only: scope/identity, not contents, before and after stages."""
    if not (valid_csv_scope(scope) if csv else valid_text_scope(scope)):raise ValueError("مسیر فایل معتبر نیست.")
    if any(re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])",p.split(".")[0],re.I) for p in scope.split("/")):
        raise ValueError("نام دستگاه به جای فایل مجاز نیست.")
    root=Path(root).resolve(strict=True);current=root;out=[]
    for i,part in enumerate(("",*scope.split("/"))):
        if part:current=current/part
        st=current.lstat()
        if not _safe_stat(st) or not st.st_ino or (i and root not in current.resolve(strict=True).parents):
            raise PermissionError("unsafe observation path")
        if i<len(scope.split("/")):
            if not stat.S_ISDIR(st.st_mode):raise PermissionError("unsafe directory")
            out.append([st.st_dev,st.st_ino])
        else:
            if not stat.S_ISREG(st.st_mode) or st.st_size>(CSV_MAX_BYTES if csv else MAX_BYTES) or st.st_nlink!=1:
                raise PermissionError("invalid text file or link")
            out.append([st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns])
    return out


def _parent(runtime,gid):
    from runtime.document_progress import KINDS, _load
    rows=[r for r in runtime.goals.list() if r.get("id")==gid]
    if len(rows)!=1 or rows[0].get("kind") not in KINDS:
        raise ValueError("برنامه مشخص و معتبر نیست.")
    row=rows[0];params,problem,_=_load(runtime,row)
    return row,params,problem


def _ready(runtime,gid,task,scope,query="",*,full=False,column=None,group=""):
    from runtime.document_progress import _context_from_row
    csv=column is not None
    valid=(full and valid_csv_scope(scope) and valid_column(column) and isinstance(group,str)
           and (not group or valid_column(group)) and column!=group and not query) if csv else (valid_text_scope(scope) and valid_text_query(query))
    if type(gid) is not int or gid<1 or not valid_text_query(task) or not valid:
        raise ValueError("شناسه برنامه، نام کار، مسیر یا واژه‌ها معتبر نیستند.")
    row,params,problem=_parent(runtime,gid)
    context=_context_from_row(runtime,row)
    if context is None:raise ValueError("برنامه فعال نیست؛ مشاهده اجرا نشد.")
    names=[n for n in problem["tasks"] if norm_key(n)==norm_key(task)]
    if len(names)!=1:raise ValueError("نام دقیق کار در همین برنامه وجود ندارد.")
    from runtime.verified_progress import effective
    name=names[0];reported=params["reported"];done=effective(params)
    if name in params.get("verified",{}):raise ValueError("معیار مستقل همین کار قبلاً تکمیل شده؛ مشاهده تازه اجرا نمی‌شود.")
    if name in reported:raise ValueError("کار قبلاً تکمیل گزارش شده است؛ مشاهده تازه‌ای برای قدم آماده اجرا نمی‌کنم.")
    if any(a not in done for a,b in problem["dependencies"] if b==name):
        raise ValueError("ابتدا تکمیل پیشنیازهای همین کار را گزارش کن؛ مشاهده اجرا نشد.")
    stamp=_stamp(runtime.root,scope,csv=csv)
    binding={"version":2 if full else 1,"plan_id":gid,"task":name,"plan_proof":context["receipt_proof"],
             "progress_proof":context["progress_proof"],"scope":scope,"query":query,
             "criterion":CRITERION,"file_stamp":stamp}
    if csv:
        binding.pop("query")
        binding.update(version=3,column=column,group=group,criterion=CSV_CRITERION,completion_mode=CSV_MODE)
    elif full:binding["completion_mode"]=COMPLETION_MODE
    return row,context,binding


def _recheck(runtime,b):
    return _ready(runtime,b["plan_id"],b["task"],b["scope"],b.get("query",""),
                  full=b.get("completion_mode") in FULL_MODES,column=b.get("column"),group=b.get("group",""))


def _title(binding):
    from runtime.document_progress import _digest
    return f"مشاهده برنامه {binding['plan_id']} کار {binding['task']} | {_digest(binding)}"


def _parameters(binding):
    from runtime.document_progress import _digest
    return {"binding":binding,"binding_proof":_digest(binding),"completion":None}


def _preview(binding,nonce):
    from runtime.document_progress import _digest
    proof={"version":1,"binding":binding,"nonce":nonce}
    return {**proof,"token":_digest(proof)[:32]}


def _view(row,binding):
    # Reserved linked child is not a generic runnable text_evidence goal.
    # The same existing scoped runner receives only its approved read view.
    if binding.get("version")==3:
        return {"id":row["id"],"scope":binding["scope"],"kind":"linked_csv_analysis",
                "parameters":{"column":binding["column"],"group":binding["group"]}}
    return {"id":row["id"],"scope":binding["scope"],"kind":"text_evidence","parameters":{"query":binding["query"]}}


def _binding(row):
    from runtime.document_progress import _digest
    p=row.get("parameters")
    if (row.get("kind") not in KINDS or row.get("status") not in {"interactive","completed"} or type(row.get("id")) is not int
            or not isinstance(p,dict) or set(p)!={"binding","binding_proof","completion"}):
        raise ValueError("رسید مشاهده معتبر نیست.")
    b=p["binding"]
    common={"version","plan_id","task","plan_proof","progress_proof","scope","query","criterion","file_stamp"}
    if (not isinstance(b,dict) or type(b.get("version")) is not int
            or not ((b["version"]==1 and set(b)==common)
                    or (b["version"]==2 and set(b)==common|{"completion_mode"} and b["completion_mode"]==COMPLETION_MODE)
                    or (b["version"]==3 and set(b)==(common-{"query"})|{"completion_mode","column","group"} and b["completion_mode"]==CSV_MODE))
            or row["kind"]!=(CSV_KIND if b["version"]==3 else KIND)
            or type(b["plan_id"]) is not int or b["plan_id"]<1
            or not valid_text_query(b["task"]) or not valid_digest(b["plan_proof"]) or not valid_digest(b["progress_proof"])
            or (not (valid_csv_scope(b["scope"]) and valid_column(b["column"]) and isinstance(b["group"],str)
                      and (not b["group"] or valid_column(b["group"])) and b["column"]!=b["group"] and b["criterion"]==CSV_CRITERION)
                if b["version"]==3 else not (valid_text_scope(b["scope"]) and valid_text_query(b["query"]) and b["criterion"]==CRITERION))
            or not isinstance(b["file_stamp"],list) or len(b["file_stamp"])!=len(b["scope"].split("/"))+1
            or any(not isinstance(s,list) or len(s)!=(5 if i==len(b["file_stamp"])-1 else 2)
                   or any(type(x) is not int for x in s) for i,s in enumerate(b["file_stamp"]))
            or row["scope"]!=b["scope"] or row["title"]!=_title(b) or p["binding_proof"]!=_digest(b)
            or (row["status"]=="interactive" and p["completion"] is not None)):
        raise ValueError("رسید مشاهده یا انتساب آن قابل تأیید نیست.")
    return b


def _runner(runtime,row,binding,*,advance=False):
    view=_view(row,binding)
    spec=workflow_for(view)
    if spec is None:raise ValueError("دامنهٔ مشاهده معتبر نیست.")
    state=runtime.autonomous_supervisor.goal_runner.advance_scoped(view,spec.plan(runtime.orchestrator.planner,view),advance=advance)
    return state,spec,view


def _completion(binding,state,spec):
    from runtime.document_progress import _digest
    if (not isinstance(state,dict) or state.get("status")!="completed" or state.get("step")!=len(spec.stages)
            or not valid_digest(state.get("plan_identity"))):
        raise ValueError("هر سه مشاهده قابل تأیید نیست.")
    ev=state["evidence"][str(len(spec.stages))]["observation"]
    value={"runner_identity":state["plan_identity"],"evidence_proof":_digest(state["evidence"]),"file_digest":ev["digest"]}
    if binding["version"]==3:
        value.update(overall=ev["overall"],groups=ev["groups"])
    else:value.update(match_count=ev["match_count"],line_count=ev["line_count"])
    return {**value,"proof":_digest({"binding":binding,"completion":value})}


def _validated_child(runtime,row,binding):
    """Validation without a parent load; ledger validation must not recurse."""
    if row.get("status")!="completed":raise ValueError("مشاهده تکمیل‌شده و دارای رسید معتبر نیست.")
    state,spec,view=_runner(runtime,row,binding)
    completion=_completion(binding,state,spec)
    if row["parameters"]["completion"]!=completion:
        raise ValueError("رسید نهایی مشاهده تغییر کرده یا قابل تأیید نیست.")
    receipt={"observation_id":row["id"],"plan_id":binding["plan_id"],"task":binding["task"],
             "scope":binding["scope"],"criterion":binding["criterion"],
             "plan_proof":binding["plan_proof"],"authorized_progress_proof":binding["progress_proof"],**completion}
    if binding["version"]==3:receipt.update(column=binding["column"],group=binding["group"])
    else:receipt["query"]=binding["query"]
    if binding.get("completion_mode") in FULL_MODES:receipt["completion_mode"]=binding["completion_mode"]
    return receipt,state,spec,view


def verify_for_progress(runtime,plan_id,plan_proof,name,entry):
    """Prove an exact ledger link; caller already checked immutable parent."""
    rows=[r for r in runtime.goals.list() if r.get("id")==entry["observation_id"]]
    if len(rows)!=1:raise ValueError("مشاهدهٔ تکمیل مستقل یکتا یا موجود نیست.")
    row=rows[0]
    if row.get("kind")=="plan_task_report_evidence":
        from runtime.plan_report_criterion import verify_for_progress as verify_report
        return verify_report(row,plan_id,plan_proof,name,entry)
    b=_binding(row)
    if (b["plan_id"]!=plan_id or b["plan_proof"]!=plan_proof or b["task"]!=name
            or b.get("completion_mode") not in FULL_MODES):
        raise ValueError("رسید مشاهده معیار تکمیل همین کار نیست.")
    try:receipt,_,_,_=_validated_child(runtime,row,b)
    except (OSError,AttributeError,TypeError,KeyError,StateCorruptionError) as exc:
        raise ValueError("رسید تکمیل مستقل قابل تأیید نیست.") from exc
    if receipt["proof"]!=entry["proof"]:raise ValueError("رسید معیار تکمیل مستقل تغییر کرده یا قابل تأیید نیست.")
    return receipt


def _validated_result(runtime,row,binding):
    parent,params,problem=_parent(runtime,binding["plan_id"])
    if params["proof"]!=binding["plan_proof"] or binding["task"] not in problem["tasks"]:
        raise ValueError("رسید برنامه یا نام کار تغییر کرده است.")
    receipt,state,spec,view=_validated_child(runtime,row,binding)
    if binding.get("completion_mode") in FULL_MODES:
        receipt["completion_active"]=params.get("verified",{}).get(binding["task"])=={"observation_id":row["id"],"proof":receipt["proof"]}
    return receipt,state,spec,view


def _result_text(runtime,row,binding,*,existing):
    receipt,state,spec,view=_validated_result(runtime,row,binding)
    intro=("رسید قبلی بدون خواندن تازه بازیابی شد." if existing else "مشاهدهٔ خواندنی کار با سه مشاهده سازگار تأیید شد.")
    if binding.get("completion_mode") in FULL_MODES:
        if receipt["completion_active"]:
            caveat="معیار صریح تکمیل همین کار با رسید مستقل ثبت شده است؛ گزارش کاربر یا تکمیل کار دیگر ثبت نشد."
        else:
            caveat=("معیار تحلیل" if binding["version"]==3 else "معیار جستجو")+" در زمان مشاهده تأیید شد؛ تکمیل مستقل فعال این کار نیست (مثلاً پس از بازگشایی)."
        caveat+=" این شاهد تاریخی است؛ تازگی فعلی فایل یا حقیقت محتوای آن را ادعا نمی‌کنم."
    else:
        caveat=("این فقط نتیجهٔ جستجوی مشخص است (حتی اگر تطابق صفر باشد)؛ انجام کل کار یا کارهای دیگر را تأیید نمی‌کند. "
                "تکمیل گزارش‌شدهٔ کاربر و زمان‌های برنامه تغییر نکردند. این شاهد تاریخی است؛ تازگی فعلی فایل را ادعا نمی‌کنم.")
    answer=(intro+f"\nبرنامه {binding['plan_id']} | کار «{binding['task']}» | مشاهده {row['id']}\n"
            +spec.format_completed(row["id"],view,state["evidence"])
            +"\n"+caveat+f"\nبرای بازیابی: «وضعیت مشاهده {row['id']}».")
    return answer,receipt


def _matches(runtime,binding):
    from runtime.document_progress import _digest
    rows=[];total=0;proof=_digest(binding)
    for r in runtime.goals.list():
        if r.get("kind") not in KINDS:continue
        p=r.get("parameters")
        b=p.get("binding") if isinstance(p,dict) else None
        if isinstance(b,dict) and b.get("plan_id")==binding["plan_id"]:total+=1
        if r.get("title")==_title(binding) or (isinstance(p,dict) and (p.get("binding_proof")==proof or b==binding)):
            if _binding(r)!=binding:raise ValueError("رسید مشابه مخدوش است.")
            rows.append(r)
    if len(rows)>1:raise ValueError("مشاهده مشابه یکتا نیست.")
    if not rows and total>=MAX_PER_PLAN:raise ValueError("سقف مشاهده‌های این برنامه پر شده است.")
    return rows


def plan_observation_summary(runtime,row,params,problem):
    """Read only historical receipts; no fresh file content or task mutation."""
    related=[]
    for r in runtime.goals.list():
        if r.get("kind") not in KINDS:continue
        p=r.get("parameters");b=p.get("binding") if isinstance(p,dict) else None
        hint=isinstance(r.get("title"),str) and r["title"].startswith(f"مشاهده برنامه {row['id']} کار ")
        if not hint and (not isinstance(b,dict) or b.get("plan_id")!=row["id"]):continue
        related.append(r)
    if not related:return ""
    if len(related)>MAX_PER_PLAN:return "مشاهده‌های مرتبط بیش از سقف یا نامعتبرند؛ نتیجه‌ای تأیید نمی‌کنم."
    lines=["مشاهده‌های مستقل مرتبط (جدا از تکمیل گزارش‌شدهٔ کار):"]
    for r in related:
        try:
            b=_binding(r)
            if b["plan_proof"]!=params["proof"] or b["task"] not in problem["tasks"]:raise ValueError("changed parent")
            if r["status"]=="completed":
                receipt,_,_,_=_validated_result(runtime,r,b)
                label=("؛ معیار تکمیل مستقل فعال" if receipt.get("completion_active") else
                       "؛ معیار تاریخی، تکمیل فعال نیست" if b.get("completion_mode") in FULL_MODES else "")
                metric=(f"{receipt['overall']['count']} سطر عددی، جمع {receipt['overall']['total']}" if b["version"]==3 else f"{receipt['match_count']} سطر منطبق")
                lines.append(f"• {b['task']} | مشاهده {r['id']} تأییدشدهٔ تاریخی؛ {metric}{label}؛ وضعیت مشاهده {r['id']}")
            else:lines.append(f"• {b['task']} | مشاهده {r['id']} هنوز تأیید نهایی نشده.")
        except (ValueError,KeyError,TypeError,ArithmeticError,StateCorruptionError,AttributeError,OSError):
            lines.append(f"• مشاهده {r.get('id','?')} قابل تأیید نیست.")
    return "\n".join(lines)


def execute_bound(runtime,binding):
    """Execute only a binding already authorized by the canonical typed route.

    Single observation and exact two-step chain use this same bounded
    executor. It never interprets text or grants consent. Each stage uses
    the existing verified read runner and the original explicit scope.
    """
    attempted=False
    try:
        b=binding
        full=b.get("completion_mode") in FULL_MODES
        parent,context,current=_recheck(runtime,b)
        if current!=binding:
            raise ValueError("برنامه، گزارش پیشرفت یا هویت فایل تغییر کرده؛ دوباره پیش‌نمایش بگیر.")
        prior=_matches(runtime,current)
        if prior:
            row=prior[0]
            if row["status"]=="completed":
                if full:raise ValueError("رسید معیار قبلی با وضعیت تکمیل فعال سازگار نیست؛ موفقیت اعلام نمی‌کنم.")
                answer,receipt=_result_text(runtime,row,current,existing=True)
                return answer,"PASS",receipt,context
        else:
            row=runtime.goals.add(_title(current),status="interactive",scope=current["scope"],kind=CSV_KIND if current["version"]==3 else KIND,parameters=_parameters(current))
        # Check current binding before and after every authorized stage.
        for _ in range(3):
            if _recheck(runtime,b)[2]!=current:
                raise ValueError("برنامه یا فایل هنگام مشاهده تغییر کرد؛ موفقیت اعلام نمی‌کنم.")
            attempted=True
            state,spec,_=_runner(runtime,row,current,advance=True)
            if _recheck(runtime,b)[2]!=current:
                raise ValueError("برنامه یا فایل هنگام مشاهده تغییر کرد؛ موفقیت اعلام نمی‌کنم.")
            if state.get("status")!="running":break
        if state.get("status")!="completed":
            return f"مشاهده {row['id']} تأیید نهایی نشد؛ فایل یا نتیجهٔ مستقل قابل بررسی نیست. برای تلاش دوباره پیش‌نمایش تازه بگیر.","UNKNOWN",None,None
        completion=_completion(current,state,spec)
        parent_replacement=None
        if full:
            from runtime.verified_progress import register
            checked,params,problem=_parent(runtime,b["plan_id"])
            if checked!=parent:raise ValueError("رسید برنامه تغییر کرد.")
            parent_replacement=register(params,problem,current,row["id"],completion)
        final=runtime.goals.complete_linked_observation(row["id"],row["parameters"],parent,completion,parent_replacement=parent_replacement)
        if final is None:raise ValueError("رسید یا برنامه در این فاصله تغییر کرد؛ موفقیت اعلام نمی‌کنم.")
        answer,receipt=_result_text(runtime,final,current,existing=False)
        if full:
            from runtime.document_progress import make_progress_context
            context=make_progress_context(runtime,b["plan_id"])
        return answer,"PASS",receipt,context
    except (ValueError,OSError) as exc:
        message=str(exc) if isinstance(exc,ValueError) else "مسیر یا هویت فایل قابل تأیید نیست؛ موفقیت مشاهده اعلام نمی‌شود."
        if attempted:message+=" مشاهدهٔ جزئی ممکن است انجام شده باشد؛ رسید نهایی تأیید نشده."
        return message,("UNKNOWN" if attempted else "NOT_EXECUTED"),None,None
    except (TypeError,KeyError,ArithmeticError,StateCorruptionError,AttributeError):
        return "رسید برنامه یا مشاهده قابل تأیید نیست؛ موفقیت اعلام نمی‌شود.","UNKNOWN",None,None


def transition(runtime,intent,pending):
    from runtime.document_progress import _context_from_row
    try:
        if intent.action=="plan_observation_invalid":
            return ("دستور دقیق: «پیش نمایش مشاهده برنامه ۴ کار بررسی داده؛ جستجوی واژه های فروش در فایل notes.txt». "
                    "برای تحلیل عددی: «پیش نمایش مشاهده برنامه ۴ کار بررسی داده؛ تحلیل فایل sales.csv ستون مبلغ؛ بدون گروه بندی؛ معیار تکمیل همین کار: همین تحلیل». "
                    "برای گروه بندی، صریحاً «گروه بندی ستون دسته» را جایگزین کن.","NOT_EXECUTED",None,None,None)
        if intent.action=="plan_observation_status":
            rows=[r for r in runtime.goals.list() if r.get("id")==intent.goal_id]
            if len(rows)!=1 or rows[0].get("kind") not in KINDS:raise ValueError("مشاهده مرتبط با برنامه پیدا نشد.")
            row=rows[0];b=_binding(row);parent,params,problem=_parent(runtime,b["plan_id"])
            if params["proof"]!=b["plan_proof"] or b["task"] not in problem["tasks"]:raise ValueError("انتساب مشاهده قابل تأیید نیست.")
            if row["status"]!="completed":
                return f"مشاهده {row['id']} برای کار «{b['task']}» هنوز تأیید نهایی نشده؛ برای تلاش دوباره پیش‌نمایش تازه بگیر.","NOT_VERIFIED",None,None,None
            answer,receipt=_result_text(runtime,row,b,existing=True)
            return answer,"PASS",None,receipt,None
        if intent.action=="plan_observation_preview":
            _,_,b=_ready(runtime,intent.goal_id,intent.subject,intent.scope,intent.query,full=intent.complete_observation,
                         column=intent.column if intent.kind=="linked_csv_analysis" else None,group=intent.group)
            prior=_matches(runtime,b)
            old=""
            if prior and prior[0]["status"]=="completed":
                _validated_result(runtime,prior[0],b)
                old="رسید همین مشاهده قبلاً ثبت شده؛ تأیید آن را بدون خواندن تازه بازیابی می‌کند.\n"
            preview=_preview(b,secrets.token_hex(16))
            if b["version"]==3:
                group=f"گروه بندی ستون {b['group']}" if b["group"] else "بدون گروه بندی"
                return (f"پیش‌نمایش مشاهده کار «{b['task']}» در برنامه {b['plan_id']}\n"
                        f"فقط فایل {b['scope']} | ستون عددی: {b['column']} | {group}\n"
                        "معیار کامل همین کار همین تحلیل دقیق است: تعداد، جمع، میانگین، کمینه و بیشینه با سه مشاهده سازگار. "
                        "سطر نامعتبر یا تغییر فایل مانع تکمیل است. هنوز محتوای فایل خوانده نشده.\n"
                        +f"برای اجازهٔ همین مشاهده تایپ کن: «تایید مشاهده برنامه {preview['token']}».",
                        "NOT_EXECUTED",preview,None,None)
            consent_text=("طبق انتخاب صریح تو، همین جستجوی تأییدشده معیار کامل همین کار است (صفر تطابق هم پایان معتبر جستجوست). "
                          "پس از تأیید واقعی فقط تکمیل مستقل همین معیار ثبت می‌شود و پیشنیازهای بعدی بر این اساس بررسی می‌شوند."
                          if b.get("completion_mode") in FULL_MODES else "این فقط مشاهده خواندنی است و کل کار یا تکمیل آن را اثبات نمی‌کند.")
            return (f"پیش‌نمایش مشاهده کار «{b['task']}» در برنامه {b['plan_id']}\n"
                    f"فقط فایل {b['scope']} | واژه‌ها: {b['query']}\n"
                    "معیار موفقیت: سه مشاهدهٔ سازگارِ جستجوی واژگانی؛ صفر تطابق هم نتیجهٔ معتبر جستجوست. "
                    +consent_text+" هنوز محتوای فایل خوانده نشده.\n"+old
                    +f"برای اجازهٔ همین مشاهده تایپ کن: «تایید مشاهده برنامه {preview['token']}».",
                    "NOT_EXECUTED",preview,None,None)
        if intent.action!="plan_observation_confirm":return "دستور مشخص نیست.","NOT_EXECUTED",None,None,None
        if (not isinstance(pending,dict) or set(pending)!={"version","binding","nonce","token"}
                or type(pending["version"]) is not int or pending["version"]!=1 or not isinstance(pending["binding"],dict)
                or not isinstance(pending["nonce"],str) or len(pending["nonce"])!=32
                or any(c not in "0123456789abcdef" for c in pending["nonce"]) or intent.query!=pending["token"]):
            raise ValueError("پیش‌نمایش فعال یا کد تأیید مشاهده معتبر نیست.")
        b=pending["binding"]
        parent,context,current=_recheck(runtime,b)
        if _preview(current,pending["nonce"])!=pending:
            raise ValueError("برنامه، گزارش پیشرفت یا هویت فایل تغییر کرده؛ دوباره پیش‌نمایش بگیر.")
        answer,verified,receipt,context=execute_bound(runtime,current)
        return answer,verified,None,receipt,context
    except (ValueError,OSError) as exc:
        message=str(exc) if isinstance(exc,ValueError) else "مسیر یا هویت فایل قابل تأیید نیست؛ موفقیت مشاهده اعلام نمی‌شود."
        return message,("UNKNOWN" if intent.action=="plan_observation_status" else "NOT_EXECUTED"),None,None,None
    except (TypeError,KeyError,ArithmeticError,StateCorruptionError,AttributeError):
        return "رسید برنامه یا مشاهده قابل تأیید نیست؛ موفقیت اعلام نمی‌شود.","UNKNOWN",None,None,None
