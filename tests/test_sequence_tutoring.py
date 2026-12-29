"""Public runtime transcripts plus independent iterative sequence oracle."""
import random
from pathlib import Path
import pytest
from core.sequence_tutoring import KEY, respond
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime


def test_audit_lesson_practice_and_scope(tmp_path):
    r=make_runtime(tmp_path)
    try:
        before=r.dialogue.state.turns
        a=r.handle('می‌خوام اول فرق دنباله حسابی و هندسی رو یاد بگیرم')
        assert 'اختلاف دو جمله' in a and 'نسبت ثابت' in a and 'n−1' in a
        assert r.dialogue.last_trace.reasoning_status=='TUTOR_LESSON'
        assert r.dialogue.state.turns==before+1
        assert r.learning_missions.find('می‌خوام اول فرق دنباله حسابی و هندسی') is None
        a=r.handle('با مثال ساده‌ترش کن')
        assert 'دنبالهٔ حسابی:' in a and 'دنبالهٔ هندسی:' in a
        assert a != r.memory.recent(4)[-3][1]
        a=r.handle('حالا یک تمرین بده ولی جوابش رو نگو')
        assert 'جملهٔ شمارهٔ' in a and '=' not in a
        assert r.dialogue.last_trace.reasoning_status=='TUTOR_PRACTICE'
        e=r.dialogue.state.references[KEY]['exercise']
        expected=e['first']
        for _ in range(e['n']-1): expected+=e['step']
        a=r.handle(str(expected+e['step']))
        assert 'یک بار بیشتر' in a and '=' not in a
        assert r.dialogue.last_trace.reasoning_status=='TUTOR_RETRY'
        a=r.handle('جوابم '+str(expected))
        assert 'درسته' in a and '= '+str(expected) in a
        assert r.dialogue.last_trace.reasoning_status=='TUTOR_CORRECT'
        assert r.dialogue.state.references[KEY]['exercise'] is None
        assert 'هندسی' in r.handle('تمرین بعدی بده')
        assert 'تهران' in r.handle('پایتخت ایران کجاست؟')
        assert KEY not in r.dialogue.state.references
        r.handle('27')
        assert not r.dialogue.last_trace.reasoning_status.startswith('TUTOR_')
    finally:r.close()


def test_custom_parameters_restart_grading_and_provenance(tmp_path):
    r=make_runtime(tmp_path)
    try:
        q='تمرین دنباله هندسی با جمله اول ۷ و نسبت ۳ و شماره جمله ۶ بده'
        a=r.handle(q)
        assert '1701' not in a and '۱۷۰۱' not in a and '6' in a
        assert r.dialogue.state.references[KEY]['exercise']==dict(kind='geometric',first=7,step=3,n=6)
        assert r.dialogue.last_trace.verification_status=='PASS'
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        a=r.handle('راهنمایی کن')
        assert '5 بار' in a and '1701' not in a
        a=r.handle('جوابم ۱۷۰۱')
        assert 'درسته' in a and '= 1701' in a
        assert r.dialogue.last_trace.reasoning_status=='TUTOR_CORRECT'
        a=r.handle('از کجا مطمئنی؟')
        assert 'محاسبه' in a and '1701' in a,a
        assert KEY not in r.dialogue.state.references
    finally:r.close()


def test_user_learning_does_not_write_mission_or_credit(tmp_path,monkeypatch):
    r=make_runtime(tmp_path)
    try:
        def blocked(*a,**k): raise AssertionError('tutoring is not learning credit')
        monkeypatch.setattr(r,'observe_knowledge_use',blocked)
        monkeypatch.setattr(r.effect_learning,'learning_priority',blocked)
        monkeypatch.setattr(r.learning_missions,'create',blocked)
        a=r.handle('به من دنباله هندسی را درس بده')
        assert 'نسبت ثابت' in a
        r.handle('تمرین بده')
        r.handle('راهنمایی')
        assert r.dialogue.last_trace.reasoning_status=='TUTOR_HINT'
    finally:r.close()


@pytest.mark.parametrize("text",["خودت دنباله هندسی رو یاد بگیر","دنباله حسابی رو به یادگیری اضافه کن","پایتخت ایران کجاست و دنباله هندسی را درس بده","ماشین حساب رو باز کن","۸+۹","دنباله هندسی را یاد گرفتم"])
def test_non_tutoring_intents_not_swallowed(text):
    st=dict(topic='compare',exercise=dict(kind='arithmetic',first=2,step=5,n=4),attempts=0,count=1)
    assert respond(text,st,4) is None


def test_independent_many_parameter_values():
    rng=random.Random(20261229)
    for _ in range(160):
        kind=rng.choice(['arithmetic','geometric'])
        a,d,n=rng.randint(-30,30),rng.randint(-6,6),rng.randint(2,12)
        label,relation=('حسابی','اختلاف') if kind=='arithmetic' else ('هندسی','نسبت')
        reply=respond(f'تمرین دنباله {label} با جمله اول {a} و {relation} {d} و شماره جمله {n} بده',None,0)
        assert reply.status=='PRACTICE'
        st=reply.state
        # Independent recurrence oracle, not the implementation's closed form.
        v=a
        for i in range(1,n):
            v=v+d if kind=='arithmetic' else v*d
        bad=respond(str(v+1),st,1)
        assert bad.status=='RETRY'
        assert '=' not in bad.answer and bad.state['exercise']==st['exercise']
        good=respond(str(v),st,2)
        assert good.status=='CORRECT' and f'= {v}' in good.answer
        assert good.state['exercise'] is None


def test_invalid_custom_data_and_phase_transitions():
    assert respond('تمرین دنباله هندسی با جمله اول 2 و اختلاف 4 و شماره جمله 5 بده',None,0).status=='CLARIFY'
    assert respond('تمرین دنباله حسابی با جمله اول 3 و اختلاف 4 و شماره جمله 99 بده',None,0).status=='CLARIFY'
    r=respond('روابط بازگشتی را توضیح بده',None,0)
    assert 'aₙ₋₂=a₂' in r.answer
    assert respond('15',r.state,1) is None
    assert respond('درس رو تموم کن',r.state,1).state is None


def test_runtime_unseen_parameters_and_command_scope(tmp_path):
    r=make_runtime(tmp_path)
    rng=random.Random(719)
    try:
        for i in range(14):
            a,d,n=rng.randint(-12,24),rng.randint(-4,6),rng.randint(3,8)
            kind,relation=('حسابی','اختلاف') if i%2 else ('هندسی','نسبت')
            q=f'تمرین دنباله {kind} با جمله اول {a} و {relation} {d} و شماره جمله {n} بده'
            answer=r.handle(q)
            assert 'جملهٔ شمارهٔ' in answer and r.dialogue.last_trace.reasoning_status=='TUTOR_PRACTICE'
            v=a
            for _ in range(1,n): v=v+d if i%2 else v*d
            result=r.handle(str(v))
            assert 'درسته' in result and f'= {v}' in result, (q,result)
            assert r.dialogue.last_trace.verification_status=='PASS'
        r.handle('تمرین بعدی بده')
        r.handle('/help')
        assert KEY not in r.dialogue.state.references
        r.handle('دنباله حسابی رو درس بده')
        r.handle('تمرین بده')
        r.handle('خودت زبان آلمانی را یاد بگیر')
        assert KEY not in r.dialogue.state.references
        assert not str(r.cognitive_system.last_output.get('learning_mission','')).strip() in {'None',''}
    finally:r.close()
