"""Read-only, exact selection of prerequisite-closed tracked work.

At most four remaining tasks. Priorities are explicit scenario inputs,
not estimated importance, stored facts or asserted achievements.
"""
from dataclasses import dataclass
from itertools import combinations
from core.document_reasoning import norm_key
from core.constraint_planning import verify_schedule
from runtime.document_schedule import checked_schedule,independent_minimum

@dataclass(frozen=True)
class Candidate:
    names:tuple[str,...]
    score:int
    minutes:int
    schedule:tuple

@dataclass(frozen=True)
class Selection:
    candidates:tuple[Candidate,...]
    chosen:Candidate
    alternatives:tuple[Candidate,...]


def explicit_weights(problem,mode,pairs):
    labels={norm_key(name):name for name in problem["tasks"]}
    if mode=="equal" and not pairs:return {name:1 for name in problem["tasks"]}
    if mode!="weighted" or not isinstance(pairs,tuple):
        raise ValueError("اولویت برابر یا امتیاز صریح هر کار باقی‌مانده را مشخص کن.")
    weights={}
    for pair in pairs:
        if not isinstance(pair,tuple) or len(pair)!=2 or not isinstance(pair[0],str):
            raise ValueError("نام و امتیاز دقیق هر کار لازم است.")
        label,weight=pair
        name=labels.get(norm_key(label))
        if name is None or name in weights or type(weight) is not int or not 1<=weight<=100:
            raise ValueError("نام هر کار باقی‌مانده را یک بار و با امتیاز صحیح ۱ تا ۱۰۰ مشخص کن؛ کار تکمیل‌شده یا نام حدسی مجاز نیست.")
        weights[name]=weight
    missing=[name for name in problem["tasks"] if name not in weights]
    if missing:raise ValueError("برای این کارهای باقی‌مانده هم امتیاز لازم است: "+ "، ".join(missing))
    return weights


def _valid(problem,weights):
    tasks=problem["tasks"]
    return (1<=len(tasks)<=4 and set(tasks)==set(weights)
            and all(type(t) is int and 1<=t<=120 for t in tasks.values())
            and all(type(v) is int and 1<=v<=100 for v in weights.values())
            and type(problem["workers"]) is int and 1<=problem["workers"]<=4
            and type(problem["deadline"]) is int and 1<=problem["deadline"]<=1440
            and all(a in tasks and b in tasks and a!=b for a,b in problem["dependencies"]))


def _subproblem(problem,names):
    chosen=set(names)
    return {"tasks":{n:problem["tasks"][n] for n in names},
            "dependencies":[(a,b) for a,b in problem["dependencies"] if b in chosen],
            "workers":problem["workers"],"deadline":problem["deadline"]}


def _rank(candidates,deadline):
    feasible=[c for c in candidates if c.minutes<=deadline]
    score=max(c.score for c in feasible)
    alternatives=tuple(sorted((c for c in feasible if c.score==score),key=lambda c:(c.minutes,c.names)))
    return Selection(tuple(candidates),alternatives[0],alternatives)


def optimize(problem,weights):
    if not _valid(problem,weights):raise ValueError("ظرفیت، مهلت یا اولویت انتخاب کار معتبر نیست.")
    names=tuple(sorted(problem["tasks"]))
    candidates=[]
    for count in range(len(names)+1):
        for subset in combinations(names,count):
            # A prerequisite may have already been reported complete; those
            # edges were removed by the existing remaining-work projection.
            chosen=set(subset)
            if any(b in chosen and a not in chosen for a,b in problem["dependencies"]):continue
            if not subset:
                candidates.append(Candidate((),0,0,()));continue
            p=_subproblem(problem,subset)
            r=checked_schedule(p)
            if r.status not in {"FEASIBLE","INFEASIBLE"} or r.makespan is None:
                raise ArithmeticError("subset optimum unverified")
            candidates.append(Candidate(subset,sum(weights[n] for n in subset),r.makespan,r.schedule))
    return _rank(candidates,problem["deadline"])


def independent_reference(problem,weights):
    """Separate bit-mask enumeration plus existing independent time oracle."""
    names=list(sorted(problem["tasks"]))
    table={}
    for mask in range(1<<len(names)):
        chosen=tuple(name for i,name in enumerate(names) if mask&(1<<i))
        if not all(b not in chosen or a in chosen for a,b in problem["dependencies"]):continue
        if not chosen:table[chosen]=(0,0);continue
        p={"tasks":{n:problem["tasks"][n] for n in chosen},
           "dependencies":[edge for edge in problem["dependencies"] if all(n in chosen for n in edge)],
           "workers":problem["workers"],"deadline":problem["deadline"]}
        minimum=independent_minimum(p)
        if minimum is None:raise ArithmeticError("unexpected cyclic verified task subset")
        table[chosen]=(sum(weights[n] for n in chosen),minimum)
    feasible={names:values for names,values in table.items() if values[1]<=problem["deadline"]}
    maximum=max(v[0] for v in feasible.values())
    best=tuple(sorted((n for n,v in feasible.items() if v[0]==maximum),key=lambda n:(feasible[n][1],n)))
    return table,best


def checked_selection(problem,weights):
    if not _valid(problem,weights):raise ValueError("ظرفیت، مهلت یا اولویت انتخاب کار معتبر نیست.")
    result=optimize(problem,weights)
    if not isinstance(result,Selection) or not isinstance(result.candidates,tuple) or not isinstance(result.alternatives,tuple) or not isinstance(result.chosen,Candidate) or not all(isinstance(c,Candidate) for c in result.candidates+result.alternatives):
        raise ArithmeticError("invalid subset result")
    table,best=independent_reference(problem,weights)
    actual={c.names:(c.score,c.minutes) for c in result.candidates}
    if (len(actual)!=len(result.candidates) or actual!=table or result.chosen.names!=best[0]
            or tuple(c.names for c in result.alternatives)!=best):
        raise ArithmeticError("unverified subset optimum or ties")
    chosen={c.names:c for c in result.candidates}
    if result.chosen!=chosen[best[0]] or any(c!=chosen[c.names] for c in result.alternatives):
        raise ArithmeticError("unverified chosen candidate")
    for c in result.candidates:
        if type(c.score) is not int or type(c.minutes) is not int:raise ArithmeticError("invalid candidate numbers")
        if not c.names:
            if c.schedule:raise ArithmeticError("empty subset schedule")
            continue
        if (not isinstance(c.schedule,tuple) or not c.schedule
                or not all(isinstance(row,tuple) and len(row)==4 and all(type(v) is int for v in row[1:]) for row in c.schedule)
                or not verify_schedule(_subproblem(problem,c.names),c.schedule)):
            raise ArithmeticError("invalid candidate schedule")
        if max(row[3] for row in c.schedule)!=c.minutes:
            raise ArithmeticError("invalid makespan")
    return result


def selection_text(problem,weights,result,mode):
    chosen=result.chosen;deadline=problem["deadline"]
    all_names=tuple(sorted(problem["tasks"]))
    table={c.names:c for c in result.candidates}
    full=table[all_names]
    lines=[f"انتخاب کارهای قابل انجام با {problem['workers']} نفر و مهلت {deadline} دقیقه",
           "معیار: "+("بیشترین تعداد کار با اولویت برابر." if mode=="equal" else "بیشترین مجموع امتیازهای صریح کاربر."),
           "امتیازها: "+"، ".join(f"{n}: {weights[n]}" for n in all_names),
           f"کل کارهای باقی‌مانده حداقل {full.minutes} دقیقه لازم دارند؛ "+("همه در مهلت شدنی‌اند." if full.minutes<=deadline else f"کمبود زمان کل = {full.minutes-deadline} دقیقه.")]
    if not chosen.names:
        lines.append("هیچ کار کاملی با تمام پیش‌نیازهای لازم در این مهلت جا نمی‌شود؛ کار جزئی را تکمیل فرض نمی‌کنم.")
    else:
        lines.append("انتخاب پیشنهادی: "+"، ".join(chosen.names))
    lines.append(f"تعداد انتخاب = {len(chosen.names)}؛ مجموع امتیاز = {chosen.score}؛ حداقل زمان انتخاب = {chosen.minutes} دقیقه؛ زمان آزاد = {deadline-chosen.minutes} دقیقه.")
    lines.extend(f"• {name}: دقیقه {start} تا {end} (نفر {worker})" for name,worker,start,end in chosen.schedule)
    if len(result.alternatives)>1:
        lines.append("گزینه‌های هم‌امتیاز (کوتاه‌ترین زمان ترجیح داده شده؛ در زمان برابر ترتیب نام فقط برای نمایش است):")
        lines.extend("• "+("، ".join(c.names) or "هیچ کار")+f"؛ {c.minutes} دقیقه" for c in result.alternatives)
    deferred=[name for name in all_names if name not in chosen.names]
    lines.append("کارهای به تعویق افتاده (نه حذف یا تکمیل): "+("، ".join(deferred) or "هیچ‌کدام"))
    for name in deferred:
        # Closure of selected work plus this deferred task. The optimal
        # positive-weight subset proves the combined set cannot fit.
        required=set(chosen.names)|{name}
        while True:
            add={a for a,b in problem["dependencies"] if b in required}
            if add<=required:break
            required|=add
        combined=table[tuple(sorted(required))]
        if combined.minutes<=deadline:raise ArithmeticError("positive-weight omitted task fits")
        related=[c for c in result.candidates if name in c.names and c.minutes<=deadline]
        lines.append(f"• افزودن {name} و پیش‌نیازهایش به همین انتخاب: حداقل {combined.minutes} دقیقه؛ {combined.minutes-deadline} دقیقه بیش از مهلت."
                     +(f" بهترین انتخاب جایگزین شامل این کار، امتیاز {max(c.score for c in related)} دارد." if related else " هیچ زیرمجموعهٔ شدنی شامل این کار نیست."))
    lines.append(f"وارسی مستقل: {len(result.candidates)} زیرمجموعهٔ دارای پیش‌نیاز کامل (شامل انتخاب خالی) و کمینهٔ زمان هر کدام بررسی شدند. این فقط توصیه بر اساس برآورد و اولویت صریح است؛ هیچ کار، گزارش، اولویت ذخیره‌شده یا نمره‌ای تغییر نکرد.")
    return "\n".join(lines)
