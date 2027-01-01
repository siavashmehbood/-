"""Selected document premises yield conditional proof, not claimed world truth."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def run():
 with TemporaryDirectory() as tmp:
    root=Path(tmp);p=root/"rules.md";q=root/"cases.txt"
    p.write_text("فرض: هر سپر یک آذر است\nفرض: هر آذر یک باران است\nفرض: هیچ باران یک مهر نیست\n",encoding="utf-8")
    q.write_text("فرض: نیلو یک سپر است\nفرض: نیلو یک باران نیست\n",encoding="utf-8")
    r=make_runtime(root);turns=[]
    def step(cmd,need,reads):
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:ans=r.handle(cmd)
        observed=[c.args[0] for c in spy.call_args_list if c.args]
        turns.append({"input":cmd,"answer":ans,"reads":observed,"passed":all(x in ans for x in need) and observed==reads})
    try:
        for i,name in enumerate(("rules.md","cases.txt"),1):
            step(f"هدف: جستجوی واژه‌های فرض در فایل {name}",[f"هدف {i}"],[])
            step(f"اجرای هدف {i}",["تطابق واژگانی تأییدشده"],["scoped_text_lines","scoped_text_evidence","scoped_text_evidence"])
        r.close();r=IranRuntime(root);r.internet_access.disable()
        step("استنتاج مستند از هدف ۱ سطر ۱ و هدف ۱ سطر ۲ و هدف ۲ سطر ۱: آیا نیلو یک باران است؟",
             ["بله","نیلو یک باران است","rules.md، سطر 1","rules.md، سطر 2","cases.txt، سطر 1","مشروط به فرض‌های انتخابی"],[])
        step("استنتاج مستند از هدف ۱ سطر ۱ و هدف ۱ سطر ۲ و هدف ۱ سطر ۳ و هدف ۲ سطر ۱: آیا نیلو یک مهر است؟",
             ["خیر","نیلو یک مهر نیست","rules.md، سطر 3"],[])
        step("استنتاج مستند از هدف ۱ سطر ۲ و هدف ۲ سطر ۱: آیا نیلو یک باران است؟",
             ["UNKNOWN","نبودِ اثبات"],[])
        step("استنتاج مستند از هدف ۱ سطر ۱ و هدف ۱ سطر ۲ و هدف ۲ سطر ۱ و هدف ۲ سطر ۲: آیا نیلو یک باران است؟",
             ["متناقض","cases.txt، سطر 2"],[])
        p.write_text("فرض: هر سپر یک مهر است\n",encoding="utf-8")
        step("استنتاج مستند از هدف ۱ سطر ۱ و هدف ۱ سطر ۲ و هدف ۲ سطر ۱: آیا نیلو یک باران است؟",
             ["بله","شواهد تاریخی"],[])
    finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"oracle":["ENTAILED","REFUTED","UNKNOWN","CONFLICT","ENTAILED"],"transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
