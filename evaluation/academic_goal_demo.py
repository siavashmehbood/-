"""Fresh combined study/grade decision on explicitly selected historical sources."""
import json, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime

COURSE="منطق دیجیتال"
RUBRIC="مقیاس نمره منطق دیجیتال: 0 تا 20\nوزن بخش میانترم منطق دیجیتال: 25 درصد\nحداقل بخش میانترم منطق دیجیتال: 0 از 20\nوزن بخش تمرین منطق دیجیتال: 25 درصد\nحداقل بخش تمرین منطق دیجیتال: 0 از 20\nوزن بخش پایانترم منطق دیجیتال: 50 درصد\nحداقل بخش پایانترم منطق دیجیتال: 10 از 20\n"
MARKS="نمره بخش میانترم منطق دیجیتال: 12 از 20\nنمره بخش تمرین منطق دیجیتال: 18 از 20\nنمره بخش پایانترم منطق دیجیتال: ثبت نشده\n"
TASKS="مدت کار مرور گیت: 35 دقیقه\nپیشنیاز کار مرور گیت: بدون پیشنیاز\nمدت کار حل مدار: 25 دقیقه\nپیشنیاز کار حل مدار: مرور گیت\n"
EXTRA="مدت کار تمرین مکمل: 20 دقیقه\nپیشنیاز کار تمرین مکمل: بدون پیشنیاز\n"
def query(gid,tgid,target=16,workers=1,deadline=80,fixed=""):
    return f"سنجش هدف مطالعه از پرونده {gid} درس {COURSE} بخش های میانترم، تمرین، پایانترم با هدف {target} از 20 و گام 0.25{fixed} و از پرونده کارها {tgid} کارهای مرور گیت، حل مدار، تمرین مکمل با {workers} نفر و مهلت {deadline} دقیقه"

def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        for name,body in (("rubric.txt",RUBRIC),("marks.md",MARKS),("tasks.txt",TASKS),("extra.md",EXTRA)):
            (root/name).write_text(body,encoding="utf-8")
        r=make_runtime(root);r.internet_access.disable();turns=[]
        def step(q,need,reads=(),forbid=()):
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:ans=r.handle(q)
            got=[c.args[0] for c in spy.call_args_list if c.args]
            turns.append({"input":q,"answer":ans,"reads":got,"passed":all(x in ans for x in need)
                          and not any(x in ans for x in forbid) and got==list(reads)})
        def search(path,gid,word):
            step(f"هدف: جستجوی واژه‌های {word} در فایل {path}",[f"هدف {gid}"])
            step(f"اجرای هدف {gid}",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
        try:
            search("rubric.txt",1,COURSE);search("marks.md",2,COURSE);search("tasks.txt",3,"کار");search("extra.md",4,"کار")
            step("ساخت پرونده مستند از هدف ۱ و ۲",["پرونده مستند 5"])
            step("ساخت پرونده مستند از هدف ۳ و ۴",["پرونده مستند 6"])
            step(query(5,6),["هر دو شرط محاسباتی شدنی‌اند","حداقل 80 دقیقه","حاشیه زمان = 0 دقیقه","پایانترم: 17 از 20","نمره کل پیشنهادی = 16","هیچ نمره‌ای را تضمین یا پیش‌بینی نمی‌کند","rubric.txt، سطر 6","marks.md، سطر 1","tasks.txt، سطر 1"])
            step("مهلت رو ۶۰ دقیقه کن",["همان پرونده نمره 5 و پرونده کارها 6","نتیجه قبلی: جمع‌بندی هدف: هر دو شرط","مانع زمان‌بندی","کمبود زمان = 20 دقیقه","پایانترم: 17 از 20"])
            step("هدف نمره رو ۱۸ کن",["مانع در هر دو شرط","کمبود زمان = 20 دقیقه","کسری هدف حتی در بهترین حالت = 0.5 از 20","سقف محاسباتی 17.5"])
            step("با دو نفر چطور؟",["مانع هدف نمره","حاشیه زمان = 0 دقیقه","حداقل 60 دقیقه","کسری هدف حتی در بهترین حالت = 0.5"])
            r.close()
            (root/"tasks.txt").write_text(TASKS.replace("35 دقیقه","50 دقیقه"),encoding="utf-8")
            r=IranRuntime(root);r.internet_access.disable()
            step("هدف نمره را ۱۶ کن",["همان پرونده نمره 5 و پرونده کارها 6","هر دو شرط محاسباتی شدنی‌اند","حداقل 60 دقیقه"],forbid=("50 دقیقه (",))
            step("اگر نمره بخش پایانترم ۹ از ۲۰ باشه چی؟",["مانع هدف نمره","شرط حداقل صریح نقض شده","حاشیه زمان = 0 دقیقه"])
            step("اگر بدون فرض نمره باشه چی؟",["هر دو شرط محاسباتی شدنی‌اند","پایانترم: 17 از 20"])
            step("سلام",["سلام"])
            step("مهلت رو ۶۰ دقیقه کن",["تصمیم مستند قبلی مشخص نیست"])
            search("tasks.txt",7,"کار")
            step("ساخت پرونده مستند از هدف ۳ و ۴ و ۷",["پرونده مستند 8"])
            step(query(5,8),["داده یا وارسی کافی برای جمع‌بندی","مدت کار مرور گیت","ناسازگار","پایانترم: 17 از 20"],forbid=("هر دو شرط محاسباتی شدنی‌اند","کمبود زمان ="))
            step("ساخت پرونده مستند از هدف ۴ و ۷",["پرونده مستند 9"])
            step(query(5,9,16,1,80),["مانع زمان‌بندی","کمبود زمان = 15 دقیقه","پایانترم: 17 از 20"])
            # Cross-role dossiers cannot be treated as proof of missing fields.
            step(query(6,9,18,1,80),["مانع زمان‌بندی","وضعیت هدف نمره هنوز نامعلوم","کمبود زمان = 15 دقیقه","داده قطعی کافی نیست"],forbid=("کسری هدف حتی","نمره کل پیشنهادی ="))
            step(query(5,5,18),["مانع هدف نمره","وضعیت زمان‌بندی هنوز نامعلوم","کسری هدف حتی در بهترین حالت = 0.5"],forbid=("حداقل 80 دقیقه",))
            # Combining both types of searches into one dossier must NOT silently
            # discard inappropriate search coverage, even if values are visible.
            step("ساخت پرونده مستند از هدف ۱ و ۲ و ۳ و ۴",["پرونده مستند 10"])
            step(query(10,10),["داده یا وارسی کافی برای جمع‌بندی","شاهد ناقص یا عبارت جستجو نامناسب"],forbid=("هر دو شرط محاسباتی شدنی‌اند",))
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
