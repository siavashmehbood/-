"""Independent mixed-question coverage through the actual public runtime."""
import json
from pathlib import Path
import random
import pytest
from runtime.app import IranRuntime
from core.compound_turn import analyze_compound
from tests.chatgpt_test_helper import mark_chatgpt_correct


def make_runtime(root):
    cfg=json.loads((Path(__file__).parents[1]/'config.json').read_text(encoding='utf-8-sig'))
    cfg['language_engine']['enabled']=False
    (root/'config.json').write_text(json.dumps(cfg),encoding='utf-8')
    r=IranRuntime(root);r.internet_access.disable();return r


def test_multiple_independent_questions_do_not_drop_units_or_fake_turns(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle('اسم من نوید است'); r.handle('رنگ کیف من آبی است')
        before=r.dialogue.state.turns
        q='اسم من چیه و رنگ کیفم چیه و ۷+۵ چند میشه و پایتخت فرانسه کجاست؟'
        a=r.handle(q)
        assert all(x in a for x in ('نوید','آبی','7+5 = 12','پاریس')),a
        assert len(a.splitlines())==4 and r.dialogue.state.turns==before+1
        assert r.dialogue.last_trace.reasoning_status=='COMPOUND_SOLVED'
        assert r.dialogue.last_trace.missing_units==[]
        assert sum(row[0]=='user' and row[1]==q for row in r.memory.recent(30))==1
        assert 'local_calculate_tool' in r.dialogue.last_trace.evidence_sources
        assert 'verified_local_seed' in r.dialogue.last_trace.evidence_sources
    finally:r.close()


def test_compound_personal_declarations_and_owned_goal_recall_across_restart(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle('اسم من نوید است. اسم پروژه‌ام آذر است.')
        assert 'نوید' in a and 'آذر' in a
        r.handle('هدف پروژه من مدیریت موجودی کتابخانه است')
        assert 'من' not in r.dialogue.state.topic_goals
        assert r.dialogue.state.topic_goals['آذر']=='مدیریت موجودی کتابخانه'
        a=r.handle('اسم من و هدف پروژه‌ام چی بود؟')
        assert 'نوید' in a and 'مدیریت موجودی کتابخانه' in a
        assert 'آذر' in r.handle('هدف پروژه من چیه؟')
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        a=r.handle('اسم پروژه و هدفش چی شد؟')
        assert 'آذر' in a and 'مدیریت موجودی کتابخانه' in a
        assert r.dialogue.last_trace.reasoning_status=='COMPOUND_SOLVED'
    finally:r.close()


def test_scoped_reference_and_unknown_unit_do_not_reuse_wrong_fact(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle('رنگ ماشین من آبی است و مدل ماشین من آریا است')
        r.handle('رنگ دوچرخه من زرد است')
        a=r.handle('رنگ ماشینم چیه و مدلش چی بود و پایتخت گالینور کجاست؟')
        assert 'آبی' in a and 'آریا' in a and 'اطلاعات قابل اتکای' in a and 'زرد' not in a
        assert r.dialogue.last_trace.reasoning_status=='COMPOUND_PARTIAL'
        assert r.dialogue.last_trace.missing_units==['پایتخت گالینور کجاست؟']
        a=r.handle('مدل دوچرخه ام چیه و رنگ ماشینم چیه؟')
        assert 'آبی' in a and 'آریا' not in a
    finally:r.close()


def test_batch_conflicting_personal_values_not_written_and_mixed_question_no_write(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle('اسم من نادر است')
        a=r.handle('اسم من نوید است و اسم من بهرام است')
        assert 'دو مقدار متفاوت' in a and r.user_model.current_belief('name')[0]['object']=='نادر'
        r.handle('اسم من نوید است؟ و ۳+۵ چند میشه؟')
        assert r.user_model.current_belief('name')[0]['object']=='نادر'
        a=r.handle('اسم من ناهید است. اسم من چیه؟')
        assert 'ناهید' in a and r.user_model.current_belief('name')[0]['object']=='ناهید'
    finally:r.close()


@pytest.mark.parametrize('action',['ماشین حساب رو باز کن لطفا','اسکرین شات','volume down','create folder demo','نوت پد را باز کن'])
def test_questions_do_not_execute_mixed_side_effects(tmp_path,monkeypatch,action):
    r=make_runtime(tmp_path)
    try:
        r.handle('اسم من مهتاب است')
        def forbidden(*args,**kwargs): raise AssertionError('side effect routed from compound message')
        monkeypatch.setattr(r.computer_use,'execute',forbidden)
        monkeypatch.setattr(r.orchestrator,'run_tool',forbidden)
        a=r.handle('اسم من چیه و '+action)
        assert 'مهتاب' in a and 'اجرا نکردم' in a
        assert r.dialogue.last_trace.reasoning_status=='COMPOUND_PARTIAL'
    finally:r.close()


def test_new_approved_graph_relation_generalizes_not_canned(tmp_path):
    r=make_runtime(tmp_path)
    try:
        payload={'subject':'سایه‌بان نوا','predicate':'جنس','object':'پارچه ضدآب','confidence':.97,'source':'fixture_reference'}
        prop=r.queue_learning_candidate('knowledge.add_fact',payload)['proposal_id']
        q='جنس سایه‌بان نوا چیست و ۱۴+۷ چند میشه؟'
        assert 'پارچه ضدآب' not in r.handle(q)
        mark_chatgpt_correct(r,prop,'independent fixture confirmation')
        assert not r.approve_learning(prop,human_confirmed=False)['ok']
        assert 'پارچه ضدآب' not in r.handle(q)
        assert r.approve_learning(prop,human_confirmed=True,source='test_human')['ok']
        a=r.handle(q)
        assert 'پارچه ضدآب' in a and '14+7 = 21' in a,a
        assert 'پارچه ضدآب' not in r.handle('قیمت سایه‌بان نوا چیست و ۱۴+۷ چند میشه؟')
    finally:r.close()


def test_multiple_arithmetic_and_punctuation_variants(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle('۲+۳ و ۴+۵')
        assert '2+3 = 5' in a and '4+5 = 9' in a
        a=r.handle('۱۲٫۵ + ۲٫۵ چند میشه؟ پایتخت ایران؟')
        assert '12.5+2.5 = 15' in a and 'تهران' in a
        a=r.handle('هفته چند روز دارد؟ پایتخت فرانسه کجاست؟')
        assert 'هفت' in a and 'پاریس' in a
        a=r.handle('۸/۰ چند میشه؟ ۶*۷ چند میشه؟')
        assert 'تقسیم بر صفر' in a and '6*7 = 42' in a
    finally:r.close()


def test_independent_generated_profiles_and_calculations(tmp_path):
    r=make_runtime(tmp_path)
    rng=random.Random(169)
    try:
        for i,name in enumerate(('رها','نیما','سحر','مینا','آرمان','آوا','سامان','لیلا','بهرام','نوید')):
            project=f'آذر{i}'
            r.handle(f'اسم من {name} است و اسم پروژه من {project} است')
            a,b=rng.randint(3,90),rng.randint(1,30); result=a+b
            answer=r.handle(f'اسم من چیه؛ {a}+{b} چند میشه؟ اسم پروژه من چی بود؟')
            assert name in answer and project in answer and f'{a}+{b} = {result}' in answer,answer
    finally:r.close()


def test_decomposition_does_not_split_one_dependent_problem():
    for query in ('آیا سگ و گربه پستاندارند؟','من ۱۲ کتاب دارم، ۵ تا قرض دادم و ۳ تا خریدم. چند کتاب دارم؟','اگر هر نوا یک تارا است و آوا یک نوا است، آیا آوا یک تارا است؟','«اسم من چیه و ماشین حساب رو باز کن» یعنی چی؟','بیست و پنج ضربدر سه چند میشه؟','پایتون چیه و چرا محبوبه و برای پروژه من چه فایده‌ای داره؟'):
        assert analyze_compound(query) is None,query
    assert analyze_compound('؟ '.join(['اسم من چیه']*7)+'؟').overflow


def test_quantity_problem_keeps_premises_and_followup_within_compound(tmp_path):
    r=make_runtime(tmp_path)
    try:
        q='من ۲۵ مهره دارم، ۷ تا فروختم. چند مهره دارم؟ و پایتخت فرانسه کجاست؟'
        a=r.handle(q)
        assert '18 مهره' in a and 'پاریس' in a and r.dialogue.last_trace.reasoning_status=='COMPOUND_SOLVED'
        a=r.handle('من ۱۳ دفتر دارم، ۲ تا خریدم. چند دفتر دارم؟ اگر ۳ تا دیگه بخرم چند تا میشه؟')
        assert '15 دفتر' in a and '18 دفتر' in a and 'فرضی' in a
        assert '19 دفتر' in r.handle('اگر ۱ دفتر دیگر بخرم چند تا میشه؟')
        a=r.handle('در سه ساعت درس و ورزش رو جا بدم. درس ۹۰ دقیقه و ورزش ۴۵ دقیقه. چقدر وقت خالی دارم؟ و ۴+۵ چند میشه؟')
        assert '45 دقیقه وقت آزاد' in a and '4+5 = 9' in a
    finally:r.close()


def test_clock_and_current_project_are_observations_not_guess(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle('من روی پروژه هما کار می‌کنم')
        r.handle('هدف پروژه من آموزش ریاضی است')
        a=r.handle('هدف پروژه من چی بود و ساعت الان چنده؟')
        assert 'هما' in a and 'آموزش ریاضی' in a and 'زمان سیستم' in a,a
        assert 'local_tool_observation' in r.dialogue.last_trace.evidence_sources
    finally:r.close()


def test_unqualified_project_goal_without_named_project_does_not_write_man(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle('هدف پروژه من مدیریت کتابخانه است')
        assert 'اسم پروژه' in a and not r.dialogue.state.topic_goals
        assert 'UNKNOWN:' in r.handle('هدف پروژه من چیه؟')
    finally:r.close()


def test_greeting_plus_real_question_and_fact_plus_action(tmp_path,monkeypatch):
    r=make_runtime(tmp_path)
    try:
        a=r.handle('سلام، پایتخت فرانسه کجاست؟')
        assert 'سلام' in a and 'پاریس' in a
        def forbidden(*args,**kwargs): raise AssertionError('unexpected action from a compound turn')
        monkeypatch.setattr(r.computer_use,'execute',forbidden)
        a=r.handle('اسم من رامین است و ماشین حساب را باز لطفاً')
        assert 'رامین' in a and 'اجرا نکردم' in a
        assert r.user_model.current_belief('name')[0]['object']=='رامین'
    finally:r.close()


def test_unknown_in_one_clause_does_not_refute_other_clause_and_scope_verified(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle('من ۵ گلدان دارم، ۹ تا فروختم. چند گلدان دارم؟ و پایتخت فرانسه کجاست؟')
        assert 'سازگار نیست' in a and 'پاریس' in a and not a.startswith('UNKNOWN:'),a
        assert r.dialogue.last_trace.reasoning_status=='COMPOUND_PARTIAL'
        from core.semantic_verifier import SemanticVerifier
        scoped=[{'subject':'ایران','predicate':'پایتخت','object':'تهران','source':'verified_local_seed','resolved':True,'unit_index':1},
                {'subject':'فرانسه','predicate':'پایتخت','object':'پاریس','source':'verified_local_seed','resolved':True,'unit_index':2}]
        verifier=SemanticVerifier()
        check=verifier.verify('پایتخت ایران و فرانسه؟','۱) تهران\n۲) پاریس',evidence=scoped)
        assert check.accepted and check.evidence_status=='SUPPORTED'
        wrong=verifier.verify('پایتخت ایران و فرانسه؟','۱) پاریس\n۲) تهران',evidence=scoped)
        assert not wrong.accepted and wrong.evidence_status!='SUPPORTED'
    finally:r.close()


def test_conditional_action_mention_not_executed(tmp_path,monkeypatch):
    r=make_runtime(tmp_path)
    try:
        monkeypatch.setattr(r.computer_use,'execute',lambda *a,**kw:pytest.fail('hypothesis triggered a real action'))
        a=r.handle('اگر ماشین حساب را باز کنم، چه اتفاقی می‌افتد؟ و اسم من چیست؟')
        assert 'اجرا نشد' in a and r.dialogue.last_trace.reasoning_status=='COMPOUND_DEFERRED'
    finally:r.close()


def test_different_permutations_keep_each_unit_and_proof_in_order(tmp_path):
    import itertools
    r=make_runtime(tmp_path)
    try:
        r.handle('اسم من آرش است و مدل ساز من آذرگون است')
        r.handle('جواب تکراری نده')
        clauses=[('اسم من چیه','آرش'),('مدل ساز من چیه','آذرگون'),('پایتخت کشور فرانسه کجاست','پاریس'),('۱۹ ضربدر ۳ چند میشه','57')]
        for i,perm in enumerate(itertools.permutations(clauses)):
            separator=' و ' if i % 2 else '؟ '
            q=separator.join(u for u,_ in perm)+'؟'
            a=r.handle(q)
            assert r.dialogue.last_trace.reasoning_status=='COMPOUND_SOLVED',a
            lines=a.splitlines(); assert len(lines)==4,a
            for line,(_,expected) in zip(lines,perm):
                assert expected in line,(q,a,expected)
    finally:r.close()
