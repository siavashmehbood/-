"""Canonical roles are observations, not permissions or knowledge receipts."""
from unittest.mock import patch
import pytest
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def snapshot(r):
    return r.cognitive_system.pipeline.conversation_foundation.current_state()

@pytest.mark.parametrize("text,role",[
    ("چطور می‌تونم نوت پد را باز کنم؟","mention"),
    ("نمی‌خواهم صدا را قطع کنی","mention"),
    ("دوستم گفت ماشین حساب را باز کن","mention"),
    ("عبارت «open notepad» یعنی چه؟","mention"),
])
def test_mentions_never_become_selected_actions(tmp_path,text,role):
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.computer_use,"execute") as spy:
            r.handle(text)
        f=snapshot(r)
        assert spy.call_count==0
        assert f["latest_message"]["roles"]["action"]==role
        assert f["latest_message"]["roles"]["route"]=="conversation"
        assert f["latest_message"]["intent"]["name"]!="tool_request"
        assert "requested_action" not in f["slots"]
    finally:r.close()

@pytest.mark.parametrize("success",[True,False])
def test_selected_action_observed_once_and_receipt_separate(tmp_path,success):
    r=make_runtime(tmp_path)
    try:
        r.handle("سلام")
        p=r.cognitive_system.pipeline
        before=len([e for e in snapshot(r)["events"] if e["type"]=="user"])
        with patch.object(r.computer_use,"execute",return_value={"success":success,"verification":{"reason":"fixture"}}) as spy,\
             patch.object(p.engine,"_parse",wraps=p.engine._parse) as parse:
            r.handle("create folder Fixture-A1")
        f=snapshot(r); msg=f["latest_message"]
        assert [spy.call_count,parse.call_count]==[1,1]
        assert len([e for e in f["events"] if e["type"]=="user"])==before+1
        assert msg["roles"]["route"]=="computer_action"
        assert msg["roles"]["candidates"]["action_candidate"]=={"tool":"create_folder","arguments":{"path":"Fixture-A1"}}
        assert f["slots"]["requested_action"]=="create_folder"
        assert f["events"][-1]["data"]["verification"]==("PASS" if success else "UNKNOWN")
        assert "پاریس" in r.handle("پایتخت فرانسه کجاست؟")
        assert "requested_action" not in snapshot(r)["slots"]
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        assert "requested_action" not in snapshot(r)["slots"]
        assert snapshot(r)["latest_message"]["roles"]["route"]=="conversation"
    finally:r.close()

def test_mismatched_router_candidate_is_not_selected(tmp_path):
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.orchestrator.router,"choose",return_value=("open_application",{"name":"notepad"})),\
             patch.object(r.computer_use,"execute") as spy:
            r.handle("open calculator")
        f=snapshot(r)
        assert not spy.called and f["latest_message"]["roles"]["route"]=="conversation"
        assert f["latest_message"]["roles"]["action"]=="request"
        assert "requested_action" not in f["slots"]
    finally:r.close()

def test_learning_roles_and_information_request(tmp_path):
    r=make_runtime(tmp_path)
    try:
        gate=r.learning_gate.stats()
        r.handle("به من زمین شناسی یاد بده")
        assert snapshot(r)["latest_message"]["intent"]["name"]=="study_request"
        assert not r.learning_missions.list()
        r.handle("خودت زبان نروژی را یاد بگیر")
        f=snapshot(r); roles=f["latest_message"]["roles"]
        assert roles["route"]=="learning_mission" and roles["learning"]=="mission"
        assert roles["candidates"]["learning_candidate"]["topic"]=="زبان نروژی"
        assert f["events"][-1]["data"]["verification"]=="NOT_VERIFIED"
        missions=r.learning_missions.list()
        r.handle("زبان نروژی تا کجا یاد گرفته؟")
        assert snapshot(r)["latest_message"]["intent"]["name"]=="learning_control"
        assert r.learning_missions.list()==missions
        with patch.object(r,"_handle_learning_mission_intent",wraps=r._handle_learning_mission_intent) as handler:
            a=r.handle("در مورد یادگیری زبان پرتغالی اطلاعات بده")
        assert not handler.called
        assert snapshot(r)["latest_message"]["intent"]["name"]=="information_request"
        assert "هدف یادگیری را گرفتم" not in a
        after=r.learning_missions.list()
        assert all(m in after for m in missions)
        # The existing failure-observation path may create a bounded *internal*
        # weakness mission. It is not an explicit request, nor learned knowledge.
        assert all(m["source_request"].startswith("weakness:") and
                   m["requested_scope"]=="narrow" and not m["approved_learning_ids"]
                   for m in after if m not in missions)
        assert r.learning_gate.stats()==gate
    finally:r.close()

@pytest.mark.parametrize("text,is_reference",[("ژغپرسک",False),("اون یکی؟",True)])
def test_unclassified_and_unresolved_reference_not_high_confidence(tmp_path,text,is_reference):
    r=make_runtime(tmp_path)
    try:
        a=r.handle(text)
        msg=snapshot(r)["latest_message"]
        assert msg["intent"]["confidence"]<=.5
        if is_reference:
            assert "کدام" in a and msg["ambiguity"]>=.65
        else:
            assert msg["roles"]["evidence"]=="unclassified_fallback"
    finally:r.close()
