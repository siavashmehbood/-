"""Public runtime: grounded answer, conflict, unknown, no extra reads."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def run():
 with TemporaryDirectory() as tmp:
    root=Path(tmp)
    p=root/"course.md";q=root/"updated.txt"
    p.write_text("زمان آزمون آمار: پنجشنبه\nمکان آزمون آمار: سالن ۲\nزمان آزمون فیزیک: جمعه\n",encoding="utf-8")
    q.write_text("زمان آزمون آمار: شنبه\nمکان آزمون آمار: سالن ۲\nآزمون آمار را مرور کنید.\n",encoding="utf-8")
    original=[x.read_bytes() for x in (p,q)]
    r=make_runtime(root);turns=[]
    def step(cmd,need,reads):
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:ans=r.handle(cmd)
        observed=[c.args[0] for c in spy.call_args_list if c.args]
        turns.append({"input":cmd,"answer":ans,"reads":observed,"passed":all(x in ans for x in need) and observed==reads})
    try:
        for i,name in enumerate(("course.md","updated.txt"),1):
            step(f"هدف: جستجوی واژه‌های آزمون آمار در فایل {name}",[f"هدف {i}"],[])
            step(f"اجرای هدف {i}",["تطابق واژگانی تأییدشده"],["scoped_text_lines","scoped_text_evidence","scoped_text_evidence"])
        r.close();r=IranRuntime(root);r.internet_access.disable()
        step("پاسخ مستند کلید زمان آزمون آمار از هدف ۱",["مقدار ثبت‌شده: پنجشنبه","course.md، سطر 1"],[])
        step("پاسخ مستند کلید زمان آزمون آمار از هدف ۱ و ۲",["اطلاعات ناسازگار","پنجشنبه","شنبه","course.md، سطر 1","updated.txt، سطر 1"],[])
        step("پاسخ مستند کلید مکان آزمون آمار از هدف ۱ و ۲",["مقدار ثبت‌شده: سالن ۲","دو منبع انتخاب‌شده هم‌خوان‌اند"],[])
        step("پاسخ مستند کلید استاد آزمون آمار از هدف ۱ و ۲",["شاهد ساختاریافته‌ای نیافتم"],[])
        p.write_text("زمان آزمون آمار: دوشنبه\n",encoding="utf-8")
        step("پاسخ مستند کلید زمان آزمون آمار از هدف ۱",["مقدار ثبت‌شده: پنجشنبه","شواهد تاریخی"],[])
        goals=r.goals.list()
    finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"oracle":{"one":"پنجشنبه","conflict":["پنجشنبه","شنبه"],"agreement":"سالن ۲","missing":"استاد آزمون آمار"},"transcript":turns,"goals":goals,"passed":all(t["passed"] for t in turns),"source_2_unchanged":q.read_bytes()==original[1]}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
