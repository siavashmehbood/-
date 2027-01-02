"""Exact statistics, scoped clarification and compound guard."""
from fractions import Fraction
import random
import statistics
from unittest.mock import patch
from core.statistics_reasoning import KEY,fmt,respond,solve
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime


def test_public_exact_and_ambiguity_restart(tmp_path):
    r=make_runtime(tmp_path)
    try:
        before=r.learning_gate.stats();facts=r.knowledge.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            out=r.handle("میانگین و میانه داده های ۷، ۱۲، ۱۲، ۱۰ را حساب کن")
            assert "میانگین = 41/4" in out and "میانه = 11" in out and "دو دادهٔ وسط: 10 و 12" in out
            out=r.handle("میانگین داده های ۱٫۲، −۲٫۴، ۳٫۶ را حساب کن")
            assert "میانگین = 4/5" in out
            out=r.handle("واریانس داده های ۲، ۴، ۶ را حساب کن")
            assert "نمونه" in out and "جامعه" in out and "واریانس = " not in out
            assert r.dialogue.last_trace.reasoning_status=="STATISTICS_CLARIFY"
            assert not spy.called
        assert r.learning_gate.stats()==before and r.knowledge.stats()==facts and r.effect_learning.stats()["xp"]==xp
    finally:r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        out=r.handle("نمونه")
        assert "واریانس نمونه = 4" in out and "مخرج برای نمونه n−1 = 2" in out
        out=r.handle("حالا واریانس جامعه همین داده ها را حساب کن")
        assert "واریانس جامعه = 8/3" in out and "مخرج برای جامعه n = 3" in out
        assert "√(8/3) ≈ 1.6330" in r.handle("انحراف معیار جامعه همین داده ها را حساب کن")
        assert "محاسبهٔ محلی" in r.handle("از کجا مطمئنی؟")
        assert KEY not in r.dialogue.state.references
    finally:r.close()


def test_weighted_data_and_sample_boundaries(tmp_path):
    r=make_runtime(tmp_path)
    try:
        assert "میانگین وزنی = 10" in r.handle("میانگین وزنی مقادیر ۲، ۸، ۱۴ با وزن های ۱، ۲، ۳ را حساب کن")
        assert "دست‌کم دو مشاهده" in r.handle("واریانس نمونه داده های ۳ را حساب کن")
        assert "واریانس جامعه = 0" in r.handle("واریانس جامعه داده های ۳ را حساب کن")
        assert "انحراف معیار نمونه = 2" in r.handle("انحراف معیار نمونه داده های ۲، ۴، ۶ را حساب کن")
        for query in ("میانگین وزنی مقادیر ۲، ۸، ۱۴ با وزن های ۱، ۲ را حساب کن",
                      "میانگین وزنی مقادیر ۲، ۸ با وزن های ۰، ۰ را حساب کن",
                      "میانگین وزنی مقادیر ۲، ۸ با وزن های -۱، ۲ را حساب کن",
                      "میانگین داده های 1,000، 200 را حساب کن",
                      "میانگین داده های 1000001، 2 را حساب کن"):
            assert r.handle(query).startswith("UNKNOWN:"),query
            assert KEY not in r.dialogue.state.references
        assert "میانه = 3" in r.handle("میانه داده های 8، 3، 1 را حساب کن")
        assert "دامنه تغییرات = 7" in r.handle("دامنه تغییرات همین داده ها را حساب کن")
    finally:r.close()


def test_scope_compound_no_unrequested_execution(tmp_path):
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            out=r.handle("میانگین داده های ۲، ۴، ۶ را حساب کن و ماشین حساب رو باز کن")
            assert "میانگین = 4" in out and "اجرا نکردم" in out
            assert KEY not in r.dialogue.state.references
        out=r.handle("میانگین داده های ۲، ۴، ۶ چند است؟ و پایتخت ایران کجاست؟")
        assert "میانگین = 4" in out and "تهران" in out
        assert r.dialogue.last_trace.reasoning_status=="COMPOUND_SOLVED"
        assert "1) «4»" in r.handle("از کجا می‌دونی؟")
        r.handle("واریانس داده های ۲، ۴، ۶ را حساب کن")
        r.handle("پایتخت فرانسه کجاست؟")
        assert KEY not in r.dialogue.state.references
        r.handle("نمونه");assert not r.dialogue.last_trace.reasoning_status.startswith("STATISTICS_")
        for q in ('«میانگین داده های 2، 4 را حساب کن»',
                  'او گفت میانگین داده های 2، 4 را حساب کن',
                  'میانگین داده های 1\u200b2، 5 را حساب کن'):
            out=r.handle(q)
            assert r.dialogue.last_trace.reasoning_status!="STATISTICS_SOLVED"
    finally:r.close()


def test_malformed_persisted_state_fail_closed():
    for p in ({"values":["1/2","2"],"weights":None,"metrics":["واریانس"],"x":1},
              {"values":["1/3","2"],"weights":None,"metrics":["واریانس"]},
              {"values":["1/0","2"],"weights":None,"metrics":["واریانس"]},
              {"values":["1000001","2"],"weights":None,"metrics":["واریانس"]},
              {"values":["1","2"],"weights":None,"metrics":["میانگین وزنی"]}):
        assert respond("نمونه",p) is None


def test_generated_exact_stats_independent_oracle():
    rng=random.Random(2071)
    for _ in range(170):
        values=[Fraction(rng.randint(-150,150),10) for _ in range(rng.randint(2,15))]
        metrics=["میانگین","میانه","دامنه تغییرات","واریانس نمونه","واریانس جامعه"]
        out,evidence=solve(values,metrics)
        observed={f["predicate"]:f["object"] for f in evidence}
        # Pairwise squared distances independently equal n × sum squared
        # deviations; avoids repeating implementation's deviations formula.
        n=len(values)
        pair=sum((a-b)**2 for i,a in enumerate(values) for b in values[i+1:])
        assert observed=={"میانگین":fmt(statistics.mean(values)),"میانه":fmt(statistics.median(values)),
                          "دامنه تغییرات":fmt(max(values)-min(values)),
                          "واریانس نمونه":fmt(pair/(n*(n-1))),"واریانس جامعه":fmt(pair/(n*n))}
        weights=[Fraction(rng.randint(1,12),10) for _ in values]
        result,_=solve(values,["میانگین وزنی"],weights)
        assert "میانگین وزنی = "+fmt(sum(a*b for a,b in zip(values,weights))/sum(weights)) in result
