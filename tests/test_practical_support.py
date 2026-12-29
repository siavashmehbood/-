"""Test practical study plans via public IRAN runtime, not only grammar."""
import re
import pytest

from core.practical_support import KEY, allocation, respond
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime


def test_exact_time_allocation_for_every_supported_duration():
    for budget in range(1,721):
        stages=allocation(budget)
        assert sum(minutes for _,minutes in stages)==budget
        assert all(minutes>0 for _,minutes in stages)
        assert len({task for task,_ in stages})==len(stages)
        if budget>=5:
            assert len(stages)==4
    for invalid in (0,-5,721,1.5,True):
        with pytest.raises(ValueError):
            allocation(invalid)


def test_runtime_study_plan_and_scope(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle("سلام، برای امتحان جبر خطی نگرانم. چطور شروع کنم؟")
        assert "سلام" in a and "جبر خطی" in a and "تمرین" in a and "چقدر وقت" in a
        assert r.dialogue.last_trace.reasoning_status=="PRACTICAL_STUDY"
        assert r.dialogue.state.references[KEY]=={"subject":"جبر خطی"}
        a=r.handle("فقط سی و پنج دقیقه وقت دارم")
        assert "جبر خطی" in a and "35 دقیقه" in a
        assert sum(map(int,re.findall(r"\d+\. (\d+) دقیقه",a)))==35
        assert "تهران" in r.handle("پایتخت ایران کجاست؟")
        assert KEY not in r.dialogue.state.references
        r.handle("فقط 20 دقیقه وقت دارم")
        assert not r.dialogue.last_trace.reasoning_status.startswith("PRACTICAL_")
    finally:r.close()


def test_runtime_restart_and_explicit_subject_switch(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle("برای امتحان آمار فقط ۴۵ دقیقه وقت دارم، چجوری درس بخونم؟")
        assert "«آمار»" in a and sum(map(int,re.findall(r"\d+\. (\d+) دقیقه",a)))==45
        assert r.dialogue.state.references[KEY]=={"subject":"آمار"}
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        a=r.handle("فقط یک ساعت وقت دارم")
        assert "«آمار»" in a and sum(map(int,re.findall(r"\d+\. (\d+) دقیقه",a)))==60
        a=r.handle("برای امتحان فیزیک چطور مطالعه کنم؟")
        assert "«فیزیک»" in a and "آمار" not in a
        r.handle("/help")
        assert KEY not in r.dialogue.state.references
    finally:r.close()


def test_support_intent_and_no_learning_credit(tmp_path,monkeypatch):
    r=make_runtime(tmp_path)
    try:
        def blocked(*a,**k):
            raise AssertionError("ordinary support is not learning proof")
        monkeypatch.setattr(r,"observe_knowledge_use",blocked)
        monkeypatch.setattr(r.effect_learning,"learning_priority",blocked)
        monkeypatch.setattr(r.learning_missions,"create",blocked)
        before=r.user_model.facts(limit=100)
        a=r.handle("دیروز روز خیلی بدی داشتم، میتونی کمکم کنی کمی آرام بشم؟")
        assert "استراحت" in a and "فشار" in a
        assert r.dialogue.last_trace.reasoning_status=="PRACTICAL_SUPPORT"
        a=r.handle("خیلی خسته‌ام. کمکم کن یکم حالم بهتر بشه")
        assert "کار غیرضروری" in a
        a=r.handle("ناراحتم، لطفا کمکم کن یکم آروم بشم")
        assert "بنویس" in a and "کار غیرضروری" not in a
        a=r.handle("امروز روز سختی داشتم، فقط می‌خوام حرف بزنم، نصیحت نمی‌خوام")
        assert "گوش" in a and "استراحت" not in a
        assert r.dialogue.last_trace.reasoning_status=="PRACTICAL_LISTEN"
        assert KEY not in r.dialogue.state.references
        a=r.handle("برای امتحان نظریه گراف استرس دارم. چطور درس بخونم؟")
        assert "نظریه گراف" in a
        assert r.user_model.facts(limit=100)==before
    finally:r.close()


@pytest.mark.parametrize("query",[
    "استرس چیست؟", "آیا استرس همیشه بد است؟", "او روز سختی داشت، کمکش کن",
    "امروز روز سختی داشتم و می‌خوام خودکشی کنم، کمکم کن آروم بشم",
    "برای امتحان آمار استرس دارم. چطور درس بخونم و ماشین حساب رو باز کن؟",
    "پایتخت ایران کجاست و برای امتحان فیزیک چطور مطالعه کنم؟",
    "برای امتحان آمار چطور مطالعه کنم؟ ۲+۲ چند می‌شود؟",
    "خودت زبان روسی را یاد بگیر", "ماشین حساب رو باز کن",
    "فقط ۳۰ دقیقه وقت دارم",
    "عبارت «امروز روز سختی داشتم، کمکم کن آروم بشم» را ترجمه کن",
    "برای امتحان باز کن چطور مطالعه کنم؟",
])
def test_unrelated_or_compound_not_intercepted(query):
    assert respond(query) is None


def test_followup_time_invalid_and_no_stale_subject():
    prior={"subject":"آمار"}
    assert respond("فقط صفر دقیقه وقت دارم",prior).status=="CLARIFY"
    assert respond("فقط ۱۳ ساعت وقت دارم",prior).status=="CLARIFY"
    assert respond("فقط سه و دو دقیقه وقت دارم",prior) is None
    assert respond("برای امتحان شیمی فقط ۲ دقیقه وقت دارم، چطور شروع کنم؟",prior).answer.count("دقیقه")==2
    assert respond("فقط 15 دقیقه وقت دارم",{"subject":"ماشین حساب باز کن"}) is None
