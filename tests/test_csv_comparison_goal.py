"""Composed source-local reasoning through the actual offline entry point."""
from fractions import Fraction
from unittest.mock import patch
import random
import pytest
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime
from core.turn_input import TurnInput

COMMAND="هدف: مقایسه ستون amount از فایل plan.csv با فایل done.csv بر اساس ستون subject"

def files(root,p="subject,amount\nA,10\nB,20\nC,0\n",a="subject,amount\nA,15\nB,8\nD,0\n"):
    for name,raw in (("plan.csv",p),("done.csv",a)):
        (root/name).write_text(raw,encoding="utf-8")

def test_composition_restart_distinct_scopes(tmp_path):
    files(tmp_path);r=make_runtime(tmp_path)
    original=[(tmp_path/x).read_bytes() for x in ("plan.csv","done.csv")]
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as calls:
            assert "هنوز اجرا نشده" in r.handle(COMMAND)
            assert "0 از ۶" in r.handle("وضعیت هدف ۱") and not calls.called
            assert "1 از ۶" in r.handle("ادامه هدف ۱")
            assert "2 از ۶" in r.handle("ادامه هدف ۱")
            assert [(c.args[0],c.kwargs["scope"]) for c in calls.call_args_list]==[("scoped_csv_rows","plan.csv"),("scoped_csv_rows","done.csv")]
        # A separate goal is not silently selected or executed.
        assert "هدف 2" in r.handle("هدف: تحلیل ستون amount از فایل plan.csv")
        assert "0 از ۳" in r.handle("وضعیت هدف ۲")
    finally:r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as calls:
            ans=r.handle("اجرای هدف ۱")
            assert "جمع اول: 30 | جمع دوم: 23 | اختلاف دوم − اول: -7" in ans
            assert "A: 10 → 15 | اختلاف: 5" in ans and "B: 20 → 8 | اختلاف: -12" in ans
            assert "C: فقط در فایل اول، جمع 0" in ans and "D: فقط در فایل دوم، جمع 0" in ans
            assert [(c.args[0],c.kwargs["scope"]) for c in calls.call_args_list]==[("scoped_csv_summary",x) for _ in range(2) for x in ("plan.csv","done.csv")]
            assert r.handle("وضعیت هدف ۱")==ans and calls.call_count==4
        state=r.autonomous_supervisor.goal_runner.snapshot()["1"]
        assert [state["evidence"][str(i)]["scope"] for i in range(1,7)]==["plan.csv","done.csv"]*3
        assert all("rows" not in v["observation"] for v in state["evidence"].values())
        assert [g["status"] for g in r.goals.list()]==["completed","interactive"]
        assert r.learning_gate.stats()["pending"]==0
        assert original==[(tmp_path/x).read_bytes() for x in ("plan.csv","done.csv")]
    finally:r.close()

@pytest.mark.parametrize("name,stage",[("plan.csv",2),("done.csv",2),("plan.csv",4),("done.csv",5)])
def test_changes_in_either_source_reset_both(tmp_path,name,stage):
    files(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle(COMMAND)
        for i in range(stage):assert f"{i+1} از ۶" in r.handle("ادامه هدف ۱")
        file=tmp_path/name
        # Change ordering, not the total.
        rows=file.read_text().splitlines()
        file.write_text("\n".join([rows[0]]+list(reversed(rows[1:])))+"\n",encoding="utf-8")
        ans=r.handle("اجرای هدف ۱")
        assert "تغییر کرد" in ans and "0 از ۶" in ans and "مقایسهٔ تأییدشده" not in ans
        assert r.autonomous_supervisor.goal_runner.snapshot()["1"]["evidence"]=={}
        assert "اختلاف دوم − اول: -7" in r.handle("اجرای هدف ۱")
    finally:r.close()

@pytest.mark.parametrize("bad",["subject,amount\nA,NaN\n","subject,wrong\nA,4\n","subject,amount\nA,=1+2\n"])
def test_invalid_second_source_stops_before_comparison(tmp_path,bad):
    files(tmp_path,a=bad);r=make_runtime(tmp_path)
    try:
        r.handle(COMMAND)
        assert "1 از ۶" in r.handle("اجرای هدف ۱")
        assert r.goals.list()[0]["status"]=="interactive"
        files(tmp_path)
        assert "اختلاف دوم − اول: -7" in r.handle("اجرای هدف ۱")
    finally:r.close()

def test_reject_wrong_source_receipt_and_resume(tmp_path,monkeypatch):
    files(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle(COMMAND);r.handle("ادامه هدف ۱")
        real=r.registry.run
        def wrong(action,**kw):
            return real(action,**{**kw,"scope":"plan.csv"})
        monkeypatch.setattr(r.registry,"run",wrong)
        assert "1 از ۶" in r.handle("اجرای هدف ۱")
        monkeypatch.setattr(r.registry,"run",real)
        assert "اختلاف دوم − اول: -7" in r.handle("اجرای هدف ۱")
    finally:r.close()

def test_unapproved_same_path_unsafe_voice_cancel_and_second_scope(tmp_path):
    files(tmp_path);r=make_runtime(tmp_path)
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as calls:
            for other in ("plan.csv","PLAN.csv","../done.csv","data/done.csv","done.txt"):
                r.handle(COMMAND.replace("done.csv",other))
            r.handle("«"+COMMAND+"»");r.handle(TurnInput(COMMAND,"voice"))
            assert not r.goals.list() and not calls.called
            r.handle(COMMAND);r.handle(TurnInput("اجرای هدف ۱","voice"))
            assert not calls.called
            r.handle("ادامه هدف ۱");r.handle("لغو هدف ۱")
            assert "لغو" in r.handle("اجرای هدف ۱") and calls.call_count==1
    finally:r.close()

def test_second_source_permission_denial(tmp_path,monkeypatch):
    files(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle(COMMAND);r.handle("ادامه هدف ۱")
        monkeypatch.setattr(r.policy,"allows",lambda *a,**kw:False)
        with patch.object(r.registry,"run",wraps=r.registry.run) as calls:
            assert "مجوز" in r.handle("اجرای هدف ۱") and not calls.called
    finally:r.close()

def test_random_unseen_groups_and_exact_delta(tmp_path):
    rng=random.Random(8471);r=make_runtime(tmp_path)
    try:
        for i in range(8):
            p=[(rng.choice("ABC"),rng.randrange(-200,200)) for _ in range(9)]
            a=[(rng.choice("BCD"),rng.randrange(-200,200)) for _ in range(11)]
            def csv(rows):return "subject,amount\n"+"\n".join(f"{k},{v/10:.1f}" for k,v in rows)
            files(tmp_path,csv(p),csv(a));r.handle(COMMAND)
            ans=r.handle(f"اجرای هدف {i+1}")
            x,y=Fraction(sum(v for _,v in p),10),Fraction(sum(v for _,v in a),10)
            assert f"جمع اول: {x} | جمع دوم: {y} | اختلاف دوم − اول: {y-x}" in ans
            for k in set(k for k,_ in p)&set(k for k,_ in a):
                x,y=Fraction(sum(v for t,v in p if t==k),10),Fraction(sum(v for t,v in a if t==k),10)
                assert f"{k}: {x} → {y} | اختلاف: {y-x}" in ans
        assert all(g["status"]=="completed" for g in r.goals.list())
    finally:r.close()

def test_without_groups_and_link_second_file(tmp_path):
    files(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle(COMMAND.split(" بر اساس")[0])
        ans=r.handle("اجرای هدف ۱")
        assert "اختلاف دوم − اول: -7" in ans and "به تفکیک" not in ans
        link=tmp_path/"link.csv"
        try: link.symlink_to(tmp_path/"done.csv")
        except OSError:pytest.skip("symlink unavailable")
        r.handle(COMMAND.replace("done.csv","link.csv"))
        assert "1 از ۶" in r.handle("اجرای هدف ۲")
    finally:r.close()

def test_persisted_swapped_source_cannot_claim_report(tmp_path):
    files(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle(COMMAND);r.handle("اجرای هدف ۱")
        runner=r.autonomous_supervisor.goal_runner
        state=runner.snapshot()
        state["1"]["evidence"]["6"]["scope"]="plan.csv"
        runner._save(state)
        with patch.object(r.registry,"run",wraps=r.registry.run) as calls:
            assert "مدرک تکمیل" in r.handle("وضعیت هدف ۱")
            assert not calls.called
    finally:r.close()
