"""Matrix speech acts and coordinated clauses, exercised at public runtime."""
from unittest.mock import patch
import pytest
from core.question_form import recognize_question
from core.compound_turn import analyze_compound
from core.turn_input import TurnInput
from tests.test_compound_turn_grounding import make_runtime

@pytest.mark.parametrize("subject",["برادرم","همکارم","مریم","معلم ریاضی"])
@pytest.mark.parametrize("separator",[" و ","، ","؟ "])
def test_reported_questions_never_disclose_or_inspect(tmp_path,subject,separator):
    r=make_runtime(tmp_path)
    try:
        r.handle("اسم من باران است")
        r.handle("رنگ چمدان من سبز است")
        before=r.user_model.current_profile(100); gate=r.learning_gate.stats()
        q=f"{subject} پرسید رنگ چمدانم چیه{separator}اسمم چیه و رم من چقدره؟"
        with patch.object(r.orchestrator,"run_tool",side_effect=AssertionError("unrequested read")) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("action")) as act:
            a=r.handle(TurnInput(q,"voice","text"))
        assert "نقل" in a and "سبز" not in a and "باران" not in a and not spy.called and not act.called,a
        assert not a.startswith("UNKNOWN:")
        assert before==r.user_model.current_profile(100) and gate==r.learning_gate.stats()
        msg=r.cognitive_system.pipeline.conversation_foundation.current_state()["latest_message"]
        assert msg["intent"]["name"]=="nonrequest_scope"
        assert msg["input"]["raw_text"]==q and msg["input"]["modality"]=="voice"
        assert msg["roles"]["candidates"]["question_scopes"][0]["role"]=="reported"
    finally:r.close()

@pytest.mark.parametrize("prefix",["نمیخوام بدونم","من نمی خواهم بدانم","نمی‌خواهم بفهمم"])
def test_declined_coordinated_facts_do_not_write_or_answer(tmp_path,prefix):
    r=make_runtime(tmp_path)
    try:
        r.handle("اسم من دریا است")
        q=f"{prefix} اسمم چیه و اسم من نوید است و پایتخت ایران کجاست"
        before=r.user_model.current_profile(100)
        a=r.handle(q)
        assert "پاسخ نمی" in a and all(x not in a for x in ("دریا","نوید","تهران")),a
        assert r.user_model.current_profile(100)==before
        assert recognize_question(q).scope=="declined"
    finally:r.close()

@pytest.mark.parametrize("q",[
    "می‌خواهم بدانم حاصل ۱۵*۶ چنده",
    "درود، میخوام بدونم ۹۰ چند درصد از ۱۰۰ است", # unsupported percentage phrasing: no invented calculator request
    "دوستم پرسید حاصل ۳*۲ چنده و حالا خودم می‌خواهم بدانم ۱۵*۶ چنده",
])
def test_explicit_request_complement_exact_authority(tmp_path,q):
    r=make_runtime(tmp_path)
    try:
        real=r.orchestrator.run_tool
        def fixture(name,**kwargs):
            assert name=="calculate"
            return real(name,**kwargs)
        with patch.object(r.orchestrator,"run_tool",side_effect=fixture) as spy:
            a=r.handle(q)
        if "۱۵*۶" in q:
            assert "90" in a and spy.call_count==1 and spy.call_args.kwargs["expression"]=="15*6",a
        else:
            assert not spy.called,a
    finally:r.close()


def test_report_punctuation_or_weak_discourse_marker_not_new_permission(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("اسم من رها است")
        a=r.handle("دوستم پرسید پایتخت فرانسه کجاست و حالا اسمم چیه")
        assert "رها" not in a and "پاریس" not in a,a
        a=r.handle("دوستم پرسید پایتخت فرانسه کجاست، حالا اسمم چیه")
        assert "رها" not in a and "پاریس" not in a,a
        a=r.handle("دوستم پرسید پایتخت فرانسه کجاست. حالا اسمم چیه")
        assert "رها" in a and "پاریس" not in a,a
        a=r.handle("میخوام بدونم اسم من و رنگ کیف من چی بود")
        assert "رها" in a and "نمی" in a,a
    finally:r.close()

@pytest.mark.parametrize("q",["سلام، میخوام بدونم ر\u200fم من چقدره؟","میخوام بدونم\nرم من چقدره؟","میخوام بدونم ۲\u200f۳+۴ چنده"])
def test_projection_does_not_erase_raw_read_or_number_boundary(tmp_path,q):
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.orchestrator,"run_tool",side_effect=AssertionError("ambiguous input")) as spy:
            a=r.handle(q)
        assert not spy.called,a
    finally:r.close()
