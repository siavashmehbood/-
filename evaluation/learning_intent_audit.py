"""Public-runtime learning-role audit, synthetic topics, no external reviews."""
import json, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime

cases=[
    ("quoted","عبارت «هندسه فضایی را یاد بگیر» یعنی چه؟","unchanged"),
    ("negative","نمی‌خوام زبان ایتالیایی رو یاد بگیری","unchanged"),
    ("conditional","اگر زبان اسپانیایی رو یاد بگیرم چی میشه؟","unchanged"),
    ("reported","دوستم گفت زبان هلندی را یاد بگیر","unchanged"),
    ("user_goal","می‌خوام اخترشناسی رو یاد بگیرم","study:اخترشناسی"),
    ("user_teach","به من جبر خطی یاد بده","study:جبر خطی"),
    ("user_how","چطور زبان سوئدی رو یاد بگیرم؟","study:زبان سوئدی"),
    ("ordinary_continue","داستانم را ادامه بده","unchanged"),
    ("self_learn","خودت زبان ترکی را یاد بگیر","create:زبان ترکی"),
    ("explicit_add","زبان فرانسوی رو هم به یادگیری اضافه کن","create:زبان فرانسوی"),
    ("legacy_narrow","فقط احتمال شرطی رو یاد بده","create:احتمال شرطی"),
    ("fuzzy_pause","فعلا زبان سوئدی را متوقف کن","unchanged"),
    ("explicit_pause","مأموریت زبان سوئدی پیشرفته را متوقف کن","pause:زبان سوئدی پیشرفته"),
    ("status","زبان سوئدی پیشرفته تا کجا یاد گرفته؟","status"),
    ("explicit_resume","زبان سوئدی پیشرفته را ادامه بده","resume:زبان سوئدی پیشرفته"),
]
rows=[]
for name,q,expected in cases:
    with TemporaryDirectory() as tmp:
        r=make_runtime(Path(tmp))
        try:
            if name in {"fuzzy_pause","explicit_pause","status","explicit_resume"}:
                m=r.learning_missions.create("زبان سوئدی پیشرفته","full")
                if name=="explicit_resume":r.learning_missions.pause(m["mission_id"])
            before=r.learning_missions.list()
            gate=r.learning_gate.stats()
            with patch.object(r,"_handle_learning_mission_intent",wraps=r._handle_learning_mission_intent) as spy:
                answer=r.handle(q)
            after=r.learning_missions.list()
            goal=r.dialogue.state.active_goal
            if expected=="unchanged":
                ok=after==before and spy.call_count==0
            elif expected=="status":
                ok=after==before and spy.call_count==1
            else:
                operation,topic=expected.split(":",1)
                if operation=="study":
                    ok=after==before and goal==expected and spy.call_count==0
                elif operation=="create":
                    ok=len(after)==len(before)+1 and after[-1]["title"]==topic and spy.call_count==1
                else:
                    ok=len(after)==len(before) and any(m["title"]==topic and m["status"]==("paused" if operation=="pause" else "active") for m in after) and spy.call_count==1
            ok=bool(ok and r.learning_gate.stats()==gate)
            rows.append({"id":name,"input":q,"expected":expected,"answer":answer,"goal":goal,
                         "before":[(m["title"],m["status"]) for m in before],
                         "after":[(m["title"],m["status"]) for m in after],
                         "explicit_mission_handler_calls":spy.call_count,"gate_unchanged":r.learning_gate.stats()==gate,"pass":ok})
        finally:r.close()
print(json.dumps({"commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                  "tracked_working_tree_clean":not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),
                  "cases":rows},ensure_ascii=False,indent=2))
