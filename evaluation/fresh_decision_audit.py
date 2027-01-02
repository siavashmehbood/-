"""Five previously unseen multi-turn planning/evidence decisions.

Capture actual public-runtime response excerpts and their full SHA-256,
not a capability percentage. Each case has a separate fresh local fixture.
Prior completed study/scheduling mechanisms are controls; quote comparisons
stress a missing decision mechanism. No external action or private inputs.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib,json,subprocess
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime
from evaluation.quote_decision_demo import quote,query

def run():
    cases=[]
    with TemporaryDirectory() as tmp:
        def scenario(name,files,body):
            root=Path(tmp)/name;root.mkdir()
            for p,s in files.items():(root/p).write_text(s,encoding="utf-8")
            r=make_runtime(root);r.internet_access.disable();turns=[]
            def step(q,need,reads=(),forbid=()):
                with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
                    ans=r.handle(q)
                got=[c.args[0] for c in spy.call_args_list if c.args]
                turns.append({"input":q,"response_excerpt":ans[:1800],"response_sha256":hashlib.sha256(ans.encode()).hexdigest(),
                    "reads":got,"passed":all(x in ans for x in need) and not any(x in ans for x in forbid) and got==list(reads)})
            def restart():
                nonlocal r
                r.close();r=IranRuntime(root);r.internet_access.disable()
            def documents(paths,term):
                for i,p in enumerate(paths,1):
                    step(f"هدف: جستجوی واژه‌های {term} در فایل {p}",[f"هدف {i}"])
                    step(f"اجرای هدف {i}",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
                step("ساخت پرونده مستند از هدف "+" و ".join(map(str,range(1,len(paths)+1))),[f"پرونده مستند {len(paths)+1}"])
            try:body(step,restart,documents)
            finally:r.close()
            cases.append({"scenario":name,"passed":all(t["passed"] for t in turns),"turns":turns})

        def study(step,restart,docs):
            step("هدف: مقایسه ستون دقیقه از فایل goals.csv با فایل done.csv بر اساس ستون درس",["هدف 1"])
            step("اجرای هدف ۱",["مقایسهٔ تأییدشده"],["scoped_csv_rows"]*2+["scoped_csv_summary"]*4)
            step("شروع برنامه جبرانی مطالعه از مقایسه ۱ با ۵۰ دقیقه",["شبکه: دقیقه 0 تا 45","فیزیک: دقیقه 45 تا 50","برنامه نویسی: عملکرد قبلی نامعلوم"])
            step("پیشرفت هدف ۲ درس شبکه مجموع ۳۰ دقیقه",["زمان باقی‌مانده: 20","فیزیک: دقیقه 0 تا 20","کسری معلوم پس از انجام پیشنهاد: 20 دقیقه"])
            restart()
            step("وضعیت هدف ۲",["زمان باقی‌مانده: 20","شبکه: 30 دقیقه"])
            step("پیشرفت هدف ۲ درس شبکه مجموع ۱۰ دقیقه",["زمان باقی‌مانده: 40","شبکه: دقیقه 0 تا 35","فیزیک: دقیقه 35 تا 40"])
        scenario("study_time_correction",{"goals.csv":"درس,دقیقه\nشبکه,60\nفیزیک,45\nبرنامه نویسی,40\n","done.csv":"درس,دقیقه\nشبکه,15\nفیزیک,20\n"},study)

        def schedule(step,restart,docs):
            docs(["tasks.txt","review.md"],"کار")
            q="برنامه کارها از پرونده ۳ کارهای آماده سازی، چاپ، بازبینی، ارسال با ۲ نفر و مهلت ۳۶ دقیقه"
            step(q,["حداقل زمان 36 دقیقه","مهلت 36 دقیقه شدنی است","کار ارسال: دقیقه 30 تا 36"])
            step(q.replace("۲ نفر","۱ نفر"),["حداقل زمان 56 دقیقه","شدنی نیست"])
            restart()
            step(q.replace("۳۶ دقیقه","۳۵ دقیقه"),["حداقل زمان 36 دقیقه","شدنی نیست","tasks.txt، سطر 1"])
        scenario("workshop_deadline",{
            "tasks.txt":"مدت کار آماده سازی: 18 دقیقه\nپیشنیاز کار آماده سازی: بدون پیشنیاز\nمدت کار چاپ: 12 دقیقه\nپیشنیاز کار چاپ: آماده سازی\n",
            "review.md":"مدت کار بازبینی: 20 دقیقه\nپیشنیاز کار بازبینی: بدون پیشنیاز\nمدت کار ارسال: 6 دقیقه\nپیشنیاز کار ارسال: چاپ، بازبینی\n"},schedule)

        def conflict(step,restart,docs):
            docs(["a.md","b.txt"],"کار")
            q="برنامه کارها از پرونده ۳ کارهای بسته بندی، بررسی با ۲ نفر و مهلت ۴۰ دقیقه"
            step(q,["برنامه کامل نمی‌سازم","مدت کار بسته بندی","ناسازگار"],forbid=("حداقل زمان",))
            restart()
            step(q,["ناسازگار","a.md، سطر 1","b.txt، سطر 1"],forbid=("حداقل زمان",))
        scenario("conflicting_task_estimates",{
            "a.md":"مدت کار بسته بندی: 15 دقیقه\nپیشنیاز کار بسته بندی: بررسی\nمدت کار بررسی: 10 دقیقه\nپیشنیاز کار بررسی: بدون پیشنیاز\n",
            "b.txt":"مدت کار بسته بندی: 25 دقیقه\nپیشنیاز کار بسته بندی: بررسی\n"},conflict)

        def quotes(step,restart,docs):
            docs(["north.txt","south.md"],"پیشنهاد")
            # 5 bulbs: North cap3; three north 3*19+20, two south 2*28+4 =137.
            q=query(3,"شمال، جنوب","لامپ مدل ک",5,140,2)
            step(q,["شمال: 3 عدد","جنوب: 2 عدد","کمترین هزینه = 137 تومان","مانده بودجه = 3 تومان","north.txt، سطر 2"])
            step(query(3,"شمال، جنوب","لامپ مدل ک",5,136,2),["کمبود بودجه = 1 تومان"])
            restart()
            step(query(3,"شمال، جنوب","لامپ مدل ک",5,140,1),["کمبود تعداد = 1 عدد"],forbid=("کمترین هزینه =",))
        scenario("delivered_cost_split",{"north.txt":quote("شمال","لامپ مدل ک",19,20,3,2),
            "south.md":quote("جنوب","لامپ مدل ک",28,4,4,1)},quotes)

        def incomplete(step,restart,docs):
            docs(["red.txt","blue.md"],"پیشنهاد")
            q=query(3,"قرمز، آبی","جعبه مدل ر",3,500,3,"تک فروشنده")
            step(q,["داده قطعی کافی نیست","هزینه نهایی ارسال پیشنهاد آبی"],forbid=("کمترین هزینه =",))
            restart()
            step(q,["داده قطعی کافی نیست"],forbid=("کمترین هزینه =",))
        scenario("missing_delivery_cost",{"red.txt":quote("قرمز","جعبه مدل ر",55,10,5,1),
            "blue.md":"\n".join(x for x in quote("آبی","جعبه مدل ر",40,0,5,2).splitlines() if not x.startswith("هزینه"))+"\n"},incomplete)
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"cases":cases,
        "passed":sum(c["passed"] for c in cases)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
