"""One exact mixed consent, verified search+numeric stages and safe resume."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.verified_task_completion_demo import fixture,CALLS as TEXT_CALLS
from evaluation.plan_csv_demo import CSV,CALLS as CSV_CALLS
from evaluation.plan_chain_demo import CONFIRM,token
from evaluation.plan_observation_demo import CONFIRM as SINGLE,token as single_token
from runtime.app import IranRuntime

PREVIEW=("پیش نمایش زنجیره تکمیل برنامه ۱؛ کار جستجوی فروش: جستجوی واژه های فروش در فایل sales.txt؛ "
         "کار جستجوی هزینه: تحلیل فایل costs.csv ستون مبلغ، گروه بندی ستون دسته")
SECOND=("پیش نمایش مشاهده برنامه ۱ کار جستجوی هزینه؛ تحلیل فایل costs.csv ستون مبلغ؛ "
        "گروه بندی ستون دسته؛ معیار تکمیل همین کار: همین تحلیل")

def run():
    with TemporaryDirectory() as t:
        root=Path(t);turns=[]
        def scenario(folder):
            p=root/folder;p.mkdir();r=fixture(p)
            (p/"costs.csv").write_text(CSV,encoding="utf-8")
            return p,r
        def step(q,needs,*,reads=(),same=True,delta=0,mutate=None):
            before=r.goals.list();original=r.registry.run
            def wrapped(name,**kwargs):
                result=original(name,**kwargs)
                if mutate:mutate(name,kwargs)
                return result
            with patch.object(r.registry,"run",side_effect=wrapped) as spy:a=r.handle(q)
            calls=[(c.args[0],c.kwargs.get("scope")) for c in spy.call_args_list]
            after=r.goals.list()
            turns.append({"input":q,"answer":a,"tools":calls,"parent_unchanged":before[0]==after[0],
                          "passed":all(x in a for x in needs) and calls==list(reads)
                          and len(after)-len(before)==delta and (not same or before[0]==after[0])})
            return a
        text=tuple((c,"sales.txt") for c in TEXT_CALLS);csv=tuple((c,"costs.csv") for c in CSV_CALLS)
        p,r=scenario("success")
        try:
            step(PREVIEW.replace("، گروه بندی ستون دسته",""),["دقیقاً دو کار"])
            step(PREVIEW.replace("گروه بندی ستون دسته","گروه بندی ستون مبلغ"),["دقیقاً دو کار"])
            a=step(PREVIEW,["هنوز محتوای هیچ فایل خوانده نشده","ستون عددی: مبلغ","گروه بندی ستون دسته"])
            step(CONFIRM+"0"*32,["پیش‌نمایش فعال"])
            a=step(PREVIEW,["پیش‌نمایش زنجیره"])
            r.close();r=IranRuntime(p);r.internet_access.disable()
            step(CONFIRM+token(a),["هر دو قدم مجاز با رسید مستقل تکمیل شدند","مشاهده 2، 2 سطر منطبق","مشاهده 3، 4 سطر عددی، جمع 38، میانگین 19/2"],reads=text+csv,same=False,delta=2)
            step("وضعیت برنامه ۱",["تکمیل مستقل معیار صریح: 2 از 3","گزارش‌شده توسط کاربر: 0 از 3","نوشتن خلاصه"])
            step("وضعیت مشاهده ۳",["رسید قبلی بدون خواندن تازه","جمع: 38"])
        finally:r.close()
        p,r=scenario("changed")
        try:
            a=step(PREVIEW,["پیش‌نمایش زنجیره"])
            def changed(name,kwargs):
                if name=="scoped_text_lines":(p/"costs.csv").write_text(CSV+"2,دفتر\n",encoding="utf-8")
            step(CONFIRM+token(a),["زنجیره متوقف شد","1 رسید مستقل","رسیدهای موفق حفظ شدند"],reads=text,same=False,delta=1,mutate=changed)
            step("وضعیت برنامه ۱",["تکمیل مستقل معیار صریح: 1 از 3","جستجوی هزینه"])
            r.close();r=IranRuntime(p);r.internet_access.disable()
            a=step(SECOND,["معیار کامل همین کار همین تحلیل دقیق است"])
            step(SINGLE+single_token(a),["تعداد: 5 | جمع: 40","معیار صریح تکمیل همین کار"],reads=csv,same=False,delta=1)
            step("وضعیت برنامه ۱",["تکمیل مستقل معیار صریح: 2 از 3","گزارش‌شده توسط کاربر: 0 از 3"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
