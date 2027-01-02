"""Two real tracked plans; scoped natural reports, estimates and recovery."""
import json, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.academic_goal_demo import COURSE,RUBRIC,MARKS,TASKS,EXTRA,query
from evaluation.academic_tracking_demo import PREVIEW,CONFIRM,token
from core.turn_input import TurnInput
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime

START="شروع پیگیری برنامه کارها از پرونده ۶ کارهای مرور گیت، حل مدار، تمرین مکمل با ۱ نفر و مهلت ۸۰ دقیقه"
def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        for name,body in (("rubric.txt",RUBRIC),("marks.md",MARKS),("tasks.txt",TASKS),("extra.md",EXTRA)):
            (root/name).write_text(body,encoding="utf-8")
        r=make_runtime(root);r.internet_access.disable();turns=[]
        def step(q,need,reads=(),forbid=()):
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:ans=r.handle(q)
            got=[c.args[0] for c in spy.call_args_list if c.args]
            turns.append({"input":str(q),"modality":q.modality if isinstance(q,TurnInput) else "typed","answer":ans,"reads":got,
                          "passed":all(x in ans for x in need) and not any(x in ans for x in forbid) and got==list(reads)})
            return ans
        def search(path,gid,word):
            step(f"هدف: جستجوی واژه‌های {word} در فایل {path}",[f"هدف {gid}"])
            step(f"اجرای هدف {gid}",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
        try:
            search("rubric.txt",1,COURSE);search("marks.md",2,COURSE);search("tasks.txt",3,"کار");search("extra.md",4,"کار")
            step("ساخت پرونده مستند از هدف ۱ و ۲",["پرونده مستند 5"])
            step("ساخت پرونده مستند از هدف ۳ و ۴",["پرونده مستند 6"])
            step(query(5,6),["هر دو شرط محاسباتی شدنی‌اند"])
            out=step(PREVIEW,["پیش‌نمایش پیگیری هدف مطالعه"])
            step(CONFIRM+token(out),["برنامه مستند 7","0 از 3","پایانترم: 17 از 20"])
            step("چی مونده؟",["برنامه مستند 7","0 از 3","کارهای آمادهٔ شروع"])
            step("مرور گیت رو انجام دادم",["برنامه مستند 7","1 از 3","تکمیل گزارش‌شده: مرور گیت","پایانترم: 17 از 20"])
            step("قدم بعدی چیه؟",["برنامه مستند 7","1 از 3","کارهای آمادهٔ شروع بر اساس گزارش پیش‌نیازها: تمرین مکمل، حل مدار"])
            step("برای حل مدار پانزده دقیقه مونده",["حل مدار: 15 دقیقه برآورد کاربر","1 از 3"])
            step("با یک نفر و سی دقیقه باقی مونده چطور؟",["مهلت 30 دقیقه شدنی نیست","حداقل زمان 35 دقیقه"])
            # Identical labels in another plan must never share reports.
            step(START,["برنامه مستند 8","0 از 3"],forbid=("هدف نمره ثبت‌شده",))
            step("حل مدار رو انجام دادم",["ابتدا تکمیل پیشنیاز"])
            step("چی مونده؟",["برنامه مستند 8","0 از 3"])
            step("مرور گیت رو تموم کردم",["برنامه مستند 8","1 از 3"])
            step("وضعیت برنامه مستند ۷",["برنامه مستند 7","1 از 3","حل مدار: 15 دقیقه برآورد کاربر"])
            step("اون رو انجام دادم",["نام دقیق کار را بگو"])
            step("تمرین تازه رو انجام دادم",["در برنامه 7 نام این کار یکتا و دقیق نیست"])
            step("تمرین مکمل رو تمام کردم",["برنامه مستند 7","2 از 3","پایانترم: 17 از 20"])
            r.close();(root/"tasks.txt").write_text(TASKS.replace("35 دقیقه","50 دقیقه"),encoding="utf-8")
            r=IranRuntime(root);r.internet_access.disable()
            step("چی مونده؟",["برنامه مستند 7","2 از 3","کارهای آمادهٔ شروع بر اساس گزارش پیش‌نیازها: حل مدار"])
            step("با یک نفر و ده دقیقه باقی مونده چطور؟",["حداقل زمان 15 دقیقه","مهلت 10 دقیقه شدنی نیست"])
            step("گزارش تکمیل تمرین مکمل رو پس می‌گیرم",["برنامه مستند 7","1 از 3"])
            step(TurnInput("حل مدار رو انجام دادم","voice"),["تایپ"],forbid=("2 از 3",))
            step("کار حل مدار رو انجام دادم",["برنامهٔ فعال مشخص نیست"])
            step("وضعیت برنامه مستند ۷",["1 از 3","حل مدار: 15 دقیقه برآورد کاربر"])
            step("حل مدار رو انجام دادم",["2 از 3","پایانترم: 17 از 20"])
            step(TurnInput("چی مونده؟","voice"),["برنامه مستند 7","2 از 3"])
            step("وضعیت برنامه مستند ۸",["برنامه مستند 8","1 از 3"],forbid=("هدف نمره ثبت‌شده",))
            step("سلام",["سلام"])
            step("کارهای برنامه چی مونده؟",["برنامهٔ فعال مشخص نیست"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
