"""New, end-to-end two-source demonstration with independent integer oracle."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def run():
 with TemporaryDirectory() as tmp:
    root=Path(tmp);planned=root/"planned.csv";actual=root/"actual.csv"
    p=[("ریاضی",50),("فیزیک",60),("زبان",30)]
    a=[("ریاضی",35),("ریاضی",25),("فیزیک",40),("آمار",20)]
    for path,sample in ((planned,p),(actual,a)):
        path.write_text("درس,دقیقه\n"+"\n".join(f"{k},{v}" for k,v in sample),encoding="utf-8")
    contents=[x.read_bytes() for x in (planned,actual)]
    oracle={"first":sum(v for _,v in p),"second":sum(v for _,v in a),
            "delta":sum(v for _,v in a)-sum(v for _,v in p),
            "shared":{k:sum(v for t,v in a if t==k)-sum(v for t,v in p if t==k) for k in set(t for t,_ in p)&set(t for t,_ in a)}}
    r=make_runtime(root);turns=[]
    def step(q,required,expected):
        with patch.object(r.registry,"run",wraps=r.registry.run) as calls:ans=r.handle(q)
        observed=[[c.args[0],c.kwargs.get("scope")] for c in calls.call_args_list if c.args]
        turns.append({"input":q,"reply":ans,"reads":observed,"passed":all(s in ans for s in required) and observed==expected})
    try:
        step("هدف: مقایسه ستون دقیقه از فایل planned.csv با فایل actual.csv بر اساس ستون درس",["هدف 1","هنوز اجرا نشده"],[])
        step("ادامه هدف ۱",["1 از ۶"],[["scoped_csv_rows","planned.csv"]])
        step("ادامه هدف ۱",["2 از ۶"],[["scoped_csv_rows","actual.csv"]])
        r.close();r=IranRuntime(root);r.internet_access.disable()
        expected=[["scoped_csv_summary",name] for _ in range(2) for name in ("planned.csv","actual.csv")]
        step("اجرای هدف ۱",["جمع اول: 140 | جمع دوم: 120 | اختلاف دوم − اول: -20","ریاضی: 50 → 60 | اختلاف: 10","فیزیک: 60 → 40 | اختلاف: -20","زبان: فقط در فایل اول، جمع 30","آمار: فقط در فایل دوم، جمع 20"],expected)
        step("وضعیت هدف ۱",["اختلاف دوم − اول: -20"],[])
        goals=r.goals.list()
    finally:r.close()
    unchanged=contents==[x.read_bytes() for x in (planned,actual)]
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "oracle":oracle,"transcript":turns,"goals":goals,"unchanged":unchanged,
            "passed":all(t["passed"] for t in turns) and unchanged and any(g["status"]=="completed" for g in goals)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
