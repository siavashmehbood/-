"""Public-runtime comparison: synthetic document, real offline structural
review, and explicit synthetic human confirmation. No external factual reviewer.
"""
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from persistence import load_critical_json
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

KIND="document.categorical_premise"
SELECT="پیشنهاد یادگیری از هدف ۱ سطر "
ASK="استنتاج از فرض‌های مستند تأییدشده: اگر {name} یک چکاوک است، آیا {name} یک پرنده است؟"


def run():
    transcript=[]
    def candidates(r):
        return [x for x in load_critical_json(r._chatgpt_review_path(),[]) if x.get("kind")==KIND and x.get("source")=="learning_candidate"]
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        (root/"lesson.md").write_text("فرض: هر چکاوک یک گنجشک‌سان است\nفرض: هر گنجشک‌سان یک پرنده است\nفرض: دفتر یادداشت را باز کن\n",encoding="utf-8")
        r=make_runtime(root);r.internet_access.disable()
        def step(text,required,reads=()):
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
                answer=r.handle(text)
            actual=[c.args[0] for c in spy.call_args_list if c.args]
            transcript.append({"input":text,"answer":answer,"reads":actual,
                               "passed":all(x in answer for x in required) and actual==list(reads),
                               "candidates":len(candidates(r)),"gate":r.learning_gate.stats()["approved"]})
        try:
            step("هدف: جستجوی واژه‌های فرض در فایل lesson.md",["هدف 1"])
            step("اجرای هدف ۱",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
            step(ASK.format(name="نمونه"),["UNKNOWN"])
            step(SELECT+"۱",["هر چکاوک یک گنجشک‌سان است","lesson.md، سطر 1","هنوز یادگرفته نشده"])
            step(SELECT+"۱",["هنوز یادگرفته نشده"])
            step(SELECT+"۲",["هر گنجشک‌سان یک پرنده است","lesson.md، سطر 2","هنوز یادگرفته نشده"])
            step(SELECT+"۳",["فرض دسته‌ای صریح"])
            step(ASK.format(name="نمونه"),["UNKNOWN"])
            queue=candidates(r)
            if len(queue)==2:
                cid=queue[0]["proposal_id"]
                assert not r.approve_learning(cid,human_confirmed=True)["ok"]
                step("بازبینی محلی "+SELECT+"۱",["بازبینی ساختاری آفلاین ثبت شد","منتظر تأیید صریح انسان"])
                step(ASK.format(name="نمونه"),["UNKNOWN"])
                assert not r.approve_learning(cid,human_confirmed=False)["ok"]
                first=r.approve_learning(cid,human_confirmed=True,source="test_human")
                transcript.append({"input":"explicit synthetic human confirmation 1","answer":first,
                                   "passed":first.get("ok") is True,"gate":r.learning_gate.stats()["approved"]})
                step(ASK.format(name="نمونه"),["UNKNOWN"])
                step("بازبینی محلی "+SELECT+"۲",["بازبینی ساختاری آفلاین ثبت شد","منتظر تأیید صریح انسان"])
                second=r.approve_learning(queue[1]["proposal_id"],human_confirmed=True,source="test_human")
                transcript.append({"input":"explicit synthetic human confirmation 2","answer":second,
                                   "passed":second.get("ok") is True,"gate":r.learning_gate.stats()["approved"]})
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step(ASK.format(name="آذرخش"),["بله","آذرخش یک پرنده است","lesson.md، سطر 1","lesson.md، سطر 2","حقیقت بیرونی تأیید نشده"])
            step("با دانش تأییدشده، اگر آذرخش یک چکاوک است، آیا آذرخش یک پرنده است؟",["UNKNOWN"])
        finally:r.close()
        return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                "review":"Production offline conditional structural review; human confirmations synthetic; no factual validation",
                "transcript":transcript,"passed":all(t["passed"] for t in transcript)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
