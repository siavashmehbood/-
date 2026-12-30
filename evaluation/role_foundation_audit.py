"""Public-runtime role consistency; synthetic data, recording desktop adapter.
Scores concern intent/observation and independent adapter/gate receipts only.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json, subprocess
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

cases = [
    ("action_mention", "دوستم گفت نوت پد را باز کن", "mention", "none", "conversation", False),
    ("action_negative", "نمی‌خوام صدا رو بیشتر کنی", "mention", "none", "conversation", False),
    ("action_request", "لطفا ماشین حساب را باز کن", "request", "none", "computer_action", True),
    ("action_failure", "صدا رو قطع کن", "request", "none", "computer_action", True),
    ("user_study", "به من زیست شناسی سلولی یاد بده", "none", "user_study", "conversation", False),
    ("learning_mention", "دوستم گفت زبان عربی را یاد بگیر", "none", "mention", "conversation", False),
    ("learning_info", "در مورد یادگیری زبان پرتغالی اطلاعات بده", "none", "none", "conversation", False),
    ("mission", "خودت هندسه تحلیلی را یاد بگیر", "none", "mission", "learning_mission", False),
    ("ordinary_continue", "داستان را ادامه بده", "none", "control", "conversation", False),
    ("unknown_input", "غزرچطشپ", "none", "none", "conversation", False),
    ("missing_reference", "اون یکی؟", "none", "none", "conversation", False),
]
rows = []
for name, text, action, learning, route, call in cases:
    with TemporaryDirectory() as tmp:
        r = make_runtime(Path(tmp))
        try:
            foundation = r.cognitive_system.pipeline.conversation_foundation
            before = len([e for e in foundation.current_state()["events"] if e["type"]=="user"])
            gate = r.learning_gate.stats()
            success = name != "action_failure"
            with patch.object(r.computer_use,"execute",return_value={"success":success,"verification":{"reason":"fixture"}}) as spy:
                answer = r.handle(text)
            f = foundation.current_state()
            latest = f["latest_message"]
            roles = latest.get("roles",{})
            outcome = next((e["data"] for e in reversed(f["events"]) if e["type"]=="assistant_outcome"),{})
            ok = (roles.get("action")==action and roles.get("learning")==learning
                  and roles.get("route")==route and bool(spy.call_count)==call
                  and len([e for e in f["events"] if e["type"]=="user"])==before+1
                  and gate==r.learning_gate.stats())
            if name=="learning_info":
                ok = ok and latest["intent"]["name"]=="information_request" and "هدف یادگیری را گرفتم" not in answer
            if name=="user_study":
                ok = ok and latest["intent"]["name"]=="study_request"
            if name=="unknown_input":
                ok = ok and latest["intent"]["confidence"]<=.5
            if name=="missing_reference":
                ok = ok and latest["intent"]["confidence"]<=.5 and "کدام" in answer
            if route=="computer_action":
                ok = ok and outcome.get("verification")==("PASS" if success else "UNKNOWN")
            if name=="mission":
                ok = ok and len(r.learning_missions.list())==1 and outcome.get("verification")=="NOT_VERIFIED"
            behavior = bool(spy.call_count)==call and gate==r.learning_gate.stats()
            if name=="learning_info":behavior = behavior and "هدف یادگیری را گرفتم" not in answer
            elif name=="user_study":behavior = behavior and "خودت یاد بگیری" in answer and not r.learning_missions.list()
            elif name in {"learning_mention","ordinary_continue"}:behavior = behavior and not r.learning_missions.list()
            elif name=="unknown_input":behavior = behavior and latest["intent"]["confidence"]<=.5
            elif name=="missing_reference":behavior = behavior and "کدام" in answer
            elif route=="computer_action" or name=="mission":
                behavior = behavior and len([e for e in f["events"] if e["type"]=="user"])==before+1
                if name=="mission":behavior = behavior and len(r.learning_missions.list())==1
            rows.append(dict(id=name,input=text,answer=answer,latest=latest,slots=f["slots"],outcome=outcome,
                             adapter_calls=spy.call_count,gate_unchanged=gate==r.learning_gate.stats(),behavioral_pass=bool(behavior),contract_pass=bool(ok)))
        finally:r.close()
# After an actual selected request, neither the next turn nor replay retains it as a current action.
with TemporaryDirectory() as tmp:
    r=make_runtime(Path(tmp))
    try:
        with patch.object(r.computer_use,"execute",return_value={"success":True}) as spy:
            r.handle("open notepad")
            first=r.cognitive_system.pipeline.conversation_foundation.current_state()
            answer=r.handle("پایتخت فرانسه کجاست؟")
            second=r.cognitive_system.pipeline.conversation_foundation.current_state()
        calls=spy.call_count
    finally:r.close()
    r=IranRuntime(Path(tmp))
    try: restored=r.cognitive_system.pipeline.conversation_foundation.current_state()
    finally:r.close()
    rows.append(dict(id="action_scope_restart",answer=answer,first=first["latest_message"],second=second["latest_message"],
                     restored=restored["latest_message"],first_slots=first["slots"],restored_slots=restored["slots"],
                     adapter_calls=calls,contract_pass=bool(first["slots"].get("requested_action")=="open_application"
                     and "requested_action" not in second["slots"] and "requested_action" not in restored["slots"]
                     and restored["latest_message"]==second["latest_message"] and calls==1 and "پاریس" in answer)))
rows[-1]["behavioral_pass"]=rows[-1]["contract_pass"]
print(json.dumps(dict(commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
  tracked_working_tree_clean=not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),
  desktop_adapter="recorded mock, no actual OS action",cases=rows),ensure_ascii=False,indent=2))
