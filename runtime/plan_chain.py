"""One consent for exactly two specified full lexical completion criteria.

No autonomous queue: make two bounded calls to the existing authorized
observation executor, check the committed ledger after each, stop on failure.
"""
import secrets

from core.document_reasoning import norm_key
from core.inspection_goal import valid_text_scope,valid_text_query
from persistence import StateCorruptionError
from runtime.plan_observation import (_parent,_ready,_stamp,execute_bound,verify_for_progress,
                                     KIND,CRITERION,COMPLETION_MODE,MAX_PER_PLAN)
from runtime.verified_progress import effective,register


def _bound(runtime,gid,steps):
    from runtime.document_progress import _context_from_row
    if type(gid) is not int or gid<1 or not isinstance(steps,(list,tuple)) or len(steps)!=2:
        raise ValueError("دقیقاً دو کار برنامه را به ترتیب مشخص کن.")
    row,params,problem=_parent(runtime,gid)
    context=_context_from_row(runtime,row)
    if context is None:raise ValueError("برنامه فعال نیست؛ زنجیره اجرا نشد.")
    done=set(effective(params));chosen=set();bound=[]
    for item in steps:
        if not isinstance(item,(list,tuple)) or len(item)!=3:raise ValueError("ساختار قدم معتبر نیست.")
        task,query,scope=item
        if not valid_text_query(task) or not valid_text_query(query) or not valid_text_scope(scope):
            raise ValueError("نام دقیق کار، واژه‌ها و فایل نسبی TXT/MD لازم است.")
        names=[n for n in problem["tasks"] if norm_key(n)==norm_key(task)]
        if len(names)!=1:raise ValueError("کار دقیق در همین برنامه پیدا نشد.")
        name=names[0]
        if name in done or name in chosen:raise ValueError("دو کار باید متفاوت و هنوز تکمیل‌نشده باشند.")
        if any(a not in done|chosen for a,b in problem["dependencies"] if b==name):
            raise ValueError(f"ترتیب پیشنیازهای کار «{name}» معتبر نیست؛ قدم لازم را پیش از آن انتخاب کن.")
        bound.append({"task":name,"scope":scope,"query":query,"file_stamp":_stamp(runtime.root,scope)})
        chosen.add(name)
    # Reserve room conservatively for both observation receipts before running
    # either step. An exact single-step retry can reuse its existing row.
    linked=[r for r in runtime.goals.list() if r.get("kind")==KIND and
            isinstance(r.get("parameters"),dict) and isinstance(r["parameters"].get("binding"),dict)
            and r["parameters"]["binding"].get("plan_id")==gid]
    if len(linked)+2>MAX_PER_PLAN:
        raise ValueError("ظرفیت کافی برای دو رسید تازه این برنامه نیست؛ یک قدم صریح را انتخاب کن.")
    return row,params,problem,{"version":1,"plan_id":gid,"plan_proof":context["receipt_proof"],
                              "progress_proof":context["progress_proof"],"criterion":CRITERION,
                              "completion_mode":COMPLETION_MODE,"steps":bound}


def _preview(binding,nonce):
    from runtime.document_progress import _digest
    payload={"version":1,"binding":binding,"nonce":nonce}
    return {**payload,"token":_digest(payload)[:32]}


def _step_binding(chain,index,progress_proof):
    step=chain["steps"][index]
    return {"version":2,"plan_id":chain["plan_id"],"plan_proof":chain["plan_proof"],"progress_proof":progress_proof,
            "criterion":CRITERION,"completion_mode":COMPLETION_MODE,**step}


def _current(runtime,chain,index,expected):
    from runtime.verified_progress import proof
    step=chain["steps"][index]
    row,context,binding=_ready(runtime,chain["plan_id"],step["task"],step["scope"],step["query"],full=True)
    if row["parameters"]!=expected or binding!=_step_binding(chain,index,proof(expected)):
        raise ValueError("وضعیت برنامه یا هویت فایل از پیش‌نمایش/نتیجهٔ مجاز قبلی تغییر کرده است.")
    return binding,context


def _checked_commit(runtime,chain,problem,expected,binding,receipt,context):
    from runtime.document_progress import _context_from_row
    if (not isinstance(receipt,dict) or receipt.get("completion_active") is not True
            or receipt.get("completion_mode")!=COMPLETION_MODE or receipt.get("plan_id")!=chain["plan_id"]
            or receipt.get("task")!=binding["task"] or receipt.get("scope")!=binding["scope"]
            or receipt.get("query")!=binding["query"] or receipt.get("plan_proof")!=chain["plan_proof"]
            or receipt.get("authorized_progress_proof")!=binding["progress_proof"]):
        raise ValueError("رسید قدم با معیار و اجازهٔ همان قدم سازگار نیست.")
    row,actual,after_problem=_parent(runtime,chain["plan_id"])
    expected_after=register(expected,problem,binding,receipt["observation_id"],{"proof":receipt["proof"]})
    # Compare the entire canonical parent parameters, not just count or a
    # successful answer string: only this exact completion may have changed.
    if (actual!=expected_after or row["status"]!="interactive" or after_problem!=problem
            or _context_from_row(runtime,row)!=context):
        raise ValueError("تغییری غیر از تکمیل مجاز همان قدم ثبت شد؛ زنجیره متوقف شد.")
    checked=verify_for_progress(runtime,chain["plan_id"],chain["plan_proof"],binding["task"],
                                expected_after["verified"][binding["task"]])
    if {**checked,"completion_active":True}!=receipt:
        raise ValueError("رسید تکمیل یا جزئیات نتیجه مجدداً تأیید نشد.")
    return expected_after,context,{**checked,"completion_active":True}


def transition(runtime,intent,pending):
    receipts=[];details=[];selected=None;attempted=False
    try:
        if intent.action=="plan_chain_invalid":
            return ("دستور دقیق: «پیش نمایش زنجیره تکمیل برنامه ۱؛ کار نام اول: جستجوی واژه های فروش در فایل sales.txt؛ "
                    "کار نام دوم: جستجوی واژه های هزینه در فایل costs.txt». دقیقاً دو کار با معیار کامل همان جستجو.",
                    "NOT_EXECUTED",None,None,None)
        if intent.action=="plan_chain_preview":
            _,_,_,chain=_bound(runtime,intent.goal_id,intent.batch_steps)
            preview=_preview(chain,secrets.token_hex(16))
            lines=[f"پیش‌نمایش زنجیره تکمیل برنامه {chain['plan_id']} | دقیقاً دو قدم به همین ترتیب"]
            lines.extend(f"{i}. کار «{step['task']}»: فقط جستجوی واژه‌های {step['query']} در فایل {step['scope']}"
                         for i,step in enumerate(chain["steps"],1))
            lines.extend(("معیار کامل هر کار همین جستجوی مستقلِ سه مشاهدهٔ سازگار است؛ صفر تطابق هم پایان معتبر جستجوست.",
                          "هنوز محتوای هیچ فایل خوانده نشده. فقط بعد از اثبات و ثبت قدم اول، و بررسی دوبارهٔ هویت فایل و برنامه، قدم دوم انجام می‌شود.",
                          "با خطا یا تغییر، زنجیره متوقف می‌شود؛ رسید موفق قبلی حفظ می‌شود. هیچ قدم دیگری اجرا نمی‌شود.",
                          f"برای اجازهٔ دقیق هر دو قدم تایپ کن: «تایید زنجیره تکمیل {preview['token']}»."))
            return "\n".join(lines),"NOT_EXECUTED",preview,None,None
        if intent.action!="plan_chain_confirm":return "دستور زنجیره مشخص نیست.","NOT_EXECUTED",None,None,None
        if (not isinstance(pending,dict) or set(pending)!={"version","binding","nonce","token"}
                or type(pending["version"]) is not int or pending["version"]!=1 or not isinstance(pending["binding"],dict)
                or not isinstance(pending["nonce"],str) or len(pending["nonce"])!=32
                or any(c not in "0123456789abcdef" for c in pending["nonce"]) or intent.query!=pending["token"]):
            raise ValueError("پیش‌نمایش فعال یا کد تأیید زنجیره معتبر نیست.")
        b=pending["binding"]
        if not isinstance(b.get("steps"),list) or len(b["steps"])!=2:
            raise ValueError("دو قدم پیش‌نمایش معتبر نیستند.")
        steps=tuple((s["task"],s["query"],s["scope"]) for s in b["steps"])
        # Reconstruct both approved scopes and initial progress before doing
        # *any* read. No trust in an old or partially edited preview.
        _,expected,problem,chain=_bound(runtime,b["plan_id"],steps)
        if _preview(chain,pending["nonce"])!=pending:
            raise ValueError("برنامه، پیشرفت یا هویت یکی از دو فایل تغییر کرده؛ پیش‌نمایش تازه بگیر.")
        for i in range(2):
            binding,_=_current(runtime,chain,i,expected)
            attempted=True
            answer,status,receipt,context=execute_bound(runtime,binding)
            if status!="PASS" or receipt is None:
                details.append(f"قدم {i+1} تأیید نهایی نشد: "+answer)
                break
            # Do not report even a successful adapter assertion before the
            # actual committed parent delta and independent child match.
            expected,selected,checked=_checked_commit(runtime,chain,problem,expected,binding,receipt,context)
            receipts.append(checked)
            details.append(f"قدم {i+1} «{checked['task']}»: مشاهده {checked['observation_id']}، "
                           f"{checked['match_count']} سطر منطبق، معیار تکمیل مستقل تأیید شد.")
        if len(receipts)==2 and len(details)==2:
            return "هر دو قدم مجاز با رسید مستقل تکمیل شدند (۲ از ۲).\n"+"\n".join(details)+"\nقدم دیگری اجرا نشد.","PASS",None,receipts,selected
        return (f"زنجیره متوقف شد؛ {len(receipts)} از ۲ رسید موفق تأیید شده.\n"+"\n".join(details)
                +"\nبرای قدم باقی‌مانده یا بررسی دوباره، پیش‌نمایش و اجازهٔ تازه لازم است.","UNKNOWN",None,receipts,None)
    except (ValueError,OSError,TypeError,KeyError,AttributeError,ArithmeticError,StateCorruptionError) as exc:
        reason=str(exc) if isinstance(exc,ValueError) else "رسید برنامه یا هویت فایل قابل تأیید نیست."
        if receipts:
            return (f"زنجیره متوقف شد؛ {len(receipts)} رسید مستقل به دست آمد، ادامه تأیید نشد.\n"
                    +"\n".join(details)+"\n"+reason+"\nرسیدهای موفق حفظ شدند؛ قبل از ادامه پیش‌نمایش و اجازهٔ تازه لازم است.",
                    "UNKNOWN",None,receipts,None)
        # A failed/uncertain execution never promises that no partial read
        # occurred; receipt absence means no verified completion.
        return (reason+"\nهیچ تکمیل موفقی برای این نوبت تأیید نمی‌کنم."
                +(" ممکن است مشاهده‌ای انجام شده باشد؛ وضعیت برنامه را بررسی کن و دوباره اجازه بده." if attempted else ""),
                "UNKNOWN" if attempted else "NOT_EXECUTED",None,[] if attempted else None,None)
