"""Exact linear algebra through public runtime, independent numeric oracle."""
from fractions import Fraction
import random
from unittest.mock import patch

from core.algebra_reasoning import KEY,solve_equation,respond,fmt
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime


def test_public_linear_equations_restart_explanation(tmp_path):
    r=make_runtime(tmp_path)
    try:
        before=r.learning_gate.stats();facts=r.knowledge.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            out=r.handle("معادله 3x+7=28 را حل کن")
            assert "از هر دو طرف 7 کم" in out and "3x = 21" in out and "x = 7" in out
            assert "طرف چپ = 28؛ طرف راست = 28" in out
            assert r.dialogue.last_trace.reasoning_status=="ALGEBRA_SOLVED"
            assert not spy.called
        assert before==r.learning_gate.stats() and facts==r.knowledge.stats() and xp==r.effect_learning.stats()["xp"]
    finally:r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        assert "ضریب x برابر 3" in r.handle("چرا تقسیم کردی؟")
        assert "یک مقدار یکسان" in r.handle("چرا از دو طرف کم کردی؟")
        assert "x = 7" in r.handle("چطور به جواب رسیدی")
        assert "محاسبهٔ محلی" in r.handle("از کجا مطمئنی؟")
        assert KEY not in r.dialogue.state.references
    finally:r.close()


def test_both_sides_fraction_parentheses_and_identity(tmp_path):
    r=make_runtime(tmp_path)
    try:
        for problem,expected in (
            ("۲(x−۳)=x+۱","7"),
            ("(3/2)x+1=4","2"),
            ("-4x+2=2x+9","-7/6"),
            ("(x+1)/3=5/2","13/2"),
            ("2.5x+1.25=3.75","1"),
            ("(2+3)(x-1)=8","13/5"),
        ):
            out=r.handle(f"معادله {problem} را حل کن");assert f"x = {expected}" in out and "وارسی با جایگذاری" in out,(problem,out)
            assert r.dialogue.last_trace.verification_status=="PASS"
        assert "بی‌نهایت جواب" in r.handle("معادله 2(x+1)=2x+2 را حل کن")
        assert r.dialogue.last_trace.reasoning_status=="ALGEBRA_IDENTITY"
        out=r.handle("معادله 2x+2=2x+3 را حل کن")
        assert "هیچ جوابی ندارد" in out and "0 = 1" in out
        assert r.dialogue.last_trace.reasoning_status=="ALGEBRA_CONTRADICTION"
        assert "تقسیم بر صفر تعریف‌نشده" in r.handle("چرا تقسیم کردی؟")
    finally:r.close()


def test_non_linear_unsupported_zero_ambiguity_and_mixed_scope(tmp_path):
    r=make_runtime(tmp_path)
    try:
        for eq in ("x*x=4","x^2=4","x+y=4","1/x=3","x/0=1","3/2x=1",
                   "x=2=3","2 3*x=5","(x+2=3","2**x=3","x/(x-x+1)=3","12345678x=3"):
            out=r.handle(f"معادله {eq} را حل کن")
            assert out.startswith("UNKNOWN:") and KEY not in r.dialogue.state.references,(eq,out)
        for q in ("«معادله 3x+7=28 را حل کن»","او گفت معادله 2x=6 را حل کن","معادله 1\u200b2x=24 را حل کن"):
            r.handle(q);assert r.dialogue.last_trace.reasoning_status!="ALGEBRA_SOLVED"
        with patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            reply=r.handle("معادله 2x=6 را حل کن و ماشین حساب رو باز کن")
            assert "x = 3" in reply and "اجرا نکردم" in reply
            assert KEY not in r.dialogue.state.references
        reply=r.handle("معادله x/2=3 را حل کن و پایتخت ایران کجاست؟")
        assert "x = 6" in reply and "تهران" in reply
        assert r.dialogue.last_trace.reasoning_status=="COMPOUND_SOLVED"
        r.handle("معادله 3x+7=28 را حل کن");r.handle("پایتخت فرانسه کجاست؟")
        assert KEY not in r.dialogue.state.references
        r.handle("چرا تقسیم کردی؟");assert r.dialogue.last_trace.reasoning_status!="ALGEBRA_SOLVED"
    finally:r.close()


def test_generated_exact_root_independent_oracle():
    rng=random.Random(208)
    for _ in range(200):
        a,b,c,d,e,f,g=[rng.randint(-9,9) for _ in range(7)]
        eq=f"({a})*(({b})*x+({c}))+({d})=({e})*(x+({f}))+({g})"
        if a*b==e:
            s=solve_equation(eq)
            assert s.status==("IDENTITY" if a*c+d==e*f+g else "CONTRADICTION")
        else:
            # Derive an independent closed solution directly from the
            # generated data; check actual unexpanded sides numerically.
            x=Fraction(e*f+g-a*c-d,a*b-e)
            s=solve_equation(eq);assert s.status=="SOLVED" and s.root==x
            assert a*(b*x+c)+d==e*(x+f)+g==s.verified_value
            out=respond(f"معادله {eq} را حل کن")
            assert f"x = {fmt(x)}" in out.answer


def test_verifier_disagreement_returns_unknown(monkeypatch):
    import core.algebra_reasoning as ar
    real=ar.evaluate
    monkeypatch.setattr(ar,"evaluate",lambda node,x:real(node,x)+1)
    r=respond("معادله 3x+7=28 را حل کن")
    assert r.status=="UNKNOWN" and "وارسی مستقل" in r.answer and r.state is None
