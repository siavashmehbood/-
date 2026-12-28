"""Held-out Persian arithmetic scenarios, actual runtime and independent oracles."""
import json
from pathlib import Path
import random

import pytest
from core.quantity_reasoning import reason, number, minutes
from core.tool_router import ToolRouter
from runtime.app import IranRuntime


def make_runtime(root):
    cfg=json.loads((Path(__file__).parents[1]/'config.json').read_text(encoding='utf-8-sig'))
    cfg['language_engine']['enabled']=False
    (root/'config.json').write_text(json.dumps(cfg),encoding='utf-8')
    r=IranRuntime(root);r.internet_access.disable();return r


def test_user_reported_book_example_and_context_restarts(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle('من ۱۲ کتاب دارم، ۵ تا قرض دادم و ۳ تا خریدم. چند کتاب دارم؟')
        assert '10 کتاب' in a and '12 − 5 + 3 = 10' in a
        assert r.cognitive_system.last_trace.reasoning_status=='QUANTITY_SOLVED'
        assert 'quantity_solver' in r.cognitive_system.last_trace.sources
        assert r.cognitive_system.last_trace.evidence_status=='SUPPORTED'
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        a=r.handle('اگر ۲ کتاب دیگه بخرم چند تا میشه؟')
        assert '12 کتاب' in a and 'فرضی' in a
        assert '12 − 5 + 3 + 2 = 12' in r.handle('چرا؟')
        r.handle('پایتون چیست؟')
        assert r.handle('اگر ۳ کتاب دیگر بخرم چند تا می‌شود؟').startswith('UNKNOWN:')
    finally:r.close()


@pytest.mark.parametrize('text,result,unit',[
    ('لیلا بیست و پنج مداد داشت و هفت تا فروخت و سه مداد خرید. چند مداد دارد؟',21,'مداد'),
    ('من ۴۰ مهره دارم؛ ۸ تا از آن‌ها قرض دادم و ۵ تا دیگه خریدم. چند مهره دارم؟',37,'مهره'),
    ('من ٢٤ جلد کتاب داستان داشتم، ٦ تا گم کردم و ٧ جلد کتاب داستان هدیه گرفتم. چند کتاب داستان دارم؟',25,'کتاب داستان'),
    ('فرهاد ۴۸ بلیت دارد، ۱۱ بلیت بخشید و ۴ تا پیدا کرد. حالا چند بلیت دارد؟',41,'بلیت'),
    ('من ۱۰۰ دانه زیتون دارم. ۲۵ تا خوردم و ۵ تا گرفتم. چند زیتون دارم؟',80,'زیتون'),
    ('من پانزده ماگ دارم، هفت تا قرض گرفتم و دو تا قرض دادم. چند ماگ دارم؟',20,'ماگ'),
    ('من ۵ مهر دارم و ۵ تا دادم. چند تا دارم؟',0,'مهر'),
])
def test_unseen_quantity_language_through_runtime(tmp_path,text,result,unit):
    r=make_runtime(tmp_path)
    try:
        a=r.handle(text); assert f'{result} {unit}' in a, a
        assert r.cognitive_system.last_trace.reasoning_status=='QUANTITY_SOLVED'
    finally:r.close()


@pytest.mark.parametrize('text',[
    'من ۵ سیب دارم، ۲ پرتقال خریدم. چند سیب دارم؟',
    'من ۵ سیب دارم و ۹ تا فروختم. چند سیب دارم؟',
    'مینا ۸ کیف داشت. رضا ۲ تا خرید. چند کیف دارد؟',
    'من ۱۲ مهره دارم، ۵ تا دادم و ۳ تا شاید خریدم. چند تا دارم؟',
    'من ۱۲ مهره دارم، ۲ تا نخریدم. چند مهره دارم؟',
    'من ۸ مهره دارم و ۳ تا خریدم. چند سیب دارم؟',
    'اگر ۳ تا بخرم چند تا میشه؟',
])
def test_ambiguity_is_not_guessed(tmp_path,text):
    r=make_runtime(tmp_path)
    try:
        a=r.handle(text); assert a.startswith('UNKNOWN:'),a
        assert 'quantity_context' not in r.dialogue.state.references
    finally:r.close()


def test_natural_time_budget_and_order_preserve_constraints(tmp_path,monkeypatch):
    r=make_runtime(tmp_path)
    try:
        def forbidden(*a,**kw): raise AssertionError('a planning question must not execute a tool')
        monkeypatch.setattr(r.computer_use,'execute',forbidden)
        monkeypatch.setattr(r.orchestrator,'_auto_tool_outcome',forbidden)
        a=r.handle('می‌خوام در سه ساعت درس و ورزش و خرید رو جا بدم. درس ۹۰ دقیقه، ورزش ۴۵ دقیقه و خرید ۳۰ دقیقه طول می‌کشه. چقدر وقت خالی دارم؟')
        assert '15 دقیقه وقت آزاد' in a and '180 − (90 + 45 + 30) = 15' in a
        b=r.handle('اول خرید رو انجام بدم و بعد درس، یه برنامه زمانی بده')
        assert 'خرید: 0 تا 30' in b and 'درس: 30 تا 120' in b and 'ورزش: 120 تا 165' in b
        c=r.handle('فقط دو ساعت وقت دارم. پیاده روی ۴۵ دقیقه و مطالعه ۱ ساعت و ۲۰ دقیقه. چقدر وقت آزاد دارم؟')
        assert '5 دقیقه کمبود زمان' in c and '120 − (45 + 80) = -5' in c
        assert r.cognitive_system.last_trace.evidence_status=='SUPPORTED'
    finally:r.close()


def test_quantity_scope_does_not_survive_other_intent_or_command(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle('من ۱۰ شمع دارم و ۲ تا فروختم. چند شمع دارم؟')
        assert 'quantity_context' in r.dialogue.state.references
        assert 'زمان سیستم' in r.handle('ساعت الان')
        assert 'quantity_context' not in r.dialogue.state.references
        assert r.handle('اگر ۳ شمع بخرم چند تا میشه؟').startswith('UNKNOWN:')
        assert 'زمان سیستم' not in r.handle('زمان مطالعه این کتاب چقدر است؟')
        r.handle('من ۱۰ شمع دارم و ۲ تا فروختم. چند شمع دارم؟')
        r.handle('/help')
        assert 'quantity_context' not in r.dialogue.state.references
    finally:r.close()


def test_independent_generated_count_and_time_oracle():
    rng=random.Random(137)
    labels=('مهره سبز','بلیت','گلدان','پاکت','مهر','سکه','کاغذ رنگی','مانتو','باتری','قاب')
    for _ in range(120):
        item=rng.choice(labels); initial=rng.randint(10,110); loss=rng.randint(1,initial); gain=rng.randint(1,30)
        old=f'من {initial} {item} داشتم؛ {loss} تا {rng.choice(("فروختم","قرض دادم","گم کردم"))} و {gain} تا {rng.choice(("خریدم","قرض گرفتم","هدیه گرفتم"))}. چند {item} دارم؟'
        proof=reason(old);assert proof and proof.status=='SOLVED',old
        expected=initial-loss+gain
        assert proof.proof['result']==expected
        extra=rng.randint(1,40)
        follow=reason(f'اگر {extra} {item} دیگر بخرم چند تا می‌شود؟',proof.state)
        assert follow.proof['result']==expected+extra and follow.state['hypothetical']
    for _ in range(80):
        budget=rng.randint(1,9)*60; durations=[rng.randint(5,150) for _ in range(3)]
        q=f'در {budget//60} ساعت وقت دارم. طراحی {durations[0]} دقیقه، خواندن {durations[1]} دقیقه و خرید {durations[2]} دقیقه. چقدر وقت خالی دارم؟'
        result=reason(q);assert result and result.status=='SOLVED',q
        assert result.proof['result']==budget-sum(durations)
        schedule=reason('اول خرید و بعد طراحی، برنامه زمانی بده',result.state)
        assert schedule.proof['schedule']==[('خرید',1,0,durations[2]),('طراحی',1,durations[2],durations[2]+durations[0]),('خواندن',1,durations[2]+durations[0],sum(durations))]


def test_invalid_numbers_unknown_and_clock_router_separation():
    assert number('صد و بیست و پنج')==125
    assert number('سه و دو') is None
    assert number('بیست و یازده') is None
    assert minutes('یک ساعت و نیم')==90
    assert minutes('یک ساعت و ۲۰ دقیقه'.translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹','0123456789')))==80
    router=ToolRouter()
    assert router.choose('ساعت الان')[0]=='time_now'
    assert router.choose('امروز تاریخ چیه؟')[0]=='time_now'
    assert router.choose('زمان لازم برای مطالعه این کتاب چقدر است؟')[0]!='time_now'
    assert router.choose('در ۳ ساعت چه کارهایی می‌شود انجام داد؟')[0]!='time_now'


def test_alternative_duration_order_and_word_budget(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle('دو ساعت وقت دارم. ۴۰ دقیقه مطالعه و ۲۵ دقیقه خرید، ۱۰ دقیقه استراحت. چه قدر وقت خالی دارم؟')
        assert '45 دقیقه وقت آزاد' in a and '120 − (40 + 25 + 10) = 45' in a
        a=r.handle('من ۷ کتاب دارم. چند کتاب دارم؟')
        assert '7 کتاب' in a
    finally:r.close()
