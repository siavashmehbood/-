"""Evidence-to-plan contract: exact budget, uncertainty and no tool execution."""
from dataclasses import replace
from fractions import Fraction
from unittest.mock import patch
import random
import pytest
from planning.evidence_recovery import RecoveryProblem,allocate,verify_recovery,StudySlot
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime
from core.turn_input import TurnInput

SOURCE="هدف: مقایسه ستون دقیقه از فایل plan.csv با فایل done.csv بر اساس ستون درس"
REQUEST="برنامه جبرانی مطالعه از مقایسه ۱ با {} دقیقه"

def setup_files(root,p="درس,دقیقه\nA,50\nB,30\nC,10\nE,5\n",a="درس,دقیقه\nA,10\nB,10\nE,0\nD,20\n"):
    (root/"plan.csv").write_text(p,encoding="utf-8")
    (root/"done.csv").write_text(a,encoding="utf-8")

def compare(r):
    r.handle(SOURCE)
    assert "مقایسهٔ تأییدشده" in r.handle("اجرای هدف ۱")

def test_public_recovery_restart_change_budget_no_reads(tmp_path):
    setup_files(tmp_path);r=make_runtime(tmp_path)
    try:compare(r)
    finally:r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        state=r.autonomous_supervisor.goal_runner.snapshot()
        before=r.goals.list()
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            result=r.handle(REQUEST.format("۴۵"))
            assert "A: دقیقه 0 تا 40" in result and "B: دقیقه 40 تا 45" in result
            assert "کسری معلوم باقی‌مانده: 20" in result
            assert "C: عملکرد نامعلوم" in result and "D: فقط عملکرد" in result
            result=r.handle(REQUEST.format(70))
            assert "E: دقیقه 60 تا 65" in result and "زمان تخصیص‌نیافته: 5" in result
            assert "کسری معلوم باقی‌مانده: 0" in result
            assert not spy.called
        assert r.goals.list()==before and r.autonomous_supervisor.goal_runner.snapshot()==state
        assert r.learning_gate.stats()["pending"]==0
    finally:r.close()

def test_missing_actual_never_zero_and_historical_source(tmp_path):
    setup_files(tmp_path);r=make_runtime(tmp_path)
    try:
        compare(r)
        before=r.handle(REQUEST.format(70))
        (tmp_path/"done.csv").write_text("درس,دقیقه\nA,50\nC,10\n",encoding="utf-8")
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            after=r.handle(REQUEST.format(70))
            assert before==after and "فایل‌ها دوباره خوانده نشدند" in after and not spy.called
            assert "C: عملکرد نامعلوم" in after and "C: دقیقه" not in after
    finally:r.close()

@pytest.mark.parametrize("budget",[0,1441,-1,"بسیار زیاد","۱۰۰۰۰"])
def test_invalid_budget_no_read_or_plan(tmp_path,budget):
    setup_files(tmp_path);r=make_runtime(tmp_path)
    try:
        compare(r)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            ans=r.handle(REQUEST.format(budget))
            assert "زمان پیشنهادی:" not in ans and not spy.called
    finally:r.close()

def test_pending_cancelled_other_id_and_voice(tmp_path):
    setup_files(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle(SOURCE)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "مقایسهٔ تکمیل‌شده" in r.handle(REQUEST.format(30))
            assert "هدف مشخصی" in r.handle(REQUEST.format(30).replace("۱","۲"))
            assert not spy.called and r.goals.list()[0]["status"]=="interactive"
            r.handle("لغو هدف ۱")
            assert "لغو" in r.handle(REQUEST.format(30))
            r.handle(TurnInput(REQUEST.format(30),"voice"))
            assert not spy.called
    finally:r.close()

def test_wrong_goal_kind_and_unlabelled_numbers(tmp_path):
    setup_files(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle("هدف: تحلیل ستون دقیقه از فایل plan.csv بر اساس ستون درس")
        r.handle("اجرای هدف ۱")
        assert "مقایسهٔ تکمیل‌شده" in r.handle(REQUEST.format(30))
        setup_files(tmp_path,"category,amount\nA,10\n","category,amount\nA,3\n")
        r.handle("هدف: مقایسه ستون amount از فایل plan.csv با فایل done.csv بر اساس ستون category")
        r.handle("اجرای هدف ۲")
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            ans=r.handle(REQUEST.format(30).replace("۱","۲"))
            assert "واحد یا معنای داده را حدس نمی‌زنم" in ans and not spy.called
    finally:r.close()

def test_negative_duration_refused(tmp_path):
    setup_files(tmp_path,a="درس,دقیقه\nA,-2\nA,10\n")
    r=make_runtime(tmp_path)
    try:
        compare(r)
        assert "مدت مطالعه باید نامنفی" in r.handle(REQUEST.format(30))
    finally:r.close()

@pytest.mark.parametrize("tamper",["source","id","summary"])
def test_corrupted_completed_evidence_fails_closed(tmp_path,tamper):
    setup_files(tmp_path);r=make_runtime(tmp_path)
    try:
        compare(r);runner=r.autonomous_supervisor.goal_runner
        state=runner.snapshot()
        if tamper=="source":state["1"]["evidence"]["6"]["scope"]="wrong.csv"
        elif tamper=="id":state["1"]["goal_id"]=2
        else:state["1"]["evidence"]["6"]["observation"]["overall"]["total"]="200"
        runner._save(state)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "مقایسهٔ تکمیل‌شده" in r.handle(REQUEST.format(30)) and not spy.called
    finally:r.close()

def test_other_verified_goal_selected_only_by_id(tmp_path):
    setup_files(tmp_path);r=make_runtime(tmp_path)
    try:
        compare(r)
        setup_files(tmp_path,"درس,دقیقه\nX,20\n","درس,دقیقه\nX,5\n")
        r.handle(SOURCE);r.handle("اجرای هدف ۲")
        assert "X: دقیقه 0 تا 15" in r.handle(REQUEST.format(30).replace("۱","۲"))
        assert "A: دقیقه 0 تا 30" in r.handle(REQUEST.format(30))
    finally:r.close()

def test_failed_independent_verifier_does_not_publish(tmp_path,monkeypatch):
    setup_files(tmp_path);r=make_runtime(tmp_path)
    try:
        compare(r)
        monkeypatch.setattr("planning.evidence_recovery.verify_recovery",lambda *args:False)
        assert "قابل تأیید نیست" in r.handle(REQUEST.format(30))
    finally:r.close()

def test_generated_oracle_and_mutations():
    rng=random.Random(1548)
    for _ in range(150):
        p={k:Fraction(rng.randrange(0,400),10) for k in rng.sample(list("ABCDEFG"),rng.randrange(1,8))}
        a={k:Fraction(rng.randrange(0,400),10) for k in rng.sample(list("ABCDEFG"),rng.randrange(1,8))}
        budget=rng.randrange(1,50)
        problem=RecoveryProblem(budget,tuple(sorted(p.items())),tuple(sorted(a.items())))
        plan=allocate(problem)
        # Decimal tenth-minute simulation, independent of allocation/verifier.
        deficits={k:int(10*(p[k]-a[k])) for k in p.keys()&a.keys() if p[k]>a[k]}
        ordered=sorted(deficits,key=lambda k:(-deficits[k],k))
        per_tick=[k for k in ordered for _ in range(deficits[k])][:budget*10]
        actual_ticks=[s.subject for s in plan.slots for _ in range(int((s.end-s.start)*10))]
        assert actual_ticks==per_tick and verify_recovery(problem,plan)
        assert plan.unused==Fraction(budget*10-len(per_tick),10)
        assert not verify_recovery(problem,replace(plan,unused=plan.unused+1))
        if plan.slots:
            slot=plan.slots[0]
            assert not verify_recovery(problem,replace(plan,slots=(StudySlot(slot.subject,slot.start,slot.end+1),)+plan.slots[1:]))

def test_exact_fraction_and_tie_priority(tmp_path):
    setup_files(tmp_path,"درس,دقیقه\nB,2.5\nA,2.5\n","درس,دقیقه\nB,0\nA,0\n")
    r=make_runtime(tmp_path)
    try:
        compare(r);result=r.handle(REQUEST.format(3))
        assert "A: دقیقه 0 تا 5/2" in result and "B: دقیقه 5/2 تا 3" in result
        assert "کسری معلوم باقی‌مانده: 2" in result
    finally:r.close()
