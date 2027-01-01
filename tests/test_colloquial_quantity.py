"""Held-out language substitutions with independent exact price/count oracles."""
from fractions import Fraction
import random
import pytest
from core.quantity_reasoning import reason
from tests.test_compound_turn_grounding import make_runtime

@pytest.mark.parametrize("q,expected", [
    ("یه آینه ۳۲۰ هزار تومنه، اگه ۲۵ درصد ارزونتر بشه چند باید بدم؟","240000"),
    ("قیمت یه چراغ ۲۴۰ دلاره، ۱۲٫۵ درصد گرونتر شده، قیمتش چنده؟","270"),
    ("یک بسته ۹۰ ریاله، اگر ده درصد ارزان تر شود قیمتش چقدر است؟","81"),
    ("قیمت یه قاب ۴۰ یورو هست با ۵ درصد تخفیف چند درمیاد؟","38"),
    ("دیشب ۴۸ ماگ داشتم که هفت تاش رو بخشیدم و ۹ تا از خواهرم گرفتم، چند تا ماگ برام مونده؟","50"),
    ("پریروز ۳۰ پاکت داشتم، ۴ تاش را دادم و شش تای دیگر خریدم، چند تا مونده؟","32"),
])
def test_new_items_and_exact_proof(tmp_path,q,expected):
    r=make_runtime(tmp_path)
    try:
        ans=r.handle(q)
        assert f"= {expected}" in ans,ans
        assert r.dialogue.last_trace.reasoning_status=="QUANTITY_SOLVED"
        assert r.dialogue.last_trace.verification_status=="PASS"
        assert "local_quantity_proof" in r.dialogue.last_trace.evidence_sources
    finally:r.close()

@pytest.mark.parametrize("q", [
    "یه آینه ۵۰ یورو هست، اگه ۲۰ درصد ارزونتر بشه چند ریال باید بدم؟",
    "یه دفتر ۵۰ تومنه، اگه ۱۲۰ درصد ارزونتر بشه قیمتش چنده؟",
    "یه دفتر ۵۰ تومنه، اگه ۱۰ درصد ارزونتر نشه قیمتش چنده؟",
    "یه دفتر ۵۰ تومنه و ده درصد، قیمتش چنده؟",
    "یه دفتر ۵۰ تومنه، اگه ۱۰ درصد ارزونتر بشه چقدر تخفیف میدم؟",
    "صبح ۹ پرتقال داشتم، ۲ سیب از دوستم گرفتم، چند تا پرتقال برام مونده؟",
    "صبح ۹ پرتقال داشتم، ۲ تا از دوستم دادم، چند تا پرتقال برام مونده؟",
    "صبح علی ۹ پرتقال داشت، ۲ تاشو داد، چند تا برام مونده؟",
    "صبح ۹ پرتقال داشتم که ۲ تاشو خوردم و شاید ۳ تا گرفتم، چند تا دارم؟",
    "صبح ۹ پرتقال داشتم که ۱۲ تاشو خوردم و ۵ تا گرفتم، چند تا دارم؟",
    "صبح ۹ پرتقال داشتم، ۲ تاشو فروختم و ۵ تا از دوستم نگرفتم، چند تا دارم؟",
])
def test_unsupported_and_ambiguous_frames_have_no_proof(tmp_path,q):
    result=reason(q)
    assert result is None or result.status!="SOLVED"
    r=make_runtime(tmp_path)
    try:
        ans=r.handle(q)
        assert "محاسبه:" not in ans and "قیمت نهایی:" not in ans,ans
        assert r.dialogue.last_trace.reasoning_status!="QUANTITY_SOLVED"
        assert "quantity_context" not in r.dialogue.state.references
    finally:r.close()

def test_randomized_composition_independent_oracle():
    rng=random.Random(17745)
    labels=("سینی","قاب","گلدان بزرگ","چراغ","کیسه","مهره سبز")
    for _ in range(160):
        item=rng.choice(labels);base=rng.randrange(1,9000)
        percent=rng.randrange(0,101)
        up=rng.choice((True,False))
        word=rng.choice(("گرون‌تر","گران تر") if up else ("ارزونتر","ارزان‌تر"))
        cur=rng.choice(("تومنه","ریاله","دلاره","یورو هست"))
        q=f"یه {item} {base} هزار {cur}، اگه {percent} درصد {word} بشه چند باید بدم؟"
        v=reason(q)
        expected=Fraction(base*1000*(100+percent if up else 100-percent),100)
        assert v and v.status=="SOLVED",q
        assert Fraction(v.proof["result"])==expected and v.state["item"]==item
    for _ in range(160):
        item=rng.choice(labels); base=rng.randrange(1,200);loss=rng.randrange(0,base+1);gain=rng.randrange(0,40)
        when=rng.choice(("دیروز","صبح","دیشب")); part=rng.choice(("تاشو","تاش رو","تاش را"))
        source=rng.choice(("دوستم","برادرم","همکارم"))
        q=f"{when} {base} {item} داشتم که {loss} {part} دادم و {gain} تا از {source} گرفتم، چند تا {item} برام مونده؟"
        v=reason(q); assert v and v.status=="SOLVED",q
        # Independent ledger simulation, not parser or solver formula.
        ledger=[item]*base
        for _ in range(loss): ledger.pop()
        ledger.extend([item]*gain)
        assert v.proof["result"]==len(ledger) and v.state["owner"]=="من"

def test_colloquial_followup_original_basis_and_scope(tmp_path):
    r=make_runtime(tmp_path)
    try:
        assert "= 720" in r.handle("یه ساعت ۸۰۰ تومنه، اگه ۱۰ درصد ارزونتر بشه چند باید بدم؟")
        assert "= 600" in r.handle("اگه ۲۵ درصد ارزونتر بشه چند باید بدم؟")
        r.handle("پایتخت ایران کجاست؟")
        assert r.handle("اگه ۲۵ درصد ارزونتر بشه چند باید بدم؟").startswith("UNKNOWN:")
        assert "= 14" in r.handle("دیشب ۱۸ مهره داشتم که ۴ تاشو دادم، چند تا مونده؟")
        assert "فرضی" in r.handle("اگر ۲ تای دیگه بخرم چند تا میشه؟")
        assert "16 مهره" in r.handle("چرا؟")
    finally:r.close()
