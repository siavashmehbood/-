"""Real offline evidence retrieval, source path, exact line, restart."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def run():
 with TemporaryDirectory() as tmp:
    root=Path(tmp);file=root/"notes.md"
    body="جلسه دوشنبه درباره شبکه بود.\nبرای آزمون آمار، فصل احتمال خوانده شود.\nآمار بدون تمرین کافی نیست.\nآزمون آمار پنجشنبه برگزار می‌شود.\nآزمون فیزیک جمعه است.\n"
    file.write_text(body,encoding="utf-8");original=file.read_bytes()
    r=make_runtime(root);turns=[]
    def step(q,required,reads):
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:answer=r.handle(q)
        observed=[[c.args[0],c.kwargs.get("scope")] for c in spy.call_args_list if c.args]
        turns.append({"input":q,"answer":answer,"reads":observed,"passed":all(x in answer for x in required) and observed==reads})
    try:
        step("هدف: جستجوی واژه‌های آزمون آمار در فایل notes.md",["هدف 1","هنوز اجرا نشده"],[])
        step("ادامه هدف ۱",["1 از ۳"],[["scoped_text_lines","notes.md"]])
        r.close();r=IranRuntime(root);r.internet_access.disable()
        step("اجرای هدف ۱",["تعداد سطرهای منطبق: 2","سطر 2: برای آزمون آمار، فصل احتمال خوانده شود.","سطر 4: آزمون آمار پنجشنبه برگزار می‌شود.","تطابق واژگانی"],[["scoped_text_evidence","notes.md"]]*2)
        step("وضعیت هدف ۱",["سطر 4: آزمون آمار پنجشنبه برگزار می‌شود."],[])
        step("هدف: جستجوی واژه‌های زیست شناسی در فایل notes.md",["هدف 2"],[])
        step("اجرای هدف ۲",["تعداد سطرهای منطبق: 0","شاهدی نیافتم"],[["scoped_text_lines","notes.md"],["scoped_text_evidence","notes.md"],["scoped_text_evidence","notes.md"]])
        goals=r.goals.list()
    finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"oracle":{"matching_lines":[2,4],"match_count":2},"transcript":turns,"untouched":file.read_bytes()==original,"goals":goals,"passed":all(t["passed"] for t in turns) and file.read_bytes()==original}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
