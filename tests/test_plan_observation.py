"""One scoped read, separate proof, and exact authorized ready-step binding."""
from copy import deepcopy
import hashlib
import os
import subprocess
from unittest.mock import patch

import pytest

from core.plan_observation import KEY
from evaluation.plan_observation_demo import fixture,run,PREVIEW,CONFIRM,token,TEXT
from evaluation.document_report_export_demo import opt_in,token as export_token,CONFIRM as EXPORT_CONFIRM
from runtime.plan_observation import KIND
from tests.test_document_dossier import search


def test_public_plan_observation_demo():
    result=run()
    assert result["passed"],[t for t in result["transcript"] if not t["passed"]]


def test_no_registry_read_before_consent_or_after_verification(tmp_path):
    r=fixture(tmp_path)
    try:
        before=deepcopy(r.goals.list()[0]);gate=r.learning_gate.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            a=r.handle(PREVIEW)
            assert "هنوز محتوای فایل خوانده نشده" in a and not spy.called and len(r.goals.list())==1
            out=r.handle(CONFIRM+token(a))
            assert "2 از 3" in out and "مشاهده 2" in out
            assert [c.args[0] for c in spy.call_args_list]==["scoped_text_lines","scoped_text_evidence","scoped_text_evidence"]
            assert all(c.kwargs=={"scope":"sales.txt","query":"فروش"} for c in spy.call_args_list)
            observed=r.cognitive_system.last_output["observation_receipt"]
            assert observed["file_digest"]==hashlib.sha256((tmp_path/"sales.txt").read_bytes()).hexdigest()
            assert observed["plan_id"]==1 and observed["task"]=="بررسی داده" and observed["match_count"]==2
            assert observed["criterion"]=="three_consistent_lexical_observations"
            assert r.goals.list()[0]==before
            child=r.goals.list()[1]
            assert child["kind"]==KIND and child["status"]=="completed"
            spy.reset_mock()
            assert "مشاهده 2 تأییدشدهٔ تاریخی" in r.handle("وضعیت برنامه ۱")
            assert "هدف مشخصی با این شناسه ندارم" in r.handle("اجرای هدف ۲")
            a=r.handle(PREVIEW)
            assert "قبلاً ثبت شده" in a
            assert "رسید قبلی بدون خواندن تازه" in r.handle(CONFIRM+token(a))
            assert not spy.called and r.goals.list()==[before,child]
        assert r.learning_gate.stats()==gate and r.effect_learning.stats()["xp"]==xp
    finally:r.close()


def test_stale_progress_and_tampered_preview_no_read(tmp_path):
    r=fixture(tmp_path)
    try:
        a=r.handle(PREVIEW);pending=deepcopy(r.dialogue.state.references[KEY])
        r.dialogue.state.references[KEY]["binding"]["query"]="موجودی"
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "تغییر کرده" in r.handle(CONFIRM+token(a))
            assert not spy.called and len(r.goals.list())==1
            # Fresh preview, then out-of-date scope artificially restored
            # after a legitimate progress edit (normal turn expires it).
            a=r.handle(PREVIEW);pending=deepcopy(r.dialogue.state.references[KEY])
            r.handle("زمان باقی مانده کار در برنامه ۱ کار بررسی داده ۶ دقیقه")
            r.dialogue.state.references[KEY]=pending
            assert "تغییر کرده" in r.handle(CONFIRM+token(a))
            assert not spy.called and len(r.goals.list())==1
    finally:r.close()


def test_failed_permission_retry_and_generic_child_execution_denied(tmp_path):
    r=fixture(tmp_path)
    try:
        a=r.handle(PREVIEW)
        with patch.object(r.policy,"allows",return_value=False),patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "تأیید نهایی نشد" in r.handle(CONFIRM+token(a))
            assert not spy.called
        assert r.goals.list()[1]["status"]=="interactive"
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "هدف مشخصی با این شناسه ندارم" in r.handle("اجرای هدف ۲")
            assert "هنوز تأیید نهایی نشده" in r.handle("وضعیت مشاهده ۲")
            assert not spy.called
            a=r.handle(PREVIEW)
            out=r.handle(CONFIRM+token(a))
            assert "مشاهده 2" in out and "2 از 3" in out
            assert [c.args[0] for c in spy.call_args_list]==["scoped_text_lines","scoped_text_evidence","scoped_text_evidence"]
        assert len(r.goals.list())==2 and r.goals.list()[1]["status"]=="completed"
    finally:r.close()


def test_change_during_read_and_invalid_independent_observation(tmp_path):
    r=fixture(tmp_path)
    try:
        a=r.handle(PREVIEW);original=r.registry.run
        def changed(name,**kwargs):
            result=original(name,**kwargs)
            if name=="scoped_text_lines":(tmp_path/"sales.txt").write_text(TEXT+"فروش قلم\n",encoding="utf-8")
            return result
        with patch.object(r.registry,"run",side_effect=changed):
            out=r.handle(CONFIRM+token(a))
            assert "تغییر کرد" in out and "observation_receipt" not in r.cognitive_system.last_output
        assert r.goals.list()[1]["status"]=="interactive"
        a=r.handle(PREVIEW)
        def inconsistent(name,**kwargs):
            result=original(name,**kwargs)
            if name=="scoped_text_evidence":
                result["observation"]["digest"]="f"*64
            return result
        with patch.object(r.registry,"run",side_effect=inconsistent):
            assert "تأیید نهایی نشد" in r.handle(CONFIRM+token(a))
            assert "observation_receipt" not in r.cognitive_system.last_output
        assert all(g["status"]=="interactive" for g in r.goals.list())
        assert "هنوز تأیید نهایی نشده" in r.handle("وضعیت مشاهده ۳")
    finally:r.close()


def test_corrupted_completion_and_runner_evidence_not_pass(tmp_path):
    r=fixture(tmp_path)
    try:
        r.handle(CONFIRM+token(r.handle(PREVIEW)))
        rows=r.goals.list()
        bad=deepcopy(rows);bad[1]["parameters"]["completion"]["match_count"]=0;r.goals._save(bad)
        assert "قابل تأیید نیست" in r.handle("وضعیت مشاهده ۲")
        assert "مشاهده 2 قابل تأیید نیست" in r.handle("وضعیت برنامه ۱")
        r.goals._save(rows)
        runner=r.autonomous_supervisor.goal_runner
        saved=runner.snapshot();bad=deepcopy(saved)
        for ev in bad["2"]["evidence"].values():ev["observation"]["digest"]="f"*64
        runner._save(bad)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "قابل تأیید نیست" in r.handle("وضعیت مشاهده ۲")
            assert not spy.called
        runner._save(saved)
        assert "2 از 3" in r.handle("وضعیت مشاهده ۲")
    finally:r.close()


@pytest.mark.parametrize("bad",["«{c}»","نه {c}","{c}؟","{c}\nسلام","{c}\u200b","{c}؛ ماشین حساب رو باز کن"])
def test_nonconsenting_confirmation_does_not_read(tmp_path,bad):
    r=fixture(tmp_path)
    try:
        c=CONFIRM+token(r.handle(PREVIEW))
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            r.handle(bad.format(c=c))
            assert KEY not in r.dialogue.state.references and len(r.goals.list())==1
            assert not spy.called
            assert "پیش‌نمایش فعال" in r.handle(c) and not spy.called
    finally:r.close()


def test_hardlink_and_reparse_directory_never_read(tmp_path):
    r=fixture(tmp_path)
    try:
        os.link(tmp_path/"sales.txt",tmp_path/"alias.txt")
        outside=tmp_path/"outside";outside.mkdir();(outside/"text.txt").write_text(TEXT,encoding="utf-8")
        link=tmp_path/"link"
        if os.name=="nt":
            subprocess.run(["cmd","/c","mklink","/J",str(link),str(outside)],check=True,capture_output=True)
        else:link.symlink_to(outside,target_is_directory=True)
        try:
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
                for scope in ("alias.txt","link/text.txt"):
                    a=r.handle(PREVIEW.replace("sales.txt",scope))
                    assert "هویت فایل قابل تأیید نیست" in a and KEY not in r.dialogue.state.references
                assert not spy.called and len(r.goals.list())==1
        finally:
            if os.name=="nt":link.rmdir()
            else:link.unlink()
    finally:r.close()


def test_linked_report_and_historical_plan_remain_separate(tmp_path):
    # Historical evidence-backed plan uses the same tracker without changing
    # the original dossier receipt or interpreting declared source as fact.
    (tmp_path/"reports").mkdir()
    (tmp_path/"a.txt").write_text("مدت کار خواندن: 20 دقیقه\nپیشنیاز کار خواندن: بدون پیشنیاز\n",encoding="utf-8")
    (tmp_path/"b.txt").write_text("مدت کار مرور: 10 دقیقه\nپیشنیاز کار مرور: خواندن\n",encoding="utf-8")
    r=opt_in(tmp_path,fixture(tmp_path))
    try:
        search(r,"a.txt",2,"کار");search(r,"b.txt",3,"کار")
        assert "پرونده مستند 4" in r.handle("ساخت پرونده مستند از هدف ۲ و ۳")
        assert "برنامه مستند 5" in r.handle("شروع پیگیری برنامه کارها از پرونده ۴ کارهای خواندن، مرور با ۱ نفر و مهلت ۳۰ دقیقه")
        before=deepcopy(r.goals.list())
        a=r.handle(PREVIEW.replace("برنامه ۱ کار بررسی داده","برنامه ۵ کار خواندن"))
        assert "خواندن" in a
        assert "مشاهده 6" in r.handle(CONFIRM+token(a))
        assert r.goals.list()[:5]==before
        assert "مشاهده 6 تأییدشدهٔ تاریخی" in r.handle("وضعیت برنامه مستند ۵")
        assert "مشاهده 6" not in r.handle("وضعیت برنامه ۱")
        a=r.handle("پیش نمایش گزارش برنامه ۵ در فایل reports/observed.md")
        assert "مشاهده 6 تأییدشدهٔ تاریخی" in a and "0 از 2" in a
        assert "فایل جدید ساخته و با بازخوانی تأیید شد" in r.handle(EXPORT_CONFIRM+export_token(a))
        body=(tmp_path/"reports/observed.md").read_text(encoding="utf-8")
        assert "مشاهده 6 تأییدشدهٔ تاریخی" in body and "0 از 2" in body
        assert r.goals.list()[:5]==before
    finally:r.close()


def test_fresh_documents_match_independent_line_oracle(tmp_path):
    import random
    rng=random.Random(220)
    words=("کتاب","فروش","قلم","موجودی","دفتر")
    for i in range(8):
        root=tmp_path/str(i);root.mkdir()
        r=fixture(root)
        try:
            n=rng.randint(8,35)
            cases=[rng.sample(words,rng.randint(1,len(words))) for _ in range(n)]
            query=rng.sample(words,2)
            lines=[" ".join(row) for row in cases]
            file=root/f"heldout-{i}.txt"
            file.write_text("\n".join(lines)+"\n",encoding="utf-8")
            expected=[j+1 for j,row in enumerate(cases) if set(query)<=set(row)]
            parent=deepcopy(r.goals.list()[0])
            a=r.handle(PREVIEW.replace("فروش"," ".join(query)).replace("sales.txt",file.name))
            assert "هنوز محتوای فایل خوانده نشده" in a
            out=r.handle(CONFIRM+token(a))
            receipt=r.cognitive_system.last_output["observation_receipt"]
            assert receipt["match_count"]==len(expected) and receipt["line_count"]==n
            assert receipt["file_digest"]==hashlib.sha256(file.read_bytes()).hexdigest()
            assert f"تعداد سطرهای منطبق: {len(expected)} از {n}" in out
            assert all(f"سطر {num}: {lines[num-1]}" in out for num in expected[:8])
            assert r.goals.list()[0]==parent and r.goals.list()[1]["status"]=="completed"
        finally:r.close()
