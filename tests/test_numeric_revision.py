"""Typed scoped decision patches, exact fresh data and old context integrity."""
from copy import deepcopy
from fractions import Fraction
import random
from unittest.mock import patch
import pytest
from core.turn_input import TurnInput
from core.decision_revision import KEY,canonical_query,classify_patch,apply_patch
from core.inspection_goal import classify_inspection
from evaluation.numeric_evidence_demo import fixture,QUESTION,PREFIX
from evaluation.numeric_revision_demo import run
from runtime.app import IranRuntime

def test_numeric_revision_public_demo():
    outcome=run()
    assert outcome["passed"],[t for t in outcome["transcript"] if not t["passed"]]

@pytest.mark.parametrize("seed",range(8))
def test_fresh_sequential_numbers_and_same_receipts(tmp_path,seed):
    rng=random.Random(seed)
    a=[rng.randint(1,1000) for _ in range(4+seed)]
    b=[rng.randint(0,700) for _ in range(5+seed)]
    def csv(xs):return "مبلغ,دسته\n"+"".join(f"{n/10:.1f},{'کتاب' if i%2 else 'دفتر'}\n" for i,n in enumerate(xs))
    r=fixture(tmp_path,csv(a),csv(b))
    try:
        before=r.goals.list();runner=r.autonomous_supervisor.goal_runner.snapshot()
        gate=r.learning_gate.stats();xp=r.effect_learning.stats()["xp"]
        knowledge=r.knowledge.stats()
        rev=Fraction(sum(a),10);cost=Fraction(sum(b),10)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected execution")):
            r.handle(QUESTION)
            first=deepcopy(r.cognitive_system.last_output["numeric_evidence_receipt"])
            initial=r.dialogue.state.references[KEY]["proof"]
            p=Fraction(rng.randint(0,500),10);t=Fraction(rng.randint(0,2000),10)
            for query,percent,threshold in ((f"اگه هزینه {float(p):.1f} درصد بیشتر بشه چی؟",p,Fraction(100)),
                    (f"حداقل مازاد رو {float(t):.1f} تومان کن",p,t)):
                assert "نتیجه با تغییر" in r.handle(query)
                receipt=r.cognitive_system.last_output["numeric_evidence_receipt"]
                assert receipt["sources"]==first["sources"]
                q=receipt["question"];v=receipt["result"]["scenario"]
                assert Fraction(q["cost_increase"])==percent and Fraction(q["threshold"])==threshold
                n=rev-cost*(1+percent/100)
                assert Fraction(v["net"])==n and Fraction(v["slack"])==n-threshold
                assert v["meets"]==(n>=threshold)
                assert r.dialogue.state.references[KEY]["proof"]==initial
                assert r.dialogue.state.references[KEY]["result_proof"]==receipt["proof"]
            assert not spy.called
        assert r.goals.list()==before and r.autonomous_supervisor.goal_runner.snapshot()==runner
        assert r.learning_gate.stats()==gate and r.effect_learning.stats()["xp"]==xp and r.knowledge.stats()==knowledge
    finally:r.close()

def test_revision_scope_tampering_and_source_change(tmp_path):
    r=fixture(tmp_path)
    try:
        r.handle(QUESTION);context=deepcopy(r.dialogue.state.references[KEY])
        corrupt=(dict(context,proof="f"*64),dict(context,result_proof="f"*64),
                 dict(context,query=context["query"].replace("حداقل مازاد 100","حداقل مازاد 101")),
                 dict(context,query=context["query"].replace("مشاهده 2","مشاهده 3")),dict(context,version=1))
        for altered in corrupt:
            r.dialogue.state.references[KEY]=altered
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
                r.handle("حداقل مازاد رو ۸۰ کن")
                assert not spy.called
            assert "numeric_evidence_receipt" not in r.cognitive_system.last_output and KEY not in r.dialogue.state.references
        r.handle(QUESTION)
        rows=r.goals.list();bad=deepcopy(rows);bad[2]["parameters"]["completion"]["overall"]["total"]="1";r.goals._save(bad)
        assert "قابل تأیید نیست" in r.handle("اگه هزینه ۲۰ درصد بیشتر بشه چی؟")
        assert KEY not in r.dialogue.state.references and "numeric_evidence_receipt" not in r.cognitive_system.last_output
        r.goals._save(rows)
        r.handle(QUESTION);assert "نتیجه با تغییر" in r.handle("حداقل مازاد رو ۸۰ کن")
    finally:r.close()

@pytest.mark.parametrize("bad",["«{q}»","نه {q}","او گفت {q}","{q}\u200b","{q}\nسلام","{q}؛ ماشین حساب رو باز کن","{q} و حداقل مازاد رو ۸۰ کن"])
def test_quoted_mixed_or_negated_scope_expires(tmp_path,bad):
    r=fixture(tmp_path)
    try:
        r.handle(QUESTION)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            r.handle(bad.format(q="اگه هزینه ۲۰ درصد بیشتر بشه چی؟"))
            assert not spy.called
        assert KEY not in r.dialogue.state.references and "numeric_evidence_receipt" not in r.cognitive_system.last_output
    finally:r.close()

def test_only_named_change_no_guess(tmp_path):
    r=fixture(tmp_path)
    try:
        r.handle(QUESTION);old=deepcopy(r.dialogue.state.references[KEY])
        for q in ("اگه هزینه ۲۰ بیشتر بشه چی؟","اگه درآمد ۲۰ درصد بیشتر بشه چی؟","حداقل مازاد رو ۲۰ ریال کن","اگه ۲۰ درصد بیشتر بشه چی؟"):
            r.handle(q)
            assert r.dialogue.state.references.get(KEY)==old and "numeric_evidence_receipt" not in r.cognitive_system.last_output
        r.handle("اگه هزینه ۱۰۰۱ درصد بیشتر بشه چی؟")
        assert r.dialogue.state.references.get(KEY)==old and "numeric_evidence_receipt" not in r.cognitive_system.last_output
        r.handle("هدف نمره رو ۱۸ کن");assert KEY not in r.dialogue.state.references
        assert "تصمیم مستند قبلی مشخص نیست" in r.handle("حداقل مازاد رو ۸۰ کن")
        r.handle(PREFIX+"اختلاف جمع");assert KEY not in r.dialogue.state.references
    finally:r.close()

def test_exact_canonical_roundtrip_and_named_patch_oracle():
    rng=random.Random(226)
    old=classify_inspection(QUESTION)
    for _ in range(120):
        p=rng.randint(0,1000000);t=rng.randint(0,1000000)
        # Six decimal places, including non-integer canonical fractions.
        pp=f"{p/10000:.4f}";tt=f"{t/1000000:.6f}"
        new=apply_patch(old,classify_patch(f"اگه هزینه {pp} درصد بیشتر بشه چی؟"))
        new=apply_patch(new,classify_patch(f"حداقل مازاد رو {tt} کن"))
        assert classify_inspection(canonical_query(new))==new
        assert new.numeric_question.first==old.numeric_question.first and new.numeric_question.second==old.numeric_question.second
        assert Fraction(new.numeric_question.cost_increase)==Fraction(p,10000)
        assert Fraction(new.numeric_question.threshold)==Fraction(t,1000000)

def test_cross_plan_revision_keeps_order_and_group_scope(tmp_path):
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
        q=QUESTION.replace("مشاهده ۳","مشاهده ۵").replace("دامنه کل","دامنه گروه دسته مقدار کتاب")
        assert "مازاد درآمد بر هزینه: 118" in r.handle(q)
        sources=r.cognitive_system.last_output["numeric_evidence_receipt"]["sources"]
        r.close();r=IranRuntime(tmp_path);r.internet_access.disable()
        assert "مازاد درآمد بر هزینه: 120" not in r.handle("اگه هزینه ۲۰ درصد بیشتر بشه چی؟")
        receipt=r.cognitive_system.last_output["numeric_evidence_receipt"]
        assert receipt["sources"]==sources and [x["plan_id"] for x in sources]==[1,4]
        assert receipt["result"]["scenario"]["net"]=="602/5"
        assert receipt["question"]["first"]["group_label"]=="کتاب"
    finally:r.close()
