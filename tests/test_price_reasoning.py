"""Actual offline public-runtime acceptance and independent arithmetic oracle."""
from fractions import Fraction
from decimal import Decimal
import random
import pytest

from core.quantity_reasoning import reason
from core.price_reasoning import numeric
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime


@pytest.mark.parametrize("q,expected", [
    ("قیمت یک کتاب ۲۴۰ هزار تومان است، با ۱۵ درصد تخفیف چقدر می‌شود؟","204000"),
    ("هر دفتر ۳۵۰۰۰ تومان است، ۶ دفتر چقدر می‌شود؟","210000"),
    ("۳ کیلو برنج ۲۷۰۰۰۰ تومان است، ۵ کیلو چقدر می‌شود؟","450000"),
    ("۵۰۰۰۰۰ تومان دارم، ۳ کتاب هر کدام ۱۲۰۰۰۰ تومان می‌خرم. چقدر پول می‌ماند؟","140000"),
    ("قیمت یک کیف ۸۰۰۰۰ تومان است، اگر ۱۰ درصد گران شود قیمت جدید چقدر است؟","88000"),
    ("۲۰ درصد از ۳۵۰ چند می‌شود؟","70"),
    ("قیمت گلدان ۳۵۰٬۰۰۰ ریال است، با ۱۲٫۵ درصد تخفیف قیمت نهایی چقدر است؟","306250"),
    ("سه لیتر شیر ده تومان است، یک لیتر چقدر می‌شود؟","10/3"),
    ("هر خودکار ۲٫۵ دلار است، ۷ خودکار چند می‌شود؟","17.5"),
    ("پنج درصد از دویست و چهل چند می‌شود؟","12"),
])
def test_word_problem_public_runtime(tmp_path,q,expected):
    r=make_runtime(tmp_path)
    try:
        a=r.handle(q)
        assert not a.startswith("UNKNOWN:") and f"= {expected}" in a,a
        assert r.dialogue.last_trace.reasoning_status=="QUANTITY_SOLVED"
        assert r.dialogue.last_trace.verification_status=="PASS"
        assert "local_quantity_proof" in r.dialogue.last_trace.evidence_sources
    finally:r.close()


def test_discount_recomputes_from_original_basis_restart_and_expiry(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle("قیمت کاپشن ۲ میلیون تومان است، با ۲۰ درصد تخفیف چقدر می‌شود؟")
        assert "= 1600000" in a
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        a=r.handle("اگر تخفیف ۳۵ درصد باشد چقدر می‌شود؟")
        assert "= 1300000" in a and "2000000" in a
        assert "محاسبه" in r.handle("چطور حساب کردی")
        a=r.handle("از کجا مطمئنی؟")
        assert "1300000" in a and "محاسبه" in a
        r.handle("پایتخت ایران کجاست؟")
        a=r.handle("اگر تخفیف ۲۵ درصد باشد چقدر می‌شود؟")
        assert a.startswith("UNKNOWN:") and "قیمت اولیه" in a
    finally:r.close()


def test_rate_followups_and_shortfall(tmp_path):
    r=make_runtime(tmp_path)
    try:
        assert "= 56250" in r.handle("۳ کیلوگرم خرما ۲۲۵۰۰ تومان است، ۷٫۵ کیلو چقدر می‌شود؟")
        assert "= 90000" in r.handle("اگر ۱۲ کیلو خرما بخرم چقدر می‌شود؟")
        assert r.handle("اگر ۲ گرم خرما بخرم چقدر می‌شود؟").startswith("UNKNOWN:")
        assert "= 5" in r.handle("۱۲ تومان دارم، ۱ قلم هر کدام ۷ تومان می‌خرم. چقدر پول می‌ماند؟")
        a=r.handle("اگر ۳ قلم بخرم چقدر می‌شود؟")
        assert "= -9" in a and "9 تومان کمبود" in a
        r.handle("/help")
        assert "quantity_context" not in r.dialogue.state.references
        assert not r.handle("اگر ۴ قلم بخرم چقدر می‌شود؟").startswith("با همان نرخ")
    finally:r.close()


def test_compound_price_problems_retain_premises_and_other_questions(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle("قیمت یک کتاب ۲۴۰,۰۰۰ تومان است، با ۱۵ درصد تخفیف چقدر می‌شود؟ و ۹+۸ چند می‌شود؟")
        assert "204000" in a and "9+8 = 17" in a
        assert r.dialogue.last_trace.reasoning_status=="COMPOUND_SOLVED"
        a=r.handle("۵۰۰۰۰۰ تومان دارم، ۳ کتاب هر کدام ۱۲۰۰۰۰ تومان می‌خرم. چقدر پول می‌ماند؟ و پایتخت فرانسه کجاست؟")
        assert "140000" in a and "پاریس" in a
        assert r.dialogue.last_trace.reasoning_status=="COMPOUND_SOLVED"
    finally:r.close()


@pytest.mark.parametrize("q",[
    "۳ کیلو برنج ۲۷۰۰۰۰ تومان است، ۵ گرم چقدر می‌شود؟",
    "هر کتاب ۹۰ تومان است، ۶ دفتر چقدر می‌شود؟",
    "قیمت کیف ۸۰۰۰۰ تومان است، با ۱۵۰ درصد تخفیف چقدر می‌شود؟",
    "۰ لیتر بنزین ۸۰ تومان است، ۲ لیتر چقدر می‌شود؟",
    "۵۰۰ تومان دارم، ۳ کتاب هر کدام ۱۲۰ ریال می‌خرم. چقدر پول می‌ماند؟",
    "هر کتاب ۹۰ تومان است، ۲٫۵ کتاب چقدر می‌شود؟",
])
def test_explicit_inconsistent_inputs_clarified(q):
    r=reason(q)
    assert r.status=="CLARIFY" and r.proof is None and r.state is None


@pytest.mark.parametrize("q",[
    "قیمت کتاب امروز چقدر است؟",
    "قیمت کیف ۸۰۰۰۰ تومان است، با ۱۰ درصد تخفیف و ۵ درصد مالیات چقدر می‌شود؟",
    "قیمت کیف ۸۰۰۰۰ تومان است، با ۱۰ درصد تخفیف و ۵ درصد دیگر چقدر می‌شود؟",
    "قیمت کیف ۸۰۰۰۰ تومان است، با ۱۰ درصد تخفیف چقدر می‌شود و نوت پد را باز کن",
])
def test_unsupported_or_mixed_action_not_solved(q):
    result=reason(q)
    assert result is None or result.status!="SOLVED"


def test_independent_randomized_exact_oracle():
    rng=random.Random(2846)
    for _ in range(100):
        p=rng.randint(0,100);base=rng.randint(1,900000)
        mode=rng.choice(("تخفیف","افزایش قیمت"))
        q=f"قیمت میز {base} تومان است، با {p} درصد {mode} چقدر می شود؟"
        v=reason(q)
        expected=Decimal(base)*(Decimal(1)+Decimal(p if mode=="افزایش قیمت" else -p)/100)
        assert v.status=="SOLVED" and Fraction(v.proof["result"])==Fraction(expected)
    for _ in range(100):
        count=rng.randint(1,12);cost=rng.randint(1,1000);budget=rng.randint(0,12000)
        v=reason(f"{budget} تومان دارم، {count} لیوان هر کدام {cost} تومان می خرم. چقدر پول می ماند؟")
        expected=budget
        for i in range(count):expected-=cost
        assert v.status=="SOLVED" and Fraction(v.proof["result"])==expected
    for _ in range(100):
        q=rng.randint(1,12);t=rng.randint(1,12);cost=rng.randint(1,1000)
        v=reason(f"{q} متر پارچه {cost} ریال است، {t} متر چقدر می شود؟")
        got=Fraction(v.proof["result"])
        # Independent allocation oracle: sum equal shares for target units.
        expected=sum((Fraction(cost,q) for _ in range(t)),Fraction(0))
        assert got==expected


def test_strict_amount_formatting():
    assert numeric("12,000.5")==Fraction(24001,2)
    assert numeric("12,00") is None
    assert numeric("سه و دو") is None
    assert numeric("2.5 میلیون",True)==2500000


def test_hundreds_cardinals_map_exactly():
    from core.persian_numbers import parse_quantity_integer
    for n,w in zip(range(100,1000,100),"صد دویست سیصد چهارصد پانصد ششصد هفتصد هشتصد نهصد".split()):
        assert parse_quantity_integer(w)==n
        assert parse_quantity_integer(w+" و چهل و پنج")==n+45
    assert parse_quantity_integer("یکصد")==100


def test_no_unstated_currency_conversion():
    for q in ("هر دفتر ۵ دلار است، ۲ دفتر چند تومان می‌شود؟",
              "قیمت کیف ۵۰ دلار است، با ۱۰ درصد تخفیف چند تومان می‌شود؟",
              "۲۰ درصد از ۵۰ چند تومان می‌شود؟"):
        assert reason(q).status=="CLARIFY"
