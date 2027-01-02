"""Read-only conversation edits preserve source and boundary authority."""
from copy import deepcopy
import random
from unittest.mock import patch
from core.decision_revision import KEY, classify_patch, apply_patch, canonical_query
from core.inspection_goal import classify_inspection
from core.turn_input import TurnInput
from runtime.app import IranRuntime
from tests.test_document_quote_decision import ready, ITEM
from evaluation.quote_decision_demo import query
from evaluation.decision_revision_demo import run

def test_three_domain_runtime_demo():
    result=run()
    assert result["passed"],[t for t in result["transcript"] if not t["passed"]]

def test_scope_revalidation_and_no_effects(tmp_path):
    r,gid=ready(tmp_path)
    q=query(gid,"الف، ب",ITEM,3,140,2)
    try:
        before=r.goals.list();states=r.autonomous_supervisor.goal_runner.snapshot()
        r.handle("اسم من نوید است")
        gate=r.learning_gate.stats();facts=r.knowledge.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected execution")):
            assert "کمترین هزینه = 95 تومان" in r.handle(q)
            assert "کمبود بودجه = 1 تومان" in r.handle("حالا اگه بودجه ۹۴ تومان بشه چی؟")
            assert "مانده بودجه = 5 تومان" in r.handle("بودجه را صد تومان کن")
            context=deepcopy(r.dialogue.state.references[KEY])
            assert "کمترین هزینه = 95 تومان" in r.handle("روش رو تک فروشنده کن")
            # Explicit unsupported/ambiguous change cannot manufacture a new decision.
            assert "کدام پارامتر" in r.handle("حالا اگه ۱۲۰ باشه چی؟")
            assert KEY in r.dialogue.state.references
            assert "مانده بودجه = 25 تومان" in r.handle("بودجه را ۱۲۰ تومان کن")
            assert before==r.goals.list()
            r.handle("سلام")
            assert "تصمیم مستند قبلی مشخص نیست" in r.handle("بودجه را صد تومان کن")
            r.handle(q)
            assert "تایپ" in r.handle(TurnInput("بودجه را صد تومان کن","voice"))
            assert KEY not in r.dialogue.state.references
            # Restore stale/corrupt scope deliberately; source proof and query integrity checked.
            for changed in (dict(context,proof="0"*64),dict(context,query=context["query"].replace("بودجه 100","بودجه 101")),dict(context,query="اجرای هدف 1")):
                r.dialogue.state.references[KEY]=changed
                out=r.handle("بودجه را صد تومان کن")
                assert "قابل تأیید نیست" in out and KEY not in r.dialogue.state.references
            r.handle(q)
            rows=r.goals.list();row=next(x for x in rows if x["id"]==gid)
            row["parameters"]["proof"]="0"*64;r.goals._save(rows)
            out=r.handle("بودجه را صد تومان کن")
            assert "قابل تأیید نیست" in out and "کمترین هزینه" not in out
            assert not spy.called
            assert r.user_model.current_belief("name")[0]["object"]=="نوید"
        assert states==r.autonomous_supervisor.goal_runner.snapshot()
        # Only the intentionally corrupted proof differs in goals.
        assert len(before)==len(r.goals.list())
        assert xp==r.effect_learning.stats()["xp"]
        assert facts==r.knowledge.stats() and gate==r.learning_gate.stats()
    finally:r.close()

def test_quoted_negated_and_mixed_revision_is_not_authority(tmp_path):
    r,gid=ready(tmp_path);q=query(gid,"الف، ب",ITEM,3,140,2)
    try:
        for bad in ("«بودجه رو ۹۴ تومان کن»","بودجه رو ۹۴ تومان نکن",
                "او گفت بودجه رو ۹۴ تومان کن","بودجه رو ۹۴ تومان کن و ماشین حساب رو باز کن",
                "بودجه رو ۹\u200b۴ تومان کن","بودجه رو ۹۴ تومان کن\nاجرای هدف 1",
                "بودجه رو ۹۴ تومان و بودجه رو ۱۰۰ تومان کن"):
            assert classify_patch(bad,active=True) is None
            r.handle(q)
            with patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected execution")):
                out=r.handle(bad)
            assert "نتیجه با تغییر" not in out and KEY not in r.dialogue.state.references,bad
        r.handle(q)
        out=r.handle("اگر بودجه ۹۴ ریال باشه چی؟")
        assert "کدام پارامتر" in out and "نتیجه با تغییر" not in out
        assert "کمبود بودجه = 1 تومان" in r.handle("بودجه را ۹۴ تومان کن")
        r.handle(q);r.handle("۷+۵ چند میشه؟")
        assert "تصمیم مستند قبلی مشخص نیست" in r.handle("بودجه را صد تومان کن")
    finally:r.close()

def test_generated_patch_preserves_unmodified_parameters():
    rng=random.Random(212)
    for _ in range(100):
        gid=rng.randint(1,999);n=rng.randint(1,60);deadline=rng.randint(0,365);budget=rng.randint(0,100000)
        old=classify_inspection(query(gid,"الف، ب",ITEM,n,budget,deadline))
        new_budget=rng.randint(0,100000);new_days=rng.randint(0,365)
        patch=classify_patch(f"اگر بودجه {new_budget} تومان و مهلت {new_days} روز باشد چه می شود؟")
        new=apply_patch(old,patch)
        assert new==classify_inspection(query(gid,"الف، ب",ITEM,n,new_budget,new_days))
        assert classify_inspection(canonical_query(new))==new

def test_generated_schedule_and_grade_patch_preserves_sources():
    from evaluation.grade_target_demo import query as grade_query
    rng=random.Random(213)
    for _ in range(100):
        gid=rng.randint(1,999);workers=rng.randint(1,4);deadline=rng.randint(1,1440)
        base=f"برنامه کارها از پرونده {gid} کارهای نقاشی، تعمیر با {workers} نفر و مهلت {deadline} دقیقه"
        old=classify_inspection(base)
        w=rng.randint(1,4);d=rng.randint(1,1440)
        updated=apply_patch(old,classify_patch(f"با {w} نفر و مهلت {d} دقیقه چطور؟"))
        assert updated==classify_inspection(f"برنامه کارها از پرونده {gid} کارهای نقاشی، تعمیر با {w} نفر و مهلت {d} دقیقه")
        grade=classify_inspection(grade_query(gid,rng.randint(0,20)))
        target=rng.randint(0,20);mark=rng.randint(0,20)
        changed=apply_patch(grade,classify_patch(f"هدف نمره را {target} کن"))
        changed=apply_patch(changed,classify_patch(f"اگر نمره بخش پایانترم {mark} از ۲۰ باشد چی؟"))
        assert changed==classify_inspection(grade_query(gid,target,fixed=f" با فرض نمره بخش پایانترم {mark} از 20"))
