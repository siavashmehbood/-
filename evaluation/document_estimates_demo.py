"""Actual public runtime: estimate remaining work, compare, preserve receipt."""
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
EST="زمان باقی مانده کار در برنامه ۴ کار "
COMPARE="مقایسه برنامه مستند ۴ با ۱ نفر و مهلت ۴۰ دقیقه در برابر ۲ نفر و مهلت ۳۰ دقیقه"
REPLAN="بازبرنامه ریزی برنامه ۴ با ۲ نفر و زمان باقی مانده ۴۰ دقیقه"

def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp);(root/"a.md").write_text(A,encoding="utf-8");(root/"b.txt").write_text(B,encoding="utf-8")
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
            step(START,["برنامه مستند 4","0 از 3","حداقل زمان 50 دقیقه"])
            step("تکمیل کار در برنامه ۴ کار ریاضی",["1 از 3"])
            step(EST+"فیزیک ۱۵ دقیقه",["1 از 3","فیزیک: 15 دقیقه برآورد کاربر؛ مدت مستند اولیه 40 دقیقه"])
            step(REPLAN,["حداقل زمان 20 دقیقه","کار فیزیک: دقیقه 0 تا 15"])
            step(COMPARE,["حداقل زمان 35 دقیقه","حداقل زمان 20 دقیقه","زمان آزاد تا مهلت: 5 دقیقه","حالت 2 به اندازه 15 دقیقه سریع‌تر است"])
            r.close();(root/"b.txt").write_text(B.replace("۴۰","۱۲۰"),encoding="utf-8")
            r=IranRuntime(root);r.internet_access.disable()
            step("وضعیت برنامه مستند ۴",["فیزیک: 15 دقیقه برآورد کاربر","حداقل زمان 50 دقیقه"])
            step(EST+"فیزیک ۶۰ دقیقه",["فیزیک: 60 دقیقه برآورد کاربر"])
            step(REPLAN,["مهلت 40 دقیقه شدنی نیست؛ حداقل زمان 60 دقیقه"])
            step("بازنشانی زمان کار در برنامه ۴ کار فیزیک",["فیزیک: 40 دقیقه مدت مستند اولیه"])
            step(REPLAN,["حداقل زمان 40 دقیقه"])
            step(EST+"آمار ۵ دقیقه",["آمار: 5 دقیقه برآورد کاربر","1 از 3"])
            step("تکمیل کار در برنامه ۴ کار آمار",["2 از 3"])
            step("بازگشایی کار در برنامه ۴ کار آمار",["آمار: 20 دقیقه مدت مستند اولیه","1 از 3"],forbid=("آمار: 5 دقیقه برآورد",))
        finally:r.close()
        return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                "transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
