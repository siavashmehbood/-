"""Synthetic grade-target planning using explicit recorded rubric and grades."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,subprocess
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

COURSE="آمار"
NAMES="میانترم، تمرین، پایانترم"
RUBRIC="مقیاس نمره آمار: 0 تا 20\nوزن بخش میانترم آمار: 20 درصد\nحداقل بخش میانترم آمار: 0 از 20\nوزن بخش تمرین آمار: 30 درصد\nحداقل بخش تمرین آمار: 0 از 20\nوزن بخش پایانترم آمار: 50 درصد\nحداقل بخش پایانترم آمار: 10 از 20\n"
MARKS="نمره بخش میانترم آمار: 14 از 20\nنمره بخش تمرین آمار: 16 از 20\nنمره بخش پایانترم آمار: ثبت نشده\n"

def query(gid,target,step="0.25",fixed="",course=COURSE,names=NAMES):
    return f"برنامه مستند نمره از پرونده {gid} درس {course} بخش های {names} با هدف {target} از 20 و گام {step}"+fixed

def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp);(root/"rubric.txt").write_text(RUBRIC,encoding="utf-8");(root/"marks.md").write_text(MARKS,encoding="utf-8")
        r=make_runtime(root);r.internet_access.disable();turns=[]
        def step(q,need,reads=(),forbid=()):
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:ans=r.handle(q)
            got=[c.args[0] for c in spy.call_args_list if c.args]
            turns.append({"input":q,"answer":ans,"reads":got,"passed":all(x in ans for x in need) and not any(x in ans for x in forbid) and got==list(reads)})
        try:
            for gid,path in enumerate(("rubric.txt","marks.md"),1):
                step(f"هدف: جستجوی واژه‌های آمار در فایل {path}",[f"هدف {gid}"])
                step(f"اجرای هدف {gid}",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
            step("ساخت پرونده مستند از هدف ۱ و ۲",["پرونده مستند 3"])
            # Earned contribution 14*.2+16*.3=7.6. Required final 18.8,
            # step 0.25 → 19 and final 17.1. Max 17.6.
            q=query(3,17)
            step(q,["سهم ثابت = 7.6","میانگین لازم = 18.8","پایانترم: 19 از 20","نمره کل پیشنهادی = 17.1","rubric.txt، سطر 6","marks.md، سطر 1"])
            step(query(3,18),["هدف شدنی نیست","بیشینه نمره کل = 17.6"],forbid=("نمره کل پیشنهادی =",))
            step(query(3,10),["پایانترم: 10 از 20","نمره کل پیشنهادی = 12.6"])
            step(query(3,16,"0.5"),["میانگین لازم = 16.8","پایانترم: 17 از 20","نمره کل پیشنهادی = 16.1"])
            step(query(3,16,fixed=" با فرض نمره بخش پایانترم 18 از 20"),["فرض کاربر","نمره کل = 16.6","هدف شدنی است"])
            r.close();(root/"marks.md").write_text(MARKS.replace("16 از 20","ثبت نشده"),encoding="utf-8")
            r=IranRuntime(root);r.internet_access.disable()
            step(q,["پایانترم: 19 از 20","نمره کل پیشنهادی = 17.1"])
            step("هدف: جستجوی واژه‌های آمار در فایل marks.md",["هدف 4"])
            step("اجرای هدف ۴",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
            step("ساخت پرونده مستند از هدف ۱ و ۲ و ۴",["پرونده مستند 5"])
            step(query(5,16),["داده قطعی کافی نیست","نمره بخش تمرین آمار","ناسازگار"],forbid=("نمره کل پیشنهادی =",))
            step("ساخت پرونده مستند از هدف ۱ و ۴",["پرونده مستند 6"])
            step(query(6,16),["تمرین: 16.5 از 20","پایانترم: 16.5 از 20","نمره کل پیشنهادی = 16"])
            step(query(6,16,fixed=" با فرض نمره بخش تمرین 12 از 20"),["فرض کاربر","پایانترم: 19.25 از 20","نمره کل پیشنهادی = 16.025"])
            step(query(6,16,fixed=" با فرض نمره بخش پایانترم 9 از 20"),["شرط حداقل","هدف شدنی نیست"],forbid=("نمره کل پیشنهادی =",))
            step(query(6,16,names="میانترم، پایانترم"),["وزن","100"],forbid=("نمره کل پیشنهادی =",))
        finally:r.close()
        return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
