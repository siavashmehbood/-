"""Descriptive statistics through public handle, including restart clarification."""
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
            step("میانگین و میانه داده های ۷، ۱۲، ۱۲، ۱۰ را حساب کن",["میانگین = 41/4","میانه = 11","دو دادهٔ وسط"])
            step("میانگین داده های ۱٫۲، −۲٫۴، ۳٫۶ را حساب کن",["میانگین = 4/5"])
            step("واریانس داده های ۲، ۴، ۶ را حساب کن",["نمونه","جامعه","داده‌ها را حفظ کردم"],("واریانس = ",))
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step("نمونه",["واریانس نمونه = 4","مخرج برای نمونه n−1 = 2"])
            step("حالا واریانس جامعه همین داده ها را حساب کن",["واریانس جامعه = 8/3","مخرج برای جامعه n = 3"])
            step("انحراف معیار جامعه همین داده ها را حساب کن",["√(8/3) ≈ 1.6330"])
            step("از کجا مطمئنی؟",["محاسبهٔ محلی"])
            step("میانگین وزنی مقادیر ۲، ۸، ۱۴ با وزن های ۱، ۲، ۳ را حساب کن",["مجموع وزن‌ها = 6","میانگین وزنی = 10"])
            step("واریانس نمونه داده های ۳ را حساب کن",["UNKNOWN:","دست‌کم دو مشاهده"])
            step("میانگین داده های ۲، ۴، ۶ را حساب کن و پایتخت ایران کجاست؟",["میانگین = 4","تهران"])
            step("میانگین داده های ۲، ۴، ۶ را حساب کن و ماشین حساب رو باز کن",["میانگین = 4","اجرا نکردم"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
