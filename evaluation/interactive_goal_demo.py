"""Novel end-to-end goal demo, real fixture filesystem, no external models."""
import json,subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def run():
    with TemporaryDirectory() as tmp:
        root=Path(tmp);folder=root/"نمونه گزارش";folder.mkdir()
        (folder/"plan.txt").write_bytes(b"x"*120)
        (folder/"main.py").write_bytes(b"x"*400)
        (folder/"summary.md").write_bytes(b"x"*70)
        (folder/"sub").mkdir();(folder/"sub"/"task.txt").write_bytes(b"x"*10)
        expected={p.relative_to(folder).as_posix():p.stat().st_size for p in folder.rglob("*") if p.is_file()}
        r=make_runtime(root);rows=[]
        def step(q,required,expected_reads):
            with patch.object(r.registry,"run",wraps=r.registry.run) as calls:
                a=r.handle(q)
            reads=[c.args[0] for c in calls.call_args_list if c.args]
            rows.append({"input":q,"reply":a,"actual_tools":reads,"expected_tools":expected_reads,
                         "passed":all(x in a for x in required) and reads==expected_reads})
        try:
            step("هدف: گزارش فایل‌های پوشه نمونه گزارش",["هدف 1","هنوز اجرا نشده","معیار"],[])
            step("ادامه هدف ۱",["1 از ۳"],["scoped_project_inventory"])
            step("وضعیت هدف ۱",["1 از ۳"],[])
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step("اجرای هدف ۱",["تعداد فایل‌ها: 4 | حجم کل: 600 بایت","main.py: 400","plan.txt: 120"],["scoped_project_summary","scoped_project_summary"])
            step("وضعیت هدف ۱",["گزارش تأییدشده","600 بایت"],[])
            goals=r.goals.list()
        finally:r.close()
        current={p.relative_to(folder).as_posix():p.stat().st_size for p in folder.rglob("*") if p.is_file()}
        return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                "tracked_working_tree_clean":not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),
                "fixture_oracle":expected,"transcript":rows,"stored_goals":goals,
                "unchanged_fixture":current==expected,"passed":all(x["passed"] for x in rows) and current==expected and any(g.get("status")=="completed" for g in goals)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
