"""Guided derivation via the existing public tutor and independent oracle."""
import random
from core.sequence_derivation import Recurrence
from core.sequence_tutoring import KEY,respond
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime

ARITH="رابطه بازگشتی a₁=4 و aₙ=aₙ₋₁+5 تا جمله 10 را مرحله به مرحله درس بده"
AFFINE="رابطه بازگشتی a1=2 و an=3*a(n-1)+2 تا جمله 4 را درس بده"


def test_public_guided_index_then_value_restart(tmp_path):
    r=make_runtime(tmp_path)
    try:
        learning=r.learning_gate.stats()
        out=r.handle(ARITH);assert "چند حرکت" in out and "1 | 4" in out and "49" not in out
        assert "فرمول صریح:" not in out
        assert "جمله دهم" in r.handle("اول بگو این رابطه به چه درد میخوره")
        assert "خود شمارهٔ جمله" in r.handle("۱۰")
        out=r.handle("چرا n-2");assert "10−2=8" in out and "نه کم کردن 2" in out
        assert "درسته" in r.handle("۹")
        assert r.dialogue.state.references[KEY]["derivation"]["phase"]=="value"
        assert "یک حرکت بیشتر" in r.handle("۵۴")
        assert r.dialogue.state.references[KEY]["attempts"]==1
        assert r.learning_gate.stats()==learning
    finally:r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        out=r.handle("۴۹")
        assert "درسته" in out and "9 جایگذاری" in out and "4 + (5) × (n−1)" in out and "= 49" in out
        assert "شماره جمله:" in r.handle("با یه مثال خیلی آسون توضیح بده")
        out=r.handle("چجوری به جواب رسیدیم")
        assert "بعد از k جایگذاری" in out and "= 49" in out
        out=r.handle("تمرین بعدی بده")
        assert "چند حرکت" in out
        assert r.dialogue.state.references[KEY]["derivation"]["relation"]["multiplier"]!=1
        assert "تهران" in r.handle("پایتخت ایران کجاست؟")
        assert KEY not in r.dialogue.state.references
        r.handle("9");assert not r.dialogue.last_trace.reasoning_status.startswith("TUTOR_")
    finally:r.close()


def test_affine_actual_substitution_and_transfer(tmp_path):
    r=make_runtime(tmp_path)
    try:
        out=r.handle(AFFINE)
        assert "1 | 2" in out and "2 | 8" in out and "3 | 26" in out and "80" not in out
        out=r.handle("2");assert "یک حرکت کمتر" in out and "80" not in out
        out=r.handle("3");assert "درسته" in out and "در 3 ضرب کن و سپس 2 را جمع کن" in out
        out=r.handle("26");assert "یک حرکت کمتر" in out and "80" not in out
        out=r.handle("80")
        assert all(t in out for t in ("(3) × a(3) + (2)","(9) × a(2) + (8)","(27) × a(1) + (26)","1+(3)+…+(3)^(k−1)","= 80"))
        assert r.dialogue.last_trace.reasoning_status=="TUTOR_CORRECT"
        assert r.dialogue.last_trace.verification_status=="PASS"
        out=r.handle("رابطه بازگشتی با جمله اول ۷ و ضریب ۲ و مقدار ثابت ۳ تا جمله ۵ را درس بده")
        assert "80" not in out and "1 | 7" in out
        r.handle("4");assert "= 157" in r.handle("157")
    finally:r.close()


def test_explicit_comparison_same_example_and_novel_practice(tmp_path):
    r=make_runtime(tmp_path)
    try:
        out=r.handle("فرق رابطه بازگشتی و فرمول صریح دنباله چیه؟")
        assert "جملهٔ قبلی" in out and "مستقیم" in out
        simpler=r.handle("با یه مثال خیلی آسون توضیح بده")
        assert "3 → 5 → 7 → 9" in simpler and "جایگذاری:" not in simpler and len(simpler)<len(out)
        assert "چند حرکت" in r.handle("حالا یک تمرین بده ولی جوابش رو نگو")
        d=r.dialogue.state.references[KEY]["derivation"]["relation"]
        assert r.handle(str(d["target"]-1)).startswith("درسته")
        val=d["first"]
        for _ in range(d["target"]-1):val=d["multiplier"]*val+d["offset"]
        assert f"= {val}" in r.handle(str(val))
    finally:r.close()


def test_bounded_and_hidden_or_unrelated_turns(tmp_path):
    r=make_runtime(tmp_path)
    try:
        assert "پشتیبانی" in r.handle(ARITH.replace("aₙ₋₁","aₙ₋₂"))
        assert "شماره ۲ تا ۱۲" in r.handle(ARITH.replace("10","99"))
        r.handle(ARITH)
        r.handle("1\u200b0")
        assert r.dialogue.last_trace.reasoning_status!="TUTOR_CORRECT"
        r.handle(ARITH);r.handle("/help")
        assert KEY not in r.dialogue.state.references
        r.handle(ARITH);r.handle("خودت دنباله حسابی رو یاد بگیر")
        assert KEY not in r.dialogue.state.references
        r.handle(ARITH);r.handle("درس رو تموم کن")
        assert KEY not in r.dialogue.state.references
    finally:r.close()


def test_generated_affine_relations_and_wrong_attempt_oracle():
    rng=random.Random(205)
    for _ in range(150):
        a,p,q,n=rng.randint(-30,30),rng.randint(-5,5),rng.randint(-20,20),rng.randint(2,12)
        spec=Recurrence(a,p,q,n)
        val=a
        values=[val]
        for i in range(1,n):
            val=p*val+q
            values.append(val)
        assert spec.values()==values and spec.closed(n)==val
        prompt=f"رابطه بازگشتی با جمله اول {a} و ضریب {p} و مقدار ثابت {q} تا جمله {n} را درس بده"
        reply=respond(prompt,None,0);assert reply.status=="PRACTICE"
        assert respond(str(n),reply.state,1).status=="RETRY"
        grade=respond(str(n-1),reply.state,2)
        assert grade.status=="CORRECT" and grade.state["derivation"]["phase"]=="value"
        bad=respond(str(val+1),grade.state,3)
        assert bad.status=="RETRY"
        good=respond(str(val),grade.state,4)
        assert good.status=="CORRECT" and f"= {val}" in good.answer
        assert good.state["derivation"]["phase"]=="solved"
        if p!=1 and q:assert "بخش ثابت" in good.answer
