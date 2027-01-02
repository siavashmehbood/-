"""Public historical schedule tracking and replanning."""
from unittest.mock import patch
from runtime.app import IranRuntime
from core.turn_input import TurnInput
from tests.test_document_schedule import ready,QUERY,A,B

START="شروع پیگیری "+QUERY
STATUS="وضعیت برنامه مستند ۴"
DONE="تکمیل کار در برنامه ۴ کار "
UNDO="بازگشایی کار در برنامه ۴ کار "
REPLAN="بازبرنامه ریزی برنامه ۴ با ۲ نفر و زمان باقی مانده ۴۰ دقیقه"


def test_public_progress_replan_restart_idempotence(tmp_path):
    r=ready(tmp_path)
    try:
        learning=r.learning_gate.stats()
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            first=r.handle(START)
            assert "برنامه مستند 4" in first and "0 از 3" in first and "حداقل زمان 50 دقیقه" in first
            initial=r.goals.list()
            assert "ابتدا تکمیل پیشنیاز" in r.handle(DONE+"آمار")
            assert r.goals.list()==initial
            assert "1 از 3" in r.handle(DONE+"ریاضی")
            reported=r.goals.list()
            assert "1 از 3" in r.handle(DONE+"ریاضی")
            assert r.goals.list()==reported
            assert "1 از 3" in r.handle(START.replace("ریاضی، آمار، فیزیک","آمار، فیزیک، ریاضی"))
            assert r.goals.list()==reported
            repl=r.handle(REPLAN).split("برنامه پیشنهادی از اکنون")[1]
            assert "حداقل زمان 40 دقیقه" in repl and "کار آمار: دقیقه 0 تا 20" in repl and "کار ریاضی:" not in repl
            assert "مهلت 25 دقیقه شدنی نیست؛ حداقل زمان 40 دقیقه" in r.handle(REPLAN.replace("۴۰","۲۵"))
            assert r.goals.list()==reported and not spy.called
        assert r.learning_gate.stats()==learning
    finally:r.close()
    (tmp_path/"a.md").write_text(A.replace("۳۰","۱۲۰"),encoding="utf-8")
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        assert "1 از 3" in r.handle(STATUS) and "حداقل زمان 50 دقیقه" in r.handle("وضعیت هدف ۴")
        assert "2 از 3" in r.handle(DONE+"آمار")
        assert "ابتدا گزارش تکمیل کار وابسته را اصلاح کن" in r.handle(UNDO+"ریاضی")
        assert "1 از 3" in r.handle(UNDO+"آمار")
        assert "0 از 3" in r.handle(UNDO+"ریاضی")
        for n in ("ریاضی","آمار","فیزیک"):r.handle(DONE+n)
        assert "همه به گزارش کاربر تمام شده‌اند" in r.handle(STATUS)
        assert "کار باقی‌مانده‌ای" in r.handle(REPLAN)
        assert "تأیید مستقل اجرای کار نیست" in r.handle(STATUS)
        assert "در حال پیگیری" in r.handle(STATUS)
        assert "کارها را اجرا نمی‌کند" in r.handle("اجرای هدف ۴")
        assert "لغو شد" in r.handle("لغو هدف ۴")
        assert "لغو شده" in r.handle(DONE+"آمار")
        assert "لغو شده" in r.handle(START)
        assert len(r.goals.list())==4
    finally:r.close()


def test_cannot_start_infeasible_missing_or_voice(tmp_path):
    r=ready(tmp_path)
    try:
        before=r.goals.list()
        assert "فقط برنامه شدنی" in r.handle(START.replace("۶۰","۴۵"))
        assert "اطلاعات معتبر لازم است" in r.handle(START.replace("ریاضی، آمار، فیزیک","آمار، فیزیک"))
        r.handle(TurnInput(START,"voice"))
        assert r.goals.list()==before
        r.handle(START);before=r.goals.list()
        r.handle(TurnInput(DONE+"ریاضی","voice"))
        assert "نام کار در این برنامه وجود ندارد" in r.handle(DONE+"شیمی")
        assert "وجود ندارد" in r.handle(DONE.replace("۴","۱")+"ریاضی")
        assert r.goals.list()==before
    finally:r.close()


def test_receipt_and_report_corruption(tmp_path):
    r=ready(tmp_path)
    try:
        r.handle(START);original=r.goals.list()
        for mutate in (
            lambda p:p["receipt"]["tasks"].update({"ریاضی":2}),
            lambda p:p["receipt"].update({"makespan":45}),
            lambda p:p.update({"reported":["آمار"]}),
            lambda p:p.update({"reported":["ریاضی","ریاضی"]}),
        ):
            rows=r.goals.list();p=next(x for x in rows if x["id"]==4)["parameters"]
            mutate(p);r.goals._save(rows)
            assert "معتبر نیست" in r.handle(STATUS) or "سازگار نیست" in r.handle(STATUS)
            assert "1 از 3" not in r.handle(DONE+"ریاضی")
            assert r.goals.list()==rows
            r.goals._save(original)
        rows=r.goals.list();next(x for x in rows if x["id"]==3)["parameters"]["proof"]="0"*64
        r.goals._save(rows)
        assert "رسید پروندهٔ مستند معتبر نیست" in r.handle(REPLAN)
        assert r.goals.list()==rows
    finally:r.close()


def test_forged_recomputed_schedule_receipt_and_scope(tmp_path):
    from runtime.document_progress import _digest,_title
    r=ready(tmp_path)
    try:
        r.handle(START)
        rows=r.goals.list();row=next(x for x in rows if x["id"]==4);p=row["parameters"]
        p["receipt"]["makespan"]=1;p["proof"]=_digest(p["receipt"]);row["title"]=_title(p["receipt"])
        r.goals._save(rows)
        assert "نتیجه قابل تأیید نیست" in r.handle(STATUS)
        assert "نتیجه قابل تأیید نیست" in r.handle(START)
        assert len(r.goals.list())==4
    finally:r.close()


def test_replan_one_job_and_preserve_receipt(tmp_path):
    r=ready(tmp_path)
    try:
        r.handle(START);r.handle(DONE+"فیزیک");r.handle(DONE+"ریاضی")
        before=r.goals.list()
        out=r.handle(REPLAN).split("برنامه پیشنهادی از اکنون")[1]
        assert "حداقل زمان 20 دقیقه" in out and "کار آمار: دقیقه 0 تا 20" in out
        assert "کار فیزیک:" not in out and "کار ریاضی:" not in out
        assert r.goals.list()==before
    finally:r.close()


def test_generated_progress_replans_exact_remaining_work(tmp_path):
    import random
    rng=random.Random(203)
    for i in range(12):
        root=tmp_path/str(i);root.mkdir()
        names=[f"مرحله{j}" for j in range(4)]
        times={n:rng.randint(1,25) for n in names}
        deps=[(a,b) for j,a in enumerate(names) for b in names[j+1:] if rng.random()<.4]
        lines=[f"مدت کار {n}: {times[n]} دقیقه\nپیشنیاز کار {n}: "+
               ("، ".join(a for a,b in deps if b==n) or "بدون پیشنیاز")+"\n" for n in names]
        r=ready(root,"".join(lines[:2]),"".join(lines[2:]))
        try:
            cmd="شروع پیگیری برنامه کارها از پرونده ۳ کارهای "+"، ".join(names)+" با ۲ نفر و مهلت ۱۲۰ دقیقه"
            assert "0 از 4" in r.handle(cmd)
            count=rng.randint(1,3)
            for n in names[:count]:r.handle(DONE+n)
            assert f"{count} از 4" in r.handle(STATUS)
            before=r.goals.list()
            out=r.handle(REPLAN.replace("۲ نفر","۱ نفر")).split("برنامه پیشنهادی از اکنون")[1]
            assert f"حداقل زمان {sum(times[n] for n in names[count:])} دقیقه" in out
            assert all(f"کار {n}:" not in out for n in names[:count])
            assert all(f"کار {n}:" in out for n in names[count:])
            assert r.goals.list()==before
        finally:r.close()
