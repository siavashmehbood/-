"""Independent synthetic linear equation cases and scoped explanations."""
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime


def run():
    turns=[]
    with TemporaryDirectory() as tmp:
        root=Path(tmp);r=make_runtime(root);r.internet_access.disable()
        def step(cmd,need,forbid=()):
            out=r.handle(cmd)
            turns.append({"input":cmd,"answer":out,"reasoning_status":r.dialogue.last_trace.reasoning_status,
                          "passed":all(t in out for t in need) and not any(t in out for t in forbid)})
        try:
            step("معادله 3x+7=28 را حل کن",["3x = 21","x = 7","طرف چپ = 28؛ طرف راست = 28"])
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step("چرا تقسیم کردی؟",["ضریب x برابر 3","تساوی را حفظ","x = 7"])
            step("چرا از دو طرف کم کردی؟",["یک مقدار یکسان","x = 7"])
            step("معادله ۲(x−۳)=x+۱ را حل کن",["2x − 6 = x + 1","به هر دو طرف 6 اضافه","x = 7"])
            step("معادله -4x+2=2x+9 را حل کن",["x = -7/6","طرف چپ = 20/3؛ طرف راست = 20/3"])
            step("معادله (x+1)/3=5/2 را حل کن",["x = 13/2","طرف چپ = 5/2؛ طرف راست = 5/2"])
            step("معادله 2(x+1)=2x+2 را حل کن",["0 = 0","بی‌نهایت جواب"])
            step("معادله 2x+2=2x+3 را حل کن",["0 = 1","هیچ جوابی ندارد"])
            step("چرا تقسیم کردی؟",["تقسیم بر صفر تعریف‌نشده"])
            step("معادله x*x=4 را حل کن",["UNKNOWN:","غیرخطی"],("x = 2",))
            step("معادله 1/x=3 را حل کن",["UNKNOWN:","مخرج"])
            step("معادله x/2=3 را حل کن و پایتخت ایران کجاست؟",["x = 6","تهران"])
            step("معادله 2x=6 را حل کن و ماشین حساب رو باز کن",["x = 3","اجرا نکردم"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
