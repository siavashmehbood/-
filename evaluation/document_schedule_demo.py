"""Historical sources -> capacity/deadline decision through IranRuntime."""
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime

A="مدت کار ریاضی: ۳۰ دقیقه\nپیشنیاز کار ریاضی: بدون پیشنیاز\nمدت کار آمار: ۲۰ دقیقه\nپیشنیاز کار آمار: ریاضی\n"
B="مدت کار فیزیک: ۴۰ دقیقه\nپیشنیاز کار فیزیک: بدون پیش‌نیاز\n"
QUERY="برنامه کارها از پرونده ۳ کارهای ریاضی، آمار، فیزیک با ۲ نفر و مهلت ۶۰ دقیقه"

def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        (root/"a.md").write_text(A,encoding="utf-8")
        (root/"b.txt").write_text(B,encoding="utf-8")
        r=make_runtime(root);r.internet_access.disable();turns=[]
        def step(cmd,need,reads=(),forbid=()):
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
                output=r.handle(cmd)
            observed=[c.args[0] for c in spy.call_args_list if c.args]
            turns.append({"input":cmd,"answer":output,"reads":observed,
                          "passed":all(t in output for t in need) and not any(t in output for t in forbid) and observed==list(reads)})
        try:
            for gid,path in enumerate(("a.md","b.txt"),1):
                step(f"هدف: جستجوی واژه‌های کار در فایل {path}",[f"هدف {gid}"])
                step(f"اجرای هدف {gid}",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
            step("ساخت پرونده مستند از هدف ۱ و ۲",["پرونده مستند 3"])
            needed=["حداقل زمان 50 دقیقه","مهلت 60 دقیقه شدنی است","کار آمار: دقیقه 30 تا 50","کار فیزیک: دقیقه 0 تا 40","a.md، سطر 1","b.txt، سطر 2","نه اجرای کار"]
            step(QUERY,needed)
            step(QUERY.replace("۲ نفر","۱ نفر"),["مهلت 60 دقیقه شدنی نیست؛ حداقل زمان 90 دقیقه"])
            step(QUERY.replace("۶۰","۴۵"),["مهلت 45 دقیقه شدنی نیست؛ حداقل زمان 50 دقیقه"])
            step(QUERY.replace("ریاضی، آمار، فیزیک","آمار، فیزیک"),["برنامه کامل نمی‌سازم","پیشنیاز کار آمار"],forbid=("حداقل زمان",))
            r.close();(root/"b.txt").write_text(B.replace("۴۰","۱۲۰"),encoding="utf-8")
            r=IranRuntime(root);r.internet_access.disable()
            step(QUERY,needed,forbid=("۱۲۰ دقیقه",))
            # A new conflicting receipt produces a new dossier, not a silent
            # revision of the previously selected historical evidence.
            step("هدف: جستجوی واژه‌های کار در فایل b.txt",["هدف 4"])
            step("اجرای هدف ۴",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
            step("ساخت پرونده مستند از هدف ۱ و ۲ و ۴",["پرونده مستند 5"])
            step(QUERY.replace("پرونده ۳","پرونده ۵"),["برنامه کامل نمی‌سازم","مدت کار فیزیک","ناسازگار"],forbid=("حداقل زمان",))
        finally:r.close()
        return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                "transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
