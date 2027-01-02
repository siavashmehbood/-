"""Track explicit user reports against an immutable historical schedule.

No execution, no elapsed-time inference, no extra reads. The GoalStore is the
only durable state. Replay validates the historical inputs and optimum before
displaying or mutating reports.
"""
from dataclasses import replace
from fractions import Fraction
import hashlib
import json

from core.document_reasoning import norm_key
from persistence import StateCorruptionError
from runtime.document_dossier import _parameters
from runtime.document_schedule import dossier_problem, checked_schedule, schedule_text

KIND="historical_document_schedule"
SCOPE="historical_schedule_tracking"
VERSION=1


def _digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def _receipt(runtime,gid,names,workers,deadline):
    names=tuple(sorted(names,key=norm_key))
    report,problem,issues=dossier_problem(runtime,gid,names,workers,deadline)
    if issues:
        raise ValueError("برنامه قابل پیگیری نیست؛ اطلاعات معتبر لازم است: "+ "، ".join(issues))
    result=checked_schedule(problem)
    if result.status!="FEASIBLE":
        raise ValueError("فقط برنامه شدنی قابل پیگیری است. "+schedule_text(problem,result))
    receipt={"version":VERSION,"dossier":gid,"names":list(names),"workers":workers,
             "deadline":deadline,"dossier_binding":_parameters(report.snapshots),
             "tasks":problem["tasks"],"dependencies":[list(edge) for edge in problem["dependencies"]],
             "schedule":[list(row) for row in result.schedule],"makespan":result.makespan}
    return receipt,problem,result


def _academic_receipt(runtime,context):
    """Convert a previously verified, feasible joint decision to the existing
    schedule receipt. Recheck both ordered historical roles every time.
    No new source reads, task execution, or change to the grade record.
    """
    from runtime.decision_revision import restore_context, retain_context
    from runtime.document_academic_plan import assess_academic, joint_text, next_constraints
    from runtime.document_grade_target import fmt
    intent=restore_context(runtime,context)
    if intent.action!="document_academic_plan":
        raise ValueError("ابتدا یک سنجش مشترک هدف مطالعه را درخواست کن.")
    # Canonicalize unordered selections and equivalent finite decimals so
    # a rephrased, otherwise identical academic plan cannot reset progress.
    names=tuple(sorted(intent.keys,key=norm_key))
    fixed_name=intent.grade_fixed_component
    if fixed_name:
        fixed_name=next((n for n in names if norm_key(n)==norm_key(fixed_name)),fixed_name)
    intent=replace(intent,keys=names,task_keys=tuple(sorted(intent.task_keys,key=norm_key)),
                   grade_target=fmt(Fraction(intent.grade_target)),grade_fixed_component=fixed_name,
                   grade_fixed_score=fmt(Fraction(intent.grade_fixed_score)) if intent.grade_fixed_score else "")
    canonical=retain_context(runtime,intent)
    if canonical is None or canonical["proof"]!=context["proof"]:
        raise ArithmeticError("academic scope canonicalization failed")
    joint=assess_academic(runtime,intent)
    if joint.joint_status!="BOTH_FEASIBLE":
        raise ValueError("پیگیری هدف مطالعه آغاز نشد؛ هر دو شرط باید شدنی و دارای شواهد معتبر باشند. "+joint_text(joint)+"\n"+next_constraints(joint))
    receipt,problem,result=_receipt(runtime,intent.second_goal_id,intent.task_keys,intent.workers,intent.deadline)
    if (result.makespan!=joint.time.result.makespan
            or receipt["dossier_binding"]!=_parameters(joint.time.report.snapshots)):
        raise ArithmeticError("academic schedule source changed")
    # Store a small typed result, never treat a formatted answer as evidence.
    p=joint.grade.problem
    g=joint.grade.result
    receipt["academic"]={"context":canonical,"course":intent.subject,"grade_dossier":intent.goal_id,
        "grade_binding":_parameters(joint.grade.report.snapshots),
        "target":fmt(p.target),"grid":fmt(p.step),"scores":[[name,fmt(score)] for name,score in g.scores],
        "total":fmt(g.total),"fixed":([p.fixed[0],fmt(p.fixed[1])] if p.fixed else None)}
    return receipt,problem,result


def _academic_text(receipt):
    a=receipt.get("academic")
    if a is None:return ""
    lines=[f"هدف مطالعه | درس {a['course']}، پرونده نمره {a['grade_dossier']} و پرونده کارها {receipt['dossier']}",
           f"هدف نمره ثبت‌شده برای سناریو: {a['target']} از 20؛ گام {a['grid']}.",
           "نمره‌های لازم در برنامهٔ محاسباتی اولیه: "+("، ".join(f"{n}: {v} از 20" for n,v in a["scores"]) or "بخش مجهول دیگری در سناریو نمانده"),
           f"نمره کل محاسباتی سناریوی اولیه = {a['total']} از 20."]
    if a["fixed"] is not None:lines.append(f"فرض انتخابی نمره (نه ثبت واقعی): {a['fixed'][0]}: {a['fixed'][1]} از 20.")
    lines.extend(("پیشرفت کارها، برآورد زمان و تکمیل گزارش‌شده نمره را تغییر نمی‌دهند و نشانهٔ کسب آن نیستند.",
                  "شواهد نمره: "+ "، ".join(f"هدف {m['goal_id']} ({m['scope']})" for m in a["grade_binding"]["members"])))
    return "\n".join(lines)


def _title(receipt):
    # Binding to precise selected source, constraints and schedule.
    return f"پیگیری برنامه مستند پرونده {receipt['dossier']} | {_digest(receipt)}"


def _validate_reports(problem,reported):
    if (not isinstance(reported,list) or len(reported)>len(problem["tasks"])
            or any(not isinstance(n,str) or n not in problem["tasks"] for n in reported)
            or len(set(reported))!=len(reported)):
        raise ValueError("گزارش پیشرفت معتبر نیست.")
    observed=set()
    for name in reported:
        if any(a not in observed for a,b in problem["dependencies"] if b==name):
            raise ValueError("گزارش پیشرفت با ترتیب پیشنیازها سازگار نیست.")
        observed.add(name)


def _progress_proof(proof,reported,estimates):
    # Integrity binding, not a signature or independent confirmation of the
    # user's report. Legacy rows without estimates are still replay-validated.
    return _digest({"receipt":proof,"reported":reported,"estimates":estimates})


def _validate_estimates(problem,reported,estimates):
    if (not isinstance(estimates,dict) or len(estimates)>len(problem["tasks"])
            or any(n not in problem["tasks"] or n in reported or type(v) is not int or not 1<=v<=120
                   for n,v in estimates.items())):
        raise ValueError("برآورد زمان باقی‌مانده معتبر نیست.")


def _load(runtime,row):
    params=row.get("parameters")
    if (row.get("kind")!=KIND or row.get("scope")!=SCOPE or row.get("status") not in {"interactive","cancelled"}
            or not isinstance(params,dict) or set(params) not in ({"receipt","proof","reported"},
                                                                    {"receipt","proof","reported","estimates","progress_proof"})):
        raise ValueError("رسید برنامه معتبر نیست.")
    original=params["receipt"]
    if (not isinstance(original,dict) or params["proof"]!=_digest(original)
            or row.get("title")!=_title(original)):
        raise ValueError("رسید برنامه معتبر نیست.")
    if "academic" in original:
        receipt,problem,result=_academic_receipt(runtime,original["academic"]["context"])
    else:
        receipt,problem,result=_receipt(runtime,original["dossier"],original["names"],original["workers"],original["deadline"])
    # Canonical serialized comparison also distinguishes bools from ints.
    if _digest(receipt)!=_digest(original):
        raise ValueError("شاهد اولیه یا رسید برنامه تغییر کرده است؛ نتیجه قابل تأیید نیست.")
    _validate_reports(problem,params["reported"])
    _validate_estimates(problem,params["reported"],params.get("estimates",{}))
    if "estimates" in params and params["progress_proof"]!=_progress_proof(params["proof"],params["reported"],params["estimates"]):
        raise ValueError("رسید گزارش پیشرفت معتبر نیست.")
    return params,problem,result


def _format(row,params,problem,result):
    reported=params["reported"]
    remaining=[n for n in problem["tasks"] if n not in reported]
    text=[f"برنامه مستند {row['id']} | پرونده {params['receipt']['dossier']} | {'لغو شده' if row['status']=='cancelled' else 'در حال پیگیری'}",
          f"گزارش‌شده توسط کاربر: {len(reported)} از {len(problem['tasks'])} کار",
          "تکمیل گزارش‌شده: "+("، ".join(reported) or "هیچ‌کدام"),
          "باقی‌مانده: "+("، ".join(remaining) or "هیچ‌کدام؛ همه به گزارش کاربر تمام شده‌اند"),
          "این گزارش تأیید مستقل اجرای کار نیست؛ زمان واقعی سپری‌شده را نمی‌دانم.",
          "برنامه اولیه (بدون تغییر):",schedule_text(problem,result),
          "رسید تاریخی: "+params["proof"][:16],
          "شواهد اولیه: "+ "، ".join(f"هدف {m['goal_id']} ({m['scope']})" for m in params["receipt"]["dossier_binding"]["members"])]
    estimates=params.get("estimates",{})
    if row["status"]!="cancelled":
        ready=[n for n in remaining if all(a in reported for a,b in problem["dependencies"] if b==n)]
        text.append("کارهای آمادهٔ شروع بر اساس گزارش پیش‌نیازها: "+("، ".join(ready) or "هیچ‌کدام"))
    if "academic" in params["receipt"]:text.append(_academic_text(params["receipt"]))
    text.append("مبنای زمان باقی‌مانده (نه زمان سپری‌شده):")
    for n in remaining:
        if n in estimates:
            text.append(f"• {n}: {estimates[n]} دقیقه برآورد کاربر؛ مدت مستند اولیه {problem['tasks'][n]} دقیقه.")
        else:
            text.append(f"• {n}: {problem['tasks'][n]} دقیقه مدت مستند اولیه؛ برآورد جدید ندارم.")
    return "\n".join(text)


def _start(runtime,intent):
    receipt,problem,result=_receipt(runtime,intent.goal_id,intent.keys,intent.workers,intent.deadline)
    return _start_receipt(runtime,receipt,problem,result)


def _identity(receipt):
    identity={key:receipt.get(key) for key in ("dossier","names","workers","deadline")}
    academic=receipt.get("academic")
    if isinstance(academic,dict):
        # Identify the exact academic scenario even if its proof was corrupted.
        context=academic.get("context")
        identity["academic_query"]=context.get("query") if isinstance(context,dict) else None
    elif "academic" in receipt:identity["academic_query"]=None
    return identity


def _matching_rows(runtime,receipt):
    # Same input, even different name order, must not silently reset progress;
    # do not evade corrupted receipts by creating a second copy.
    prior=[]
    for row in runtime.goals.list():
        if row.get("kind")!=KIND:continue
        other=row.get("parameters")
        old=other.get("receipt") if isinstance(other,dict) else None
        same=isinstance(old,dict) and _identity(old)==_identity(receipt)
        if row.get("title")==_title(receipt) or same:prior.append(row)
    if len(prior)>1:raise ValueError("چند برنامه مشابه وجود دارد؛ شناسه برنامه را مشخص کن.")
    return prior


def _start_receipt(runtime,receipt,problem,result):
    proof=_digest(receipt)
    params={"receipt":receipt,"proof":proof,"reported":[],"estimates":{},"progress_proof":_progress_proof(proof,[],{})}
    prior=_matching_rows(runtime,receipt)
    if prior:
        row=prior[0];params,problem,result=_load(runtime,row)
    else:
        row=runtime.goals.add(_title(receipt),status="interactive",kind=KIND,scope=SCOPE,parameters=params)
    return (_format(row,params,problem,result)+f"\nبرای گزارش: «تکمیل کار در برنامه {row['id']} کار نام‌کار»."
            +f"\nبرای اصلاح: «بازگشایی کار در برنامه {row['id']} کار نام‌کار»."
            +f"\nبرای برآورد: «زمان باقی مانده کار در برنامه {row['id']} کار نام‌کار ۱۵ دقیقه»."
            +f"\nبرای برنامه تازه: «بازبرنامه ریزی برنامه {row['id']} با ۲ نفر و زمان باقی مانده ۴۰ دقیقه»."),"NOT_VERIFIED"


def academic_tracking_transition(runtime,intent,decision_context,preview):
    """CognitiveSystem provides request-local, consumed scope; it alone
    decides whether this typed transition is allowed. Preview never mutates
    GoalStore. Confirmation is bound to the exact immutable receipt."""
    try:
        if intent.action=="document_academic_tracking_preview":
            receipt,problem,result=_academic_receipt(runtime,decision_context)
            proof=_digest(receipt)
            prior=_matching_rows(runtime,receipt)
            if prior:
                _load(runtime,prior[0])
            pending={"version":1,"context":receipt["academic"]["context"],"receipt_proof":proof}
            previous=(f"برنامه مستند {prior[0]['id']} قبلاً ثبت شده؛ تأیید فقط همان رسید و گزارش‌ها را بازیابی می‌کند."
                      if prior else "هنوز هیچ برنامه‌ای برای این هدف ثبت نشده.")
            text=("پیش‌نمایش پیگیری هدف مطالعه؛ این پیش‌نمایش برنامهٔ تازه‌ای ثبت نکرده. "+previous+"\n"
                  +_academic_text(receipt)+"\nبرنامه اولیهٔ قابل پیگیری:\n"+schedule_text(problem,result)
                  +"\nفقط گزارش‌های صریح تکمیل یا برآورد باقی‌مانده را ثبت می‌کنم؛ هیچ کاری خودکار اجرا نمی‌شود."
                  +f"\nبرای تأیید همین برنامه تایپ کن: «تایید پیگیری هدف مطالعه {proof[:24]}».")
            return text,"NOT_EXECUTED",pending
        if intent.action=="document_academic_tracking_confirm":
            if (not isinstance(preview,dict) or set(preview)!={"version","context","receipt_proof"}
                    or type(preview["version"]) is not int or preview["version"]!=1
                    or not isinstance(preview["receipt_proof"],str)
                    or intent.query!=preview["receipt_proof"][:24]):
                raise ValueError("تأیید معتبر یا پیش‌نمایش فعال نیست؛ دوباره سنجش و پیش‌نمایش را درخواست کن.")
            receipt,problem,result=_academic_receipt(runtime,preview["context"])
            if _digest(receipt)!=preview["receipt_proof"]:
                raise ValueError("رسید پیش‌نمایش تغییر کرده؛ برای پیگیری باید دوباره تأیید کنی.")
            answer,status=_start_receipt(runtime,receipt,problem,result)
            return answer,status,None
        return "برای آماده‌سازی یا تأیید دقیق هدف مطالعه، دستور کامل نمایش‌داده‌شده را تایپ کن.","NOT_EXECUTED",None
    except ValueError as exc:return str(exc),"NOT_EXECUTED",None
    except (ArithmeticError,TypeError,KeyError,StateCorruptionError):
        return "رسید هدف مطالعه قابل تأیید نیست؛ برنامه‌ای ثبت نشد.","UNKNOWN",None


def _existing(runtime,row,intent,action):
    params,problem,result=_load(runtime,row)
    if action in {"status","document_progress_status"}:
        return _format(row,params,problem,result),"NOT_VERIFIED"
    if row["status"]=="cancelled":
        return "برنامه لغو شده است؛ تغییری ثبت نشد.","NOT_EXECUTED"
    if action=="cancel":
        runtime.goals.update(row["id"],status="cancelled")
        return "پیگیری برنامه لغو شد؛ رسید و گزارش‌ها حفظ شدند.","NOT_EXECUTED"
    if action in {"run","step"}:
        return "این برنامه فقط پیگیری گزارش کاربر است؛ ایران کارها را اجرا نمی‌کند.","NOT_EXECUTED"
    reported=list(params["reported"])
    estimates=dict(params.get("estimates",{}))
    if action in {"document_progress_done","document_progress_undo","document_progress_estimate","document_progress_reset"}:
        name=next((n for n in problem["tasks"] if norm_key(n)==norm_key(intent.subject)),None)
        if name is None:raise ValueError("نام کار در این برنامه وجود ندارد.")
        if action=="document_progress_done" and name not in reported:
            if any(a not in reported for a,b in problem["dependencies"] if b==name):
                raise ValueError("ابتدا تکمیل پیشنیاز این کار را گزارش کن؛ تغییری ثبت نشد.")
            reported.append(name)
            estimates.pop(name,None)
        if action=="document_progress_undo" and name in reported:
            if any(a==name and b in reported for a,b in problem["dependencies"]):
                raise ValueError("ابتدا گزارش تکمیل کار وابسته را اصلاح کن؛ تغییری ثبت نشد.")
            reported.remove(name)
            # A completed task loses its old estimate; reopening never revives it.
            estimates.pop(name,None)
        if action in {"document_progress_estimate","document_progress_reset"}:
            if name in reported:
                raise ValueError("این کار تکمیل گزارش شده؛ ابتدا آن را بازگشایی کن.")
            if action=="document_progress_estimate":
                if type(intent.minutes) is not int or not 1<=intent.minutes<=120:
                    raise ValueError("برآورد باید ۱ تا ۱۲۰ دقیقه باشد؛ صفر به معنای تکمیل نیست.")
                estimates[name]=intent.minutes
            else:
                estimates.pop(name,None)
        _validate_reports(problem,reported)
        _validate_estimates(problem,reported,estimates)
        saved=runtime.goals.replace_document_progress(row["id"],params,reported,estimates,_progress_proof(params["proof"],reported,estimates))
        if saved is None:raise ValueError("برنامه در این فاصله تغییر کرد؛ دوباره وضعیت را بررسی کن.")
        return _format(saved,saved["parameters"],problem,result),"NOT_VERIFIED"
    if action in {"document_progress_replan","document_progress_compare"}:
        remaining={n:estimates.get(n,t) for n,t in problem["tasks"].items() if n not in reported}
        if not remaining:return _format(row,params,problem,result)+"\nکار باقی‌مانده‌ای برای برنامه‌ریزی نیست.","NOT_VERIFIED"
        variants=[(intent.workers,intent.deadline)]
        if action=="document_progress_compare":
            variants.append((intent.alternate_workers,intent.alternate_deadline))
        outcomes=[]
        for workers,deadline in variants:
            if type(workers) is not int or not 1<=workers<=4 or type(deadline) is not int or not 1<=deadline<=1440:
                raise ValueError("ظرفیت و مهلت دقیق لازم است.")
            updated={"tasks":remaining,"dependencies":[(a,b) for a,b in problem["dependencies"] if a in remaining and b in remaining],
                     "workers":workers,"deadline":deadline}
            next_result=checked_schedule(updated)
            outcomes.append((updated,next_result))
        prefix=_format(row,params,problem,result)
        if len(outcomes)==1:
            output="برنامه پیشنهادی از اکنون بر اساس گزارش کاربر:\n"+schedule_text(*outcomes[0])
        else:
            output="مقایسه دو حالت با همان گزارش‌ها و برآوردهای فعلی:\n"
            for i,(p,r) in enumerate(outcomes,1):
                output+=f"حالت {i}: ظرفیت {p['workers']} نفر، مهلت {p['deadline']} دقیقه\n"+schedule_text(p,r)+"\n"
                if r.makespan is not None:
                    diff=p["deadline"]-r.makespan
                    output+=f"{'زمان آزاد تا مهلت' if diff>=0 else 'کسری زمان نسبت به مهلت'}: {abs(diff)} دقیقه.\n"
            left,right=(r for _,r in outcomes)
            if left.makespan is not None and right.makespan is not None:
                delta=left.makespan-right.makespan
                output+=(f"حالت {2 if delta>0 else 1} به اندازه {abs(delta)} دقیقه سریع‌تر است." if delta else "حداقل زمان دو حالت برابر است.")
            else:output+="حداقل زمان قابل مقایسه نیست."
        caveat=("برای کارهای دارای برآورد کاربر همان برآورد و سایر کارها کل مدت مستند را لحاظ کردم؛ "
                if estimates else "برای کارهای باقی‌مانده کل مدت مستند را لحاظ کردم؛ پیشرفت جزئی و زمان سپری‌شده معلوم نیست. ")
        return prefix+"\n"+output+"\n"+caveat+"برآوردها قطعی یا تأیید مستقل نیستند؛ برنامه اولیه و گزارش‌ها تغییر نکردند.","NOT_VERIFIED"
    return None


def handle_document_progress(runtime,intent):
    action=intent.action
    if action=="document_progress_invalid":
        return "شناسه و نام دقیق کار یا زمان باقی‌مانده را مشخص کن.","NOT_EXECUTED"
    try:
        if action=="document_schedule_start":return _start(runtime,intent)
        explicit=action.startswith("document_progress_")
        if not explicit and action not in {"status","run","step","cancel"}:return None
        all_rows=[r for r in runtime.goals.list() if r.get("id")==intent.goal_id]
        rows=[r for r in all_rows if r.get("kind")==KIND]
        if not rows:return ("برنامه مستند با این شناسه وجود ندارد.","NOT_EXECUTED") if explicit else None
        if len(all_rows)!=1:raise ValueError("شناسه برنامه یکتا نیست.")
        return _existing(runtime,rows[0],intent,action)
    except ValueError as exc:return str(exc),"NOT_EXECUTED"
    except (ArithmeticError,TypeError,KeyError,StateCorruptionError):
        return "رسید یا پیشرفت برنامه قابل تأیید نیست؛ تغییری ثبت نشد.","UNKNOWN"
