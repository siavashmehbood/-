"""Three selected synthetic notices -> persistent multi-key evidence dossier."""
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

KIND="text_evidence_dossier"
CREATE="ساخت پرونده مستند از هدف ۱ و ۲ و ۳"
QUERY="پاسخ مستند پرونده ۴ کلیدهای زمان آزمون آمار، مکان آزمون آمار، وسایل آزمون آمار، استاد آزمون آمار"


def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        (root/"notice.md").write_text("زمان آزمون آمار: پنجشنبه\nمکان آزمون آمار: سالن ۲\nوسایل آزمون آمار: مداد\n",encoding="utf-8")
        (root/"class.txt").write_text("زمان آزمون آمار: شنبه\nمکان آزمون آمار: سالن 2\n",encoding="utf-8")
        (root/"reminder.md").write_text("زمان آزمون آمار: پنجشنبه\nمکان آزمون آمار: سالن ۲\n",encoding="utf-8")
        r=make_runtime(root);r.internet_access.disable();turns=[]
        def step(cmd,need,reads=(),forbid=()):
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
                output=r.handle(cmd)
            observed=[c.args[0] for c in spy.call_args_list if c.args]
            turns.append({"input":cmd,"answer":output,"reads":observed,
                          "dossiers":len([g for g in r.goals.list() if g.get("kind")==KIND]),
                          "passed":all(t in output for t in need) and not any(t in output for t in forbid) and observed==list(reads)})
        try:
            for gid,path in enumerate(("notice.md","class.txt","reminder.md"),1):
                step(f"هدف: جستجوی واژه‌های آزمون آمار در فایل {path}",[f"هدف {gid}"])
                step(f"اجرای هدف {gid}",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
            step(CREATE,["پرونده مستند 4","3 شاهد تاریخی","notice.md","class.txt","reminder.md"])
            step("ساخت پرونده مستند از هدف ۳ و ۲ و ۱",["پرونده مستند 4"])
            r.close();(root/"notice.md").write_text("زمان آزمون آمار: دوشنبه\n",encoding="utf-8")
            r=IranRuntime(root);r.internet_access.disable()
            step("وضعیت پرونده مستند ۴",["پرونده مستند 4","Notice".lower()+".md","شواهد تاریخی"])
            step(QUERY,["زمان آزمون آمار: تعارض","مکان آزمون آمار: سالن ۲","وسایل آزمون آمار: مداد","استاد آزمون آمار: بدون شاهد",
                        "پنجشنبه","شنبه","دست‌کم دو فایل با مسیر و محتوای متفاوت","notice.md، سطر 1","class.txt، سطر 1","هیچ اقدام یا یادگیری انجام نشد"],forbid=("دوشنبه",))
            step("پاسخ مستند پرونده ۴ کلید ظرفیت کلاس",["شاهد ناقص"],forbid=("مقدار ثبت‌شده:",))
            step("پاسخ مستند پرونده ۹ کلید زمان آزمون آمار",["پروندهٔ مستند معتبر"])
            # The same file receipts and scope remain fixed after restart.
            step("وضعیت هدف ۴",["پرونده مستند 4","شواهد تاریخی"])
        finally:r.close()
        return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                "transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
