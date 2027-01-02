"""Actual file output, exact bytes, no false completion on failures."""
from copy import deepcopy
import hashlib,re
from unittest.mock import patch
import pytest
from evaluation.plan_report_criterion_demo import fixture,PREVIEW,SCOPE,run
from evaluation.document_report_export_demo import opt_in,CONFIRM,token
from runtime.app import IranRuntime
from core.report_export import KEY
from tools.scoped_report import ExportReceipt
from runtime.plan_report_criterion import KIND

def test_report_criterion_public_demo():
    result=run()
    assert result["passed"],[x for x in result["transcript"] if not x["passed"]]

def test_plain_export_not_completion_and_ready_only(tmp_path):
    r=opt_in(tmp_path,fixture(tmp_path))
    try:
        before=r.goals.list()
        a=r.handle("پیش نمایش گزارش برنامه ۱ در فایل reports/plain.md")
        assert "این تصویر وضعیت" in a
        assert "فایل جدید ساخته" in r.handle(CONFIRM+token(a))
        assert r.goals.list()==before
        assert "تکمیل مستقل معیار صریح: 2 از 3" in r.handle("وضعیت برنامه ۱")
    finally:r.close()

@pytest.mark.parametrize("failure",["cas","readback","fake","permission","stale","different"])
def test_report_failure_never_completes(tmp_path,failure):
    r=opt_in(tmp_path,fixture(tmp_path));path=tmp_path/SCOPE
    try:
        a=r.handle(PREVIEW);before=r.goals.list()
        with patch("runtime.document_report_export.publish",wraps=__import__("tools.scoped_report",fromlist=["publish"]).publish) as pub:
            if failure=="cas":
                with patch.object(r.goals,"add_completed_report",return_value=None):
                    answer=r.handle(CONFIRM+token(a))
                assert path.exists()
            elif failure=="readback":
                with patch("runtime.document_report_export.verify_published",return_value=False):
                    answer=r.handle(CONFIRM+token(a))
                assert path.exists()
            elif failure=="fake":
                p=r.dialogue.state.references[KEY]["binding"]
                pub.return_value=ExportReceipt("CREATED_VERIFIED",SCOPE,p["content_digest"],p["size"])
                answer=r.handle(CONFIRM+token(a));assert not path.exists()
            elif failure=="permission":
                r.policy.allow_report_exports=False
                answer=r.handle(CONFIRM+token(a));assert not pub.called and not path.exists()
            elif failure=="stale":
                r.dialogue.state.references[KEY]["binding"]["scope"]="reports/other.md"
                answer=r.handle(CONFIRM+token(a));assert not pub.called and not path.exists()
            else:
                path.write_bytes(b"untouched")
                answer=r.handle(CONFIRM+token(a));assert path.read_bytes()==b"untouched"
        assert r.cognitive_system.last_output["inspection_goal"]["verification"]!="PASS"
        assert "artifact_receipt" not in r.cognitive_system.last_output and r.goals.list()==before
        if failure=="cas":
            content=path.read_bytes();mtime=path.stat().st_mtime_ns
            r.close();r=IranRuntime(tmp_path);r.internet_access.disable()
            assert "فایل یکسان از قبل وجود داشت" in r.handle(CONFIRM+token(r.handle(PREVIEW)))
            assert path.read_bytes()==content and path.stat().st_mtime_ns==mtime
            assert r.goals.list()[-1]["kind"]==KIND
    finally:r.close()

def test_report_corrupted_body_or_completion_not_accepted(tmp_path):
    r=opt_in(tmp_path,fixture(tmp_path))
    try:
        r.handle(CONFIRM+token(r.handle(PREVIEW)))
        saved=r.goals.list()
        for key in ("body","completion"):
            bad=deepcopy(saved)
            if key=="body":bad[-1]["parameters"]["body"]+="changed"
            else:bad[-1]["parameters"]["completion"]["digest"]="f"*64
            r.goals._save(bad)
            assert "قابل تأیید نیست" in r.handle("وضعیت گزارش تکمیل ۴")
            assert "قابل تأیید نیست" in r.handle("وضعیت برنامه ۱")
        r.goals._save(saved)
        assert "معیار تکمیل مستقل فعال" in r.handle("وضعیت گزارش تکمیل ۴")
    finally:r.close()

def test_report_progress_changes_during_write(tmp_path):
    from tools.scoped_report import publish
    r=opt_in(tmp_path,fixture(tmp_path))
    try:
        a=r.handle(PREVIEW)
        def changed(*args,**kwargs):
            receipt=publish(*args,**kwargs)
            # A legitimate progress edit, not simply a fake returned receipt.
            r.handle("زمان باقی مانده کار در برنامه ۱ کار نوشتن خلاصه ۴ دقیقه")
            return receipt
        with patch("runtime.document_report_export.publish",side_effect=changed):
            assert "تکمیل مستقل قابل تأیید نیست" in r.handle(CONFIRM+token(a))
        assert (tmp_path/SCOPE).exists()
        assert len(r.goals.list())==3 and r.goals.list()[0]["parameters"]["estimates"]=={"نوشتن خلاصه":4}
        assert "تکمیل مستقل معیار صریح: 2 از 3" in r.handle("وضعیت برنامه ۱")
    finally:r.close()

def test_report_exact_fresh_generated_values(tmp_path):
    # A different unseen data file yields a different report, not canned bytes.
    r=fixture(tmp_path,complete=False)
    from evaluation.plan_mixed_chain_demo import PREVIEW as MIX,CONFIRM as CHAIN,token as CT
    (tmp_path/"costs.csv").write_text("مبلغ,دسته\n-7,a\n1.25,b\n6.5,a\n",encoding="utf-8")
    r.handle(CHAIN+CT(r.handle(MIX)));r=opt_in(tmp_path,r)
    try:
        a=r.handle(PREVIEW)
        assert "تعداد 3 | جمع 3/4 | میانگین 1/4 | کمینه -7 | بیشینه 13/2" in a
        m=re.search(r"محتوای دقیق فایل \(UTF-8\):\n\n(.*?)\nSHA-256: ([0-9a-f]{64})",a,re.S);assert m
        r.handle(CONFIRM+token(a));receipt=r.cognitive_system.last_output["artifact_receipt"]
        assert (tmp_path/SCOPE).read_bytes()==m[1].encode() and receipt["digest"]==m[2]
        assert receipt["size"]==len(m[1].encode()) and receipt["completion_active"]
        assert receipt["digest"]==hashlib.sha256((tmp_path/SCOPE).read_bytes()).hexdigest()
    finally:r.close()

def test_report_changed_after_publish_never_completes(tmp_path):
    from tools.scoped_report import publish
    r=opt_in(tmp_path,fixture(tmp_path));p=tmp_path/SCOPE
    try:
        before=r.goals.list();a=r.handle(PREVIEW)
        def changed(*args,**kwargs):
            receipt=publish(*args,**kwargs)
            p.write_bytes(b"external edit")
            return receipt
        with patch("runtime.document_report_export.publish",side_effect=changed):
            assert "تکمیل مستقل قابل تأیید نیست" in r.handle(CONFIRM+token(a))
        assert p.read_bytes()==b"external edit" and r.goals.list()==before
        a=r.handle(PREVIEW)
        assert "چیزی بازنویسی نکردم" in r.handle(CONFIRM+token(a))
        assert p.read_bytes()==b"external edit" and r.goals.list()==before
    finally:r.close()

def test_report_scope_and_old_replay_after_restart(tmp_path):
    # A prior ordinary export token cannot be substituted for a complete
    # criterion; report row isn't exposed through generic goal execution.
    r=opt_in(tmp_path,fixture(tmp_path))
    try:
        old=token(r.handle("پیش نمایش گزارش برنامه ۱ در فایل reports/plain.md"))
        a=r.handle(PREVIEW)
        assert "پیش‌نمایش فعال" in r.handle(CONFIRM+old)
        assert not (tmp_path/SCOPE).exists()
        a=r.handle(PREVIEW)
        r.close();r=IranRuntime(tmp_path);r.internet_access.disable()
        assert "گزارش تکمیل 4" in r.handle(CONFIRM+token(a))
        assert "هدف مشخصی با این شناسه ندارم" in r.handle("اجرای هدف ۴")
        assert "پیش‌نمایش فعال" in r.handle(CONFIRM+token(a))
    finally:r.close()
