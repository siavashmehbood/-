"""Use actual verified CSV results to answer new, historical numerical questions."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.verified_task_completion_demo import fixture as plan_fixture
from evaluation.plan_chain_demo import CONFIRM,token
from runtime.app import IranRuntime

CHAIN=("پیش نمایش زنجیره تکمیل برنامه ۱؛ کار جستجوی فروش: تحلیل فایل sales.csv ستون مبلغ، گروه بندی ستون دسته؛ "
       "کار جستجوی هزینه: تحلیل فایل costs.csv ستون مبلغ، گروه بندی ستون دسته")
SALES="مبلغ,دسته\n100,کتاب\n50,دفتر\n30,کتاب\n"
COSTS="مبلغ,دسته\n30,کتاب\n20,دفتر\n10,کتاب\n"
PREFIX="سنجش شواهد عددی مشاهده ۲ ستون مبلغ دامنه کل واحد تومان؛ مشاهده ۳ ستون مبلغ دامنه کل واحد تومان؛ "
QUESTION=PREFIX+"فرض اول درآمد و دوم هزینه هم دوره و هم دامنه، حداقل مازاد ۱۰۰؛ افزایش فرضی هزینه ۵۰ درصد"

def fixture(root,sales=SALES,costs=COSTS):
    r=plan_fixture(root)
    (root/"sales.csv").write_text(sales,encoding="utf-8")
    (root/"costs.csv").write_text(costs,encoding="utf-8")
    a=r.handle(CHAIN)
    assert "هر دو قدم مجاز با رسید مستقل تکمیل شدند" in r.handle(CONFIRM+token(a))
    return r

def run():
    with TemporaryDirectory() as t:
        root=Path(t);r=fixture(root);turns=[]
        def step(q,needs,*,success=True,check=None):
            before=r.goals.list();gate=r.learning_gate.stats();xp=r.effect_learning.stats()["xp"]
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:a=r.handle(q)
            receipt=r.cognitive_system.last_output.get("numeric_evidence_receipt")
            calls=[c.args[0] for c in spy.call_args_list]
            turns.append({"input":q,"answer":a,"receipt":receipt,"tool_calls":calls,"unchanged_goals":before==r.goals.list(),
                          "passed":all(x in a for x in needs) and bool(receipt)==success and not calls
                          and before==r.goals.list() and gate==r.learning_gate.stats() and xp==r.effect_learning.stats()["xp"]
                          and (check is None or check(receipt))})
            return receipt
        try:
            step(PREFIX+"اختلاف جمع",["اختلاف اول − دوم = 180 − (60) = 120 تومان"])
            step(PREFIX+"نسبت جمع",["نسبت اول به دوم = 180 ÷ 60 = 3"])
            step(PREFIX+"مقایسه میانگین",["اختلاف اول − دوم = 60 − (20) = 40","مقدار اول بیشتر است"])
            step(PREFIX.replace("دامنه کل","دامنه گروه دسته مقدار کتاب")+"اختلاف جمع",["اختلاف اول − دوم = 130 − (40) = 90 تومان"])
            step(PREFIX.replace("واحد تومان","واحد ردیف")+"مقایسه تعداد",["دو مقدار برابرند","3 − (3) = 0 ردیف"])
            step(PREFIX.replace("واحد تومان","واحد ریال",1)+"اختلاف جمع",["واحد دو شاهد یکسان نیست"],success=False)
            step(PREFIX.replace("ستون مبلغ","ستون قیمت",1)+"اختلاف جمع",["ستون در مشاهده 2"],success=False)
            step(PREFIX.replace("دامنه کل","دامنه گروه دسته مقدار غایب",1)+"اختلاف جمع",["گروه غایب صفر نیست"],success=False)
            step(PREFIX.replace("مشاهده ۳","مشاهده ۲")+"اختلاف جمع",["دو مشاهدهٔ مستقل متفاوت"],success=False)
            step(PREFIX.replace("واحد تومان","") +"اختلاف جمع",["دو رسید، ستون و دامنه و واحد را دقیق تعیین کن"],success=False)
            step(PREFIX.replace("دامنه کل","دامنه گروه دسته مقدار کتاب",1)+"فرض اول درآمد و دوم هزینه هم دوره و هم دامنه، حداقل مازاد ۱۰",["دامنه‌های انتخابی"],success=False)
            receipt=step(QUESTION,["مازاد درآمد بر هزینه: 120 تومان","ظرفیت افزایش هزینه تا حداقل مازاد: 20 تومان",
                                  "افزایش فرضی هزینه 50 درصد","مازاد درآمد بر هزینه: 90 تومان","حداقل افزایش درآمد یا کاهش هزینه لازم: 10 تومان",
                                  "لزوماً سود واقعی نیست"],check=lambda r:r and r["result"]["base"]["meets"] and not r["result"]["scenario"]["meets"])
            # The receipt proves historical values, never updated content.
            (root/"sales.csv").unlink();(root/"costs.csv").write_text("مبلغ,دسته\n900,کتاب\n",encoding="utf-8")
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step(QUESTION,["بدون خواندن تازه","مازاد درآمد بر هزینه: 120 تومان","نه صحت یا تازگی فعلی منبع"],check=lambda r:r==receipt)
            step(QUESTION.replace("حداقل مازاد ۱۰۰","حداقل مازاد ۸۰"),["شرط عددی برقرار است","ظرفیت افزایش هزینه تا حداقل مازاد: 10 تومان"],check=lambda r:r and r["result"]["scenario"]["meets"])
            r.handle("بازگشایی کار تاییدشده در برنامه ۱ کار جستجوی هزینه")
            step(QUESTION,["معیار مستقل مشاهده 3 دیگر فعال نیست"],success=False)
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(x["passed"] for x in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
