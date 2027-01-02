"""A goal typed directly in chat, planning, consent, progress, real report."""
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime
from core.turn_input import TurnInput

GOAL = ("برنامه ریزی هدف آماده سازی ارائه با دو نفر و مهلت چهل دقیقه: "
        "کار خواندن مقاله: بیست دقیقه بدون پیشنیاز؛ کار نوشتن اسلاید: پانزده دقیقه بعد از خواندن مقاله؛ "
        "کار جمع آوری تصویر: ۲۵ دقیقه بدون پیشنیاز؛ کار تمرین ارائه: پنج دقیقه بعد از نوشتن اسلاید، جمع آوری تصویر")
CONFIRM = "تایید شروع برنامه "

def token(text):
    match=re.search(r"تایید شروع برنامه ([0-9a-f]{32})",text)
    return match[1] if match else "0"*32


def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        r=make_runtime(root);r.internet_access.disable()
        turns=[]
        def step(q,need,*,delta=0,forbid=(),same=False):
            before=r.goals.list()
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
                text=r.handle(q)
            calls=[c.args[0] for c in spy.call_args_list if c.args]
            after=r.goals.list()
            turns.append({"input":str(q),"answer":text,"goals_before":len(before),"goals_after":len(after),
                          "tool_calls":calls,"passed":all(x in text for x in need) and not any(x in text for x in forbid)
                          and len(after)-len(before)==delta and not calls and (not same or before==after)})
            return text
        try:
            step(CONFIRM+"0"*32,["پیش‌نمایش فعال"],same=True)
            step(GOAL.replace("با دو نفر و مهلت چهل دقیقه",""),["نام هدف، تعداد نفر و مهلت"],same=True)
            step(GOAL.replace("بیست دقیقه بدون پیشنیاز","بدون پیشنیاز"),["مدت یا نام"],same=True)
            step(GOAL.replace("بیست دقیقه بدون پیشنیاز","بیست دقیقه"),["پیشنیاز «خواندن مقاله» معلوم نیست"],same=True)
            step(GOAL.replace("بعد از خواندن مقاله","بعد از مقاله"),["در فهرست کارهای مشخص‌شده وجود ندارد"],same=True)
            step(GOAL.replace("کار جمع آوری تصویر","کار خواندن مقاله"),["تکراری است"],same=True)
            step(GOAL.replace("نوشتن اسلاید، جمع آوری تصویر","نوشتن اسلاید، نوشتن اسلاید"),["پیشنیاز کار","تکراری است"],same=True)
            step(GOAL.replace("بیست دقیقه بدون پیشنیاز","بیست دقیقه بعد از تمرین ارائه"),["چرخه دارند","برنامه‌ای ثبت نشد"],same=True)
            step(GOAL.replace("چهل دقیقه","سی دقیقه",1),["حداقل زمان 40 دقیقه","10 دقیقه مهلت بیشتر","برنامه‌ای ثبت نشد"],same=True)
            step(GOAL.replace("دو نفر","پنج نفر"),["تعداد نفر باید"],same=True)
            step(GOAL.replace("بیست دقیقه","صفر دقیقه"),["مدت کار"],same=True)
            a=step(GOAL,["پیش‌نمایش برنامه کاربر","حداقل زمان 40 دقیقه","مهلت 40 دقیقه شدنی","مبنا فقط اطلاعاتی است که خودت گفتی","هیچ برنامهٔ تازه‌ای هنوز ثبت نشده"],forbid=("پرونده مستند",),same=True)
            step(CONFIRM+"f"*32,["پیش‌نمایش فعال"],same=True)
            step(CONFIRM+token(a),["پیش‌نمایش فعال"],same=True)
            a=step(GOAL,["پیش‌نمایش برنامه کاربر"],same=True)
            step("سلام",["سلام"],same=True)
            step(CONFIRM+token(a),["پیش‌نمایش فعال"],same=True)
            a=step(GOAL,["پیش‌نمایش برنامه کاربر"],same=True)
            step(TurnInput(CONFIRM+token(a),"voice"),["هنوز اجرا نشده"],same=True)
            step(CONFIRM+token(a),["پیش‌نمایش فعال"],same=True)
            a=step(GOAL,["پیش‌نمایش برنامه کاربر"],same=True)
            # A restart preserves the precise preview, not a generic grant.
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step(CONFIRM+token(a),["برنامه کاربر 1","0 از 4","شواهد مستقل ندارم","حداقل زمان 40 دقیقه"],delta=1,forbid=("پرونده مستند",))
            step("نوشتن اسلاید رو انجام دادم",["ابتدا تکمیل پیشنیاز"],same=True)
            step("خواندن مقاله رو انجام دادم",["1 از 4","تکمیل گزارش‌شده: خواندن مقاله"])
            step("برای نوشتن اسلاید هفت دقیقه مونده",["نوشتن اسلاید: 7 دقیقه برآورد کاربر؛ مدت اعلام‌شده اولیه 15 دقیقه"])
            step("با یک نفر و سی دقیقه باقی مونده چطور؟",["حداقل زمان 37 دقیقه","مهلت 30 دقیقه شدنی نیست","کل مدت اعلام‌شده"],same=True)
            step("با دو نفر و بیست دقیقه باقی مونده بهترین کارها با اولویت برابر چیه؟",["برنامه کاربر 1","انتخاب پیشنهادی: نوشتن اسلاید","تعداد انتخاب = 1"],same=True)
            step("چی مونده؟",["1 از 4","تمرین ارائه","جمع آوری تصویر","نوشتن اسلاید"],same=True)
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step("وضعیت برنامه ۱",["برنامه کاربر 1","1 از 4","نوشتن اسلاید: 7 دقیقه برآورد کاربر"],same=True)
            # Same declared goal/input in different order and digit spelling.
            reordered="برنامه‌ریزی هدف آماده سازی ارائه با ۲ نفر و مهلت ۴۰ دقیقه: "+"؛ ".join(reversed(GOAL.split(": ",1)[1].split("؛ ")))
            a=step(reordered,["برنامه کاربر 1 قبلاً ثبت شده"],same=True)
            step(CONFIRM+token(a),["برنامه کاربر 1","1 از 4","نوشتن اسلاید: 7 دقیقه برآورد کاربر"],same=True)
            step("پیش نمایش گزارش برنامه ۱ در فایل reports/presentation.md",["گزارش برنامه اعلام‌شده کاربر ایران","سند یا منبع مستقلی بررسی نشده","1 از 4","مجوز مستقل"],forbid=("رسید تاریخی",),same=True)
            step("اجرای هدف ۱",["ایران کارها را اجرا نمی‌کند"],same=True)
            step("لغو هدف ۱",["پیگیری برنامه لغو شد"])
            a=step(GOAL,["برنامه کاربر 1 قبلاً ثبت شده"],same=True)
            step(CONFIRM+token(a),["لغو شده","1 از 4"],same=True)
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__=="__main__": print(json.dumps(run(),ensure_ascii=False,indent=2))
