"""Two explicitly authorized linked reads, verified completion, partial stop."""
import json,re,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from evaluation.verified_task_completion_demo import fixture,SECOND,SUFFIX,CALLS
from evaluation.plan_observation_demo import CONFIRM as SINGLE_CONFIRM,token as single_token
from runtime.app import IranRuntime
from core.turn_input import TurnInput

PREVIEW=("پیش نمایش زنجیره تکمیل برنامه ۱؛ کار جستجوی فروش: جستجوی واژه های فروش در فایل sales.txt؛ "
         "کار جستجوی هزینه: جستجوی واژه های هزینه در فایل costs.txt")
CONFIRM="تایید زنجیره تکمیل "


def token(text):
    m=re.search(r"تایید زنجیره تکمیل ([0-9a-f]{32})",text)
    return m[1] if m else "0"*32


def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp);turns=[]
        first=root/"success";first.mkdir();r=fixture(first)
        def step(q,need,*,reads=(),delta=0,same=True,forbid=(),mutate=None):
            before=r.goals.list();original=r.registry.run
            def wrapped(name,**kwargs):
                result=original(name,**kwargs)
                if mutate is not None:mutate(name,kwargs)
                return result
            with patch.object(r.registry,"run",side_effect=wrapped) as spy:a=r.handle(q)
            calls=[(c.args[0],c.kwargs.get("scope")) for c in spy.call_args_list]
            after=r.goals.list()
            turns.append({"input":str(q),"answer":a,"tools":calls,"goals_before":len(before),"goals_after":len(after),
                          "parent_unchanged":before[0]==after[0],"passed":all(x in a for x in need)
                          and not any(x in a for x in forbid) and calls==[list(x) if isinstance(x,list) else x for x in reads]
                          and len(after)-len(before)==delta and (not same or before[0]==after[0])})
            return a
        sales=tuple((c,"sales.txt") for c in CALLS);costs=tuple((c,"costs.txt") for c in CALLS)
        try:
            step(CONFIRM+"0"*32,["پیش‌نمایش فعال"])
            parts=PREVIEW.split("؛")
            step("؛".join([parts[0],parts[2],parts[1]]),["ترتیب پیشنیازها"])
            step(PREVIEW.replace("جستجوی هزینه:","جستجوی فروش:"),["دو کار باید متفاوت"])
            step(PREVIEW+"؛ کار سوم: جستجوی واژه های فروش در فایل sales.txt",["دقیقاً دو کار"])
            a=step(PREVIEW,["دقیقاً دو قدم","هنوز محتوای هیچ فایل خوانده نشده","قدم دیگری اجرا نمی‌شود"])
            step(CONFIRM+"f"*32,["پیش‌نمایش فعال"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            a=step(PREVIEW,["پیش‌نمایش زنجیره"])
            step(TurnInput(CONFIRM+token(a),"voice"),["هنوز اجرا نشده"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            a=step(PREVIEW,["پیش‌نمایش زنجیره"])
            step("سلام",["سلام"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            a=step(PREVIEW,["پیش‌نمایش زنجیره"])
            (first/"costs.txt").write_text("هزینه ثبت شده\n",encoding="utf-8")
            step(CONFIRM+token(a),["هویت یکی از دو فایل تغییر کرده"])
            a=step(PREVIEW,["پیش‌نمایش زنجیره"])
            r.close();r=IranRuntime(first);r.internet_access.disable()
            step(CONFIRM+token(a),["هر دو قدم مجاز با رسید مستقل تکمیل شدند","قدم 1 «جستجوی فروش»: مشاهده 2، 2 سطر","قدم 2 «جستجوی هزینه»: مشاهده 3، 1 سطر"],reads=sales+costs,delta=2,same=False)
            step("وضعیت برنامه ۱",["گزارش‌شده توسط کاربر: 0 از 3","تکمیل مستقل معیار صریح: 2 از 3","کارهای آمادهٔ شروع بر اساس تکمیل‌های ثبت‌شده: نوشتن خلاصه"])
            step("با یک نفر و پنج دقیقه باقی مونده چطور؟",["حداقل زمان 5 دقیقه"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            step(PREVIEW,["دو کار باید متفاوت و هنوز تکمیل‌نشده"])
            step("وضعیت مشاهده ۲",["رسید قبلی بدون خواندن تازه","معیار صریح تکمیل همین کار"])
            step("وضعیت مشاهده ۳",["رسید قبلی بدون خواندن تازه","معیار صریح تکمیل همین کار"])
        finally:r.close()
        second=root/"partial";second.mkdir();r=fixture(second)
        try:
            a=step(PREVIEW,["پیش‌نمایش زنجیره"])
            def changed(name,kwargs):
                if name=="scoped_text_lines" and kwargs.get("scope")=="sales.txt":
                    (second/"costs.txt").write_text("هزینه تازه\n",encoding="utf-8")
            step(CONFIRM+token(a),["زنجیره متوقف شد","1 رسید مستقل","رسیدهای موفق حفظ شدند"],reads=sales,delta=1,same=False,mutate=changed)
            step("وضعیت برنامه ۱",["تکمیل مستقل معیار صریح: 1 از 3","کارهای آمادهٔ شروع بر اساس تکمیل‌های ثبت‌شده: جستجوی هزینه"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            r.close();r=IranRuntime(second);r.internet_access.disable()
            b=step(SECOND+SUFFIX,["پیش‌نمایش مشاهده کار «جستجوی هزینه»","معیار کامل همین کار است"])
            step(SINGLE_CONFIRM+single_token(b),["مشاهده 3","معیار صریح تکمیل همین کار با رسید مستقل ثبت شده"],reads=costs,delta=1,same=False)
            step("وضعیت برنامه ۱",["تکمیل مستقل معیار صریح: 2 از 3","گزارش‌شده توسط کاربر: 0 از 3"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
