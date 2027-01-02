"""Explicitly bound criterion, atomic proof ledger, dependency closure."""
from copy import deepcopy
import random
from unittest.mock import patch

import pytest

from core.plan_observation import KEY
from evaluation.verified_task_completion_demo import fixture,run,FIRST,SECOND,SUFFIX,CALLS
from evaluation.plan_observation_demo import token,CONFIRM
from evaluation.user_plan_demo import token as plan_token,CONFIRM as PLAN_CONFIRM
from evaluation.document_report_export_demo import opt_in,token as export_token,CONFIRM as EXPORT_CONFIRM
from runtime.verified_progress import proof,effective
from tests.test_compound_turn_grounding import make_runtime


def test_public_criterion_completion_demo():
    d=run()
    assert d["passed"],[t for t in d["transcript"] if not t["passed"]]


def confirm(r,q):
    a=r.handle(q)
    assert token(a)!="0"*32,a
    return r.handle(CONFIRM+token(a))


def test_atomic_failed_read_and_failed_save_do_not_complete(tmp_path):
    r=fixture(tmp_path)
    try:
        parent=deepcopy(r.goals.list()[0])
        a=r.handle(FIRST+SUFFIX)
        with patch.object(r.policy,"allows",return_value=False),patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "تأیید نهایی نشد" in r.handle(CONFIRM+token(a))
            assert not spy.called
        assert r.goals.list()[0]==parent and r.goals.list()[1]["status"]=="interactive"
        assert "ابتدا تکمیل پیشنیازهای همین کار" in r.handle(SECOND+SUFFIX)
        a=r.handle(FIRST+SUFFIX)
        with patch.object(r.goals,"complete_linked_observation",return_value=None):
            assert "موفقیت اعلام نمی‌کنم" in r.handle(CONFIRM+token(a))
        assert r.goals.list()[0]==parent and r.goals.list()[1]["status"]=="interactive"
        # The existing runner finished all independent reads; a new explicit
        # confirmation can repair the atomic parent/child CAS without re-reading.
        a=r.handle(FIRST+SUFFIX)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            out=r.handle(CONFIRM+token(a))
            assert "معیار صریح تکمیل همین کار با رسید مستقل ثبت شده" in out
            assert not spy.called
        rows=r.goals.list();params=rows[0]["parameters"]
        assert rows[1]["status"]=="completed" and params["reported"]==[]
        assert effective(params)==["جستجوی فروش"]
        assert params["verified"]["جستجوی فروش"]["proof"]==rows[1]["parameters"]["completion"]["proof"]
        assert r.cognitive_system.last_output["observation_receipt"]["completion_active"] is True
    finally:r.close()


def test_observation_only_receipt_cannot_be_promoted_or_reused(tmp_path):
    r=fixture(tmp_path)
    try:
        # Exactly the same task and source, not authorized as a completion.
        a=r.handle(FIRST);p=deepcopy(r.dialogue.state.references[KEY])
        r.dialogue.state.references[KEY]["binding"].update(version=2,completion_mode="exact_search")
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "تغییر کرده" in r.handle(CONFIRM+token(a))
            assert not spy.called and len(r.goals.list())==1
        assert "انجام کل کار یا کارهای دیگر را تأیید نمی‌کند" in confirm(r,FIRST)
        assert "verified" not in r.goals.list()[0]["parameters"]
        assert "معیار صریح تکمیل همین کار با رسید مستقل ثبت شده" in confirm(r,FIRST+SUFFIX)
        rows=r.goals.list();good=deepcopy(rows)
        # Even a forged parent checksum cannot make an observation-only child
        # fulfill the explicit independently completed criterion.
        params=rows[0]["parameters"]
        params["verified"]["جستجوی فروش"]={"observation_id":2,"proof":rows[1]["parameters"]["completion"]["proof"]}
        params["progress_proof"]=proof(params)
        r.goals._save(rows)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            out=r.handle(SECOND+SUFFIX)
            assert "معیار تکمیل همین کار نیست" in out
            assert not spy.called
        r.goals._save(good)
        assert "تکمیل مستقل معیار صریح: 1 از 3" in r.handle("وضعیت برنامه ۱")
    finally:r.close()


def test_corrupt_proof_and_dependency_order_block_actions(tmp_path):
    r=fixture(tmp_path)
    try:
        confirm(r,FIRST+SUFFIX)
        rows=r.goals.list();good=deepcopy(rows)
        rows[1]["parameters"]["completion"]["file_digest"]="a"*64
        r.goals._save(rows)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "قابل تأیید نیست" in r.handle(SECOND+SUFFIX)
            assert "قابل تأیید نیست" in r.handle("تکمیل کار در برنامه ۱ کار جستجوی هزینه")
            assert not spy.called
        r.goals._save(good)
        confirm(r,SECOND+SUFFIX)
        rows=r.goals.list();good=deepcopy(rows)
        params=rows[0]["parameters"]
        params["completion_order"].reverse();params["progress_proof"]=proof(params)
        r.goals._save(rows)
        assert "ترتیب پیشنیازها" in r.handle("وضعیت برنامه ۱")
        r.goals._save(good)
        runner=r.autonomous_supervisor.goal_runner
        saved=runner.snapshot();bad=deepcopy(saved)
        for ev in bad["2"]["evidence"].values():ev["observation"]["digest"]="f"*64
        runner._save(bad)
        assert "قابل تأیید نیست" in r.handle("وضعیت برنامه ۱")
        runner._save(saved)
        assert "تکمیل مستقل معیار صریح: 2 از 3" in r.handle("وضعیت برنامه ۱")
    finally:r.close()


def test_reopen_multiple_times_never_reuses_old_completed_authority(tmp_path):
    r=fixture(tmp_path)
    try:
        seen=set()
        for i in range(3):
            a=r.handle(FIRST+SUFFIX)
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
                assert "معیار صریح تکمیل همین کار با رسید مستقل ثبت شده" in r.handle(CONFIRM+token(a))
                assert tuple(c.args[0] for c in spy.call_args_list)==CALLS
            params=r.goals.list()[0]["parameters"];entry=params["verified"]["جستجوی فروش"]
            assert entry["observation_id"] not in seen;seen.add(entry["observation_id"])
            before=params["revision"]
            assert "0 از 3" in r.handle("بازگشایی کار تاییدشده در برنامه ۱ کار جستجوی فروش")
            params=r.goals.list()[0]["parameters"]
            assert params["verified"]=={} and params["revision"]==before+1
            assert "تکمیل مستقل فعال این کار نیست" in r.handle(f"وضعیت مشاهده {entry['observation_id']}")
            assert "ابتدا تکمیل پیشنیازهای همین کار" in r.handle(SECOND+SUFFIX)
        assert len(seen)==3
    finally:r.close()


def test_mixed_report_and_independent_plan_export_and_selection(tmp_path):
    (tmp_path/"reports").mkdir()
    r=opt_in(tmp_path,fixture(tmp_path))
    try:
        confirm(r,FIRST+SUFFIX)
        assert "1 از 3" in r.handle("جستجوی هزینه رو انجام دادم")
        assert "تکمیل مستقل معیار صریح: 1 از 3" in r.handle("وضعیت برنامه ۱")
        q="با یک نفر و پنج دقیقه باقی مونده بهترین کارها با اولویت برابر چیه؟"
        out=r.handle(q)
        assert "انتخاب پیشنهادی: نوشتن خلاصه" in out and "تعداد انتخاب = 1" in out
        assert "ابتدا تکمیل کار وابسته" in r.handle("بازگشایی کار تاییدشده در برنامه ۱ کار جستجوی فروش")
        a=r.handle("پیش نمایش گزارش برنامه ۱ در فایل reports/completion.md")
        assert "گزارش‌شده توسط کاربر: 1 از 3" in a and "تکمیل مستقل معیار صریح: 1 از 3" in a
        assert "فایل جدید ساخته و با بازخوانی تأیید شد" in r.handle(EXPORT_CONFIRM+export_token(a))
        body=(tmp_path/"reports/completion.md").read_text(encoding="utf-8")
        assert "مجموع تکمیل ثبت‌شده (مستقل یا گزارش کاربر): 2 از 3" in body
        assert "معیار تکمیل مستقل فعال" in body
        assert "کارهای آمادهٔ شروع بر اساس تکمیل‌های ثبت‌شده: نوشتن خلاصه" in body
    finally:r.close()


def test_fresh_chains_verified_union_matches_independent_remaining_sum(tmp_path):
    rng=random.Random(221)
    for i in range(5):
        root=tmp_path/str(i);root.mkdir()
        (root/"notes.txt").write_text("واژه نمونه\n",encoding="utf-8")
        r=make_runtime(root)
        try:
            names=("جستجوی اول","جستجوی دوم","ثبت نتیجه","مرور نتیجه")
            durations=[rng.randint(2,23) for _ in names]
            deadline=sum(durations)
            q=f"برنامه ریزی هدف گزارش آزمایشی با یک نفر و مهلت {deadline} دقیقه: "+"؛ ".join(
                f"کار {name}: {durations[j]} دقیقه "+("بدون پیشنیاز" if j==0 else "بعد از "+names[j-1])
                for j,name in enumerate(names))
            assert "برنامه کاربر 1" in r.handle(PLAN_CONFIRM+plan_token(r.handle(q)))
            assert "معیار صریح تکمیل همین کار" in confirm(r,"پیش نمایش مشاهده برنامه ۱ کار جستجوی اول؛ جستجوی واژه های واژه در فایل notes.txt"+SUFFIX)
            r.handle("جستجوی دوم رو انجام دادم")
            assert "معیار صریح تکمیل همین کار" in confirm(r,"پیش نمایش مشاهده برنامه ۱ کار ثبت نتیجه؛ جستجوی واژه های نمونه در فایل notes.txt"+SUFFIX)
            out=r.handle(f"با یک نفر و {durations[-1]} دقیقه باقی مونده چطور؟")
            assert f"حداقل زمان {durations[-1]} دقیقه" in out and "تکمیل مستقل معیار صریح: 2 از 4" in out
            params=r.goals.list()[0]["parameters"]
            assert effective(params)==list(names[:3]) and params["reported"]==["جستجوی دوم"]
            assert set(params["verified"])=={"جستجوی اول","ثبت نتیجه"} and params["progress_proof"]==proof(params)
        finally:r.close()


@pytest.mark.parametrize("bad",["«{c}»","{c}؟","نه {c}","{c}\u200b","{c}؛ ماشین حساب رو باز کن"])
def test_no_independent_completion_without_exact_typed_confirm(tmp_path,bad):
    r=fixture(tmp_path)
    try:
        c=CONFIRM+token(r.handle(FIRST+SUFFIX))
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            r.handle(bad.format(c=c))
            assert not spy.called and KEY not in r.dialogue.state.references
            assert "پیش‌نمایش فعال" in r.handle(c)
        assert len(r.goals.list())==1 and "verified" not in r.goals.list()[0]["parameters"]
    finally:r.close()


def test_academic_grade_receipt_is_not_changed_by_verified_work(tmp_path):
    from tests.test_document_academic_plan import ready
    from evaluation.academic_goal_demo import query
    from evaluation.academic_tracking_demo import PREVIEW as start,CONFIRM as confirm_academic,token as academic_token
    (tmp_path/"gates.txt").write_text("مرور گیت\nتمرین گیت\n",encoding="utf-8")
    r=ready(tmp_path)
    try:
        assert "هر دو شرط محاسباتی شدنی‌اند" in r.handle(query(5,6))
        assert "برنامه مستند 7" in r.handle(confirm_academic+academic_token(r.handle(start)))
        receipt=deepcopy(r.goals.list()[-1]["parameters"]["receipt"])
        out=confirm(r,"پیش نمایش مشاهده برنامه ۷ کار مرور گیت؛ جستجوی واژه های گیت در فایل gates.txt"+SUFFIX)
        assert "معیار صریح تکمیل همین کار" in out
        out=r.handle("وضعیت برنامه مستند ۷")
        assert "تکمیل مستقل معیار صریح: 1 از 3" in out and "پایانترم: 17 از 20" in out
        parent=next(g for g in r.goals.list() if g["id"]==7)
        assert parent["parameters"]["receipt"]==receipt and parent["parameters"]["reported"]==[]
        assert "حل مدار" in out
    finally:r.close()
