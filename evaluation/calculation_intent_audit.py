"""Public runtime replay of symbolic/word calculation requests and mentions."""
import json, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from core.turn_input import TurnInput

cases = [
 ("من 2+3 را روی کاغذ نوشتم",None),
 ("نمی‌خوام ۲+۳ رو حساب کنی",None),
 ("دوستم گفت ۲+۳ رو حساب کن",None),
 ("عدد ۲+۳ چند رقم دارد؟",None),
 ("2+3abc",None),
 ("عبارت ۱۲+۸ را به عنوان مثال نوشتم",None),
 ("اگر ۲+۳ را حساب کنی",None),
 ("2+3=7",None),
 ("عبارت «2+3» چند کاراکتر دارد؟",None),
 ("فایل 2+3.txt را توضیح بده",None),
 ("۲+۳=","5"),("۲+۳ چند میشه","5"),
 ("لطفاً ۱۲ + ۸ را حساب کن","20"),("(۲+۳)×۴","20"),
 ("حاصل «۲+۳» چنده؟","5"),("۲۵ ضربدر ۴ چند میشه؟ فقط جواب بده.","100"),
 ("بیست و پنج ضربدر چهار چند میشه؟ فقط جواب بده.","100"),
 ("۶ تقسیم بر صفر","تقسیم بر صفر"),
 ("2 3+4","نامعتبر"),("2..+3","نامعتبر"),("2+","نامعتبر"),
 ("می تونی هفت ضربدر شش رو حساب کنی؟","42"),
 ("حاصل ۹×۷ چیست","63"),("calculate 8*(2+3)","40"),
 ("۲+۳ و ۴+۵","2+3 = 5|4+5 = 9"),
 ("حاصل ۱۲+۳ چیست و نتیجه ۸×۴ چنده؟","12+3 = 15|8*4 = 32"),
 ("نه ضربدر پنج","45"),("۳−۲","1"),
 ("۲ + ۳ به علاوه ۴","9"),
 ("منهای ۳ + ۸","5"),
 ("دوستم گفت ۲+۳ چنده و ۴+۵ چنده",None),
 ("عدد ۲+۳ چند رقم دارد و ۴+۵ چنده؟","4+5 = 9"),
]
rows=[]
for i,(q,expected) in enumerate(cases):
    with TemporaryDirectory() as tmp:
        r=make_runtime(Path(tmp))
        try:
            before=r.user_model.current_profile(100); gate=r.learning_gate.stats()
            with patch.object(r.orchestrator,"run_tool",wraps=r.orchestrator.run_tool) as spy:
                answer=r.handle(TurnInput(q,"voice" if i%2 else "typed","text"))
            calls=[x.kwargs.get("expression") for x in spy.call_args_list if x.args==("calculate",)]
            msg=r.cognitive_system.pipeline.conversation_foundation.current_state()["latest_message"]
            unchanged=before==r.user_model.current_profile(100) and gate==r.learning_gate.stats()
            ok=(not calls if expected is None else len(calls)==len(expected.split("|")) and all(x in answer for x in expected.split("|"))) and unchanged
            rows.append(dict(input=q,expected=expected,answer=answer,calculations=calls,unchanged=unchanged,intent=msg["intent"],passed=ok))
        finally:r.close()
print(json.dumps(dict(commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
    tracked_working_tree_clean=not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),cases=rows),ensure_ascii=False,indent=2))
