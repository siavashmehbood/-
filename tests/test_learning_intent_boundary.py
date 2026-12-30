"""Role/authority through the real public runtime, with synthetic topics."""
import pytest
from learning.intent import classify_learning
from learning.missions import LearningMissionManager
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime


@pytest.mark.parametrize("query,role",[
    ("عبارت «هندسه فضایی را یاد بگیر» یعنی چه؟","mention"),
    ("نمی‌خوام زبان ایتالیایی رو یاد بگیری","mention"),
    ("اگر زبان اسپانیایی رو یاد بگیرم چی میشه؟","mention"),
    ("دوستم گفت زبان هلندی را یاد بگیر","mention"),
    ("می‌خوام اخترشناسی رو یاد بگیرم","user_study"),
    ("من می‌خواهم رمزنگاری جبری را یاد بگیرم","user_study"),
    ("به من جبر خطی یاد بده","user_study"),
    ("جبر خطی رو بهم یاد بده","user_study"),
    ("چطور زبان سوئدی رو یاد بگیرم؟","user_study"),
    ("می‌تونی بهم احتمال شرطی یاد بدی؟","user_study"),
    ("زمین‌شناسی را یاد بده","user_study"),
    ("teach me combinatorics","user_study"),
    ("چطور می‌توانی فلان موضوع را یاد بگیری؟","mention"),
])
def test_non_mission_roles_do_not_mutate_learning(tmp_path,monkeypatch,query,role):
    r=make_runtime(tmp_path)
    try:
        r.learning_missions.create("آزمون فرضی","narrow")
        before=r.learning_missions.list()
        gate=r.learning_gate.stats()
        def forbidden(*a,**kw):pytest.fail("non-mission request invoked an explicit mission action")
        monkeypatch.setattr(r,"_handle_learning_mission_intent",forbidden)
        assert classify_learning(query).kind==role
        assert LearningMissionManager.parse_intent(query) is None
        answer=r.handle(query)
        assert answer and "درس آغازین —" not in answer
        assert r.learning_missions.list()==before
        assert r.learning_gate.stats()==gate
        assert r.dialogue.last_trace.reasoning_status in {"PRACTICAL_USER_STUDY","PRACTICAL_LEARNING_MENTION"}
        if role=="user_study":
            assert "درس مستند" in answer
            assert r.dialogue.state.active_goal.startswith("study:")
    finally:r.close()


def test_real_mission_create_control_and_tutor_precedence(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle("لطفاً، خودت زبان ترکی را یاد بگیر")
        m=r.learning_missions.exact_missions("زبان ترکی")[0]
        assert "مأموریت" in a and m["title"]=="زبان ترکی"
        assert m["approved_learning_ids"]==[]
        assert "فعال" in r.handle("زبان ترکی تا کجا یاد گرفته؟") or r.learning_missions.get(m["mission_id"])["status"]=="active"
        r.handle("مأموریت زبان ترکی را متوقف کن")
        assert r.learning_missions.get(m["mission_id"])["status"]=="paused"
        assert not r.dialogue.state.active_goal.startswith("learning:"+m["mission_id"])
        r.handle("زبان ترکی رو ادامه بده")
        assert r.learning_missions.get(m["mission_id"])["status"]=="active"
        a=r.handle("می‌خوام اول فرق دنباله حسابی و هندسی رو یاد بگیرم")
        assert "اختلاف دو جمله" in a and "نسبت ثابت" in a
        assert r.dialogue.last_trace.reasoning_status=="TUTOR_LESSON"
        assert len(r.learning_missions.list())==1
    finally:r.close()


def test_control_requires_unique_exact_mission(tmp_path,monkeypatch):
    r=make_runtime(tmp_path)
    try:
        a=r.learning_missions.create("زبان سوئدی پیشرفته","full")
        b=r.learning_missions.create("زبان نروژی","full")
        c=r.learning_missions.create("زبان نروژی","narrow")
        original=r.learning_missions.list()
        assert "متوقف شد" not in r.handle("فعلا زبان سوئدی را متوقف کن")
        assert "تغییری انجام نشد" in r.handle("مأموریت زبان نروژی را متوقف کن")
        assert "پیدا نشد" in r.handle("مأموریت سوئدی را متوقف کن")
        assert r.learning_missions.list()==original
        r.handle("مأموریت زبان سوئدی پیشرفته را متوقف کن")
        assert r.learning_missions.get(a["mission_id"])["status"]=="paused"
        assert r.learning_missions.get(b["mission_id"])["status"]=="active"
        assert r.learning_missions.get(c["mission_id"])["status"]=="active"
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        assert r.learning_missions.get(a["mission_id"])["status"]=="paused"
        assert r.learning_missions.get(b["mission_id"])["status"]=="active"
    finally:r.close()


@pytest.mark.parametrize("query",[
    "نمی‌خوام فعلا زبان سوئدی را متوقف کنی",
    "اگر زبان سوئدی را ادامه بدهیم چه می‌شود؟",
    "به من بگو «زبان سوئدی را ادامه بده» یعنی چه؟",
    "داستانم را ادامه بده",
])
def test_non_command_continuations_do_not_resume_mission(tmp_path,monkeypatch,query):
    r=make_runtime(tmp_path)
    try:
        mission=r.learning_missions.create("زبان سوئدی","full")
        r.learning_missions.pause(mission["mission_id"])
        before=r.learning_missions.list()
        r.handle(query)
        assert r.learning_missions.list()==before
    finally:r.close()
