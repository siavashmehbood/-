"""Actual two CSV receipts, conversational scenario changes and no side effects."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from core.decision_revision import KEY
from core.turn_input import TurnInput
from evaluation.numeric_evidence_demo import fixture,QUESTION,PREFIX
from runtime.app import IranRuntime

def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp);r=fixture(root);turns=[]
        def step(q,need,*,success=False,check=None,scope=None):
            before=r.goals.list();runner=r.autonomous_supervisor.goal_runner.snapshot()
            gate=r.learning_gate.stats();xp=r.effect_learning.stats()["xp"]
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:a=r.handle(q)
            receipt=r.cognitive_system.last_output.get("numeric_evidence_receipt")
            actual=r.dialogue.state.references.get(KEY)
            turns.append({"input":str(q),"answer":a,"receipt":receipt,"scope":actual,
                          "tools":[c.args[0] for c in spy.call_args_list],"unchanged_goals":before==r.goals.list(),
                          "passed":all(x in a for x in need) and not spy.called and before==r.goals.list()
                          and runner==r.autonomous_supervisor.goal_runner.snapshot() and gate==r.learning_gate.stats()
                          and xp==r.effect_learning.stats()["xp"] and bool(receipt)==success
                          and (scope is None or bool(actual)==scope) and (check is None or check(receipt))})
            return receipt
        try:
            step("اگه هزینه ۲۰ درصد بیشتر بشه چی؟",["تصمیم مستند قبلی مشخص نیست"],scope=False)
            first=step(QUESTION,["مازاد درآمد بر هزینه: 90 تومان"],success=True,scope=True)
            def expected(p,t,c,n,s):
                return lambda r:bool(r and first and r["sources"]==first["sources"] and
                    r["question"]["cost_increase"]==p and r["question"]["threshold"]==t and
                    r["result"]["scenario"]["cost"]==c and r["result"]["scenario"]["net"]==n and r["result"]["scenario"]["slack"]==s)
            step("اگه هزینه ۲۰ درصد بیشتر بشه چی؟",["همان مشاهده‌های 2 و 3","50 به 20","نتیجه قبلی:","کمبود 10 تومان","مازاد درآمد بر هزینه: 108 تومان","ظرفیت افزایش هزینه تا حداقل مازاد: 8 تومان"],
                 success=True,scope=True,check=expected("20","100","72","108","8"))
            step("حداقل مازاد رو ۸۰ کن",["100 به 80","نتیجه قبلی:","ظرفیت افزایش هزینه تا حداقل مازاد: 28 تومان"],success=True,scope=True,check=expected("20","80","72","108","28"))
            step("اگه ۲۰ درصد بیشتر بشه چی؟",["کدام پارامتر","تصمیم قبلی بدون تغییر"],scope=True)
            step("حداقل مازاد رو ۸۰ ریال کن",["واحد هدف با واحد انتخاب‌شدهٔ تصمیم قبلی سازگار نیست"],scope=True)
            step("اگه هزینه ۲۲٫۵ درصد بیشتر بشه چی؟",["20 به 45/2","مازاد درآمد بر هزینه: 213/2 تومان"],success=True,scope=True,check=expected("45/2","80","147/2","213/2","53/2"))
            # No live source freshness; the same typed scope survives restart.
            (root/"sales.csv").unlink();(root/"costs.csv").write_text("مبلغ,دسته\n900,کتاب\n",encoding="utf-8")
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step("حداقل مازاد رو ۱۰۶٫۵ تومن کن",["80 به 213/2","مازاد درآمد بر هزینه: 213/2 تومان","ظرفیت افزایش هزینه تا حداقل مازاد: 0 تومان"],
                 success=True,scope=True,check=expected("45/2","213/2","147/2","213/2","0"))
            step("اگر بدون افزایش هزینه باشه چی؟",["به بدون افزایش","مازاد درآمد بر هزینه: 120 تومان"],success=True,scope=True,
                 check=lambda r:r and r["question"]["cost_increase"]=="" and "scenario" not in r["result"])
            step("اگه هزینه ۰ درصد بیشتر بشه چی؟",["0 درصد","مازاد درآمد بر هزینه: 120 تومان"],success=True,scope=True,check=expected("0","213/2","60","120","27/2"))
            step("سلام",["سلام"],scope=False)
            step("حداقل مازاد رو ۸۰ کن",["تصمیم مستند قبلی مشخص نیست"],scope=False)
            step(QUESTION,["مازاد درآمد بر هزینه: 90 تومان"],success=True,scope=True)
            step(TurnInput("اگه هزینه ۲۰ درصد بیشتر بشه چی؟","voice"),["هنوز اجرا نشده"],scope=False)
            step("حداقل مازاد رو ۸۰ کن",["تصمیم مستند قبلی مشخص نیست"],scope=False)
            step(QUESTION,["مازاد درآمد بر هزینه: 90 تومان"],success=True,scope=True)
            old=r.dialogue.state.references.get(KEY)
            r.handle("بازگشایی کار تاییدشده در برنامه ۱ کار جستجوی هزینه")
            # Artificially restore the expired scope to demonstrate proof revalidation.
            if old:r.dialogue.state.references[KEY]=old
            step("اگه هزینه ۲۰ درصد بیشتر بشه چی؟",["شواهد یا زمینهٔ تصمیم قبلی قابل تأیید نیست"],scope=False)
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(x["passed"] for x in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
