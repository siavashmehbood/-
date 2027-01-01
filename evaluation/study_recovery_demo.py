"""Evidence → decision with a constrained budget, actual offline entry point."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def run():
 with TemporaryDirectory() as tmp:
    root=Path(tmp)
    p=[("ریاضی",70),("فیزیک",50),("زبان",30),("آمار",25)]
    a=[("ریاضی",30),("فیزیک",35),("آمار",35),("منطق",20)]
    for name,rows in (("planned.csv",p),("actual.csv",a)):
        (root/name).write_text("درس,دقیقه\n"+"\n".join(f"{k},{v}" for k,v in rows),encoding="utf-8")
    goal="هدف: مقایسه ستون دقیقه از فایل planned.csv با فایل actual.csv بر اساس ستون درس"
    expected={"budget":45,"math_shortfall":70-30,"physics_shortfall":50-35,
              "math_slot":40,"physics_slot":5,"remaining":10,"unknown":["زبان"],"unplanned":["منطق"]}
    r=make_runtime(root);turns=[]
    def step(q,required,reads):
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:answer=r.handle(q)
        observed=[c.args[0] for c in spy.call_args_list if c.args]
        turns.append({"input":q,"answer":answer,"reads":observed,"passed":all(x in answer for x in required) and observed==reads})
    try:
        step(goal,["هدف 1","هنوز اجرا نشده"],[])
        step("اجرای هدف ۱",["مقایسهٔ تأییدشده"],["scoped_csv_rows"]*2+["scoped_csv_summary"]*4)
        r.close();r=IranRuntime(root);r.internet_access.disable()
        step("برنامه جبرانی مطالعه از مقایسه ۱ با ۴۵ دقیقه",
             ["بودجه: 45 دقیقه","ریاضی: دقیقه 0 تا 40","فیزیک: دقیقه 40 تا 45","کسری معلوم باقی‌مانده: 10","زبان: عملکرد نامعلوم","منطق: فقط عملکرد","داده‌های ثبت‌شدهٔ قبلی"],[])
        step("برنامه جبرانی مطالعه از مقایسه ۱ با ۶۰ دقیقه",
             ["بودجه: 60 دقیقه","فیزیک: دقیقه 40 تا 55","کسری معلوم باقی‌مانده: 0","زمان تخصیص‌نیافته: 5"],[])
        # Historical status is still explicit when source changed later.
        (root/"actual.csv").write_text("درس,دقیقه\nریاضی,70\n",encoding="utf-8")
        step("برنامه جبرانی مطالعه از مقایسه ۱ با ۴۵ دقیقه",
             ["ریاضی: دقیقه 0 تا 40","داده‌های ثبت‌شدهٔ قبلی","فایل‌ها دوباره خوانده نشدند"],[])
    finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "oracle":expected,"transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
