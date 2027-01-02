"""Actual grouped CSV analysis completes only its explicit planned criterion."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.verified_task_completion_demo import fixture,SECOND,SUFFIX
from evaluation.plan_observation_demo import CONFIRM,token
from runtime.app import IranRuntime
from core.turn_input import TurnInput

PREVIEW=("پیش نمایش مشاهده برنامه ۱ کار جستجوی فروش؛ تحلیل فایل sales.csv ستون مبلغ؛ "
         "گروه بندی ستون دسته؛ معیار تکمیل همین کار: همین تحلیل")
CSV="مبلغ,دسته\n12.5,کتاب\n7.5,دفتر\n20,کتاب\n-2,دفتر\n"
CALLS=("scoped_csv_rows","scoped_csv_summary","scoped_csv_summary")

def run():
    with TemporaryDirectory() as t:
        root=Path(t);r=fixture(root);turns=[]
        (root/"sales.csv").write_text(CSV,encoding="utf-8")
        def step(q,need,*,reads=(),delta=0,same=True,forbid=()):
            before=r.goals.list()
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:a=r.handle(q)
            calls=[c.args[0] for c in spy.call_args_list];after=r.goals.list()
            turns.append({"input":str(q),"answer":a,"tools":calls,"parent_unchanged":before[0]==after[0],
                          "passed":all(x in a for x in need) and not any(x in a for x in forbid)
                          and calls==list(reads) and len(after)-len(before)==delta and (not same or before[0]==after[0])})
            return a
        try:
            step(PREVIEW.split("؛ معیار")[0],["دستور دقیق"],forbid=("برای اجازهٔ همین مشاهده تایپ کن",))
            step(PREVIEW.replace("جستجوی فروش","جستجوی هزینه"),["ابتدا تکمیل پیشنیازهای همین کار"])
            step(PREVIEW.replace("sales.csv","../sales.csv"),["دستور دقیق"])
            step(PREVIEW.replace("گروه بندی ستون دسته","گروه بندی ستون مبلغ"),["دستور دقیق"])
            a=step(PREVIEW,["معیار کامل همین کار همین تحلیل دقیق است","هنوز محتوای فایل خوانده نشده"])
            step(TurnInput(CONFIRM+token(a),"voice"),["هنوز اجرا نشده"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            a=step(PREVIEW,["ستون عددی: مبلغ","گروه بندی ستون دسته"])
            (root/"sales.csv").write_text(CSV+"9,دفتر\n",encoding="utf-8")
            step(CONFIRM+token(a),["هویت فایل تغییر کرده"])
            (root/"sales.csv").write_text(CSV,encoding="utf-8")
            a=step(PREVIEW,["پیش‌نمایش مشاهده"])
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step(CONFIRM+token(a),["تعداد: 4 | جمع: 38 | میانگین: 19/2 | کمینه: -2 | بیشینه: 20",
                                 "کتاب: تعداد: 2 | جمع: 65/2",
                                 "دفتر: تعداد: 2 | جمع: 11/2",
                                 "معیار صریح تکمیل همین کار با رسید مستقل ثبت شده"],reads=CALLS,delta=1,same=False)
            step("وضعیت برنامه ۱",["گزارش‌شده توسط کاربر: 0 از 3","تکمیل مستقل معیار صریح: 1 از 3",
                                  "4 سطر عددی، جمع 38","کارهای آمادهٔ شروع بر اساس تکمیل‌های ثبت‌شده: جستجوی هزینه"])
            step("با یک نفر و سیزده دقیقه باقی مونده چطور؟",["حداقل زمان 13 دقیقه"])
            step("اجرای هدف ۲",["هدف مشخصی با این شناسه ندارم"])
            (root/"sales.csv").unlink()
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step("وضعیت مشاهده ۲",["رسید قبلی بدون خواندن تازه","جمع: 38"])
            step("بازگشایی کار تاییدشده در برنامه ۱ کار جستجوی فروش",["تکمیل مستقل معیار صریح: 0 از 3"],same=False)
            step("وضعیت مشاهده ۲",["معیار تحلیل در زمان مشاهده تأیید شد","تکمیل مستقل فعال این کار نیست"])
            (root/"sales.csv").write_text("مبلغ,دسته\nایراد,کتاب\n",encoding="utf-8")
            a=step(PREVIEW,["پیش‌نمایش مشاهده"])
            step(CONFIRM+token(a),["تأیید نهایی نشد"],reads=CALLS[:1],delta=1)
            step("وضعیت برنامه ۱",["تکمیل مستقل معیار صریح: 0 از 3","هنوز تأیید نهایی نشده"])
            (root/"sales.csv").write_text(CSV,encoding="utf-8")
            a=step(PREVIEW.replace("گروه بندی ستون دسته","بدون گروه بندی"),["بدون گروه بندی"])
            step(CONFIRM+token(a),["جمع: 38","معیار صریح تکمیل همین کار"],reads=CALLS,delta=1,same=False,forbid=("به تفکیک ستون",))
            a=step(SECOND+SUFFIX,["معیار کامل همین کار است"])
            step(CONFIRM+token(a),["0 از 1","معیار صریح تکمیل همین کار"],reads=("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"),delta=1,same=False)
            step("وضعیت برنامه ۱",["تکمیل مستقل معیار صریح: 2 از 3","گزارش‌شده توسط کاربر: 0 از 3"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
