"""End-to-end second workflow with synthetic source and independent oracle."""
import json,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fractions import Fraction
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def run():
 with TemporaryDirectory() as tmp:
    root=Path(tmp);file=root/"study.csv"
    samples=[("ریاضی",35),("فیزیک",20),("ریاضی",25),("فیزیک",30),("زبان",15)]
    file.write_text("درس,دقیقه\n"+"\n".join(f"{a},{b}" for a,b in samples),encoding="utf-8")
    data=file.read_bytes()
    expected={"count":len(samples),"total":sum(b for a,b in samples),
              "groups":{k:sum(b for a,b in samples if a==k) for k in {a for a,b in samples}}}
    r=make_runtime(root);rows=[]
    def step(q,requirements,tools):
        with patch.object(r.registry,"run",wraps=r.registry.run) as calls:ans=r.handle(q)
        calls=[c.args[0] for c in calls.call_args_list if c.args]
        rows.append({"input":q,"reply":ans,"tools":calls,"passed":all(x in ans for x in requirements) and calls==tools})
    try:
        step("هدف: تحلیل ستون دقیقه از فایل study.csv بر اساس ستون درس",["هدف 1","هنوز اجرا نشده"],[])
        step("ادامه هدف ۱",["1 از ۳"],["scoped_csv_rows"])
        r.close();r=IranRuntime(root);r.internet_access.disable()
        step("اجرای هدف ۱",["تعداد: 5 | جمع: 125 | میانگین: 25","ریاضی: تعداد: 2 | جمع: 60","فیزیک: تعداد: 2 | جمع: 50"],["scoped_csv_summary","scoped_csv_summary"])
        step("وضعیت هدف ۱",["جمع: 125"],[])
        goals=r.goals.list()
    finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "tracked_working_tree_clean":not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),
            "oracle":expected,"transcript":rows,"goals":goals,"unchanged_file":data==file.read_bytes(),
            "passed":all(x["passed"] for x in rows) and data==file.read_bytes() and any(g.get("status")=="completed" for g in goals)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
