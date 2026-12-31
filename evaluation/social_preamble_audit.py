"""Synthetic public runtime audit of social preambles and substantive requests."""
import json, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from core.turn_input import TurnInput

# Each choice is set before running either version. Answer content, scoped state,
# original observation, one turn, no side effects, no profile or gate contamination.
CASES = [
    ('سلام', ('سلام',), None, 0),
    ('سلام، پایتخت فرانسه کجاست؟', ('سلام','پاریس'), None, 0),
    ('درود پایتخت ایران کجاست', ('سلام','تهران'), None, 0),
    ('سلام ایران لطفاً پایتخت فرانسه کجاست؟', ('سلام','پاریس'), None, 0),
    ('سلام و پایتخت ایران کجاست؟', ('سلام','تهران'), None, 0),
    ('سلام! ۲۳ + ۸ چند میشه؟', ('سلام','31'), None, 1),
    ('درود لطفا هفده ضربدر سه', ('سلام','51'), None, 1),
    ('ممنون، ۳۶/۴ چنده؟', ('9',), None, 1),
    ('سلام خوبی؟ لطفاً ۱۶*۳ چند میشه', ('سلام','48'), None, 1),
    ('سلام، پایتخت ایران کجاست و نتیجه ۷*۶ چنده؟', ('سلام','تهران','42'), None, 1),
    ('سلام. برای امتحان آمار ۴۰ دقیقه وقت دارم، چطور درس بخونم؟', ('سلام','40 دقیقه','تمرین'), 'study_plan_context', 0),
    ('سلام ایران، لطفا برای امتحان آمار ۵۵ دقیقه وقت دارم، چطور درس بخونم؟', ('سلام','55 دقیقه','تمرین'), 'study_plan_context', 0),
    ('درود لطفاً برای امتحان فیزیک چطور درس بخونم؟', ('سلام','فیزیک','مرور'), 'study_plan_context', 0),
    ('لطفا برای امتحان جبر ۳۵ دقیقه وقت دارم چطور درس بخونم؟', ('35 دقیقه','تمرین'), 'study_plan_context', 0),
    ('سلام، امروز روز سختی داشتم، می تونی کمکم کنی یکم آروم بشم؟', ('سلام','استراحت'), None, 0),
    ('درود ایران. لطفاً امروز روز سختی داشتم، کمکم کن آروم بشم', ('سلام','استراحت'), None, 0),
    ('سلام لطفاً تمرین دنباله هندسی با جمله اول ۵ و نسبت ۳ و شماره جمله ۶ بده', ('سلام','جمله','6'), 'sequence_tutor', 0),
    ('ممنون، تمرین دنباله حسابی با جمله اول ۷ و اختلاف ۴ و شماره جمله ۵ بده', ('جمله','5'), 'sequence_tutor', 0),
    ('درود ایران، میخوام شیمی رو یاد بگیرم', ('شیمی','خودت یاد بگیری'), None, 0),
    ('سلام به من اخترشناسی یاد بده', ('اخترشناسی','خودت یاد بگیری'), None, 0),
    ('سلام، من ۱۸ کتاب دارم، ۴ تا قرض دادم و ۵ تا خریدم. چند کتاب دارم؟', ('سلام','19 کتاب'), 'quantity_context', 0),
    ('سلام، پایتخت ایران کجاست و ماشین حساب رو باز کن', ('تهران','اجرا نکردم'), None, 0),
    ('سلام ماشین حساب رو باز کن', ('اجرا نکردم',), None, 0),
    ('سلام، خودت زبان ترکی یاد بگیر', (), None, 0),
    ('سلام، نمیخوام ۳+۵ رو حساب کنی', (), None, 0),
    ('سلام، دوستم گفت ۲+۳ رو حساب کن', (), None, 0),
    ('سلام، اگر ۳+۴ را حساب کنی', (), None, 0),
    ('«سلام لطفا ۳+۴ رو حساب کن»', (), None, 0),
    ('گفتم سلام، ۳+۵ رو حساب نکن', (), None, 0),
    ('سلام، عبارت ۲+۳ چند رقم دارد؟', (), None, 0),
    ('سلام، پایتخت شهر خیالی زینورا کجاست؟', ('اطلاعات قابل اتکا',), None, 0),
]

def run():
    rows=[]
    for i,(q,required,scope,calls_expected) in enumerate(CASES):
        with TemporaryDirectory() as tmp:
            r=make_runtime(Path(tmp))
            try:
                before=r.user_model.current_profile(100); gate=r.learning_gate.stats(); turns=r.dialogue.state.turns
                with patch.object(r.orchestrator,'run_tool',wraps=r.orchestrator.run_tool) as spy, patch.object(r.computer_use,'execute',side_effect=AssertionError('unexpected desktop action')) as action, patch.object(r,'_handle_learning_mission_intent',side_effect=AssertionError('unexpected mission dispatch')) as mission:
                    a=r.handle(TurnInput(q,'voice' if i%2 else 'typed','text'))
                calls=[x.kwargs.get('expression') for x in spy.call_args_list if x.args==('calculate',)]
                msg=r.cognitive_system.pipeline.conversation_foundation.current_state()['latest_message']
                unchanged=before==r.user_model.current_profile(100) and gate==r.learning_gate.stats()
                valid=(all(x in a for x in required) and len(calls)==calls_expected and not action.called and not mission.called and unchanged and (not scope or scope in r.dialogue.state.references) and msg['input']['raw_text']==q and r.dialogue.state.turns==turns+1)
                rows.append(dict(input=q,answer=a,required=required,scope=scope,calculations=calls,intent=msg['intent'],raw_preserved=msg['input']['raw_text']==q,unchanged=unchanged,passed=valid))
            except Exception as exc:rows.append(dict(input=q,error=type(exc).__name__+': '+str(exc),passed=False))
            finally:r.close()
    return dict(commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
                tracked_working_tree_clean=not subprocess.check_output(['git','status','--porcelain','--untracked-files=no'],text=True).strip(),cases=rows)

if __name__=='__main__':print(json.dumps(run(),ensure_ascii=False,indent=2))
