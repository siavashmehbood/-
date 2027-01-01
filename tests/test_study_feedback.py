"""End-to-end goal feedback and adaptive budget: no claimed execution."""
from dataclasses import replace
from fractions import Fraction
import random
from unittest.mock import patch
import pytest
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime
from core.turn_input import TurnInput
from planning.evidence_recovery import RecoveryProblem,feedback_plan,verify_feedback

SOURCE="هدف: مقایسه ستون دقیقه از فایل plan.csv با فایل done.csv بر اساس ستون درس"
START="شروع برنامه جبرانی مطالعه از مقایسه ۱ با {} دقیقه"
REPORT="پیشرفت هدف {} درس {} مجموع {} دقیقه"

def setup(root):
    (root/"plan.csv").write_text("درس,دقیقه\nA,70\nB,50\nC,20\n",encoding="utf-8")
    (root/"done.csv").write_text("درس,دقیقه\nA,30\nB,35\nD,1\n",encoding="utf-8")
    r=make_runtime(root);r.handle(SOURCE);assert "مقایسهٔ تأییدشده" in r.handle("اجرای هدف ۱")
    return r

def test_feedback_restarts_absolute_totals_and_source_immutable(tmp_path):
    r=setup(tmp_path)
    proof=r.autonomous_supervisor.goal_runner.snapshot()
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as calls:
            assert "جلسه 2" in r.handle(START.format(60))
            t=r.handle(REPORT.format(2,"A",20))
            assert "A: دقیقه 0 تا 20" in t and "B: دقیقه 20 تا 35" in t and "زمان باقی‌مانده: 40" in t
            goal=r.goals.list()[1]
            assert r.handle(REPORT.format(2,"A",20))==t and r.goals.list()[1]==goal
            assert r.handle(START.format(60))==t
            assert len(r.goals.list())==2 and not calls.called
    finally:r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as calls:
            assert r.handle("وضعیت هدف ۲")==t
            result=r.handle(REPORT.format(2,"A",30))
            assert "B: دقیقه 0 تا 15" in result and "A: دقیقه 15 تا 25" in result
            assert "زمان باقی‌مانده: 30" in result
            assert "زمان باقی‌مانده: 50" in r.handle(REPORT.format(2,"A",10)) # correction
            assert "زمان باقی‌مانده: 45" in r.handle(REPORT.format(2,"C",5))
            assert "C: عملکرد قبلی نامعلوم" in r.handle("وضعیت هدف ۲")
            assert not calls.called
        assert r.autonomous_supervisor.goal_runner.snapshot()==proof
        assert r.goals.list()[0]["status"]=="completed"
        assert r.learning_gate.stats()["pending"]==0
    finally:r.close()

def test_independent_sessions_and_unrelated_turn(tmp_path):
    r=setup(tmp_path)
    try:
        r.handle(START.format(60));r.handle(START.format(30))
        r.handle(REPORT.format(2,"A",10));r.handle(REPORT.format(3,"B",7))
        before=r.goals.list()
        r.handle("سلام")
        assert r.goals.list()==before
        assert "زمان باقی‌مانده: 50" in r.handle("وضعیت هدف ۲")
        assert "زمان باقی‌مانده: 23" in r.handle("وضعیت هدف ۳")
        assert "لغو" in r.handle("لغو هدف ۲")
        assert "لغو" in r.handle(REPORT.format(2,"A",25))
        assert "زمان باقی‌مانده: 23" in r.handle("وضعیت هدف ۳")
        assert r.goals.list(status="active")==[]
    finally:r.close()

def test_overrun_unknown_subject_and_invalid_progress(tmp_path):
    r=setup(tmp_path)
    try:
        r.handle(START.format(20))
        result=r.handle(REPORT.format(2,"A",25))
        assert "از بودجه 5 دقیقه بیشتر" in result and "زمان باقی‌مانده: 0" in result
        assert "بازهٔ جدیدی پیشنهاد نمی‌شود" in result
        before=r.goals.list()
        for q in (REPORT.format(2,"unknown",10),REPORT.format(2,"B",1441),REPORT.format(2,"B",-5),
                  REPORT.format(99,"A",20),REPORT.format(1,"A",20)):
            r.handle(q);assert r.goals.list()==before
        assert "زمان باقی‌مانده: 20" in r.handle(REPORT.format(2,"A",0))
    finally:r.close()

def test_voice_and_run_cannot_report(tmp_path):
    r=setup(tmp_path)
    try:
        r.handle(TurnInput(START.format(60),"voice"));assert len(r.goals.list())==1
        r.handle(START.format(60));before=r.goals.list()
        r.handle(TurnInput(REPORT.format(2,"A",20),"voice"))
        assert "مطالعه را انجام نمی‌دهد" in r.handle("اجرای هدف ۲")
        assert r.goals.list()==before
    finally:r.close()

@pytest.mark.parametrize("tamper",["source","session"])
def test_tampered_evidence_fails_without_mutation(tmp_path,tamper):
    r=setup(tmp_path)
    try:
        r.handle(START.format(60))
        if tamper=="source":
            runner=r.autonomous_supervisor.goal_runner;state=runner.snapshot()
            state["1"]["evidence"]["6"]["scope"]="wrong.csv";runner._save(state)
        else:
            rows=r.goals.list();rows[1]["parameters"]["proof"]="0"*64;r.goals._save(rows)
        before=r.goals.list()
        assert "شواهد" in (ans:=r.handle(REPORT.format(2,"A",20))) or "شاهد" in ans
        assert r.goals.list()==before
    finally:r.close()

def test_bad_verifier_no_save(tmp_path,monkeypatch):
    r=setup(tmp_path)
    try:
        r.handle(START.format(60));before=r.goals.list()
        monkeypatch.setattr("planning.evidence_recovery.verify_feedback",lambda *a:False)
        assert "قابل تأیید نیست" in r.handle(REPORT.format(2,"A",20))
        assert r.goals.list()==before
    finally:r.close()

def test_generated_feedback_matches_independent_ticks():
    rng=random.Random(2027)
    for _ in range(150):
        p={k:Fraction(rng.randrange(1,101)) for k in "ABCD"}
        a={k:Fraction(rng.randrange(0,101)) for k in "ABX"}
        budget=rng.randrange(1,120);reported={k:rng.randrange(0,50) for k in rng.sample(list("ABCDX"),3)}
        base=RecoveryProblem(budget,tuple(sorted(p.items())),tuple(sorted(a.items())))
        result=feedback_plan(base,reported)
        needs={k:max(0,int(p[k]-a[k])-reported.get(k,0)) for k in p.keys()&a.keys()}
        ticks=[k for k in sorted(needs,key=lambda k:(-needs[k],k)) for _ in range(needs[k])][:max(0,budget-sum(reported.values()))]
        actual=[s.subject for s in result.recommendation.slots for _ in range(int(s.end-s.start))]
        assert actual==ticks and result.available==max(0,budget-sum(reported.values()))
        assert set(result.recommendation.unknown)=={"C","D"}
        assert verify_feedback(base,reported,result)
        assert not verify_feedback(base,reported,replace(result,spent=result.spent+1))
