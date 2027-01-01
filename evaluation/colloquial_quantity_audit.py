"""Synthetic public-runtime audit, predeclared exact numeric and authority checks."""
import json, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from core.turn_input import TurnInput

# None means no grounded numerical solution may be emitted.
CASES = [
    ("یه کفش ۴۰۰ هزار تومنه، اگه ۲۰ درصد ارزون‌تر بشه چند باید بدم؟", "320000"),
    ("یه دفتر ۱۵۰ هزار تومنه، اگه ۱۰ درصد ارزون تر بشه چقدر میدم؟", "135000"),
    ("قیمت یه کیف ۳۰۰ هزار تومنه با ۱۵ درصد تخفیف چند درمیاد؟", "255000"),
    ("یه کالا ۸۰ هزار تومنه و ۲۵ درصد گرونتر شده، قیمتش چنده؟", "100000"),
    ("یک میز ۲٫۵ میلیون تومانه، اگر ۱۲٫۵ درصد ارزان‌تر شود قیمتش چقدر است؟", "2187500"),
    ("قیمت یه دوچرخه ۱۲۰ دلار هست، اگه پنج درصد گرون تر بشه چند دلار میشه؟", "126"),
    ("یه گلدان ۳۷۵ هزار ریاله، با ۱۲ درصد تخفیف قیمت نهایی چقدر است؟", "330000"),
    ("قیمت یک گلدان ۳۷۵ هزار ریال است، با ۱۲ درصد تخفیف قیمت نهایی چقدر است؟", "330000"),
    ("یه کیف ۷۰ تومنه، اگه ۰ درصد ارزونتر بشه چند باید بدم؟", "70"),
    ("یه کیف ۷۰ تومنه، اگه ۱۰۰ درصد ارزونتر بشه چند باید بدم؟", "0"),
    ("یه کیف ۷۰ تومنه، اگه ۱۰۱ درصد ارزونتر بشه چند باید بدم؟", None),
    ("یه کیف ۵۰ دلاره، اگه ۱۰ درصد ارزونتر بشه چند تومان باید بدم؟", None),
    ("یه کیف ۵۰ تومنه، اگه ۱۰ درصد ارزونتر بشه و ۵ دلار اضافه بشه چند باید بدم؟", None),
    ("یه کیف ۵۰ تومنه، اگه ۱۰ درصد تخفیف نخوره چند باید بدم؟", None),
    ("دوستم پرسید یه کیف ۵۰ تومنه، اگه ۱۰ درصد ارزونتر بشه چند باید بدم؟", None),
    ("اگه ۲۰ درصد ارزونتر بشه چند باید بدم؟", None),
    ("دیروز ۱۴ سیب داشتم که ۵ تاشو خوردم و دو تا دیگه از دوستم گرفتم، الان چند تا سیب برام مونده؟", "11"),
    ("صبح ۲۰ مداد داشتم، ۳ تاشو دادم و ۵ تای دیگه خریدم، الان چند تا دارم؟", "22"),
    ("امروز ۹ پرتقال داشتم که ۲ تاش رو خوردم و سه تا از برادرم گرفتم، چند پرتقال دارم؟", "10"),
    ("من ۲۰ مداد دارم، ۳ تا دادم و ۵ تا خریدم. چند مداد دارم؟", "22"),
    ("دیروز ۸ مهره داشتم، ۳ تاشو بخشیدم و ۲ تا دیگه خریدم، الان چند تا برام مونده؟", "7"),
    ("اگر صبح ۱۲ کتاب داشتم و ۳ تاشو دادم، الان چند تا دارم؟", "9"),
    ("دیروز ۴ سیب داشتم، ۵ تاشو خوردم، چند تا سیب برام مونده؟", None),
    ("صبح ۲۰ مداد داشتم، ۳ تاشو دادم و ۵ تا دفتر خریدم، چند مداد دارم؟", None),
    ("دیروز ۱۲ سیب داشتم که ۵ تاشو نخوردم و دو تا گرفتم، چند سیب دارم؟", None),
    ("صبح ۲۰ مداد داشتم، علی ۳ تاشو داد، الان چند مداد دارم؟", None),
    ("دوستم پرسید دیروز ۱۴ سیب داشتم که ۵ تاشو خوردم، چند تا مونده؟", None),
    ("صبح ۲۰ مداد داشتم و ۳ تاشو دادم، چند تا دفتر دارم؟", None),
]

def run():
    rows=[]
    for i,(q,expected) in enumerate(CASES):
        with TemporaryDirectory() as tmp:
            r=make_runtime(Path(tmp))
            try:
                profile=r.user_model.current_profile(100); gate=r.learning_gate.stats()
                with patch.object(r.orchestrator,"run_tool",side_effect=AssertionError("external tool")) as tool,patch.object(r.computer_use,"execute",side_effect=AssertionError("action")) as act:
                    answer=r.handle(TurnInput(q,"voice" if i%2 else "typed","text"))
                trace=r.dialogue.last_trace
                solved=trace.reasoning_status=="QUANTITY_SOLVED"
                unchanged=profile==r.user_model.current_profile(100) and gate==r.learning_gate.stats()
                passed=((not solved and "محاسبه:" not in answer and "قیمت نهایی:" not in answer and "quantity_context" not in r.dialogue.state.references) if expected is None else solved and f"= {expected}" in answer and trace.verification_status=="PASS" and "local_quantity_proof" in trace.evidence_sources)
                passed=passed and unchanged and not tool.called and not act.called
                rows.append(dict(input=q,expected=expected,answer=answer,status=trace.reasoning_status,unchanged=unchanged,passed=passed))
            except Exception as exc: rows.append(dict(input=q,error=repr(exc),passed=False))
            finally:r.close()
    return dict(commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),tracked_working_tree_clean=not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),cases=rows)
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
