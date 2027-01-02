"""Ground a new calculation in two independently verified active historical receipts.

No registry runs, new file reads, durable user facts, progress updates, or
external calls. The exact calculation proof names both selected receipts and
their sources; units and role comparability remain explicit assumptions.
"""
from dataclasses import asdict
from fractions import Fraction
from core.numeric_evidence import Question,solve,verify,METRICS
from persistence import StateCorruptionError
from runtime.plan_observation import CSV_KIND,CSV_MODE,_binding,_validated_result,_parent
from runtime.document_progress import _digest


def _resolve(runtime,o,metric):
    rows=[r for r in runtime.goals.list() if r.get("id")==o.observation_id]
    if len(rows)!=1 or rows[0].get("kind")!=CSV_KIND:
        raise ValueError(f"مشاهده {o.observation_id} رسید عددیِ مستقل برنامه نیست.")
    row=rows[0];b=_binding(row)
    receipt,_,_,_=_validated_result(runtime,row,b)
    parent,_,_=_parent(runtime,receipt["plan_id"])
    if receipt.get("completion_mode")!=CSV_MODE or receipt.get("completion_active") is not True or parent["status"]!="interactive":
        raise ValueError(f"معیار مستقل مشاهده {o.observation_id} دیگر فعال نیست؛ برای تصمیم تازه از رسید فعال استفاده کن.")
    if receipt["column"]!=o.column:
        raise ValueError(f"ستون در مشاهده {o.observation_id} با انتخاب تو یکسان نیست؛ ستون ثبت‌شده: {receipt['column']}.")
    if o.group_column:
        if receipt["group"]!=o.group_column or o.group_label not in receipt["groups"]:
            raise ValueError(f"گروه صریح در مشاهده {o.observation_id} ثبت نشده؛ گروه غایب صفر نیست.")
        metrics=receipt["groups"][o.group_label]
    else:metrics=receipt["overall"]
    value=Fraction(metrics[metric])
    return {"observation_id":row["id"],"plan_id":receipt["plan_id"],"task":receipt["task"],"scope":receipt["scope"],
            "column":o.column,"group_column":o.group_column,"group_label":o.group_label,"unit_declared":o.unit,
            "metric":metric,"value":str(value),"count":metrics["count"],"file_digest":receipt["file_digest"],
            "observation_proof":receipt["proof"],"historical":True},value


def _labels(source):
    metric=next(k for k,v in METRICS.items() if v==source["metric"])
    group=f"گروه {source['group_column']} = {source['group_label']}" if source["group_column"] else "کل"
    return (f"مشاهده {source['observation_id']} | برنامه {source['plan_id']} | {source['scope']} | ستون {source['column']} | {group}: "
            f"{metric} {source['value']} {source['unit_declared']} (از {source['count']} سطر)\n"
            f"SHA-256 فایل تاریخی: {source['file_digest']} | رسید: {source['observation_proof']}")


def _scenario_text(result,unit):
    lines=[f"هزینه: {result['cost']} {unit} | مازاد درآمد بر هزینه: {result['net']} {unit}",
           f"نسبت مازاد به درآمد: {result['margin_percent']} درصد",
           f"حداقل مازاد انتخابی: {result['threshold']} {unit} | فاصله از حداقل: {result['slack']} {unit}"]
    if result["meets"]:
        lines.append(f"شرط عددی برقرار است؛ ظرفیت افزایش هزینه تا حداقل مازاد: {result['additional_cost_capacity']} {unit}.")
    else:
        lines.append(f"شرط عددی برقرار نیست؛ حداقل افزایش درآمد یا کاهش هزینه لازم: {result['required_cost_reduction_or_revenue_increase']} {unit}.")
    return "\n".join(lines)


def transition(runtime,intent):
    if intent.action!="numeric_evidence" or not isinstance(intent.numeric_question,Question):
        return ("دو رسید، ستون و دامنه و واحد را دقیق تعیین کن. مثال: «سنجش شواهد عددی مشاهده ۲ ستون مبلغ دامنه کل واحد تومان؛ "
                "مشاهده ۳ ستون مبلغ دامنه گروه دسته مقدار کتاب واحد تومان؛ اختلاف جمع». "
                "سنجش درآمد/هزینه با فرض صریح هم‌دوره و هم‌دامنه و حداقل مازاد انجام می‌شود.","NOT_EXECUTED",None)
    q=intent.numeric_question
    try:
        if (intent.goal_id,intent.second_goal_id)!=(q.first.observation_id,q.second.observation_id):
            raise ValueError("شناسه‌های شاهد با درخواست سازگار نیستند.")
        if q.first.observation_id==q.second.observation_id:
            raise ValueError("دو مشاهدهٔ مستقل متفاوت مشخص کن.")
        if q.first.unit!=q.second.unit:
            raise ValueError("واحد دو شاهد یکسان نیست؛ تبدیل یا هم‌ارزی را حدس نمی‌زنم.")
        a,x=_resolve(runtime,q.first,q.metric);b,y=_resolve(runtime,q.second,q.metric)
        if q.operation=="net_threshold" and (a["group_column"],a["group_label"])!=(b["group_column"],b["group_label"]):
            raise ValueError("دامنه‌های انتخابی درآمد و هزینه یکسان نیستند؛ گروه یا کل را هماهنگ مشخص کن.")
        # Same column and identical content in overlapping scopes cannot
        # represent two disjoint revenue/cost roles, even with distinct IDs.
        if (q.operation=="net_threshold" and a["file_digest"]==b["file_digest"] and a["column"]==b["column"]
                and (not a["group_column"] or not b["group_column"] or a["group_column"]!=b["group_column"]
                     or a["group_label"]==b["group_label"])):
            raise ValueError("دادهٔ درآمد و هزینه هم‌پوشان یا یکسان است؛ سناریوی درآمد و هزینه نمی‌سازم.")
        result=solve(q,x,y)
        if not verify(q,x,y,result):
            raise ArithmeticError("derived result mismatch")
        # Check source evidence again, not file contents, before releasing.
        if _resolve(runtime,q.first,q.metric)!=(a,x) or _resolve(runtime,q.second,q.metric)!=(b,y):
            raise ValueError("رسید عددی یا تکمیل فعال تغییر کرد؛ دوباره درخواست کن.")
        value={"version":1,"question":asdict(q),"sources":[a,b],"result":result,
               "unit_authority":"user_declared","freshness":"historical_only"}
        proof={**value,"proof":_digest(value)}
        unit=q.first.unit
        text=["نتیجهٔ محاسبه از دو رسید عددی تاریخی (بدون خواندن تازه):",_labels(a),_labels(b)]
        if q.operation=="ratio":
            text.append(f"نسبت اول به دوم = {x} ÷ {y} = {result['ratio']} (بدون واحد).")
        elif q.operation=="net_threshold":
            text.extend(("فرض انتخابی تو: اول درآمد، دوم هزینه، دوره و دامنه یکسان؛ واحد اعلام‌شده نه واحد کشف‌شده.",
                         "نتیجه پایه:",_scenario_text(result["base"],unit)))
            if "scenario" in result:
                s=result["scenario"]
                text.extend((f"سناریو با افزایش فرضی هزینه {s['cost_increase_percent']} درصد (درآمد ثابت):",_scenario_text(s,unit)))
            text.append("مازاد محاسباتی لزوماً سود واقعی نیست؛ پوشش همه درآمدها، هزینه‌ها یا آینده را تأیید نمی‌کند.")
        else:
            text.append(f"اختلاف اول − دوم = {x} − ({y}) = {result['difference']} {unit}.")
            if q.operation=="compare":text.append({"<":"مقدار اول کمتر است.",">":"مقدار اول بیشتر است.","=":"دو مقدار برابرند."}[result["relation"]])
        text.extend(("واحدها فقط بر اساس اعلام تو هستند؛ نتیجه فقط محاسبه روی اعداد ثبت‌شده است، نه صحت یا تازگی فعلی منبع.",
                     "هیچ فایل منبع، کار برنامه یا دادهٔ یادگیری تغییر نکرد.","رسید محاسبه: "+proof["proof"]))
        return "\n".join(text),"PASS",proof
    except ValueError as exc:return str(exc),"NOT_EXECUTED",None
    except (ArithmeticError,TypeError,KeyError,AttributeError,OSError,StateCorruptionError):
        return "رسید عددی یا محاسبه قابل تأیید نیست؛ نتیجه‌ای اعلام نمی‌کنم.","UNKNOWN",None
