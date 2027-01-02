"""A direct incomplete goal, one-question collection, correction, and consent."""
import json,re,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.user_plan_demo import token,CONFIRM
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime
from core.turn_input import TurnInput

GOAL=("برنامه ریزی هدف آماده سازی گزارش: کار گردآوری داده: ۲۰ دقیقه بدون پیشنیاز؛ "
      "کار بررسی داده: بعد از گردآوری داده؛ کار نوشتن گزارش: ۱۰ دقیقه")
OTHER=("برنامه ریزی هدف مطالعه هندسه با یک نفر: کار مرور جزوه: ۵ دقیقه بدون پیشنیاز؛ کار حل تمرین: ۱۰ دقیقه بعد از مرور جزوه")
CYCLE=("پیش نویس برنامه هدف آماده سازی نشریه با ۲ نفر و مهلت ۲۰ دقیقه: "
       "کار الف: ۵ دقیقه بعد از ب؛ کار ب: ۱۰ دقیقه بعد از الف")


def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp);r=make_runtime(root);r.internet_access.disable();turns=[]
        def step(q,need,*,delta=0,same=True,forbid=()):
            before=r.goals.list()
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:a=r.handle(q)
            after=r.goals.list();calls=[c.args[0] for c in spy.call_args_list if c.args]
            turns.append({"input":str(q),"answer":a,"tools":calls,"before":len(before),"after":len(after),
                          "passed":all(x in a for x in need) and not any(x in a for x in forbid) and not calls
                          and len(after)-len(before)==delta and (not same or after==before)})
            return a
        try:
            step(GOAL,["پیش‌نویس هدف «آماده سازی گزارش»","تعداد نفر چند نفر است","4 فیلد هنوز نامعلوم"],forbid=("تایید شروع برنامه",))
            step("پنج نفر",["تعداد نفر باید","4 فیلد هنوز نامعلوم"])
            step("۲۰ دقیقه",["با پرسش فعلی سازگار نیست","تعداد نفر چند نفر است"])
            step("دو نفر",["مهلت برنامه چند دقیقه است","3 فیلد هنوز نامعلوم"])
            step("سی دقیقه",["مدت کار «بررسی داده» چند دقیقه است","2 فیلد هنوز نامعلوم"])
            # Resume the exact asked field after restart.
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step("۱۵",["پیشنیاز «نوشتن گزارش» معلوم نیست","1 فیلد هنوز نامعلوم"])
            step("بعد از گزارش نهایی",["باید یکی از همین کارها باشد","پیشنیاز «نوشتن گزارش» معلوم نیست"])
            step("بعد از بررسی داده",["مهلت 30 دقیقه شدنی نیست","حداقل زمان 45 دقیقه","15 دقیقه مهلت بیشتر","هنوز برنامه‌ای ثبت نشد"],forbid=("تایید شروع برنامه",))
            a=step("مهلت رو ۵۰ دقیقه کن",["پیش‌نمایش برنامه کاربر","مهلت 50 دقیقه شدنی","حداقل زمان 45 دقیقه"],forbid=("برنامه کاربر 1 |",))
            b=step("مدت کار بررسی داده رو ۱۲ دقیقه کن",["پیش‌نمایش برنامه کاربر","حداقل زمان 42 دقیقه","مهلت 50 دقیقه شدنی"])
            # Old preview invalid even when the updated proposal is feasible.
            step(CONFIRM+token(a),["پیش‌نمایش فعال یا کد تأیید معتبر نیست"])
            step(CONFIRM+token(b),["پیش‌نمایش فعال یا کد تأیید معتبر نیست"])
            a=step(GOAL,["تعداد نفر چند نفر است"])
            step("تعداد نفر: ۲ نفر",["مهلت برنامه چند دقیقه است"])
            step("مهلت: ۵۰ دقیقه",["مدت کار «بررسی داده» چند دقیقه است"])
            step("مدت کار بررسی داده: ۱۲ دقیقه",["پیشنیاز «نوشتن گزارش» معلوم نیست"])
            a=step("پیشنیاز کار نوشتن گزارش: بعد از بررسی داده",["پیش‌نمایش برنامه کاربر","حداقل زمان 42 دقیقه"])
            step(CONFIRM+token(a),["برنامه کاربر 1","0 از 3","شواهد مستقل ندارم"],delta=1,same=False)
            step("گردآوری داده رو انجام دادم",["1 از 3","تکمیل گزارش‌شده: گردآوری داده"],same=False)
            step("با یک نفر و بیست دقیقه باقی مونده چطور؟",["حداقل زمان 22 دقیقه","مهلت 20 دقیقه شدنی نیست"])
            # No carryover between two explicit draft goals.
            step(GOAL,["آماده سازی گزارش","تعداد نفر چند نفر است"])
            step(OTHER,["مطالعه هندسه","مهلت برنامه چند دقیقه است"],forbid=("آماده سازی گزارش",))
            a=step("۲۰ دقیقه",["هدف اعلام‌شده: مطالعه هندسه","حداقل زمان 15 دقیقه"],forbid=("گردآوری داده",))
            step(CONFIRM+token(a),["برنامه کاربر 2","0 از 2"],delta=1,same=False)
            step("وضعیت برنامه ۱",["آماده سازی گزارش","1 از 3"])
            step(CYCLE,["چرخه دارند","هنوز برنامه‌ای ثبت نشد"])
            a=step("پیشنیاز کار الف: بدون پیشنیاز",["پیش‌نمایش برنامه کاربر","حداقل زمان 15 دقیقه"])
            step("سلام",["سلام"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            step(OTHER,["مهلت برنامه چند دقیقه است"])
            step(TurnInput("۲۰ دقیقه","voice"),["هنوز اجرا نشده"])
            step("۲۰ دقیقه",[],forbid=("پیش‌نمایش برنامه کاربر","مطالعه هندسه"))
            step(GOAL,["تعداد نفر چند نفر است"])
            step("لغو پیش نویس",["پیش‌نویس لغو شد"])
            step("دو نفر",[],forbid=("پیش‌نویس هدف","پیش‌نمایش برنامه کاربر"))
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"transcript":turns,
            "passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
