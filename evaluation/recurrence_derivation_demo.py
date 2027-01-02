"""Three public synthetic lessons: index, affine transfer, concept contrast."""
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime

ARITH="رابطه بازگشتی a₁=4 و aₙ=aₙ₋₁+5 تا جمله 10 را مرحله به مرحله درس بده"
AFFINE="رابطه بازگشتی a1=2 و an=3*a(n-1)+2 تا جمله 4 را درس بده"


def run():
    turns=[]
    with TemporaryDirectory() as tmp:
        root=Path(tmp);r=make_runtime(root);r.internet_access.disable()
        def step(cmd,need,forbid=()):
            out=r.handle(cmd);trace=r.dialogue.last_trace
            turns.append({"input":cmd,"answer":out,"reasoning_status":trace.reasoning_status,
                          "passed":all(t in out for t in need) and not any(t in out for t in forbid)})
        try:
            step(ARITH,["1 | 4","2 | 9","چند حرکت"],("= 49","فرمول صریح:"))
            step("۱۰",["خود شمارهٔ جمله","فاصله"],("= 49",))
            step("چرا n-2",["10−2=8","نه کم کردن 2"])
            step("۹",["درسته","9 حرکت","مقدار جمله"])
            step("۵۴",["یک حرکت بیشتر"],("= 49",))
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step("۴۹",["درسته","9 جایگذاری","= 49"])
            step("با یه مثال خیلی آسون توضیح بده",["شماره جمله:","مقدار جمله:","49"])
            step("چجوری به جواب رسیدیم",["بعد از k جایگذاری","= 49"])
            step("پایتخت ایران کجاست؟",["تهران"],("جایگذاری",))
            step(AFFINE,["1 | 2","2 | 8","3 | 26","چند حرکت"],("= 80",))
            step("۲",["یک حرکت کمتر"],("= 80",))
            step("۳",["درسته","در 3 ضرب کن و سپس 2 را جمع کن"])
            step("۲۶",["یک حرکت کمتر"],("= 80",))
            step("۸۰",["(9) × a(2) + (8)","(27) × a(1) + (26)","بخش ثابت","= 80"])
            step("رابطه بازگشتی با جمله اول ۷ و ضریب ۲ و مقدار ثابت ۳ تا جمله ۵ را درس بده",["1 | 7","چند حرکت"],("= 157",))
            step("۴",["درسته","4 حرکت"])
            step("۱۵۷",["درسته","= 157"])
            step("فرق رابطه بازگشتی و فرمول صریح دنباله چیه؟",["جملهٔ قبلی","مستقیم"])
            step("با یه مثال خیلی آسون توضیح بده",["3 → 5 → 7 → 9"],("جایگذاری:",))
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
