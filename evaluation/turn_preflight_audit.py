"""Public-runtime diagnostic for duplicate full-turn recognition and stale scope.

Run from the checkout under evaluation with PYTHONPATH including that checkout.
All examples are synthetic. Tool requests use a recording adapter, not a desktop.
Counts of solver calls inside independent compound clauses are intentionally
not scored against one full-turn parse.
"""
import json, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
import core.practical_support as support
import core.sequence_tutoring as tutor
import core.compound_turn as compound

queries = [
    "برای امتحان آمار فقط ۳۰ دقیقه وقت دارم، چطور درس بخونم؟",
    "دنباله هندسی رو درس بده",
    "اسم من چیه و ۲+۳ چند میشه؟",
    "من ۱۲ دفتر دارم، ۵ تا فروختم. چند دفتر دارم؟",
    "رنگ چمدان من آبی است",
    "پایتخت فرانسه کجاست؟",
]
cases=[]
for q in queries:
    with TemporaryDirectory() as tmp:
        r=make_runtime(Path(tmp))
        try:
            p=r.cognitive_system.pipeline
            with patch.object(support,"respond",wraps=support.respond) as a, \
                 patch.object(tutor,"respond",wraps=tutor.respond) as b, \
                 patch.object(compound,"analyze_compound",wraps=compound.analyze_compound) as c, \
                 patch.object(p.engine,"_parse",wraps=p.engine._parse) as d:
                answer=r.handle(q)
                cases.append({"input":q,"answer":answer,"status":r.dialogue.last_trace.reasoning_status,
                              "counts":{"support":a.call_count,"tutor":b.call_count,
                                        "compound":c.call_count,"language_parse":d.call_count}})
        finally:r.close()

scopes=[]
for interrupt in ("/help","open notepad","خودت زبان روسی را یاد بگیر"):
    with TemporaryDirectory() as tmp:
        r=make_runtime(Path(tmp))
        calls=[]
        try:
            with patch.object(r.computer_use,"execute",side_effect=lambda *a,**k:calls.append(a) or {"success":True}):
                start=r.handle("رنگ چمدان من آبی است")
                response=r.handle(interrupt)
                active=r.dialogue.state.references.get("active_owned_property_entity")
                followup=r.handle("رنگش چیه؟")
                explicit=r.handle("رنگ چمدانم چیه؟")
                scopes.append({"interrupt":interrupt,"start":start,"response":response,"active_after":active,
                               "followup":followup,"explicit_recall":explicit,"mock_action_calls":len(calls),
                               "pass":not active and "کدام" in followup and "آبی" in explicit})
        finally:r.close()

print(json.dumps({"commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                  "tracked_working_tree_clean":not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),
                  "fixture_desktop_adapter":True,"cases":cases,"scopes":scopes},ensure_ascii=False,indent=2))
