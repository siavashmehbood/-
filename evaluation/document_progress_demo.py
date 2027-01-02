"""Actual public runtime demonstration; historical plans, user reports, restart."""
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime

A="مدت کار ریاضی: ۳۰ دقیقه\nپیشنیاز کار ریاضی: بدون پیشنیاز\nمدت کار آمار: ۲۰ دقیقه\nپیشنیاز کار آمار: ریاضی\n"
B="مدت کار فیزیک: ۴۰ دقیقه\nپیشنیاز کار فیزیک: بدون پیش‌نیاز\n"
START="شروع پیگیری برنامه کارها از پرونده ۳ کارهای ریاضی، آمار، فیزیک با ۲ نفر و مهلت ۶۰ دقیقه"
DONE="تکمیل کار در برنامه ۴ کار "
UNDO="بازگشایی کار در برنامه ۴ کار "
REPLAN="بازبرنامه ریزی برنامه ۴ با ۲ نفر و زمان باقی مانده ۴۰ دقیقه"

def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        (root/"a.md").write_text(A,encoding="utf-8")
        (root/"b.txt").write_text(B,encoding="utf-8")
        r=make_runtime(root);r.internet_access.disable();turns=[]
        def step(cmd,need,reads=(),forbid=()):
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:out=r.handle(cmd)
            observed=[c.args[0] for c in spy.call_args_list if c.args]
            turns.append({"input":cmd,"answer":out,"reads":observed,
                          "passed":all(t in out for t in need) and not any(t in out for t in forbid) and observed==list(reads)})
        try:
            for gid,path in enumerate(("a.md","b.txt"),1):
                step(f"هدف: جستجوی واژه‌های کار در فایل {path}",[f"هدف {gid}"])
                step(f"اجرای هدف {gid}",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
            step("ساخت پرونده مستند از هدف ۱ و ۲",["پرونده مستند 3"])
            step(START,["برنامه مستند 4","0 از 3","حداقل زمان 50 دقیقه","تأیید مستقل اجرای کار نیست"])
            step(DONE+"آمار",["ابتدا تکمیل پیشنیاز"])
            step(DONE+"ریاضی",["1 از 3","تکمیل گزارش‌شده: ریاضی"])
            step(DONE+"ریاضی",["1 از 3"])
            step(REPLAN,["برنامه پیشنهادی از اکنون","حداقل زمان 40 دقیقه","کار آمار: دقیقه 0 تا 20","پیشرفت جزئی و زمان سپری‌شده معلوم نیست"])
            step(REPLAN.replace("۴۰","۲۵"),["مهلت 25 دقیقه شدنی نیست؛ حداقل زمان 40 دقیقه"])
            r.close();(root/"a.md").write_text(A.replace("۳۰","۱۲۰"),encoding="utf-8")
            r=IranRuntime(root);r.internet_access.disable()
            step("وضعیت برنامه مستند ۴",["1 از 3","حداقل زمان 50 دقیقه"])
            step(DONE+"آمار",["2 از 3"])
            step(UNDO+"ریاضی",["ابتدا گزارش تکمیل کار وابسته را اصلاح کن"])
            step(UNDO+"آمار",["1 از 3"])
            step(DONE+"فیزیک",["2 از 3"])
            step(REPLAN,["حداقل زمان 20 دقیقه","کار آمار: دقیقه 0 تا 20"])
            step(DONE+"آمار",["3 از 3","همه به گزارش کاربر تمام شده‌اند"])
            step(REPLAN,["کار باقی‌مانده‌ای برای برنامه‌ریزی نیست"])
        finally:r.close()
        return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                "transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
