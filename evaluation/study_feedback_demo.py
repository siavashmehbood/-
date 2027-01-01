"""Real offline session: historical evidence, user feedback, plan adjustment."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def run():
 with TemporaryDirectory() as tmp:
    root=Path(tmp)
    for name,rows in (("plan.csv",[("ریاضی",70),("فیزیک",50),("زبان",30)]),("done.csv",[("ریاضی",30),("فیزیک",35)])):
        (root/name).write_text("درس,دقیقه\n"+"\n".join(f"{k},{v}" for k,v in rows),encoding="utf-8")
    r=make_runtime(root);turns=[]
    def step(q,need,reads):
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:answer=r.handle(q)
        observed=[c.args[0] for c in spy.call_args_list if c.args]
        turns.append({"input":q,"answer":answer,"reads":observed,"passed":all(x in answer for x in need) and observed==reads})
    try:
        step("هدف: مقایسه ستون دقیقه از فایل plan.csv با فایل done.csv بر اساس ستون درس",["هدف 1"],[])
        step("اجرای هدف ۱",["مقایسهٔ تأییدشده"],["scoped_csv_rows"]*2+["scoped_csv_summary"]*4)
        step("شروع برنامه جبرانی مطالعه از مقایسه ۱ با ۶۰ دقیقه",["جلسه 2","ریاضی: دقیقه 0 تا 40","زمان باقی‌مانده: 60"],[])
        step("پیشرفت هدف ۲ درس ریاضی مجموع ۲۰ دقیقه",["زمان باقی‌مانده: 40","ریاضی: دقیقه 0 تا 20","فیزیک: دقیقه 20 تا 35","گزارش کاربر"],[])
        step("پیشرفت هدف ۲ درس ریاضی مجموع ۲۰ دقیقه",["زمان باقی‌مانده: 40"],[])
        r.close();r=IranRuntime(root);r.internet_access.disable()
        step("وضعیت هدف ۲",["زمان باقی‌مانده: 40","ریاضی: 20 دقیقه"],[])
        step("پیشرفت هدف ۲ درس ریاضی مجموع ۳۰ دقیقه",["زمان باقی‌مانده: 30","ریاضی: دقیقه 15 تا 25","فیزیک: دقیقه 0 تا 15"],[])
        step("پیشرفت هدف ۲ درس زبان مجموع ۵ دقیقه",["زمان باقی‌مانده: 25","زبان: عملکرد قبلی نامعلوم","ریاضی: دقیقه 15 تا 25"],[])
        step("لغو هدف ۲",["لغو"],[])
        step("پیشرفت هدف ۲ درس ریاضی مجموع ۳۰ دقیقه",["لغو"],[])
    finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "oracle":{"budget":60,"initial_shortfalls":{"ریاضی":40,"فیزیک":15},"reported":{"ریاضی":30,"زبان":5},"remaining_budget":25},
            "transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
