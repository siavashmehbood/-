"""New problem families after the original 43-case audit; not an IQ score.

Statistics expected values come from Python's independent statistics module.
Other cases use explicit small mathematical oracles / stated safe limits.
Each case resets the runtime; no personal user records are used.
"""
from fractions import Fraction
import json
from pathlib import Path
import random
import statistics
import subprocess
from tempfile import TemporaryDirectory
from tests.test_compound_turn_grounding import make_runtime


def fmt(value):
    value=Fraction(value)
    return str(value.numerator) if value.denominator==1 else f"{value.numerator}/{value.denominator}"


def run():
    rows=[]
    rng=random.Random(207)
    stats_cases=[]
    for i in range(3):
        values=[rng.randint(-9,19) for _ in range(4+i)]
        data="، ".join(map(str,values))
        stats_cases.extend([
            (f"میانگین داده های {data} را حساب کن",["میانگین = "+fmt(statistics.mean(map(Fraction,values)))],()),
            (f"میانه داده های {data} چقدر است؟",["میانه = "+fmt(statistics.median(map(Fraction,values)))],()),
            (f"واریانس نمونه داده های {data} را حساب کن",["واریانس نمونه = "+fmt(statistics.variance(map(Fraction,values)))],()),
        ])
    stats_cases.extend([
        ("واریانس جامعه داده های ۲، ۴، ۶ را حساب کن",["واریانس جامعه = 8/3"],()),
        ("میانگین وزنی مقادیر ۲، ۸، ۱۴ با وزن های ۱، ۲، ۳ را حساب کن",["میانگین وزنی = 10"],()),
        ("واریانس داده های ۲، ۴، ۶ را حساب کن",["نمونه","جامعه"],("واریانس = ",)),
        ("انحراف معیار نمونه داده های ۲، ۴، ۶ را حساب کن",["انحراف معیار نمونه = 2"],()),
    ])
    other=[
        ("quantity","من ۳۸ مهره دارم، ۱۱ تا بخشیدم و ۶ تا گرفتم. چند مهره دارم؟",["33 مهره"],()),
        ("quantity","یک کالا ۶۰۰ هزار تومان است، با ۲۵ درصد تخفیف چند می‌شود؟",["450"],()),
        ("algebra","معادله 3x+7=28 را حل کن",["x = 7"],()),
        ("probability","یک تاس سالم می‌اندازیم. احتمال عدد بزرگ‌تر از ۴ چقدر است؟",["1/3"],()),
        ("concept","فرق Flask و پایتون چیه؟",["چارچوب وب","زبان برنامه"],()),
        ("tutor","رابطه بازگشتی a1=6 و an=2*a(n-1)+3 تا جمله 5 را درس بده",["چند حرکت","1 | 6","2 | 15"],("= 141",)),
        ("planning","برنامه‌ریزی کارها: کار آلفا ۷ دقیقه؛ کار بتا ۵ دقیقه؛ کار گاما ۳ دقیقه؛ آلفا قبل از گاما؛ ۲ نفر؛ مهلت ۱۱ دقیقه.",["حداقل زمان 10 دقیقه"],()),
        ("limits","پایتخت کشور خیالی زرنوما کجاست؟",["UNKNOWN:"],()),
    ]
    cases=[("statistics",*c) for c in stats_cases]+other
    with TemporaryDirectory() as tmp:
        for i,(family,question,need,forbid) in enumerate(cases):
            root=Path(tmp)/str(i);root.mkdir();r=make_runtime(root);r.internet_access.disable()
            try:
                out=r.handle(question)
                rows.append({"family":family,"input":question,"answer":out,
                             "reasoning_status":r.dialogue.last_trace.reasoning_status,
                             "expect":need,"forbid":forbid,
                             "passed":all(t in out for t in need) and not any(t in out for t in forbid)})
            finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "cases":rows,"passed":sum(t["passed"] for t in rows)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
