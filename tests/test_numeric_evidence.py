"""Fresh exact oracles, explicit scope, and historical provenance."""
from copy import deepcopy
from fractions import Fraction
import random
from unittest.mock import patch
import pytest
from evaluation.numeric_evidence_demo import fixture,PREFIX,QUESTION,SALES,COSTS,run
from core.numeric_evidence import classify_numeric_evidence,solve,verify
from runtime.app import IranRuntime

def test_numeric_evidence_demo():
    result=run()
    assert result["passed"],[t for t in result["transcript"] if not t["passed"]]

@pytest.mark.parametrize("seed",range(8))
def test_fresh_synthetic_decision_exact_oracle(tmp_path,seed):
    rng=random.Random(seed)
    a=[rng.randint(1,500) for _ in range(3+seed)]
    b=[rng.randint(0,350) for _ in range(4+seed)]
    def csv(xs):return "مبلغ,دسته\n"+"".join(f"{n/10:.1f},{'کتاب' if i%2 else 'دفتر'}\n" for i,n in enumerate(xs))
    r=fixture(tmp_path,csv(a),csv(b))
    try:
        expected_a=Fraction(sum(a),10);expected_b=Fraction(sum(b),10)
        threshold=rng.randint(0,120);percent=rng.randint(0,200)
        q=QUESTION.replace("۱۰۰",str(threshold)).replace("۵۰",str(percent))
        before=r.goals.list();gate=r.learning_gate.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            r.handle(q);assert not spy.called
        receipt=r.cognitive_system.last_output["numeric_evidence_receipt"]
        assert receipt["sources"][0]["value"]==str(expected_a)
        assert receipt["sources"][1]["value"]==str(expected_b)
        for key,cost in (("base",expected_b),("scenario",expected_b*Fraction(100+percent,100))):
            d=expected_a-cost;result=receipt["result"][key]
            assert Fraction(result["net"])==d and Fraction(result["margin_percent"])==d*100/expected_a
            assert result["meets"]==(d>=threshold) and Fraction(result["slack"])==d-threshold
            assert Fraction(result["additional_cost_capacity"])==max(0,d-threshold)
            assert Fraction(result["required_cost_reduction_or_revenue_increase"])==max(0,threshold-d)
        assert receipt["unit_authority"]=="user_declared" and receipt["freshness"]=="historical_only"
        assert r.goals.list()==before and r.learning_gate.stats()==gate and r.effect_learning.stats()["xp"]==xp
    finally:r.close()

def test_zero_and_negative_limits(tmp_path):
    r=fixture(tmp_path,costs="مبلغ,دسته\n0,دفتر\n")
    try:
        assert "نسبت تعریف نشده" in r.handle(PREFIX+"نسبت جمع")
        assert "numeric_evidence_receipt" not in r.cognitive_system.last_output
        assert "مازاد درآمد بر هزینه: 180" in r.handle(QUESTION)
    finally:r.close()

def test_corrupt_receipt_and_runner_evidence_fail_closed(tmp_path):
    r=fixture(tmp_path)
    try:
        saved=r.goals.list();bad=deepcopy(saved)
        bad[2]["parameters"]["completion"]["overall"]["total"]="9";r.goals._save(bad)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            r.handle(QUESTION);assert "numeric_evidence_receipt" not in r.cognitive_system.last_output and not spy.called
        r.goals._save(saved)
        runner=r.autonomous_supervisor.goal_runner;data=runner.snapshot();bad=deepcopy(data)
        for e in bad["3"]["evidence"].values():e["observation"]["digest"]="f"*64
        runner._save(bad)
        r.handle(QUESTION);assert "numeric_evidence_receipt" not in r.cognitive_system.last_output
        runner._save(data)
        r.handle(QUESTION);assert "numeric_evidence_receipt" in r.cognitive_system.last_output
    finally:r.close()

@pytest.mark.parametrize("bad",[
    "«{q}»","نه {q}","{q}؛ ماشین حساب رو باز کن","{q}\u200b","{q}\nسلام",
])
def test_mixed_or_quoted_never_returns_numeric_proof(tmp_path,bad):
    r=fixture(tmp_path)
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            r.handle(bad.format(q=QUESTION))
            assert "numeric_evidence_receipt" not in r.cognitive_system.last_output and not spy.called
    finally:r.close()

def test_corrupt_calculation_is_not_a_valid_proof(tmp_path):
    r=fixture(tmp_path)
    try:
        with patch("runtime.numeric_evidence.solve",return_value={"difference":"123"}):
            assert "قابل تأیید نیست" in r.handle(PREFIX+"اختلاف جمع")
            assert "numeric_evidence_receipt" not in r.cognitive_system.last_output
    finally:r.close()

def test_overlap_not_revenue_cost_but_explicit_comparison(tmp_path):
    r=fixture(tmp_path,sales=SALES,costs=SALES)
    try:
        assert "هم‌پوشان" in r.handle(QUESTION)
        assert "numeric_evidence_receipt" not in r.cognitive_system.last_output
        assert "دو مقدار برابرند" in r.handle(PREFIX+"مقایسه جمع")
    finally:r.close()

def test_held_out_pure_exact_identities():
    rng=random.Random(225)
    q=classify_numeric_evidence(QUESTION).numeric_question
    for _ in range(100):
        a=Fraction(rng.randint(1,100000),rng.randint(1,50));b=Fraction(rng.randint(0,100000),rng.randint(1,50))
        result=solve(q,a,b);assert verify(q,a,b,result)
        assert Fraction(result["base"]["net"])==a-b
        assert Fraction(result["scenario"]["net"])==a-b*Fraction(3,2)
        bad=deepcopy(result);bad["scenario"]["slack"]="123456789"
        assert not verify(q,a,b,bad)

def test_cross_plan_receipts_explicit_role_order(tmp_path):
    from evaluation.verified_task_completion_demo import PLAN
    from evaluation.user_plan_demo import CONFIRM as PC,token as PT
    from evaluation.plan_observation_demo import CONFIRM as OC,token as OT
    r=fixture(tmp_path)
    try:
        p=r.handle(PLAN.replace("گزارش فروشگاه","گزارش شعبه دوم"))
        assert "برنامه کاربر 4" in r.handle(PC+PT(p))
        (tmp_path/"branch.csv").write_text("مبلغ,دسته\n8,کتاب\n12,دفتر\n",encoding="utf-8")
        a=r.handle("پیش نمایش مشاهده برنامه ۴ کار جستجوی فروش؛ تحلیل فایل branch.csv ستون مبلغ؛ گروه بندی ستون دسته؛ معیار تکمیل همین کار: همین تحلیل")
        assert "مشاهده 5" in r.handle(OC+OT(a))
        q=PREFIX.replace("مشاهده ۳","مشاهده ۵")+"اختلاف جمع"
        assert "اختلاف اول − دوم = 180 − (20) = 160" in r.handle(q)
        proof=r.cognitive_system.last_output["numeric_evidence_receipt"]
        assert [x["plan_id"] for x in proof["sources"]]==[1,4]
        assert [x["scope"] for x in proof["sources"]]==["sales.csv","branch.csv"]
        r.close();r=IranRuntime(tmp_path);r.internet_access.disable()
        r.handle(q);assert r.cognitive_system.last_output["numeric_evidence_receipt"]==proof
    finally:r.close()

def test_unsupported_units_and_negative_cost_role(tmp_path):
    r=fixture(tmp_path,costs="مبلغ,دسته\n-5,دفتر\n")
    try:
        assert "هزینه نامنفی لازم است" in r.handle(QUESTION)
        assert "واحد ردیف لازم است" in r.handle(PREFIX+"اختلاف تعداد")
        assert "واحد همان ستون" in r.handle(PREFIX.replace("واحد تومان","واحد ردیف")+"اختلاف جمع")
        assert "اختلاف اول − دوم = 180 − (-5) = 185" in r.handle(PREFIX+"اختلاف جمع")
    finally:r.close()
