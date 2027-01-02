"""Public runtime: explicit academic preview -> consent -> existing progress tracker."""
import json,re,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.academic_goal_demo import COURSE,RUBRIC,MARKS,TASKS,EXTRA,query
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime

PREVIEW="آماده سازی پیگیری هدف مطالعه"
CONFIRM="تایید پیگیری هدف مطالعه "
def token(text):
    m=re.search(r"تایید پیگیری هدف مطالعه ([0-9a-f]{24})",text)
    return m[1] if m else "0"*24

def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        for name,body in (("rubric.txt",RUBRIC),("marks.md",MARKS),("tasks.txt",TASKS),("extra.md",EXTRA)):
            (root/name).write_text(body,encoding="utf-8")
        r=make_runtime(root);r.internet_access.disable();turns=[]
        def step(q,need,reads=(),forbid=()):
            before=len(r.goals.list())
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:ans=r.handle(q)
            got=[c.args[0] for c in spy.call_args_list if c.args];after=len(r.goals.list())
            turns.append({"input":q,"answer":ans,"reads":got,"goal_count_before":before,"goal_count_after":after,
                          "passed":all(x in ans for x in need) and not any(x in ans for x in forbid) and got==list(reads)})
            return ans
        def search(path,gid,word):
            step(f"هدف: جستجوی واژه‌های {word} در فایل {path}",[f"هدف {gid}"])
            step(f"اجرای هدف {gid}",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
        try:
            search("rubric.txt",1,COURSE);search("marks.md",2,COURSE);search("tasks.txt",3,"کار");search("extra.md",4,"کار")
            step("ساخت پرونده مستند از هدف ۱ و ۲",["پرونده مستند 5"])
            step("ساخت پرونده مستند از هدف ۳ و ۴",["پرونده مستند 6"])
            step(CONFIRM+"0"*24,["تأیید معتبر یا پیش‌نمایش فعال نیست"])
            step(query(5,6,18,1,60),["مانع در هر دو شرط"])
            step(PREVIEW,["پیگیری هدف مطالعه آغاز نشد"],forbid=("برای تأیید همین برنامه",))
            q=query(5,6)
            step(q,["هر دو شرط محاسباتی شدنی‌اند","آماده سازی پیگیری هدف مطالعه"])
            out=step(PREVIEW,["پیش‌نمایش پیگیری هدف مطالعه","این پیش‌نمایش برنامهٔ تازه‌ای ثبت نکرده","پایانترم: 17 از 20","حداقل زمان 80 دقیقه","تایید پیگیری هدف مطالعه"])
            stale=token(out)
            step("سلام",["سلام"])
            step(CONFIRM+stale,["تأیید معتبر یا پیش‌نمایش فعال نیست"])
            step(q,["هر دو شرط محاسباتی شدنی‌اند"])
            out=step(PREVIEW,["پیش‌نمایش پیگیری هدف مطالعه"])
            step(CONFIRM+token(out),["برنامه مستند 7","0 از 3","پرونده نمره 5 و پرونده کارها 6","هدف نمره ثبت‌شده برای سناریو: 16","پایانترم: 17 از 20"])
            step("تکمیل کار در برنامه ۷ کار حل مدار",["ابتدا تکمیل پیشنیاز"])
            step("تکمیل کار در برنامه ۷ کار مرور گیت",["1 از 3","تکمیل گزارش‌شده: مرور گیت","پایانترم: 17 از 20"])
            step("زمان باقی مانده کار در برنامه ۷ کار حل مدار ۱۵ دقیقه",["حل مدار: 15 دقیقه برآورد کاربر","پایانترم: 17 از 20"])
            step("بازبرنامه ریزی برنامه ۷ با ۱ نفر و زمان باقی مانده ۴۰ دقیقه",["حداقل زمان 35 دقیقه","مهلت 40 دقیقه شدنی است","نمره کل محاسباتی سناریوی اولیه = 16 از 20"])
            r.close()
            (root/"tasks.txt").write_text(TASKS.replace("35 دقیقه","50 دقیقه"),encoding="utf-8")
            (root/"marks.md").write_text(MARKS.replace("12 از 20","20 از 20"),encoding="utf-8")
            r=IranRuntime(root);r.internet_access.disable()
            step("وضعیت برنامه مستند ۷",["1 از 3","حداقل زمان 80 دقیقه","پایانترم: 17 از 20","حل مدار: 15 دقیقه برآورد کاربر"])
            step("بازبرنامه ریزی برنامه ۷ با ۱ نفر و زمان باقی مانده ۳۰ دقیقه",["مهلت 30 دقیقه شدنی نیست","حداقل زمان 35 دقیقه","پایانترم: 17 از 20"])
            step(q,["هر دو شرط محاسباتی شدنی‌اند"])
            out=step(PREVIEW,["پیش‌نمایش پیگیری هدف مطالعه"])
            step(CONFIRM+token(out),["برنامه مستند 7","1 از 3"],forbid=("برنامه مستند 8",))
            step("تکمیل کار در برنامه ۷ کار حل مدار",["2 از 3","پایانترم: 17 از 20"])
            step("بازگشایی کار در برنامه ۷ کار مرور گیت",["ابتدا گزارش تکمیل کار وابسته را اصلاح کن"])
            step("تکمیل کار در برنامه ۷ کار تمرین مکمل",["3 از 3","همه به گزارش کاربر تمام شده‌اند","نمره را تغییر نمی‌دهند"])
            step("بازبرنامه ریزی برنامه ۷ با ۱ نفر و زمان باقی مانده ۱۰ دقیقه",["کار باقی‌مانده‌ای برای برنامه‌ریزی نیست","پایانترم: 17 از 20"])
            step("اجرای هدف ۷",["ایران کارها را اجرا نمی‌کند"])
            # Existing standard timetable remains its own tracked plan.
            step("شروع پیگیری برنامه کارها از پرونده ۶ کارهای مرور گیت، حل مدار، تمرین مکمل با ۱ نفر و مهلت ۸۰ دقیقه",["برنامه مستند 8","0 از 3"],forbid=("هدف نمره ثبت‌شده",))
            step("وضعیت برنامه مستند ۷",["3 از 3","پایانترم: 17 از 20"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
