"""Real multi-turn hypothetical edits of three historical decision domains."""
import json, subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime
from evaluation.quote_decision_demo import quote,query as quote_query
from evaluation.grade_target_demo import RUBRIC,MARKS,query as grade_query
from evaluation.document_schedule_demo import A,B

def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        inputs=(("a.txt",quote("سپهر","دفتر آ۴",40,150,8,2),"پیشنهاد"),
            ("b.md",quote("باران","دفتر آ۴",55,10,6,1),"پیشنهاد"),
            ("c.txt",quote("آوا","دفتر آ۴",48,0,4,5),"پیشنهاد"),
            ("rubric.txt",RUBRIC,"آمار"),("marks.md",MARKS,"آمار"),
            ("tasks.md",A,"کار"),("tasks2.txt",B,"کار"))
        for filename,content,_ in inputs:(root/filename).write_text(content,encoding="utf-8")
        r=make_runtime(root);r.internet_access.disable();turns=[]
        def step(q,need,reads=(),forbid=()):
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:ans=r.handle(q)
            got=[c.args[0] for c in spy.call_args_list if c.args]
            turns.append({"input":q,"answer":ans,"reads":got,"passed":all(x in ans for x in need)
                          and not any(x in ans for x in forbid) and got==list(reads)})
        def create(filename,word,gid):
            step(f"هدف: جستجوی واژه‌های {word} در فایل {filename}",[f"هدف {gid}"])
            step(f"اجرای هدف {gid}",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
        try:
            for i,(name,_,word) in enumerate(inputs,1):create(name,word,i)
            for ids,gid in (("1 و 2 و 3",8),("4 و 5",9),("6 و 7",10)):
                step("ساخت پرونده مستند از هدف "+ids,[f"پرونده مستند {gid}"])
            q=quote_query(8,"سپهر، باران، آوا","دفتر آ۴",10,600,2)
            step(q,["کمترین هزینه = 590 تومان"])
            step("حالا اگر بودجه ۵۸۰ تومان باشه چی؟",["همان پرونده 8","نتیجه قبلی: پیشنهاد شدنی","کمبود بودجه = 10 تومان","هیچ خریدی انجام نشد"])
            step("مهلت رو ۵ روز کن",["همان پرونده 8","نتیجه قبلی: بودجه کافی نیست","کمترین هزینه = 532 تومان","مانده بودجه = 48 تومان"])
            r.close()
            (root/"b.md").write_text(inputs[1][1].replace("55 تومان","90 تومان"),encoding="utf-8")
            r=IranRuntime(root);r.internet_access.disable()
            step("اگر تعداد ۴ عدد باشد چی؟",["همان پرونده 8","کمترین هزینه = 192 تومان"],forbid=("90 تومان",))
            step("هدف نمره رو ۱۸ کن",["سازگار نیست"],forbid=("نتیجه با تغییر",))
            step("حالا اگر بودجه ۴۰۰ تومان باشه چی؟",["تصمیم مستند قبلی مشخص نیست"])
            step(grade_query(9,17),["نمره کل پیشنهادی = 17.1"])
            step("هدف نمره رو ۱۸ کن",["همان پرونده 9","نتیجه قبلی: هدف شدنی است","هدف شدنی نیست","بیشینه نمره کل = 17.6"])
            step("هدف نمره را ۱۶ کن",["نمره کل پیشنهادی = 16.1","پایانترم: 17 از 20"],forbid=()) # exact 16.1
            step("اگر نمره بخش پایانترم ۱۸ از ۲۰ باشه چی؟",["همان پرونده 9","فرض کاربر 18","نمره کل = 16.6"])
            step("اگر بدون فرض نمره باشه چی؟",["همان پرونده 9","نمره کل پیشنهادی = 16.1"])
            s="برنامه کارها از پرونده 10 کارهای ریاضی، آمار، فیزیک با ۲ نفر و مهلت ۶۰ دقیقه"
            step(s,["حداقل زمان 50 دقیقه"])
            step("با یک نفر و ۳۵ دقیقه چطور؟",["همان پرونده 10","نتیجه قبلی: برنامه پیشنهادی با 2 نفر","مهلت 35 دقیقه شدنی نیست","حداقل زمان 90 دقیقه"])
            step("با دو نفر چطور؟",["همان پرونده 10","حداقل زمان 50 دقیقه","مهلت 35 دقیقه شدنی نیست"])
            step("سلام",["سلام"])
            step("با یک نفر و ۳۵ دقیقه چطور؟",["تصمیم مستند قبلی مشخص نیست"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
