"""Tracked plan -> consented ready read -> verified historical evidence."""
import json,re,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.user_plan_demo import token as plan_token, CONFIRM as PLAN_CONFIRM
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime
from core.turn_input import TurnInput

PLAN=("برنامه ریزی هدف بررسی فروش با ۱ نفر و مهلت ۴۵ دقیقه: کار بررسی داده: ۱۵ دقیقه بدون پیشنیاز؛ "
      "کار نوشتن گزارش: ۲۰ دقیقه بعد از بررسی داده؛ کار مرور نتیجه: ۱۰ دقیقه بعد از نوشتن گزارش")
PREVIEW="پیش نمایش مشاهده برنامه ۱ کار بررسی داده؛ جستجوی واژه های فروش در فایل sales.txt"
CONFIRM="تایید مشاهده برنامه "
TEXT="فروش کتاب: ۱۲\nفروش دفتر: ۸\nموجودی کتاب: ۲۰\n"


def token(text):
    m=re.search(r"تایید مشاهده برنامه ([0-9a-f]{32})",text)
    return m[1] if m else "0"*32


def fixture(root):
    (root/"sales.txt").write_text(TEXT,encoding="utf-8")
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
        calls=("scoped_text_lines","scoped_text_evidence","scoped_text_evidence")
        try:
            step(CONFIRM+"0"*32,["پیش‌نمایش فعال"])
            step(PREVIEW.replace("بررسی داده","نوشتن گزارش"),["ابتدا تکمیل پیشنیازهای همین کار"])
            step(PREVIEW.replace("بررسی داده","کار نامعلوم"),["نام دقیق کار"])
            step(PREVIEW.replace("sales.txt","../sales.txt"),["دستور دقیق"])
            a=step(PREVIEW,["پیش‌نمایش مشاهده کار","هنوز محتوای فایل خوانده نشده","سه مشاهده"])
            step(CONFIRM+"f"*32,["پیش‌نمایش فعال"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            a=step(PREVIEW,["پیش‌نمایش مشاهده کار"])
            step(TurnInput(CONFIRM+token(a),"voice"),["هنوز اجرا نشده"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            a=step(PREVIEW,["پیش‌نمایش مشاهده کار"])
            step("سلام",["سلام"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            a=step(PREVIEW,["پیش‌نمایش مشاهده کار"])
            (root/"sales.txt").write_text(TEXT+"فروش قلم: ۲\n",encoding="utf-8")
            step(CONFIRM+token(a),["هویت فایل تغییر کرده"])
            a=step(PREVIEW,["پیش‌نمایش مشاهده کار"])
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step(CONFIRM+token(a),["مشاهدهٔ خواندنی کار","مشاهده 2","3 از 4","فروش قلم","تکمیل گزارش‌شدهٔ کاربر و زمان‌های برنامه تغییر نکردند"],reads=calls,delta=1)
            step("وضعیت برنامه ۱",["0 از 3","بررسی داده | مشاهده 2 تأییدشدهٔ تاریخی؛ 3 سطر منطبق"])
            step("نوشتن گزارش رو انجام دادم",["ابتدا تکمیل پیشنیاز"])
            a=step(PREVIEW,["رسید همین مشاهده قبلاً ثبت شده"])
            step(CONFIRM+token(a),["رسید قبلی بدون خواندن تازه","مشاهده 2","3 از 4"])
            step("اجرای هدف ۲",["هدف مشخصی با این شناسه ندارم"])
            r.close();(root/"sales.txt").write_text("موجودی تازه\n",encoding="utf-8");r=IranRuntime(root);r.internet_access.disable()
            step("وضعیت مشاهده ۲",["رسید قبلی بدون خواندن تازه","3 از 4","شاهد تاریخی"],forbid=("موجودی تازه",))
            a=step(PREVIEW,["پیش‌نمایش مشاهده کار"],forbid=("قبلاً ثبت شده",))
            step(CONFIRM+token(a),["مشاهده 3","0 از 1","شاهدی نیافتم"],reads=calls,delta=1)
            step("بررسی داده رو انجام دادم",["1 از 3","مشاهده 2 تأییدشدهٔ تاریخی","مشاهده 3 تأییدشدهٔ تاریخی"],parent_same=False)
            step(PREVIEW,["کار قبلاً تکمیل گزارش شده"])
            a=step(PREVIEW.replace("بررسی داده","نوشتن گزارش"),["پیش‌نمایش مشاهده کار «نوشتن گزارش»"])
            step("لغو هدف ۱",["پیگیری برنامه لغو شد"],parent_same=False)
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            step("وضعیت مشاهده ۲",["رسید قبلی بدون خواندن تازه"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"transcript":turns,
            "passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
