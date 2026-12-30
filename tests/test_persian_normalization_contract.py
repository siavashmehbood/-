"""Orthographic equivalence and literal boundaries via the actual runtime."""
from pathlib import Path
from unittest.mock import patch
import random
import re
import pytest
from core.persian_text import normalize_prose
from core.turn_input import TurnInput
from core.tool_router import ToolRouter, classify_action
from core.conversational_understanding import ConversationalUnderstanding
from core.language_engine import PersianLanguageEngine
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def test_prose_view_is_idempotent_and_does_not_rewrite_literals():
    text='پاىْتَختِ  «كِتاب  میخام» و "يِ  ك" و `میخام  ي` و C:\\Temp\\كِتاب.txt'
    expected='پایتخت «كِتاب  میخام» و "يِ  ك" و `میخام  ي` و C:\\Temp\\كِتاب.txt'
    assert normalize_prose(text)==expected
    assert normalize_prose(expected)==expected
    assert normalize_prose("دو به‌علاوه سه",joiners="space")=="دو به علاوه سه"
    assert normalize_prose("کلمهٔ اول\nكُلمه دوم",collapse=False)=="کلمهٔ اول\nکلمه دوم"
    assert normalize_prose("2\u200f3+4")=="2\u200f3+4"
    code='```python\nprint("كِتاب")\n# `میخام`\n```'
    assert normalize_prose(code)==code
    assert '«میخام  ك»' in ConversationalUnderstanding().normalize('چجوری «میخام  ك»')
    assert '«میخام  ك»' in PersianLanguageEngine().normalize('میخوام «میخام  ك»')

@pytest.mark.parametrize("query,expected",[
    ("دُروـد","سلام"),("پاىْتَختِ ايران كُجاست","تهران"),
    ("پایْتخت فرانسِه كجاست؟","پاریس"),("پایتخت\u200f فرانسه کجاست","پاریس"),
    ("دُنباله هِندسى رو دَرس بده","نسبت ثابت"),
])
def test_orthography_does_not_change_semantic_answer(tmp_path,query,expected):
    r=make_runtime(tmp_path)
    try:
        answer=r.handle(TurnInput(query,"voice","text"))
        assert expected in answer and not answer.startswith("UNKNOWN:")
        latest=r.cognitive_system.pipeline.conversation_foundation.current_state()["latest_message"]
        assert latest["input"]["raw_text"]==query and latest["input"]["modality"]=="voice"
    finally:r.close()

def test_study_numeric_and_compound_variants(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle(TurnInput("براى امتحان فيزیك ٣٧ دَقیقه وقت دارم چطور درس بخونم","voice","text"))
        stages=[int(x) for x in re.findall(r"(?m)^\d+\. (\d+) دقیقه:",a)]
        assert len(stages)==4 and sum(stages)==37
        a=r.handle("پاىْتختِ ايران كجاست؟\n٣+٧ چند مى شه؟")
        assert "تهران" in a and "10" in a and len(a.splitlines())>=2
    finally:r.close()

def test_random_word_and_digit_forms_keep_exact_arithmetic(tmp_path):
    r=make_runtime(tmp_path)
    words=["صفر","یک","دو","سه","چهار","پنج","شش","هفت","هشت","نه"]
    rng=random.Random(972)
    variations=[lambda w:w,lambda w:w.replace("ی","ي").replace("ک","ك"),
                lambda w:w[0]+"َ"+w[1:]]
    try:
        for _ in range(25):
            a,b=rng.randrange(1,10),rng.randrange(1,10)
            left=rng.choice(variations)(words[a])
            right=rng.choice([words[b],str(b).translate(str.maketrans("0123456789","٠١٢٣٤٥٦٧٨٩"))])
            op,expected=rng.choice([("به‌علاوه",a+b),("ضرب در",a*b),("منهای",a-b)])
            q=f"{left} {op} {right} چند می‌شه"
            assert r.handle(TurnInput(q,"voice","text")).strip()==str(expected),q
        for q,expected in [("دو ضربدر ۳٫۵ چند می شود","7"),("۰۰۲ ضربدر سه","6"),
                           ("۱۲ / ۳ چند میشه؟","4"),("حاصل «۲+۳» چنده؟","5"),
                           ("«۳+۴» را حساب کن","7"),("بیست و پنج ضربدر چهار چند میشه؟ فقط جواب بده.","100")]:
            assert r.handle(q).strip()==expected,q
    finally:r.close()

@pytest.mark.parametrize("q",[
    "اسم فایل «12-3.txt» چیه؟",
    r"مسیر C:\Temp\100-2.txt چیه؟",
    "عبارت «2+3» چند کاراکتر دارد؟",
    "آدرس https://example.invalid/?id=2+3 چیه؟",
    "2\u200f3+4","2\u200c3+4","سه و دو ضربدر پنج",
])
def test_literals_and_ambiguous_numbers_not_miscalculated(tmp_path,q):
    r=make_runtime(tmp_path)
    try:
        assert ToolRouter().choose(q)[0]!="calculate"
        with patch.object(r.orchestrator,"run_tool",wraps=r.orchestrator.run_tool) as spy:
            a=r.handle(q)
        assert not any(call.args and call.args[0]=="calculate" for call in spy.call_args_list)
        if q.startswith("2"):assert "نامرئی" in a
    finally:r.close()

@pytest.mark.parametrize("q",["open no\u200ftepad","open\nnotepad","ماشین\u200f حساب را باز کن",
                               "create folder Fo\u200clder","خودت زبان\nنروژی را یاد بگیر"])
def test_normalization_cannot_authorize_ambiguous_mutation(tmp_path,q):
    r=make_runtime(tmp_path)
    try:
        gate=r.learning_gate.stats()
        with patch.object(r.computer_use,"execute") as action,patch.object(r,"_handle_learning_mission_intent") as mission:
            a=r.handle(q)
        assert not action.called and not mission.called
        assert a!="انجام شد." and r.learning_gate.stats()==gate
        assert classify_action(q).kind!="request"
    finally:r.close()

def test_exact_prior_utterance_survives_normalization_and_restart(tmp_path):
    r=make_runtime(tmp_path)
    raw='دُرود  «كِتاب»'
    try:
        r.handle(raw);r.handle(raw)
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        assert raw in r.handle("آخرین چیزی که گفتم چی بود؟")
        with patch.object(r.computer_use,"execute",return_value={"success":True}) as spy:
            assert r.handle("create folder CaSe-18")=="انجام شد."
        assert spy.call_args.args[2]=={"path":"CaSe-18"}
    finally:r.close()


def test_spoken_nine_is_not_feedback_or_a_learning_signal(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("پایتخت ایران کجاست؟")
        pipe=r.cognitive_system.pipeline
        before=list(pipe.self_correction.records)
        gate=r.learning_gate.stats()
        assert r.handle(TurnInput("نه ضربدر پنج چند میشه","voice","text"))=="45"
        assert pipe.self_correction.records==before and r.learning_gate.stats()==gate
        assert r.input_fabric.recent()[-1]["units"][0]["reusable"] is False
        msg=pipe.conversation_foundation.current_state()["latest_message"]
        assert msg["intent"]["name"]=="calculation_request"
        assert msg["roles"]["candidates"]["calculation_candidate"]["expression"]=="9*5"
        assert "اصلاح" in r.handle("نه، منظورم بحث دیگری بود.")
    finally:r.close()
