"""Public runtime: concept comparisons and source-backed mechanisms."""
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime


def run():
    turns=[]
    with TemporaryDirectory() as tmp:
        root=Path(tmp);r=make_runtime(root);r.internet_access.disable()
        def step(cmd,need,forbid=(),tools=()):
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:out=r.handle(cmd)
            observed=[c.args[0] for c in spy.call_args_list if c.args]
            turns.append({"input":cmd,"answer":out,"tools":observed,
                          "status":r.dialogue.last_trace.reasoning_status,
                          "passed":all(t in out for t in need) and not any(t in out for t in forbid) and observed==list(tools)})
        try:
            step("فرق پایتون و Django چیه؟",["زبان برنامه","چارچوب وب","Django از پایتون","docs.python.org","djangoproject.com"])
            step("از کجا می‌دونی؟",["docs.python.org","djangoproject.com","بررسی بیرونی تازه انجام نشده"])
            step("فرق جنگو و فلسک چیه؟",["هر دو، چارچوب وب","زبان پایه: هر دو، پایتون","WSGI"])
            step("فرق تبخیر و میعان چیه؟",["مایع به گاز","گاز به مایع","openstax.org"])
            step("فرق تبخیر و جوشیدن چیه؟",["سطح مایع","درون مایع","کمتر از نقطه جوش","فشار بخار"])
            step("چرا آب تبخیر می‌شود؟",["مولکول","انرژی","جاذبه","سطح","کمتر از نقطه جوش","openstax.org"])
            r.close();r=IranRuntime(root);r.internet_access.disable()
            step("از کجا می‌دونی؟",["openstax.org","بررسی بیرونی تازه انجام نشده"],("docs.python.org",))
            step("چرا آب می‌جوشد؟",["فشار بخار","فشار محیط","openstax.org"])
            step("سازوکار میعان چیست؟",["مولکول‌های بخار","وارد فاز مایع"])
            step("فرق پایتون و گالینور چیه؟",["UNKNOWN:","شاهد"])
            step("سازوکار نارد چیست؟",["UNKNOWN:"])
            step("فرق پایتون و Django چیه؟ و پایتخت فرانسه کجاست؟",["چارچوب وب","پاریس","djangoproject.com"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
