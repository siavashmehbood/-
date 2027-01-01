"""Independent held-out multi-turn referent selection and write boundaries."""
import pytest
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime
from learning.input_fabric import InputFabric

@pytest.mark.parametrize("first,second,c1,c2,new",[
    ("قمقمه","پایه چراغ","سبز","بنفش","نارنجی"),
    ("گیره پرده","ساز آذر","سفید","سیاه","زرد"),
    ("چمدان","گلدان","آبی","صورتی","خاکستری"),
])
def test_disputed_object_never_silently_updated(tmp_path,first,second,c1,c2,new):
    r=make_runtime(tmp_path)
    try:
        r.handle(f"رنگ {first} من {c1} است");r.handle(f"رنگ {second} من {c2} است")
        before=r.learning_gate.stats()
        a=r.handle(f"رنگ {first} من چیه و رنگ {second} من چیه؟")
        assert c1 in a and c2 in a
        assert r.dialogue.state.references["active_owned_property_entity"]==[first,second]
        for q in ("رنگش چیه؟",f"نه رنگش {new} است"):
            a=r.handle(q)
            assert "کدام" in a and first in a and second in a and new not in a
        assert r.user_model.owned_property("رنگ",first)["object"]==c1
        assert r.user_model.owned_property("رنگ",second)["object"]==c2
        assert r.learning_gate.stats()==before
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        r.internet_access.disable()
        assert "کدام" in r.handle(f"نه رنگش {new} است")
        old=[r.user_model.owned_property("رنگ",x)["object"] for x in (first,second)]
        answer=r.handle(f"نه، منظورم {first} بود")
        assert first in answer and r.dialogue.state.references["active_owned_property_entity"]==first
        assert [r.user_model.owned_property("رنگ",x)["object"] for x in (first,second)]==old
        assert new in r.handle(f"نه رنگش {new} است")
        assert r.user_model.owned_property("رنگ",first)["object"]==new
        assert r.user_model.owned_property("رنگ",second)["object"]==c2
        assert r.learning_gate.stats()==before
    finally:r.close()

def test_ambiguity_after_unknown_property_and_no_stale_proofs(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("رنگ میز من سفید است");r.handle("رنگ قفسه من مشکی است")
        ans=r.handle("مدل میز من چیه و رنگ قفسه من چیه و رنگش چیه؟")
        assert "مشکی" in ans and "کدام" in ans and "سفید" not in ans
        assert r.dialogue.state.references["active_owned_property_entity"]==["میز","قفسه"]
        ans=r.handle("نه منظورم گلدان بود")
        assert "کدام" in ans and not r.dialogue.state.references.get("active_owned_property_entity")
        assert "کدام" in r.handle("نه رنگش زرد است")
        assert r.user_model.owned_property("رنگ","گلدان") is None
    finally:r.close()

def test_ambiguous_attachment_clears_previous_single_scope(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("رنگ میز من سفید است");r.handle("رنگ گیره من آبی است")
        r.handle("رنگ گیرهم من سیاه است")
        ans=r.handle("رنگ میز من چیه و رنگ گیرهم چیه و مدلش چیه؟")
        assert "سفید" in ans and "کدام" in ans
        assert r.dialogue.state.references.get("active_owned_property_entity") is None
        assert "کدام" in r.handle("نه رنگش قرمز است")
        assert r.user_model.owned_property("رنگ","میز")["object"]=="سفید"
    finally:r.close()

def test_scoped_correction_does_not_overwrite_unrelated_topic_or_create_learning(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("رنگ ساعت من قرمز است");r.handle("رنگ کیف من آبی است")
        r.handle("رنگ کیفم چیه؟")
        r.handle("تمرین دنباله هندسی با جمله اول ۴ و نسبت ۳ و شماره جمله ۵ بده")
        assert r.dialogue.state.references.get("active_owned_property_entity") is None
        assert "کدام" in r.handle("نه رنگش زرد است")
        assert r.user_model.owned_property("رنگ","کیف")["object"]=="آبی"
        assert r.learning_gate.stats()["pending"]==0
        # No accidental selection of two ambiguous referents on reported question.
        r.handle("رنگ کیفم چیه و رنگ ساعتم چیه؟")
        ans=r.handle("دوستم پرسید رنگش چیه")
        assert "نقل" in ans and "قرمز" not in ans and "آبی" not in ans
        assert r.dialogue.state.references.get("active_owned_property_entity") is None
    finally:r.close()

def test_reference_corrections_local_but_explicit_knowledge_intake_preserved():
    for q in ("نه رنگش سبز است","نه، منظورم ساعت بود","نه، رنگ گیره من قرمز است"):
        unit=InputFabric.extract_units(q,"user","conversation")[0]
        assert unit["kind"]=="correction" and not unit["reusable"]
    assert InputFabric.extract_units("نه رنگش سبز است","user","correction")[0]["reusable"]
    assert InputFabric.extract_units("اشتباه است، این بخش را اصلاح کن","user","conversation")[0]["reusable"]
    assert InputFabric.extract_units("پایتون یک زبان برنامه‌نویسی است.","user","knowledge")[0]["reusable"]

def test_legacy_retry_does_not_route_local_reference_as_learning(tmp_path):
    from tests.test_input_learning_routing import FakeRuntime
    rt=FakeRuntime()
    f=InputFabric(tmp_path,runtime=rt)
    event={"source":"user","input_type":"conversation","content":"نه رنگش زرد است",
           "units":[{"kind":"correction","content":"نه رنگش زرد است","reusable":True}]}
    assert f._route_learning(event)==([],[])
    assert not rt.learning.calls
