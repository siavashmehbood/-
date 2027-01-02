"""Explicit remaining estimates and read-only counterfactual schedules."""
import random
from unittest.mock import patch
from core.turn_input import TurnInput
from runtime.app import IranRuntime
from tests.test_document_schedule import ready,A
from tests.test_document_progress import START,STATUS,DONE,UNDO,REPLAN

EST="زمان باقی مانده کار در برنامه ۴ کار "
RESET="بازنشانی زمان کار در برنامه ۴ کار "
COMPARE="مقایسه برنامه مستند ۴ با ۱ نفر و مهلت ۴۰ دقیقه در برابر ۲ نفر و مهلت ۳۰ دقیقه"


def test_partial_estimate_comparison_and_restart(tmp_path):
    r=ready(tmp_path)
    try:
        r.handle(START);r.handle(DONE+"ریاضی")
        learning=r.learning_gate.stats()
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            old=r.goals.list()
            out=r.handle(EST+"فیزیک ۱۵ دقیقه")
            assert "1 از 3" in out and "فیزیک: 15 دقیقه برآورد کاربر؛ مدت مستند اولیه 40 دقیقه" in out
            assert "حداقل زمان 50 دقیقه" in out
            before=r.goals.list()
            assert before[-1]["parameters"]["receipt"]==old[-1]["parameters"]["receipt"]
            assert "1 از 3" in r.handle(EST+"فیزیک ۱۵ دقیقه")
            assert r.goals.list()==before
            out=r.handle(REPLAN);assert "حداقل زمان 20 دقیقه" in out and "کار فیزیک: دقیقه 0 تا 15" in out
            out=r.handle(COMPARE)
            assert "حداقل زمان 35 دقیقه" in out and "حداقل زمان 20 دقیقه" in out
            assert "زمان آزاد تا مهلت: 5 دقیقه" in out and "زمان آزاد تا مهلت: 10 دقیقه" in out
            assert "حالت 2 به اندازه 15 دقیقه سریع‌تر است" in out
            assert r.goals.list()==before and not spy.called
        assert r.learning_gate.stats()==learning
    finally:r.close()
    (tmp_path/"a.md").write_text(A.replace("۳۰","۱۲۰"),encoding="utf-8")
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        assert "فیزیک: 15 دقیقه برآورد کاربر" in r.handle(STATUS)
        assert "حداقل زمان 35 دقیقه" in r.handle(COMPARE)
        assert "فیزیک: 60 دقیقه برآورد کاربر" in r.handle(EST+"فیزیک ۶۰ دقیقه")
        assert "مهلت 40 دقیقه شدنی نیست؛ حداقل زمان 60 دقیقه" in r.handle(REPLAN)
        assert "فیزیک: 40 دقیقه مدت مستند اولیه" in r.handle(RESET+"فیزیک")
        assert "حداقل زمان 40 دقیقه" in r.handle(REPLAN)
    finally:r.close()


def test_no_completion_inference_and_lifecycle(tmp_path):
    r=ready(tmp_path)
    try:
        r.handle(START);before=r.goals.list()
        for cmd in (EST+"فیزیک ۰ دقیقه",EST+"فیزیک ۱۲۱ دقیقه",EST+"شیمی ۱۰ دقیقه",
                    EST.replace("۴","۱")+"فیزیک ۱۰ دقیقه",
                    EST+"فیزیک ۱۰ تا ۲۰ دقیقه",TurnInput(EST+"فیزیک ۱۵ دقیقه","voice")):
            r.handle(cmd);assert r.goals.list()==before
        # Estimate on blocked task is planning input, not evidence it started.
        assert "0 از 3" in r.handle(EST+"آمار ۵ دقیقه")
        assert "ابتدا تکمیل پیشنیاز" in r.handle(DONE+"آمار")
        r.handle(DONE+"ریاضی");r.handle(DONE+"آمار")
        before=r.goals.list()
        assert "ابتدا آن را بازگشایی کن" in r.handle(EST+"آمار ۶ دقیقه")
        assert r.goals.list()==before
        out=r.handle(UNDO+"آمار")
        assert "آمار: 20 دقیقه مدت مستند اولیه" in out and "آمار: 5 دقیقه برآورد کاربر" not in out
        r.handle(DONE+"آمار");r.handle(DONE+"فیزیک")
        assert "کار باقی‌مانده‌ای" in r.handle(COMPARE)
        r.handle("لغو هدف ۴")
        assert "لغو شده" in r.handle(EST+"فیزیک ۳ دقیقه")
    finally:r.close()


def test_legacy_migration_and_checksum_validation(tmp_path):
    from runtime.document_progress import _progress_proof
    r=ready(tmp_path)
    try:
        r.handle(START);r.handle(DONE+"ریاضی")
        rows=r.goals.list();p=rows[-1]["parameters"]
        del p["estimates"];del p["progress_proof"];r.goals._save(rows)
        assert "1 از 3" in r.handle(STATUS) and r.goals.list()==rows
        assert "حداقل زمان 40 دقیقه" in r.handle(REPLAN) and r.goals.list()==rows
        r.handle(EST+"فیزیک ۱۵ دقیقه")
        migrated=r.goals.list()
        assert migrated[-1]["parameters"]["reported"]==["ریاضی"]
        assert migrated[-1]["parameters"]["receipt"]==p["receipt"]
        for mutate in (
            lambda x:x["estimates"].update({"فیزیک":16}),
            lambda x:x["estimates"].update({"فیزیک":True}),
            lambda x:x["estimates"].update({"ریاضی":10}),
            lambda x:x["estimates"].update({"ناشناخته":20}),
        ):
            rows=r.goals.list();q=rows[-1]["parameters"];mutate(q)
            r.goals._save(rows)
            assert "معتبر نیست" in r.handle(COMPARE) and r.goals.list()==rows
            r.goals._save(migrated)
        rows=r.goals.list();q=rows[-1]["parameters"];q["estimates"]["فیزیک"]=0
        q["progress_proof"]=_progress_proof(q["proof"],q["reported"],q["estimates"])
        r.goals._save(rows)
        assert "معتبر نیست" in r.handle(REPLAN)
    finally:r.close()


def test_unseen_estimated_capacity_variants(tmp_path):
    rng=random.Random(204)
    for case in range(10):
        root=tmp_path/str(case);root.mkdir()
        names=[f"بخش{j}" for j in range(4)]
        historical=[rng.randint(1,25) for _ in names]
        lines=[f"مدت کار {n}: {t} دقیقه\nپیشنیاز کار {n}: بدون پیشنیاز\n" for n,t in zip(names,historical)]
        r=ready(root,"".join(lines[:2]),"".join(lines[2:]))
        try:
            start="شروع پیگیری برنامه کارها از پرونده ۳ کارهای "+"، ".join(names)+" با ۲ نفر و مهلت ۱۲۰ دقیقه"
            assert "0 از 4" in r.handle(start)
            r.handle(DONE+names[0])
            estimates=[rng.randint(1,40) for _ in names[1:]]
            for n,t in zip(names[1:],estimates):
                assert "1 از 4" in r.handle(EST+f"{n} {t} دقیقه")
            before=r.goals.list()
            out=r.handle(COMPARE.replace("۲ نفر","۴ نفر")).split("مقایسه دو حالت")[1]
            assert f"حداقل زمان {sum(estimates)} دقیقه" in out
            assert f"حداقل زمان {max(estimates)} دقیقه" in out
            assert r.goals.list()==before
        finally:r.close()
