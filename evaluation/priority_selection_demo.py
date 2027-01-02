"""Choose a verified feasible subset of tracked work, not an execution."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.academic_goal_demo import COURSE,RUBRIC,MARKS,TASKS,EXTRA,query
from evaluation.academic_tracking_demo import PREVIEW,CONFIRM,token
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime

PROJECT_A="مدت کار خواندن سند: 20 دقیقه\nپیشنیاز کار خواندن سند: بدون پیشنیاز\nمدت کار تحلیل نیاز: 15 دقیقه\nپیشنیاز کار تحلیل نیاز: خواندن سند\n"
PROJECT_B="مدت کار بررسی ریسک: 15 دقیقه\nپیشنیاز کار بررسی ریسک: بدون پیشنیاز\nمدت کار نوشتن خلاصه: 10 دقیقه\nپیشنیاز کار نوشتن خلاصه: بدون پیشنیاز\n"
WEIGHTS="خواندن سند ۲، تحلیل نیاز ۸، بررسی ریسک ۳، نوشتن خلاصه ۲"
def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        files=(("project-a.md",PROJECT_A,"کار"),("project-b.txt",PROJECT_B,"کار"),
               ("rubric.txt",RUBRIC,COURSE),("marks.md",MARKS,COURSE),("tasks.txt",TASKS,"کار"),("extra.md",EXTRA,"کار"))
        for name,body,_ in files:(root/name).write_text(body,encoding="utf-8")
        r=make_runtime(root);r.internet_access.disable();turns=[]
        def step(q,need,reads=(),forbid=(),readonly=False):
            before=r.goals.list()
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:ans=r.handle(q)
            got=[c.args[0] for c in spy.call_args_list if c.args]
            unchanged=before==r.goals.list()
            turns.append({"input":q,"answer":ans,"reads":got,"goals_unchanged":unchanged,
                          "passed":all(x in ans for x in need) and not any(x in ans for x in forbid) and got==list(reads)
                          and (unchanged or not readonly)})
            return ans
        def search(name,gid,word):
            step(f"هدف: جستجوی واژه‌های {word} در فایل {name}",[f"هدف {gid}"])
            step(f"اجرای هدف {gid}",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
        try:
            for gid,(name,_,word) in enumerate(files,1):search(name,gid,word)
            for ids,gid in (("1 و 2",7),("3 و 4",8),("5 و 6",9)):
                step("ساخت پرونده مستند از هدف "+ids,[f"پرونده مستند {gid}"])
            step("شروع پیگیری برنامه کارها از پرونده ۷ کارهای خواندن سند، تحلیل نیاز، بررسی ریسک، نوشتن خلاصه با ۱ نفر و مهلت ۶۰ دقیقه",["برنامه مستند 10","0 از 4"])
            step("با یک نفر و سی و پنج دقیقه باقی مونده بهترین کارها چیه؟",["اولویت را حدس نمی‌زنم"],readonly=True)
            step("با یک نفر و سی و پنج دقیقه باقی مونده، بهترین کارها با اولویت برابر چیه؟",["برنامه مستند 10","انتخاب پیشنهادی: بررسی ریسک، نوشتن خلاصه","تعداد انتخاب = 2","حداقل زمان انتخاب = 25 دقیقه","گزینه‌های هم‌امتیاز"],readonly=True)
            step("با یک نفر و سی و پنج دقیقه باقی مونده بهترین کارها با امتیازهای "+WEIGHTS+" چیه؟",["انتخاب پیشنهادی: تحلیل نیاز، خواندن سند","مجموع امتیاز = 10","حداقل زمان انتخاب = 35 دقیقه","کارهای به تعویق افتاده"],readonly=True)
            # Adjust budget/priority explicitly; high priority dependent cannot be chosen alone.
            step("با یک نفر و بیست دقیقه باقی مونده بهترین کارها با امتیازهای "+WEIGHTS+" چیه؟",["انتخاب پیشنهادی: بررسی ریسک","مجموع امتیاز = 3","هیچ زیرمجموعهٔ شدنی شامل این کار نیست"],readonly=True)
            step("با دو نفر و سی و پنج دقیقه باقی مونده بهترین کارها با امتیازهای "+WEIGHTS+" چیه؟",["همه در مهلت شدنی‌اند","تعداد انتخاب = 4","مجموع امتیاز = 15","حداقل زمان انتخاب = 35 دقیقه"],readonly=True)
            step("با یک نفر و پنج دقیقه باقی مونده بهترین کارها با اولویت برابر چیه؟",["هیچ کار کاملی","تعداد انتخاب = 0"],readonly=True)
            step("با یک نفر و سی دقیقه باقی مونده بهترین کارها با امتیازهای خواندن سند ۵ چیه؟",["هم امتیاز لازم است"],readonly=True)
            step("خواندن سند رو انجام دادم",["1 از 4","تکمیل گزارش‌شده: خواندن سند"])
            step("برای تحلیل نیاز شش دقیقه مونده",["تحلیل نیاز: 6 دقیقه برآورد کاربر"])
            step("با یک نفر و بیست و پنج دقیقه باقی مونده بهترین کارها با امتیازهای تحلیل نیاز ۸، بررسی ریسک ۳، نوشتن خلاصه ۲ چیه؟",["انتخاب پیشنهادی: بررسی ریسک، تحلیل نیاز","مجموع امتیاز = 11","حداقل زمان انتخاب = 21 دقیقه","1 از 4"],readonly=True)
            r.close();(root/"project-a.md").write_text(PROJECT_A.replace("20 دقیقه","90 دقیقه"),encoding="utf-8")
            r=IranRuntime(root);r.internet_access.disable()
            step("با یک نفر و بیست و پنج دقیقه باقی مونده بهترین کارها با امتیازهای تحلیل نیاز ۸، بررسی ریسک ۳، نوشتن خلاصه ۲ چیه؟",["برنامه مستند 10","مجموع امتیاز = 11","حداقل زمان انتخاب = 21 دقیقه"],readonly=True)
            # New explicit plan selection remains independent of project priorities.
            step(query(8,9),["هر دو شرط محاسباتی شدنی‌اند"])
            out=step(PREVIEW,["پیش‌نمایش پیگیری هدف مطالعه"])
            step(CONFIRM+token(out),["برنامه مستند 11","0 از 3","پایانترم: 17 از 20"])
            step("با یک نفر و چهل دقیقه باقی مونده بهترین کارها با اولویت برابر چیه؟",["برنامه مستند 11","انتخاب پیشنهادی: تمرین مکمل","حداقل زمان انتخاب = 20 دقیقه","پایانترم: 17 از 20"],readonly=True)
            step("با یک نفر و شصت دقیقه باقی مونده بهترین کارها با امتیازهای مرور گیت ۳، حل مدار ۱۰، تمرین مکمل ۱ چیه؟",["انتخاب پیشنهادی: حل مدار، مرور گیت","مجموع امتیاز = 13","حداقل زمان انتخاب = 60 دقیقه","پایانترم: 17 از 20"],readonly=True)
            step("وضعیت برنامه مستند ۱۰",["1 از 4","تحلیل نیاز: 6 دقیقه برآورد کاربر"],readonly=True)
            step("سلام",["سلام"],readonly=True)
            step("در همین برنامه با یک نفر و سی دقیقه باقی مونده بهترین کارها با اولویت برابر چیه؟",["برنامهٔ فعال مشخص نیست"],readonly=True)
            step("انتخاب کارهای برنامه ۱۰ با ۱ نفر و ۲۵ دقیقه باقی مانده با اولویت برابر",["برنامه مستند 10","انتخاب پیشنهادی: تحلیل نیاز، نوشتن خلاصه","تعداد انتخاب = 2","حداقل زمان انتخاب = 16 دقیقه"],readonly=True)
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
