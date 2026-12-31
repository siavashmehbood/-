"""A numeric fragment is not an evaluation request; full-turn real ingress."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import random
import pytest
from core.calculation_intent import classify_calculation, CalculationIntent
from core.question_form import recognize_question
from core.tool_router import ToolRouter
from core.turn_input import TurnInput
from core.orchestrator import Orchestrator
from tests.test_compound_turn_grounding import make_runtime

@pytest.mark.parametrize("q",[
    "من 11+4 را روی کاغذ نوشتم","نمی خواهم 11+4 را حساب کنی",
    "همکارم گفت ۱۱+۴ را حساب کن","عبارت 11+4 چند کاراکتر دارد",
    "11+4abc","اگر 11+4 را حساب کنی","11+4=16","فایل 11+4.txt را بررسی کن",
    "همکارم پرسید ۱۱+۴ چنده و ۸+۷ چنده",
    "محاسبه «11+4» را انجام نده","عبارت `11+4` یعنی چی",
])
def test_mentions_do_not_execute_or_become_calculation_roles(tmp_path,q):
    r=make_runtime(tmp_path)
    try:
        before=r.user_model.current_profile(100); gate=r.learning_gate.stats()
        with patch.object(r.orchestrator,"run_tool",wraps=r.orchestrator.run_tool) as spy:
            for modality in ("typed","voice"):
                r.handle(TurnInput(q,modality,"text"))
                msg=r.cognitive_system.pipeline.conversation_foundation.current_state()["latest_message"]
                assert msg["intent"]["name"]!="calculation_request"
                assert "calculation_candidate" not in msg["roles"]["candidates"]
        assert not any(x.args==("calculate",) for x in spy.call_args_list)
        assert not ToolRouter().choose(q)[0]=="calculate"
        assert before==r.user_model.current_profile(100) and gate==r.learning_gate.stats()
    finally:r.close()

@pytest.mark.parametrize("q,expr,answer",[
    ("لطفا ۱۲×۷ رو حساب کن","12*7","84"),
    ("نتیجه «۱۷−۸» چیست؟","17-8","9"),
    ("می تونی هشت به توان دو رو حساب کنی؟","8**2","64"),
    ("(۷+۵)÷۳=","(7+5)/3","4"),
    ("calculate (7+2)*5","(7+2)*5","45"),
    ("هفت ضربدر هشت چند می شه؟ فقط جواب بده.","7*8","56"),
    ("3..+4","3..+4","نامعتبر"),
    ("5 +","5+","نامعتبر"),
    ("۷ تقسیم بر صفر","7/0","تقسیم بر صفر"),
])
def test_calculation_intent_question_role_and_receipt_agree(tmp_path,q,expr,answer):
    r=make_runtime(tmp_path)
    try:
        before=r.user_model.current_profile(100);gate=r.learning_gate.stats()
        assert classify_calculation(q)==CalculationIntent("request",expr)
        assert recognize_question(q).marker=="arithmetic"
        assert ToolRouter().choose(q)==("calculate",{"expression":expr})
        with patch.object(r.orchestrator,"run_tool",wraps=r.orchestrator.run_tool) as spy:
            a=r.handle(TurnInput(q,"voice","text"))
        assert spy.call_count==1 and spy.call_args.args==("calculate",) and spy.call_args.kwargs=={"expression":expr}
        assert answer in a,a
        msg=r.cognitive_system.pipeline.conversation_foundation.current_state()["latest_message"]
        assert msg["intent"]["name"]=="calculation_request"
        assert msg["roles"]["candidates"]["calculation_candidate"]=={"expression":expr}
        assert before==r.user_model.current_profile(100) and gate==r.learning_gate.stats()
        if answer in ("نامعتبر","تقسیم بر صفر"):
            assert r.cognitive_system.last_trace.answer_status=="TOOL_ERROR"
        else:
            assert r.cognitive_system.last_trace.answer_status=="DIRECT_FACT"
    finally:r.close()

def test_multiple_explicit_frames_keep_independent_receipts(tmp_path):
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.orchestrator,"run_tool",wraps=r.orchestrator.run_tool) as spy:
            a=r.handle("حاصل ۱۳+۸ چیست و نتیجه «۶×۹» چنده؟")
        assert "13+8 = 21" in a and "6*9 = 54" in a,a
        assert [x.kwargs for x in spy.call_args_list]==[{"expression":"13+8"},{"expression":"6*9"}]
        with patch.object(r.orchestrator,"run_tool",wraps=r.orchestrator.run_tool) as spy:
            a=r.handle("عبارت ۱۳+۸ چند رقم دارد و حاصل ۶×۹ چنده؟")
        assert spy.call_count==1 and spy.call_args.kwargs=={"expression":"6*9"}
        assert "6*9 = 54" in a and "اطلاعات" in a
    finally:r.close()

def test_generated_operator_precedence_across_frames_and_mentions(tmp_path):
    rng=random.Random(98277)
    r=make_runtime(tmp_path)
    digits=str.maketrans("0123456789","۰۱۲۳۴۵۶۷۸۹")
    try:
        for i in range(36):
            a,b,c=[rng.randrange(2,31) for _ in range(3)]
            expression=f"({a}+{b})×{c}" if i%2==0 else f"{a}+{b}×{c}"
            expected=(a+b)*c if i%2==0 else a+b*c
            expression=expression.translate(digits) if i%3 else expression
            q=[f"حاصل «{expression}» چنده",f"لطفا {expression} را حساب کن",expression+"="][i%3]
            assert r.handle(TurnInput(q,"voice" if i%2 else "typed","text"))==str(expected)
            with patch.object(r.orchestrator,"run_tool",wraps=r.orchestrator.run_tool) as spy:
                r.handle(f"متن {expression} را در دفترم نوشتم")
            assert not spy.called
    finally:r.close()

def test_forged_packet_cannot_change_expression_or_select_calculator():
    fake=SimpleNamespace(router=ToolRouter(),run_tool=lambda *a,**k:pytest.fail("unrequested evaluation"))
    assert Orchestrator._auto_tool_outcome(fake,"3+4",calculation_intent=CalculationIntent("request","9+9")) is None
    assert Orchestrator._auto_tool_outcome(fake,"من 3+4 را نوشتم",calculation_intent=CalculationIntent("request","3+4")) is None
