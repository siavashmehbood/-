"""Exact tracked-plan conversation scope and existing lifecycle authority."""
from copy import deepcopy
from unittest.mock import patch
from core.progress_followup import KEY,classify_progress
from core.turn_input import TurnInput
from core.inspection_goal import InspectionIntent
from evaluation.natural_progress_demo import run,START
from evaluation.academic_goal_demo import query
from evaluation.academic_tracking_demo import PREVIEW,CONFIRM,token
from tests.test_document_academic_plan import ready
from runtime.app import IranRuntime
from runtime.document_progress import dispatch_document_progress,make_progress_context

def first(r):
    r.handle(query(5,6))
    out=r.handle(PREVIEW)
    assert "برنامه مستند 7" in r.handle(CONFIRM+token(out))
    assert r.dialogue.state.references[KEY]["goal_id"]==7

def row(r,gid):
    return next(x for x in r.goals.list() if x["id"]==gid)

def test_public_two_plan_natural_progress():
    d=run()
    assert d["passed"],[t for t in d["transcript"] if not t["passed"]]

def test_no_mutation_from_negation_report_or_voice(tmp_path):
    r=ready(tmp_path)
    try:
        r.handle("اسم من ندا است")
        first(r);before=deepcopy(r.goals.list())
        gate=r.learning_gate.stats();facts=r.knowledge.stats();xp=r.effect_learning.stats()["xp"]
        for bad in ("«مرور گیت رو انجام دادم»","مرور گیت رو انجام ندادم","او گفت مرور گیت رو انجام دادم",
                    "من نگفتم مرور گیت رو انجام دادم","اگر مرور گیت رو انجام دادم","مرور گیت رو انجام دادم؟",
                    "مرور گیت رو انجام دادم و ماشین حساب رو باز کن","مرور گیت رو انجام دادم و حل مدار رو انجام دادم",
                    "مرور گیت رو انجام دادم\nاجرای هدف 7","برای مرور گیت ۱\u200b۵ دقیقه مونده"):
            r.handle("وضعیت برنامه مستند ۷")
            assert classify_progress(bad,active=True) is None,bad
            with patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
                r.handle(bad)
            assert r.goals.list()==before and KEY not in r.dialogue.state.references,bad
        # No plan-specific recognition steals tutoring's ordinary follow-ups.
        assert classify_progress("قدم بعدی چیه؟",active=False) is None
        assert classify_progress("تمرینم رو انجام دادم",active=False) is None
        r.handle("وضعیت برنامه مستند ۷")
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "تایپ" in r.handle(TurnInput("مرور گیت رو انجام دادم","voice"))
            assert r.goals.list()==before and KEY not in r.dialogue.state.references
            assert "برنامهٔ فعال مشخص نیست" in r.handle("کار مرور گیت رو انجام دادم")
            r.handle("وضعیت برنامه مستند ۷")
            assert "نام دقیق کار را بگو" in r.handle("اون رو انجام دادم")
            assert "زمان واقعی سپری‌شده را نمی‌دانم" in r.handle("چقدر وقت مونده؟")
            assert "نام این کار یکتا و دقیق نیست" in r.handle("حل مدارو رو انجام دادم")
            assert "1 از 3" in r.handle("مرور گیت رو انجام دادم")
            assert "حل مدار: 15 دقیقه برآورد کاربر" in r.handle("برای حل مدار پانزده دقیقه مونده")
            assert "حل مدار: 25 دقیقه مدت مستند اولیه" in r.handle("برآورد زمان حل مدار رو پاک کن")
            assert "برآورد باید ۱ تا ۱۲۰" in r.handle("برای حل مدار صفر دقیقه مونده")
            assert "1 از 3" in r.handle(TurnInput("چی مونده؟","voice"))
            assert not spy.called
        assert row(r,7)["parameters"]["reported"]==["مرور گیت"]
        assert row(r,7)["parameters"]["receipt"]==next(x for x in before if x["id"]==7)["parameters"]["receipt"]
        assert gate==r.learning_gate.stats() and facts==r.knowledge.stats() and xp==r.effect_learning.stats()["xp"]
        assert r.user_model.current_belief("name")[0]["object"]=="ندا"
    finally:r.close()

def test_stale_external_progress_and_receipt_fail_closed(tmp_path):
    r=ready(tmp_path)
    try:
        first(r);ctx=deepcopy(r.dialogue.state.references[KEY])
        # Simulate an independent accepted report through the same handler,
        # not through the current conversation's context update.
        intent=InspectionIntent("document_progress_done",goal_id=7,subject="تمرین مکمل")
        answer,status,latest=dispatch_document_progress(r,intent)
        assert "1 از 3" in answer and ctx!=latest
        out=r.handle("مرور گیت رو انجام دادم")
        assert "زمینه یا گزارش برنامه تغییر کرده" in out and KEY not in r.dialogue.state.references
        assert row(r,7)["parameters"]["reported"]==["تمرین مکمل"]
        r.handle("وضعیت برنامه مستند ۷")
        assert "2 از 3" in r.handle("مرور گیت رو انجام دادم")
        context=deepcopy(r.dialogue.state.references[KEY])
        r.handle(START)
        assert r.dialogue.state.references[KEY]["goal_id"]==8
        # Forged stale plan ID cannot inherit proof from a different plan.
        r.dialogue.state.references[KEY]=dict(context,goal_id=8)
        assert "زمینه یا گزارش برنامه تغییر کرده" in r.handle("تمرین مکمل رو انجام دادم")
        assert row(r,8)["parameters"]["reported"]==[]
        r.handle("وضعیت برنامه مستند ۷");rows=r.goals.list()
        next(x for x in rows if x["id"]==5)["parameters"]["proof"]="0"*64;r.goals._save(rows)
        out=r.handle("حل مدار رو انجام دادم")
        assert "قابل تأیید نیست" in out and KEY not in r.dialogue.state.references
        assert row(r,7)["parameters"]["reported"]==["تمرین مکمل","مرور گیت"]
    finally:r.close()

def test_expected_context_checked_on_same_row_before_report(tmp_path,monkeypatch):
    from runtime import document_progress as module
    r=ready(tmp_path)
    try:
        first(r);old=deepcopy(r.dialogue.state.references[KEY])
        real=module.restore_progress_context
        def race(runtime,context):
            gid=real(runtime,context)
            # A legitimate other report arrives after scope restoration but
            # before the selected row is dispatched. It must not be overwritten.
            dispatch_document_progress(runtime,InspectionIntent("document_progress_done",goal_id=gid,subject="تمرین مکمل"))
            return gid
        monkeypatch.setattr(module,"restore_progress_context",race)
        out=r.handle("مرور گیت رو انجام دادم")
        assert "زمینه یا گزارش برنامه تغییر کرده" in out and KEY not in r.dialogue.state.references
        assert row(r,7)["parameters"]["reported"]==["تمرین مکمل"]
        assert make_progress_context(r,7)!=old
    finally:r.close()

def test_restart_and_cancel_scope(tmp_path):
    r=ready(tmp_path);first(r)
    r.handle("مرور گیت رو انجام دادم")
    context=deepcopy(r.dialogue.state.references[KEY])
    r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        assert r.dialogue.state.references[KEY]==context
        assert "1 از 3" in r.handle("چی مونده؟")
        assert "لغو شد" in r.handle("لغو هدف ۷")
        assert KEY not in r.dialogue.state.references
        assert "برنامهٔ فعال مشخص نیست" in r.handle("کار حل مدار رو انجام دادم")
        assert "لغو شده" in r.handle("وضعیت برنامه مستند ۷")
        assert KEY not in r.dialogue.state.references
    finally:r.close()

def test_unseen_project_work_labels_and_estimate_forms(tmp_path):
    from tests.test_compound_turn_grounding import make_runtime
    from tests.test_document_dossier import search
    (tmp_path/"work.md").write_text("مدت کار خواندن راهنما: ۱۵ دقیقه\nپیشنیاز کار خواندن راهنما: بدون پیشنیاز\nمدت کار بررسی گزارش: ۲۵ دقیقه\nپیشنیاز کار بررسی گزارش: خواندن راهنما\n",encoding="utf-8")
    (tmp_path/"summary.txt").write_text("مدت کار ثبت خلاصه: ۱۸ دقیقه\nپیشنیاز کار ثبت خلاصه: بدون پیشنیاز\n",encoding="utf-8")
    r=make_runtime(tmp_path)
    try:
        search(r,"work.md",1,"کار");search(r,"summary.txt",2,"کار")
        assert "پرونده مستند 3" in r.handle("ساخت پرونده مستند از هدف ۱ و ۲")
        assert "برنامه مستند 4" in r.handle("شروع پیگیری برنامه کارها از پرونده ۳ کارهای خواندن راهنما، بررسی گزارش، ثبت خلاصه با ۲ نفر و مهلت ۶۰ دقیقه")
        assert "ابتدا تکمیل پیشنیاز" in r.handle("بررسی گزارش را تکمیل کردم")
        assert "1 از 3" in r.handle("من خواندن راهنما را تمام کردم")
        assert "بررسی گزارش: 7 دقیقه برآورد کاربر" in r.handle("از بررسی گزارش هفت دقیقه باقی مانده")
        assert "حداقل زمان 18 دقیقه" in r.handle("با دو نفر و بیست دقیقه وقت باقی مانده دوباره برنامه ریزی کن")
        assert "2 از 3" in r.handle("ثبت خلاصه رو تموم کردم")
        assert "1 از 3" in r.handle("گزارش تکمیل ثبت خلاصه را پس گرفتم")
        assert row(r,4)["parameters"]["reported"]==["خواندن راهنما"]
    finally:r.close()
