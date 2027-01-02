"""A real criterion completion unlocks only the explicitly dependent tasks."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.user_plan_demo import token as plan_token,CONFIRM as PLAN_CONFIRM
from evaluation.plan_observation_demo import token,CONFIRM
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

SUFFIX="؛ معیار تکمیل همین کار: همین جستجو"
PLAN=("برنامه ریزی هدف گزارش فروشگاه با ۱ نفر و مهلت ۲۳ دقیقه: "
      "کار جستجوی فروش: ۱۰ دقیقه بدون پیشنیاز؛ کار جستجوی هزینه: ۸ دقیقه بعد از جستجوی فروش؛ "
      "کار نوشتن خلاصه: ۵ دقیقه بعد از جستجوی هزینه")
FIRST="پیش نمایش مشاهده برنامه ۱ کار جستجوی فروش؛ جستجوی واژه های فروش در فایل sales.txt"
SECOND="پیش نمایش مشاهده برنامه ۱ کار جستجوی هزینه؛ جستجوی واژه های هزینه در فایل costs.txt"
CALLS=("scoped_text_lines","scoped_text_evidence","scoped_text_evidence")


def fixture(root):
    (root/"sales.txt").write_text("فروش کتاب\nفروش دفتر\nموجودی کالا\n",encoding="utf-8")
    (root/"costs.txt").write_text("موجودی کالا\n",encoding="utf-8")
    r=make_runtime(root)
    a=r.handle(PLAN);assert "پیش‌نمایش برنامه کاربر" in a
    assert "برنامه کاربر 1" in r.handle(PLAN_CONFIRM+plan_token(a))
    return r


def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp);r=fixture(root);turns=[]
        def step(q,need,*,reads=(),delta=0,parent_same=True,forbid=()):
            before=r.goals.list()
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:a=r.handle(q)
            after=r.goals.list();calls=[c.args[0] for c in spy.call_args_list if c.args]
            turns.append({"input":str(q),"answer":a,"tools":calls,"goals_before":len(before),"goals_after":len(after),
                          "parent_unchanged":before[0]==after[0],"passed":all(x in a for x in need)
                          and not any(x in a for x in forbid) and calls==list(reads)
                          and len(after)-len(before)==delta and (not parent_same or before[0]==after[0])})
            return a
        try:
            step(SECOND+SUFFIX,["ابتدا تکمیل پیشنیازهای همین کار"])
            a=step(FIRST,["این فقط مشاهده خواندنی است","هنوز محتوای فایل خوانده نشده"],forbid=("معیار کامل همین کار است",))
            step(CONFIRM+token(a),["2 از 3","انجام کل کار یا کارهای دیگر را تأیید نمی‌کند"],reads=CALLS,delta=1)
            step("وضعیت برنامه ۱",["0 از 3","مشاهده 2 تأییدشدهٔ تاریخی"],forbid=("تکمیل مستقل معیار صریح:",))
            step(SECOND+SUFFIX,["ابتدا تکمیل پیشنیازهای همین کار"])
            a=step(FIRST+SUFFIX,["معیار کامل همین کار است","هنوز محتوای فایل خوانده نشده"])
            step(CONFIRM+token(a),["معیار صریح تکمیل همین کار با رسید مستقل ثبت شده","مشاهده 3"],reads=CALLS,delta=1,parent_same=False)
            step("وضعیت برنامه ۱",["گزارش‌شده توسط کاربر: 0 از 3","تکمیل مستقل معیار صریح: 1 از 3","مجموع تکمیل ثبت‌شده (مستقل یا گزارش کاربر): 1 از 3","کارهای آمادهٔ شروع بر اساس تکمیل‌های ثبت‌شده: جستجوی هزینه"])
            step("با یک نفر و ده دقیقه باقی مونده چطور؟",["حداقل زمان 13 دقیقه","مهلت 10 دقیقه شدنی نیست"])
            step("جستجوی فروش رو انجام دادم",["معیار این کار با رسید مستقل تکمیل شده"])
            a=step(SECOND+SUFFIX,["پیش‌نمایش مشاهده کار «جستجوی هزینه»","معیار کامل همین کار است"])
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step(CONFIRM+token(a),["مشاهده 4","0 از 1","معیار صریح تکمیل همین کار با رسید مستقل ثبت شده"],reads=CALLS,delta=1,parent_same=False)
            step("با یک نفر و پنج دقیقه باقی مونده چطور؟",["تکمیل مستقل معیار صریح: 2 از 3","حداقل زمان 5 دقیقه"])
            step("نوشتن خلاصه رو انجام دادم",["گزارش‌شده توسط کاربر: 1 از 3","تکمیل مستقل معیار صریح: 2 از 3","3 از 3","همه با رسید مستقل یا گزارش کاربر ثبت شده‌اند"],parent_same=False)
            step("بازگشایی کار تاییدشده در برنامه ۱ کار جستجوی فروش",["ابتدا تکمیل کار وابسته"])
            step("بازگشایی کار در برنامه ۱ کار جستجوی هزینه",["این کار رسید مستقل دارد"])
            step("بازگشایی کار تاییدشده در برنامه ۱ کار جستجوی هزینه",["ابتدا تکمیل کار وابسته"])
            step("بازگشایی کار در برنامه ۱ کار نوشتن خلاصه",["0 از 3","تکمیل مستقل معیار صریح: 2 از 3"],parent_same=False)
            step("بازگشایی کار تاییدشده در برنامه ۱ کار جستجوی هزینه",["تکمیل مستقل معیار صریح: 1 از 3","معیار تاریخی، تکمیل فعال نیست"],parent_same=False)
            step("بازگشایی کار تاییدشده در برنامه ۱ کار جستجوی فروش",["تکمیل مستقل معیار صریح: 0 از 3","کارهای آمادهٔ شروع بر اساس تکمیل‌های ثبت‌شده: جستجوی فروش"],parent_same=False)
            step("وضعیت مشاهده ۳",["معیار جستجو در زمان مشاهده تأیید شد","تکمیل مستقل فعال این کار نیست"])
            a=step(FIRST+SUFFIX,["پیش‌نمایش مشاهده کار","معیار کامل همین کار است"],forbid=("رسید همین مشاهده قبلاً ثبت شده",))
            step(CONFIRM+token(a),["مشاهده 5","معیار صریح تکمیل همین کار با رسید مستقل ثبت شده"],reads=CALLS,delta=1,parent_same=False)
            step("وضعیت برنامه ۱",["گزارش‌شده توسط کاربر: 0 از 3","تکمیل مستقل معیار صریح: 1 از 3","مشاهده 3 تأییدشدهٔ تاریخی؛ 2 سطر منطبق؛ معیار تاریخی، تکمیل فعال نیست","مشاهده 5 تأییدشدهٔ تاریخی؛ 2 سطر منطبق؛ معیار تکمیل مستقل فعال"])
            step("لغو هدف ۱",["پیگیری برنامه لغو شد"],parent_same=False)
            step(SECOND+SUFFIX,["برنامه فعال نیست"])
            step("وضعیت مشاهده ۵",["معیار صریح تکمیل همین کار با رسید مستقل ثبت شده"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"transcript":turns,
            "passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
