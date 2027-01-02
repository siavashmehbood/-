"""Track explicit user reports against an immutable historical or declared schedule.

No execution, no elapsed-time inference, no extra reads. The GoalStore is the
only durable state. Replay validates the source binding and optimum before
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
from runtime.user_plan import KIND as USER_KIND, SCOPE as USER_SCOPE, SOURCE as USER_SOURCE
from runtime.verified_progress import EXPANDED,BASE,effective,proof as verified_proof,validate as validate_progress,updated as update_progress

KIND="historical_document_schedule"
SCOPE="historical_schedule_tracking"
VERSION=1
KINDS={KIND,USER_KIND}


def _is_user(receipt):
    return receipt.get("source")==USER_SOURCE


def _kind_scope(receipt):
    return (USER_KIND,USER_SCOPE) if _is_user(receipt) else (KIND,SCOPE)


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
    if _is_user(receipt):
        return f"پیگیری برنامه اعلام‌شده کاربر {receipt['declared']['goal']} | {_digest(receipt)}"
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
    if (row.get("kind") not in KINDS or row.get("status") not in {"interactive","cancelled"}
            or not isinstance(params,dict) or set(params) not in ({"receipt","proof","reported"},BASE,EXPANDED)):
        raise ValueError("رسید برنامه معتبر نیست.")
    original=params["receipt"]
    if (not isinstance(original,dict) or params["proof"]!=_digest(original)
            or (row.get("kind"),row.get("scope"))!=_kind_scope(original)
            or row.get("title")!=_title(original)):
        raise ValueError("رسید برنامه معتبر نیست.")
    if _is_user(original):
        if set(params) not in (BASE,EXPANDED):
            raise ValueError("رسید پیشرفت برنامه اعلام‌شده معتبر نیست.")
        from runtime.user_plan import restore_receipt
        receipt,problem,result=restore_receipt(original)
    elif "academic" in original:
        receipt,problem,result=_academic_receipt(runtime,original["academic"]["context"])
    else:
        receipt,problem,result=_receipt(runtime,original["dossier"],original["names"],original["workers"],original["deadline"])
    # Canonical serialized comparison also distinguishes bools from ints.
    if _digest(receipt)!=_digest(original):
        raise ValueError("شاهد اولیه یا رسید برنامه تغییر کرده است؛ نتیجه قابل تأیید نیست.")
    validate_progress(runtime,row,params,problem)
    return params,problem,result


def _format(row,params,problem,result,*,compact=False,runtime=None):
    reported=params["reported"]
    done=effective(params)
    remaining=[n for n in problem["tasks"] if n not in done]
    receipt=params["receipt"]
    direct=_is_user(receipt)
    headline=(f"برنامه کاربر {row['id']} | هدف اعلام‌شده: {receipt['declared']['goal']}" if direct
              else f"برنامه مستند {row['id']} | پرونده {receipt['dossier']}")
    text=[headline+f" | {'لغو شده' if row['status']=='cancelled' else 'در حال پیگیری'}",
          f"گزارش‌شده توسط کاربر: {len(reported)} از {len(problem['tasks'])} کار",
          "تکمیل گزارش‌شده: "+("، ".join(reported) or "هیچ‌کدام"),
          "باقی‌مانده: "+("، ".join(remaining) or ("هیچ‌کدام؛ همه با رسید مستقل یا گزارش کاربر ثبت شده‌اند" if "verified" in params else "هیچ‌کدام؛ همه به گزارش کاربر تمام شده‌اند")),
          ("گزارش کاربر تأیید مستقل اجرای کار نیست؛ زمان واقعی سپری‌شده را نمی‌دانم." if "verified" in params else "این گزارش تأیید مستقل اجرای کار نیست؛ زمان واقعی سپری‌شده را نمی‌دانم.")]
    if "verified" in params:
        independent=params["verified"]
        text.extend((f"تکمیل مستقل معیار صریح: {len(independent)} از {len(problem['tasks'])} کار",
                     "معیارهای تکمیل‌شده با رسید مستقل: "+("، ".join(independent) or "هیچ‌کدام"),
                     f"مجموع تکمیل ثبت‌شده (مستقل یا گزارش کاربر): {len(done)} از {len(problem['tasks'])}"))
    if direct:
        text.append("منشأ: فقط هدف، کارها، مدت‌ها و پیشنیازهای اعلام‌شده توسط کاربر؛ "+("درباره اطلاعات اولیه شواهد مستقل ندارم." if "verified" in params else "شواهد مستقل ندارم."))
        text.append("رسید اطلاعات اعلام‌شده: "+params["proof"][:16])
        if compact:text.append(f"برای برنامهٔ کامل: «وضعیت برنامه {row['id']}».")
        else:
            text.extend(("برنامه اولیه (بدون تغییر):",schedule_text(problem,result)))
            text.extend(f"پیشنیاز {t['name']}: "+("، ".join(t["prerequisites"]) or "بدون پیشنیاز") for t in receipt["declared"]["tasks"])
    elif compact:
        text.append("رسید تاریخی: "+params["proof"][:16]+f"؛ برای برنامهٔ کامل: «وضعیت برنامه مستند {row['id']}».")
    else:
        text.extend(("برنامه اولیه (بدون تغییر):",schedule_text(problem,result),
                     "رسید تاریخی: "+params["proof"][:16],
                     "شواهد اولیه: "+ "، ".join(f"هدف {m['goal_id']} ({m['scope']})" for m in params["receipt"]["dossier_binding"]["members"])))
    estimates=params.get("estimates",{})
    if row["status"]!="cancelled":
        ready=[n for n in remaining if all(a in done for a,b in problem["dependencies"] if b==n)]
        text.append(("کارهای آمادهٔ شروع بر اساس تکمیل‌های ثبت‌شده: " if "verified" in params else "کارهای آمادهٔ شروع بر اساس گزارش پیش‌نیازها: ")+("، ".join(ready) or "هیچ‌کدام"))
    if "academic" in params["receipt"]:text.append(_academic_text(params["receipt"]))
    text.append("مبنای زمان باقی‌مانده (نه زمان سپری‌شده):")
    duration_label="مدت اعلام‌شده اولیه" if direct else "مدت مستند اولیه"
    for n in remaining:
        if n in estimates:
            text.append(f"• {n}: {estimates[n]} دقیقه برآورد کاربر؛ {duration_label} {problem['tasks'][n]} دقیقه.")
        else:
            text.append(f"• {n}: {problem['tasks'][n]} دقیقه {duration_label}؛ برآورد جدید ندارم.")
    if runtime is not None:
        from runtime.plan_observation import plan_observation_summary
        summary=plan_observation_summary(runtime,row,params,problem)
        if summary:text.append(summary)
        from runtime.plan_report_criterion import report_summary
        reports=report_summary(runtime,row,params,problem)
        if reports:text.append(reports)
    return "\n".join(text)


def _start(runtime,intent):
    receipt,problem,result=_receipt(runtime,intent.goal_id,intent.keys,intent.workers,intent.deadline)
    return _start_receipt(runtime,receipt,problem,result)


def _identity(receipt):
    if _is_user(receipt):return {"source":USER_SOURCE,"declared":receipt.get("declared")}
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
        if row.get("kind") not in KINDS:continue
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
        kind,scope=_kind_scope(receipt)
        row=runtime.goals.add(_title(receipt),status="interactive",kind=kind,scope=scope,parameters=params)
    return (_format(row,params,problem,result,runtime=runtime)+f"\nبرای گزارش: «تکمیل کار در برنامه {row['id']} کار نام‌کار»."
            +f"\nبرای اصلاح: «بازگشایی کار در برنامه {row['id']} کار نام‌کار»."
            +f"\nبرای برآورد: «زمان باقی مانده کار در برنامه {row['id']} کار نام‌کار ۱۵ دقیقه»."
            +f"\nبرای برنامه تازه: «بازبرنامه ریزی برنامه {row['id']} با ۲ نفر و زمان باقی مانده ۴۰ دقیقه»."),"NOT_VERIFIED",row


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
            return text,"NOT_EXECUTED",pending,None
        if intent.action=="document_academic_tracking_confirm":
            if (not isinstance(preview,dict) or set(preview)!={"version","context","receipt_proof"}
                    or type(preview["version"]) is not int or preview["version"]!=1
                    or not isinstance(preview["receipt_proof"],str)
                    or intent.query!=preview["receipt_proof"][:24]):
                raise ValueError("تأیید معتبر یا پیش‌نمایش فعال نیست؛ دوباره سنجش و پیش‌نمایش را درخواست کن.")
            receipt,problem,result=_academic_receipt(runtime,preview["context"])
            if _digest(receipt)!=preview["receipt_proof"]:
                raise ValueError("رسید پیش‌نمایش تغییر کرده؛ برای پیگیری باید دوباره تأیید کنی.")
            answer,status,row=_start_receipt(runtime,receipt,problem,result)
            return answer,status,None,_context_from_row(runtime,row)
        return "برای آماده‌سازی یا تأیید دقیق هدف مطالعه، دستور کامل نمایش‌داده‌شده را تایپ کن.","NOT_EXECUTED",None,None
    except ValueError as exc:return str(exc),"NOT_EXECUTED",None,None
    except (ArithmeticError,TypeError,KeyError,StateCorruptionError):
        return "رسید هدف مطالعه قابل تأیید نیست؛ برنامه‌ای ثبت نشد.","UNKNOWN",None,None


def _remaining_problem(problem,reported,estimates,workers,deadline):
    if type(workers) is not int or not 1<=workers<=4 or type(deadline) is not int or not 1<=deadline<=1440:
        raise ValueError("ظرفیت و مهلت دقیق لازم است.")
    remaining={n:estimates.get(n,t) for n,t in problem["tasks"].items() if n not in reported}
    return {"tasks":remaining,"dependencies":[(a,b) for a,b in problem["dependencies"] if a in remaining and b in remaining],
            "workers":workers,"deadline":deadline}


def _existing(runtime,row,intent,action,*,compact=False):
    params,problem,result=_load(runtime,row)
    if action in {"status","document_progress_status"}:
        return _format(row,params,problem,result,compact=compact,runtime=runtime),"NOT_VERIFIED",row
    if row["status"]=="cancelled":
        return "برنامه لغو شده است؛ تغییری ثبت نشد.","NOT_EXECUTED",None
    if action=="cancel":
        runtime.goals.update(row["id"],status="cancelled")
        return "پیگیری برنامه لغو شد؛ رسید و گزارش‌ها حفظ شدند.","NOT_EXECUTED",None
    if action in {"run","step"}:
        return "این برنامه فقط پیگیری گزارش کاربر است؛ ایران کارها را اجرا نمی‌کند.","NOT_EXECUTED",None
    reported=list(params["reported"])
    estimates=dict(params.get("estimates",{}))
    verified=dict(params.get("verified",{}))
    order=effective(params)
    if action in {"document_progress_done","document_progress_undo","document_progress_estimate","document_progress_reset","document_progress_reopen_verified"}:
        name=next((n for n in problem["tasks"] if norm_key(n)==norm_key(intent.subject)),None)
        if name is None:raise ValueError("نام کار در این برنامه وجود ندارد.")
        if action=="document_progress_done":
            if name in verified:raise ValueError("معیار این کار با رسید مستقل تکمیل شده؛ گزارش تکراری کاربر ثبت نمی‌کنم.")
            if name not in reported:
                if any(a not in order for a,b in problem["dependencies"] if b==name):
                    raise ValueError("ابتدا تکمیل پیشنیاز این کار را گزارش کن؛ تغییری ثبت نشد.")
                reported.append(name);order.append(name);estimates.pop(name,None)
        if action=="document_progress_undo":
            if name in verified:raise ValueError(f"این کار رسید مستقل دارد؛ برای بازگشایی صریح «بازگشایی کار تاییدشده در برنامه {row['id']} کار {name}» را بنویس.")
            if name in reported:
                if any(a==name and b in order for a,b in problem["dependencies"]):
                    raise ValueError("ابتدا گزارش تکمیل کار وابسته را اصلاح کن؛ تغییری ثبت نشد.")
                reported.remove(name);order.remove(name);estimates.pop(name,None)
        if action=="document_progress_reopen_verified":
            if name not in verified:raise ValueError("تکمیل مستقل فعالی برای این کار وجود ندارد.")
            if any(a==name and b in order for a,b in problem["dependencies"]):
                raise ValueError("ابتدا تکمیل کار وابسته را اصلاح یا بازگشایی کن؛ تغییری ثبت نشد.")
            del verified[name];order.remove(name);estimates.pop(name,None)
        if action in {"document_progress_estimate","document_progress_reset"}:
            if name in order:raise ValueError("این کار تکمیل گزارش شده؛ ابتدا آن را بازگشایی کن." if name in reported else "معیار مستقل این کار تکمیل شده؛ ابتدا آن را صریح بازگشایی کن.")
            if action=="document_progress_estimate":
                if type(intent.minutes) is not int or not 1<=intent.minutes<=120:
                    raise ValueError("برآورد باید ۱ تا ۱۲۰ دقیقه باشد؛ صفر به معنای تکمیل نیست.")
                estimates[name]=intent.minutes
            else:
                estimates.pop(name,None)
        _validate_reports(problem,order)
        _validate_estimates(problem,order,estimates)
        replacement=update_progress(params,reported,estimates,verified,order)
        saved=runtime.goals.replace_document_progress(row["id"],params,reported,estimates,replacement.get("progress_proof"),replacement=replacement)
        if saved is None:raise ValueError("برنامه در این فاصله تغییر کرد؛ دوباره وضعیت را بررسی کن.")
        return _format(saved,saved["parameters"],problem,result,compact=compact,runtime=runtime),"NOT_VERIFIED",saved
    if action=="document_progress_priority":
        from runtime.priority_selection import explicit_weights,checked_selection,selection_text
        remaining={n:estimates.get(n,t) for n,t in problem["tasks"].items() if n not in order}
        if not remaining:
            return _format(row,params,problem,result,compact=compact,runtime=runtime)+"\nکار باقی‌مانده‌ای برای انتخاب نیست.","NOT_VERIFIED",row
        updated=_remaining_problem(problem,order,estimates,intent.workers,intent.deadline)
        weights=explicit_weights(updated,intent.priority_mode,intent.priorities)
        choice=checked_selection(updated,weights)
        return (_format(row,params,problem,result,compact=True,runtime=runtime)+"\n"+selection_text(updated,weights,choice,intent.priority_mode),
                "NOT_VERIFIED",row)
    if action in {"document_progress_replan","document_progress_compare"}:
        remaining={n:estimates.get(n,t) for n,t in problem["tasks"].items() if n not in order}
        if not remaining:return _format(row,params,problem,result,compact=compact,runtime=runtime)+"\nکار باقی‌مانده‌ای برای برنامه‌ریزی نیست.","NOT_VERIFIED",row
        variants=[(intent.workers,intent.deadline)]
        if action=="document_progress_compare":
            variants.append((intent.alternate_workers,intent.alternate_deadline))
        outcomes=[]
        for workers,deadline in variants:
            updated=_remaining_problem(problem,order,estimates,workers,deadline)
            next_result=checked_schedule(updated)
            outcomes.append((updated,next_result))
        prefix=_format(row,params,problem,result,compact=compact,runtime=runtime)
        if len(outcomes)==1:
            output=("برنامه پیشنهادی از اکنون بر اساس تکمیل‌های ثبت‌شده:\n" if "verified" in params else "برنامه پیشنهادی از اکنون بر اساس گزارش کاربر:\n")+schedule_text(*outcomes[0])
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
        basis="اعلام‌شده" if _is_user(params["receipt"]) else "مستند"
        caveat=(f"برای کارهای دارای برآورد کاربر همان برآورد و سایر کارها کل مدت {basis} را لحاظ کردم؛ "
                if estimates else f"برای کارهای باقی‌مانده کل مدت {basis} را لحاظ کردم؛ پیشرفت جزئی و زمان سپری‌شده معلوم نیست. ")
        return prefix+"\n"+output+"\n"+caveat+"برآوردها قطعی یا تأیید مستقل نیستند؛ برنامه اولیه و گزارش‌ها تغییر نکردند.","NOT_VERIFIED",row
    return None


def make_progress_context(runtime,gid):
    rows=[r for r in runtime.goals.list() if r.get("id")==gid]
    if len(rows)!=1:return None
    return _context_from_row(runtime,rows[0])


def _context_from_row(runtime,row):
    if row.get("kind") not in KINDS or row.get("status")!="interactive":return None
    gid=row.get("id")
    if type(gid) is not int or gid<1:return None
    params,_,_=_load(runtime,row)
    # Legacy receipts have no stored progress hash; replay and derive it.
    context={"version":1,"goal_id":gid,"receipt_proof":params["proof"],
             "progress_proof":verified_proof(params)}
    context["digest"]=_digest(context)
    return context


def restore_progress_context(runtime,context):
    if (not isinstance(context,dict) or set(context)!={"version","goal_id","receipt_proof","progress_proof","digest"}
            or type(context["version"]) is not int or context["version"]!=1
            or type(context["goal_id"]) is not int or context["goal_id"]<1):
        raise ValueError("برنامهٔ فعال مشخص نیست؛ ابتدا «وضعیت برنامه مستند» و شمارهٔ برنامه را بفرست.")
    if make_progress_context(runtime,context["goal_id"])!=context:
        raise ValueError("زمینه یا گزارش برنامه تغییر کرده یا قابل تأیید نیست؛ ابتدا وضعیت همان برنامه را دوباره بررسی کن.")
    return context["goal_id"]


def dispatch_document_progress(runtime,intent,*,expected_context=None,compact=False):
    """One validated handler for explicit and scoped progress requests.

    The third value binds a selected, current, interactive receipt. It must
    not be interpreted as an independent verification of completed work.
    """
    action=intent.action
    if action=="document_progress_priority_invalid":
        return "شناسه، ظرفیت، مهلت و اولویت را دقیق بنویس: «انتخاب کارهای برنامه ۴ با ۱ نفر و ۳۰ دقیقه باقی مانده با اولویت برابر» یا «با امتیازهای نام کار ۵، نام کار دیگر ۲». امتیاز هر کار باقی‌مانده لازم است.","NOT_EXECUTED",None
    if action=="document_progress_invalid":
        return "شناسه و نام دقیق کار یا زمان باقی‌مانده را مشخص کن.","NOT_EXECUTED",None
    try:
        if action=="document_schedule_start":
            answer,status,row=_start(runtime,intent)
            return answer,status,_context_from_row(runtime,row)
        explicit=action.startswith("document_progress_")
        if not explicit and action not in {"status","run","step","cancel"}:return None
        all_rows=[r for r in runtime.goals.list() if r.get("id")==intent.goal_id]
        rows=[r for r in all_rows if r.get("kind") in KINDS]
        if not rows:return ("برنامه مستند با این شناسه وجود ندارد؛ برنامه اعلام‌شده‌ای هم پیدا نشد.","NOT_EXECUTED",None) if explicit else None
        if len(all_rows)!=1:raise ValueError("شناسه برنامه یکتا نیست.")
        if expected_context is not None and _context_from_row(runtime,rows[0])!=expected_context:
            raise ValueError("زمینه یا گزارش برنامه تغییر کرده؛ ابتدا وضعیت همان برنامه را دوباره بررسی کن.")
        outcome=_existing(runtime,rows[0],intent,action,compact=compact)
        if outcome is None:return None
        answer,status,row=outcome
        return answer,status,_context_from_row(runtime,row) if row is not None and status=="NOT_VERIFIED" else None
    except ValueError as exc:return str(exc),"NOT_EXECUTED",None
    except (ArithmeticError,TypeError,KeyError,StateCorruptionError):
        return "رسید یا پیشرفت برنامه قابل تأیید نیست؛ تغییری ثبت نشد.","UNKNOWN",None


def handle_document_progress(runtime,intent):
    result=dispatch_document_progress(runtime,intent)
    return None if result is None else result[:2]


def follow_progress(runtime,request,context):
    """Resolve one typed natural follow-up against the exact active receipt."""
    from core.inspection_goal import InspectionIntent
    try:
        gid=restore_progress_context(runtime,context)
        if request.kind=="clarify":
            return "نام دقیق کار را بگو؛ از ضمیر نمی‌توانم تشخیص بدهم کدام کار را گزارش می‌کنی.","NOT_EXECUTED",context
        if request.kind=="clarify_time":
            return ("زمان واقعی سپری‌شده را نمی‌دانم؛ اگر می‌خواهی زمان کارهای باقی‌مانده را دوباره برنامه‌ریزی کنم، "
                    "تعداد نفر و مهلت باقی‌مانده را مشخص کن.","NOT_EXECUTED",context)
        if request.kind=="priority_missing":
            return ("اولویت را حدس نمی‌زنم؛ ظرفیت و مهلت باقی‌مانده را با «با اولویت برابر» یا امتیاز صریح ۱ تا ۱۰۰ برای هر کار باقی‌مانده مشخص کن.","NOT_EXECUTED",context)
        mapping={"status":"document_progress_status","next":"document_progress_status",
                 "done":"document_progress_done","undo":"document_progress_undo",
                 "estimate":"document_progress_estimate","reset":"document_progress_reset","priority":"document_progress_priority",
                 "replan":"document_progress_replan"}
        action=mapping[request.kind]
        if request.task:
            # Resolve exact normalized labels only. No fuzzy match, pronoun,
            # inference from another plan or implicit completion.
            rows=[r for r in runtime.goals.list() if r.get("id")==gid]
            if len(rows)!=1:raise ValueError("برنامهٔ فعال معتبر نیست.")
            _,problem,_=_load(runtime,rows[0])
            matches=[name for name in problem["tasks"] if norm_key(name)==norm_key(request.task)]
            if len(matches)!=1:
                return (f"در برنامه {gid} نام این کار یکتا و دقیق نیست؛ یکی از این نام‌ها را مشخص کن: "
                        +"، ".join(problem["tasks"]),"NOT_EXECUTED",context)
            task=matches[0]
        else:task=""
        intent=InspectionIntent(action,goal_id=gid,subject=task,
                                minutes=request.minutes,workers=request.workers,deadline=request.minutes,
                                priority_mode=request.priority_mode,priorities=request.priorities)
        result=dispatch_document_progress(runtime,intent,expected_context=context,compact=True)
        if result is None:raise ValueError("برنامهٔ فعال معتبر نیست.")
        answer,status,selected=result
        # A rejected report (dependency, invalid estimate, etc.) may be
        # clarified in the same unchanged plan; never retain a stale receipt.
        if selected is None and status=="NOT_EXECUTED" and make_progress_context(runtime,gid)==context:
            selected=context
        return answer,status,selected
    except ValueError as exc:return str(exc),"NOT_EXECUTED",None
    except (ArithmeticError,TypeError,KeyError,StateCorruptionError):
        return "زمینه یا گزارش برنامه قابل تأیید نیست؛ ابتدا وضعیت برنامه را بررسی کن.","UNKNOWN",None
