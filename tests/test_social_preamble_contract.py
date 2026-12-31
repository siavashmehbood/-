"""Exercise a bounded social/content boundary through the actual single runtime."""
from decimal import Decimal
import re
from unittest.mock import patch

import pytest

from core.compound_turn import split_social_preamble
from core.turn_input import TurnInput
from tests.test_compound_turn_grounding import make_runtime


@pytest.mark.parametrize("preamble", [
    "سلام. ", "درود ایران، لطفاً ", "ممنون، ", "سلام خوبی؟ لطفا ", "خیلی ممنونم ",
])
@pytest.mark.parametrize("a,b,c", [(11,7,3),(17,3,5),(6,9,2)])
def test_independent_math_after_social_preamble(tmp_path,preamble,a,b,c):
    r=make_runtime(tmp_path)
    try:
        q=f"{preamble}{a}*{b}+{c} چند میشه؟"
        before=r.dialogue.state.turns
        profile=r.user_model.current_profile(100)
        gate=r.learning_gate.stats()
        with patch.object(r.orchestrator,"run_tool",wraps=r.orchestrator.run_tool) as spy:
            answer=r.handle(TurnInput(q,"voice","text"))
        assert str(a*b+c) in answer and not answer.startswith("UNKNOWN:"),answer
        calls=[call for call in spy.call_args_list if call.args==("calculate",)]
        assert len(calls)==1 and calls[0].kwargs["expression"]==f"{a}*{b}+{c}"
        message=r.cognitive_system.pipeline.conversation_foundation.current_state()["latest_message"]
        assert message["input"]=={"raw_text":q,"modality":"voice","reply_mode":"text"}
        assert message["roles"]["candidates"]["social_preamble"]["body"]==f"{a}*{b}+{c} چند میشه؟"
        assert r.dialogue.state.turns==before+1
        assert r.user_model.current_profile(100)==profile and r.learning_gate.stats()==gate
    finally:r.close()


@pytest.mark.parametrize("preamble,subject,minutes",[
    ("درود ایران، لطفا ", "جبر", 37),
    ("سلام. ", "ساختمان گسسته", 53),
    ("لطفاً، ", "شیمی", 82),
    ("مرسی، ", "هندسه", 19),
])
def test_study_plan_allocation_and_scoped_followup(tmp_path,preamble,subject,minutes):
    r=make_runtime(tmp_path)
    try:
        q=f"{preamble}برای امتحان {subject} {minutes} دقیقه وقت دارم، چطور درس بخونم؟"
        answer=r.handle(q)
        values=[int(x) for x in re.findall(r"(?m)^\d+\. (\d+) دقیقه",answer)]
        assert sum(values)==minutes and len(values)==4 and subject in answer,answer
        second=r.handle("ممنون، فقط ۲۳ دقیقه وقت دارم")
        assert subject in second and sum(map(int,re.findall(r"(?m)^\d+\. (\d+) دقیقه",second)))==23,second
    finally:r.close()


def test_tutoring_after_polite_preface_grades_without_ungated_learning(tmp_path):
    r=make_runtime(tmp_path)
    try:
        gate=r.learning_gate.stats()
        answer=r.handle("سلام ایران! لطفاً تمرین دنباله هندسی با جمله اول ۴ و نسبت ۳ و شماره جمله ۵ بده")
        assert "جمله" in answer and "324" not in answer,answer
        assert "4 بار" in r.handle("مرسی، راهنمایی کن")
        assert "درسته" in r.handle("ممنون، جوابم ۳۲۴")
        assert r.learning_gate.stats()==gate
    finally:r.close()


@pytest.mark.parametrize("q",[
    "سلام، دوستم گفت ۶+۹ چنده و ۷*۳ چنده",
    "سلام، نمیخوام ۱۰+۴ رو حساب کنی",
    "درود، عبارت «۲+۷ را حساب کن»",
    "سلام، خودت زبان روسی یاد بگیر",
    "سلام نوت پد رو باز کن",
    "درود، ماشین حساب را باز نکن",
    "سلام، ر\u200fم من چقدره؟",
    "سلام\nرم من چقدره؟",
    "سلام، ۲\u200f۳+۴ چنده؟",
    "گفتم «سلام، ۲+۷ رو حساب کن»",
])
def test_preamble_does_not_grant_execution_or_learning_authority(tmp_path,q):
    r=make_runtime(tmp_path)
    try:
        profile=r.user_model.current_profile(100);gate=r.learning_gate.stats()
        with patch.object(r.orchestrator,"run_tool",wraps=r.orchestrator.run_tool) as read, \
             patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")) as action, \
             patch.object(r,"_handle_learning_mission_intent",side_effect=AssertionError("unexpected learning")) as mission:
            answer=r.handle(q)
        assert answer and not read.called and not action.called and not mission.called,answer
        assert profile==r.user_model.current_profile(100) and gate==r.learning_gate.stats()
    finally:r.close()


def test_decimal_preserved_and_standalone_greeting_not_question(tmp_path):
    r=make_runtime(tmp_path)
    try:
        assert split_social_preamble("سلام، .5+1").body==".5+1"
        answer=r.handle("سلام، .5+1 چنده؟")
        assert str(Decimal(".5")+1) in answer,answer
        for text in ("سلام، خوبی؟","سلام و درود","سلام ایران"):
            assert split_social_preamble(text) is None
            reply=r.handle(text)
            assert "سلام" in reply and not reply.startswith("UNKNOWN:"),reply
    finally:r.close()


def test_mixed_safe_question_and_desktop_operation_is_deferred(tmp_path):
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected")) as action:
            answer=r.handle("سلام خوبی؟ نتیجه ۹*۷ چنده و نوت پد رو باز کن")
        assert "63" in answer and "اجرا نکردم" in answer and not action.called,answer
    finally:r.close()
