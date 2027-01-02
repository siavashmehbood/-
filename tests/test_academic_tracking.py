"""Academic goals use the current documented schedule lifecycle after consent."""
from copy import deepcopy
from unittest.mock import patch
from core.decision_revision import KEY,ACADEMIC_PREVIEW_KEY
from core.turn_input import TurnInput
from evaluation.academic_tracking_demo import PREVIEW,CONFIRM,token,run
from evaluation.academic_goal_demo import query
from tests.test_document_academic_plan import ready
from runtime.app import IranRuntime
from runtime.document_progress import KIND

def preview(r,q=None):
    r.handle(q or query(5,6))
    text=r.handle(PREVIEW)
    assert "این پیش‌نمایش برنامهٔ تازه‌ای ثبت نکرده" in text
    assert ACADEMIC_PREVIEW_KEY in r.dialogue.state.references
    return CONFIRM+token(text)

def test_public_runtime_tracking_demo():
    d=run()
    assert d["passed"],[t for t in d["transcript"] if not t["passed"]]
    # Preview never registers a goal; only the first valid confirmation does.
    confirmations=[t for t in d["transcript"] if t["input"].startswith(CONFIRM)]
    assert [t["goal_count_after"]-t["goal_count_before"] for t in confirmations]==[0,0,1,0]
    assert all(t["goal_count_before"]==t["goal_count_after"] for t in d["transcript"] if t["input"]==PREVIEW)

def test_consent_expiry_voice_and_no_actions(tmp_path):
    r=ready(tmp_path)
    try:
        r.handle("اسم من ندا است")
        goals=r.goals.list();gate=r.learning_gate.stats();facts=r.knowledge.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected task execution")):
            for form in ("wrong","quoted","mixed","negated","hidden","voice","unrelated","changed"):
                confirm=preview(r)
                if form=="wrong":bad=CONFIRM+"0"*24
                elif form=="quoted":bad="«"+confirm+"»"
                elif form=="mixed":bad=confirm+" و ماشین حساب رو باز کن"
                elif form=="negated":bad=confirm+" نکن"
                elif form=="hidden":bad=confirm[:len(CONFIRM)+5]+"\u200b"+confirm[len(CONFIRM)+5:]
                elif form=="voice":bad=TurnInput(confirm,"voice")
                elif form=="unrelated":r.handle("سلام");bad=confirm
                else:r.handle(query(5,6,16,1,90));bad=confirm
                r.handle(bad)
                assert r.goals.list()==goals,form
                assert ACADEMIC_PREVIEW_KEY not in r.dialogue.state.references,form
                assert "تأیید معتبر یا پیش‌نمایش فعال نیست" in r.handle(confirm)
            # A new preview with different immutable receipt never accepts an old token.
            old=preview(r);new=preview(r,query(5,6,16,1,90))
            assert old!=new
            assert "تأیید معتبر یا پیش‌نمایش فعال نیست" in r.handle(old)
            assert r.goals.list()==goals
            # Feasibility must be proved for both dimensions.
            r.handle(query(5,6,18,1,80))
            assert "پیگیری هدف مطالعه آغاز نشد" in r.handle(PREVIEW)
            r.handle(query(5,6,16,1,60))
            assert "پیگیری هدف مطالعه آغاز نشد" in r.handle(PREVIEW)
            r.handle(query(6,5,16,1,80))
            assert "تصمیم مستند قبلی مشخص نیست" in r.handle(PREVIEW)
            assert r.goals.list()==goals and not spy.called
            confirm=preview(r)
            assert r.goals.list()==goals
            answer=r.handle(confirm)
            assert "برنامه مستند 7" in answer and "0 از 3" in answer
            assert len(r.goals.list())==len(goals)+1
            assert "تأیید معتبر یا پیش‌نمایش فعال نیست" in r.handle(confirm)
            assert not spy.called
        assert gate==r.learning_gate.stats() and facts==r.knowledge.stats() and xp==r.effect_learning.stats()["xp"]
        assert r.user_model.current_belief("name")[0]["object"]=="ندا"
    finally:r.close()

def test_preview_and_tracked_goal_revalidate_both_sources(tmp_path):
    r=ready(tmp_path)
    try:
        original=r.goals.list()
        for gid in (5,6):
            confirm=preview(r);rows=deepcopy(original)
            next(x for x in rows if x["id"]==gid)["parameters"]["proof"]="0"*64
            r.goals._save(rows)
            out=r.handle(confirm)
            assert "قابل تأیید نیست" in out and len(r.goals.list())==len(original)
            r.goals._save(original)
        confirm=preview(r)
        # Corrupt the pending context while leaving the confirmation token.
        r.dialogue.state.references[ACADEMIC_PREVIEW_KEY]["context"]["query"]=query(5,6,16,1,90)
        assert "قابل تأیید نیست" in r.handle(confirm)
        assert r.goals.list()==original
        confirm=preview(r)
        assert "برنامه مستند 7" in r.handle(confirm)
        r.handle("تکمیل کار در برنامه ۷ کار مرور گیت")
        current=r.goals.list()
        for gid in (5,6):
            rows=deepcopy(current)
            next(x for x in rows if x["id"]==gid)["parameters"]["proof"]="0"*64
            r.goals._save(rows)
            answer=r.handle("تکمیل کار در برنامه ۷ کار حل مدار")
            assert "قابل تأیید نیست" in answer and "2 از 3" not in answer
            assert r.goals.list()==rows
            r.goals._save(current)
        # Corrupted academic condition cannot masquerade as a valid grade requirement.
        rows=deepcopy(current)
        next(x for x in rows if x["id"]==7)["parameters"]["receipt"]["academic"]["target"]="20"
        r.goals._save(rows)
        assert "رسید برنامه معتبر نیست" in r.handle("وضعیت برنامه مستند ۷")
        assert r.goals.list()==rows
        r.goals._save(current)
        assert "1 از 3" in r.handle("وضعیت برنامه مستند ۷")
    finally:r.close()

def test_restart_pending_and_cancelled_confirmed_receipt(tmp_path):
    r=ready(tmp_path)
    confirm=preview(r)
    r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        assert not [x for x in r.goals.list() if x.get("kind")==KIND]
        assert "برنامه مستند 7" in r.handle(confirm)
        assert "1 از 3" in r.handle("تکمیل کار در برنامه ۷ کار مرور گیت")
        assert "لغو شد" in r.handle("لغو هدف ۷")
        receipt=next(x for x in r.goals.list() if x["id"]==7)
        assert receipt["status"]=="cancelled"
        confirm=preview(r)
        out=r.handle(confirm)
        assert "برنامه مستند 7" in out and "لغو شده" in out and "1 از 3" in out
        assert len([x for x in r.goals.list() if x.get("kind")==KIND])==1
        assert "لغو شده است" in r.handle("تکمیل کار در برنامه ۷ کار حل مدار")
    finally:r.close()

def test_equivalent_reordered_academic_goal_does_not_reset_progress(tmp_path):
    r=ready(tmp_path)
    try:
        first=preview(r)
        assert "برنامه مستند 7" in r.handle(first)
        out=r.handle("تکمیل کار در برنامه ۷ کار مرور گیت")
        assert "1 از 3" in out and "کارهای آمادهٔ شروع" in out and "حل مدار" in out
        reordered=query(5,6).replace("میانترم، تمرین، پایانترم","پایانترم، تمرین، میانترم").replace(
            "مرور گیت، حل مدار، تمرین مکمل","تمرین مکمل، حل مدار، مرور گیت").replace("هدف 16 از 20","هدف 16.0 از 20")
        again=preview(r,reordered)
        assert again==first
        out=r.handle(again)
        assert "برنامه مستند 7" in out and "1 از 3" in out
        assert len([x for x in r.goals.list() if x.get("kind")==KIND])==1
    finally:r.close()

def test_progress_order_and_estimates_never_change_grade_condition(tmp_path):
    from itertools import permutations
    labels=("مرور گیت","حل مدار","تمرین مکمل")
    original_times=dict(zip(labels,(35,25,20)))
    for trial,order in enumerate(permutations(labels)):
        root=tmp_path/str(trial);root.mkdir();r=ready(root)
        try:
            r.handle(preview(r))
            baseline=next(x for x in r.goals.list() if x["id"]==7)["parameters"]["receipt"]
            reported=set()
            for task in order:
                out=r.handle("تکمیل کار در برنامه ۷ کار "+task)
                allowed=task!="حل مدار" or "مرور گیت" in reported
                if allowed:reported.add(task)
                else:assert "ابتدا تکمیل پیشنیاز" in out
                row=next(x for x in r.goals.list() if x["id"]==7)["parameters"]
                assert set(row["reported"])==reported and row["receipt"]==baseline
                remaining={n:t for n,t in original_times.items() if n not in reported}
                if remaining:
                    n=next(iter(remaining));remaining[n]=7
                    # Explicit estimates survive completion elsewhere but not a
                    # previous estimate for the selected task; evaluate current row.
                    r.handle(f"زمان باقی مانده کار در برنامه ۷ کار {n} ۷ دقیقه")
                    params=next(x for x in r.goals.list() if x["id"]==7)["parameters"]
                    expected=sum(params["estimates"].get(n,original_times[n]) for n in remaining)
                    out=r.handle("بازبرنامه ریزی برنامه ۷ با ۱ نفر و زمان باقی مانده ۴۰ دقیقه")
                    assert f"حداقل زمان {expected} دقیقه" in out
                    assert "پایانترم: 17 از 20" in out
                    assert next(x for x in r.goals.list() if x["id"]==7)["parameters"]["receipt"]==baseline
        finally:r.close()
