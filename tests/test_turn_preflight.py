"""The actual public path consumes one full-turn analysis and one scope."""
from unittest.mock import patch
import pytest
from core.turn_preflight import prepare_turn, SCOPE_KEYS
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime
import core.practical_support as support
import core.sequence_tutoring as tutor
import core.compound_turn as compound


@pytest.mark.parametrize("query,expected,counts",[
    ("برای امتحان آمار فقط ۳۰ دقیقه وقت دارم، چطور درس بخونم؟","30 دقیقه",(1,0,1,0,0)),
    ("دنباله هندسی رو درس بده","نسبت ثابت",(1,1,1,0,0)),
    ("من ۱۲ دفتر دارم، ۵ تا فروختم. چند دفتر دارم؟","7 دفتر",(1,1,1,1,0)),
    ("رنگ چمدان من آبی است","آبی",(1,1,1,1,1)),
    ("پایتخت فرانسه کجاست؟","پاریس",(1,1,1,1,1)),
])
def test_full_turn_recognizers_are_called_once(tmp_path,query,expected,counts):
    r=make_runtime(tmp_path)
    try:
        pipeline=r.cognitive_system.pipeline
        with patch.object(support,"respond",wraps=support.respond) as a, \
             patch.object(tutor,"respond",wraps=tutor.respond) as b, \
             patch.object(compound,"analyze_compound",wraps=compound.analyze_compound) as c, \
             patch.object(pipeline.reasoning_planning,"reason_quantities",wraps=pipeline.reasoning_planning.reason_quantities) as d, \
             patch.object(r.user_model,"parse_owned_property",wraps=r.user_model.parse_owned_property) as e, \
             patch.object(pipeline.engine,"_parse",wraps=pipeline.engine._parse) as f:
            before=r.dialogue.state.turns
            assert expected in r.handle(query)
            assert (a.call_count,b.call_count,c.call_count,d.call_count,e.call_count)==counts
            assert f.call_count==1
            assert r.dialogue.state.turns==before+1
    finally:r.close()


def test_independent_compound_clauses_still_get_processed(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("اسم من آریا است")
        with patch.object(compound,"analyze_compound",wraps=compound.analyze_compound) as c:
            answer=r.handle("اسم من چیه؟\n۲+۳ چند میشه؟")
            assert "آریا" in answer and "2+3 = 5" in answer
            assert c.call_count==1
            assert r.dialogue.last_trace.reasoning_status=="COMPOUND_SOLVED"
    finally:r.close()


@pytest.mark.parametrize("interrupt",["/help","open notepad","خودت زبان روسی را یاد بگیر"])
def test_other_route_expires_reference_but_not_durable_data(tmp_path,monkeypatch,interrupt):
    r=make_runtime(tmp_path)
    try:
        monkeypatch.setattr(r.computer_use,"execute",lambda *a,**k:{"success":True})
        r.handle("رنگ چمدان من آبی است")
        assert r.dialogue.state.references["active_owned_property_entity"]=="چمدان"
        r.handle(interrupt)
        assert all(key not in r.dialogue.state.references for key in SCOPE_KEYS)
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        a=r.handle("رنگش چیه؟")
        assert "کدام" in a and "آبی" not in a
        assert "آبی" in r.handle("رنگ چمدانم چیه؟")
    finally:r.close()


def test_expired_same_turn_packet_is_recomputed(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("رنگ چمدان من آبی است")
        p=r.cognitive_system.pipeline
        q="رنگش چیه؟"
        packet=prepare_turn(p,q)
        assert dict(packet.owned_property)["entity"]=="چمدان"
        before=r.dialogue.state.turns
        r.handle("/help")
        assert r.dialogue.state.turns==before
        assert not packet.matches(q,r.dialogue.state)
        a=p.run(q,preflight=packet)
        assert "کدام" in a and "آبی" not in a
    finally:r.close()


def test_direct_legacy_pipeline_entry_still_prepares_once(tmp_path):
    r=make_runtime(tmp_path)
    try:
        p=r.cognitive_system.pipeline
        with patch.object(compound,"analyze_compound",wraps=compound.analyze_compound) as c:
            assert "پاریس" in p.run("پایتخت فرانسه کجاست؟")
            assert c.call_count==1
    finally:r.close()
