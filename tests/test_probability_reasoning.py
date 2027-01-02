"""Exact educational finite probability via the public single brain."""
from fractions import Fraction
from math import comb
from itertools import product
import random
from unittest.mock import patch
from core.probability_reasoning import KEY,respond
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def test_public_probability_scope_and_provenance(tmp_path):
    r=make_runtime(tmp_path)
    try:
        before=r.learning_gate.stats();facts=r.knowledge.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            out=r.handle("یک تاس سالم می‌اندازیم. احتمال عدد بزرگ‌تر از ۴ چقدر است؟")
            assert "2/6 = 1/3" in out and "(5)، (6)" in out
            assert r.dialogue.last_trace.reasoning_status=="PROBABILITY_SOLVED"
            assert r.dialogue.last_trace.verification_status=="PASS" and not spy.called
        assert before==r.learning_gate.stats() and facts==r.knowledge.stats() and xp==r.effect_learning.stats()["xp"]
    finally:r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        assert "3/6 = 1/2" in r.handle("حالا احتمال عدد زوج در همین تاس چقدره؟")
        assert "2/6 = 1/3" in r.handle("حالا احتمال عدد زوج و بزرگ‌تر از ۳ در همین تاس چقدره؟")
        assert "محاسبهٔ محلی" in r.handle("از کجا مطمئنی؟")
        assert KEY not in r.dialogue.state.references
        assert "UNKNOWN:" in r.handle("حالا احتمال عدد زوج در همین تاس چقدره؟")
    finally:r.close()

def test_public_limits_and_compound(tmp_path):
    r=make_runtime(tmp_path)
    try:
        for msg,need in [
            ("دو تاس سالم می‌اندازیم. احتمال مجموع برابر ۸ چقدر است؟","مستقل"),
            ("یک سکه می‌اندازیم. احتمال شیر چقدر است؟","سالم"),
            ("در یک کیسه ۳ مهره قرمز و ۲ مهره آبی داریم؛ ۲ مهره به تصادف برمی‌داریم. احتمال تعداد قرمز برابر ۱ چقدر است؟","جایگذاری"),
            ("در یک کیسه ۳ مهره قرمز و ۲ مهره آبی داریم؛ ۲ مهره بدون جایگذاری برمی‌داریم. احتمال تعداد قرمز برابر ۱ چقدر است؟","تصادفی"),
            ("دو تاس سالم و مستقل می‌اندازیم. احتمال عدد ۴ چقدر است؟","مجموع"),
            ("دو تاس سالم و مستقل می‌اندازیم. احتمال مجموع سه تاس برابر ۴ چقدر است؟","متفاوت"),
            ("یک تاس سالم می‌اندازیم. احتمال عدد زوج یا فرد و بزرگ‌تر از ۴ چقدر است؟","مبهم"),
        ]:
            out=r.handle(msg);assert out.startswith("UNKNOWN:") and need in out,(msg,out)
        for msg in ("«یک تاس سالم می‌اندازیم. احتمال عدد ۶ چقدر است؟»",
                    "او گفت یک تاس سالم می‌اندازیم. احتمال عدد ۶ چقدر است؟",
                    "یک تاس سالم می‌اندازیم. احتمال عدد 1\u200b2 چقدر است؟"):
            r.handle(msg);assert r.dialogue.last_trace.reasoning_status!="PROBABILITY_SOLVED"
        with patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            out=r.handle("یک تاس سالم می‌اندازیم. احتمال عدد ۶ چقدر است و ماشین حساب رو باز کن")
            assert "1/6" in out and "اجرا نکردم" in out and KEY not in r.dialogue.state.references
        out=r.handle("یک تاس سالم می‌اندازیم. احتمال عدد ۶ چقدر است و پایتخت ایران کجاست؟")
        assert "1/6" in out and "تهران" in out and r.dialogue.last_trace.reasoning_status=="COMPOUND_SOLVED"
    finally:r.close()

def test_missing_assumptions_resume_after_restart(tmp_path):
    r=make_runtime(tmp_path);r.internet_access.disable()
    try:
        q="دو تاس می‌اندازیم. احتمال مجموع برابر ۷ چقدر است؟"
        assert "سالم" in r.handle(q)
        assert "مستقل" in r.handle("سالم هستند")
        assert KEY in r.dialogue.state.references
    finally:r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        assert "6/36 = 1/6" in r.handle("مستقل هستند")
        q="در یک کیسه ۳ مهره قرمز و ۲ مهره آبی داریم؛ ۲ مهره به تصادف برمی‌داریم. احتمال تعداد قرمز برابر ۱ چقدر است؟"
        assert "جایگذاری" in r.handle(q)
        assert "12/25 = 12/25" in r.handle("با جایگذاری")
        r.handle(q);r.handle("پایتخت ایران کجاست؟")
        assert KEY not in r.dialogue.state.references
        r.handle("بدون جایگذاری")
        assert r.dialogue.last_trace.reasoning_status!="PROBABILITY_SOLVED"
    finally:r.close()

def test_independent_closed_oracles():
    rng=random.Random(209)
    for _ in range(100):
        a,b=rng.randint(1,9),rng.randint(1,9);n=rng.randint(1,min(3,a+b));k=rng.randint(0,n)
        for replacement in [False,True]:
            if replacement:
                expected=comb(n,k)*Fraction(a,a+b)**k*Fraction(b,a+b)**(n-k)
            else:expected=Fraction(comb(a,k)*comb(b,n-k),comb(a+b,n))
            mode="با جایگذاری" if replacement else "بدون جایگذاری"
            out=respond(f"در یک کیسه {a} مهره سبز و {b} مهره سفید داریم؛ {n} مهره {mode} به تصادف برمی‌داریم. احتمال تعداد مهره‌های سبز برابر {k} چقدر است؟")
            assert out.status=="SOLVED" and Fraction(out.evidence[0]["object"])==expected
    for _ in range(80):
        n=rng.randint(2,4);s=rng.randint(0,6*n+2)
        # Inclusion/exclusion closed form using stars and bars, independent of
        # product enumeration and runtime convolution.
        expected=sum((-1)**j*comb(n,j)*comb(s-6*j-1,n-1) for j in range(n+1) if s-6*j>=n)
        out=respond(f"{n} تاس سالم و مستقل می‌اندازیم. احتمال مجموع برابر {s} چقدر است؟")
        assert out.status=="SOLVED" and Fraction(out.evidence[0]["object"])==Fraction(expected,6**n)
    for n in range(1,5):
        for k in range(n+1):
            out=respond(f"{n} سکه سالم و مستقل می‌اندازیم. احتمال تعداد خط برابر {k} چقدر است؟")
            assert Fraction(out.evidence[0]["object"])==Fraction(comb(n,k),2**n)

def test_event_logic_and_failure(monkeypatch):
    for expr,expected in [("زوج",Fraction(1,2)),("فرد",Fraction(1,2)),
         ("بزرگ‌تر از ۴",Fraction(1,3)),("کمتر از ۴",Fraction(1,2)),
         ("حداقل ۱",Fraction(1)),("حداکثر ۰",Fraction(0)),
         ("نابرابر با ۲",Fraction(5,6)),("یکی از {1،3،5}",Fraction(1,2)),
         ("زوج و بزرگ‌تر از ۳",Fraction(1,3)),("زوج یا بزرگ‌تر از ۳",Fraction(2,3))]:
        out=respond(f"یک تاس سالم می‌اندازیم. احتمال عدد {expr} چقدر است؟")
        assert out.status=="SOLVED" and Fraction(out.evidence[0]["object"])==expected,(expr,out)
    import core.probability_reasoning as pr
    original=pr._distribution
    monkeypatch.setattr(pr,"_distribution",lambda exp,event:{**original(exp,event),1:2})
    out=respond("یک تاس سالم می‌اندازیم. احتمال عدد ۶ چقدر است؟")
    assert out.status=="UNKNOWN" and out.state is None and not out.evidence
