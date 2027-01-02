"""Educational finite chance exercises; no wagers or real-world prediction."""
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
            step("یک تاس سالم می‌اندازیم. احتمال عدد بزرگ‌تر از ۴ چقدر است؟",["2/6 = 1/3","(5)، (6)"])
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step("حالا احتمال عدد زوج در همین تاس چقدره؟",["3/6 = 1/2","2، 4، 6"])
            step("حالا احتمال عدد زوج و بزرگ‌تر از ۳ در همین تاس چقدره؟",["2/6 = 1/3","4، 6"])
            step("یک تاس سالم می‌اندازیم. احتمال عدد ۱ یا ۶ چقدره؟",["2/6 = 1/3"])
            step("یک تاس سالم می‌اندازیم. احتمال عدد نابرابر با ۲ چقدره؟",["5/6 = 5/6"])
            step("یک تاس سالم می‌اندازیم. احتمال عدد بزرگ‌تر از ۶ چقدر است؟",["0/6 = 0"])
            step("یک تاس سالم می‌اندازیم. احتمال عدد حداقل ۱ چقدر است؟",["6/6 = 1"])
            step("دو تاس سالم و مستقل می‌اندازیم؛ احتمال مجموع دو تاس برابر ۷ چقدر است؟",["6/36 = 1/6","(1،6)","(6،1)"])
            step("دو تاس سالم می‌اندازیم؛ احتمال مجموع دو تاس برابر ۷ چقدر است؟",["UNKNOWN:","مستقل"],("6/36",))
            step("مستقل هستند",["6/36 = 1/6"])
            step("یک سکه می‌اندازیم. احتمال شیر آمدن چقدر است؟",["UNKNOWN:","سالم"])
            step("سالم است",["1/2 = 1/2"])
            step("سه سکه سالم و مستقل می‌اندازیم. احتمال تعداد شیر برابر ۲ چقدر است؟",["3/8 = 3/8"])
            step("در یک کیسه ۳ مهره قرمز و ۲ مهره آبی داریم؛ ۲ مهره بدون جایگذاری به تصادف برمی‌داریم. احتمال تعداد مهره‌های قرمز برابر ۱ چقدر است؟",["12/20 = 3/5"])
            step("در یک کیسه ۳ مهره قرمز و ۲ مهره آبی داریم؛ ۲ مهره با جایگذاری به تصادف برمی‌داریم. احتمال تعداد مهره‌های قرمز برابر ۱ چقدر است؟",["12/25 = 12/25"])
            step("در یک کیسه ۳ مهره قرمز و ۲ مهره آبی داریم؛ ۲ مهره به تصادف برمی‌داریم. احتمال تعداد قرمز برابر ۱ چقدر است؟",["UNKNOWN:","با جایگذاری","بدون جایگذاری"])
            step("بدون جایگذاری",["12/20 = 3/5"])
            step("یک تاس سالم می‌اندازیم. احتمال عدد ۶ چقدر است و ماشین حساب رو باز کن",["1/6","اجرا نکردم"])
            step("پایتخت ایران کجاست؟",["تهران"])
            step("حالا احتمال عدد زوج در همین تاس چقدره؟",["UNKNOWN:","دوباره"],("3/6",))
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
        "transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
