"""Adversarial boundaries, actual files, fresh readback, and consent."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from unittest.mock import patch

import pytest

from core.report_export import valid_report_path, KEY
from core.turn_input import TurnInput
from evaluation.document_report_export_demo import run, fixture, opt_in, PREVIEW, CONFIRM, token
from tools.scoped_report import directory_binding, publish, verify_published, ExportReceipt
from runtime.app import IranRuntime


def test_public_report_demo():
    outcome = run()
    assert outcome["passed"], [t for t in outcome["transcript"] if not t["passed"]]


@pytest.mark.parametrize("scope", ["reports/../a.md","/reports/a.md","reports/a.md/","reports/a.md:ads","reports/a.md ",
    "reports/NUL.md","reports/CoM1.md","reports/LPT9.md","reports/.hidden.md","reports/x.txt","reports\\x.md",
    "Reports/x.md","data/x.md","reports/one/two.md","reports/الف.md","reports/a\u200b.md","reports/..md"])
def test_path_guard(scope):
    assert not valid_report_path(scope)


def test_policy_scope_is_explicit_and_default_denied(tmp_path):
    r = fixture(tmp_path)
    try:
        assert not r.policy.allows("report_export", explicit=True)
        assert not r.policy.allows("write", explicit=True)
        assert not r.policy.allows("shell", explicit=True)
        assert token(r.handle(PREVIEW+"reports/plan.md")) == "0"*32
        r = opt_in(tmp_path, r)
        assert r.policy.safe_mode
        assert r.policy.allows("report_export", explicit=True)
        assert not r.policy.allows("report_export")
        assert not r.policy.allows("write", explicit=True)
        assert not r.policy.allows("shell", explicit=True)
        assert not r.policy.allows("destructive", explicit=True)
        assert not r.policy.allows("network", explicit=True)
        assert r.registry.get("report_export") is None
        a = r.handle(PREVIEW+"reports/plan.md")
        assert token(a) != "0"*32
        r.policy.allow_report_exports = False
        assert "مجوز مستقل" in r.handle(CONFIRM+token(a))
        assert not (tmp_path/"reports/plan.md").exists()
    finally:r.close()


def test_corrupt_or_stale_preview_rejected_even_if_restored(tmp_path):
    r = opt_in(tmp_path, fixture(tmp_path))
    try:
        a = r.handle(PREVIEW+"reports/plan.md")
        pending = json.loads(json.dumps(r.dialogue.state.references[KEY]))
        r.dialogue.state.references[KEY]["scope"] = "reports/different.md"
        assert "تغییر کرده" in r.handle(CONFIRM+token(a))
        assert list((tmp_path/"reports").iterdir()) == []
        r.handle("تکمیل کار در برنامه ۴ کار خواندن سند")
        r.dialogue.state.references[KEY] = pending
        assert "تغییر کرده" in r.handle(CONFIRM+token(a))
        a = r.handle(PREVIEW+"reports/plan.md")
        # A forged writer receipt cannot substitute for a new readback.
        fake = ExportReceipt("CREATED_VERIFIED", "reports/plan.md",
                             r.dialogue.state.references[KEY]["content_digest"], 1)
        with patch("runtime.document_report_export.publish", return_value=fake):
            assert "تأیید نیست" in r.handle(CONFIRM+token(a))
        assert list((tmp_path/"reports").iterdir()) == []
        assert r.cognitive_system.last_output["inspection_goal"]["verification"] != "PASS"
    finally:r.close()


def test_file_adapter_no_clobber_readback_and_hardlink(tmp_path):
    (tmp_path/"reports").mkdir()
    scope = "reports/plan.md"
    body = "گزارش واقعی\n".encode()
    binding = directory_binding(tmp_path, scope)
    out = publish(tmp_path, scope, body, binding)
    assert out == ExportReceipt("CREATED_VERIFIED", scope, hashlib.sha256(body).hexdigest(), len(body))
    assert verify_published(tmp_path, scope, body, binding)
    p = tmp_path/scope
    before = p.stat()
    assert publish(tmp_path, scope, body, binding).status == "EXISTING_UNCHANGED"
    assert p.stat().st_mtime_ns == before.st_mtime_ns
    with pytest.raises(FileExistsError):
        publish(tmp_path, scope, b"different", binding)
    assert p.read_bytes() == body and list((tmp_path/"reports").iterdir()) == [p]
    p.unlink()
    outside = tmp_path/"private.txt"
    outside.write_bytes(b"private")
    os.link(outside, p)
    with pytest.raises(PermissionError):
        publish(tmp_path, scope, body, binding)
    assert outside.read_bytes() == b"private" and p.read_bytes() == b"private"


def test_replaced_or_reparse_directory_fails_closed(tmp_path):
    reports = tmp_path/"reports"
    reports.mkdir()
    scope = "reports/plan.md"
    binding = directory_binding(tmp_path, scope)
    reports.rename(tmp_path/"old-reports")
    reports.mkdir()
    with pytest.raises(PermissionError):
        publish(tmp_path, scope, b"sample", binding)
    reports.rmdir()
    outside = tmp_path/"outside"
    outside.mkdir()
    if os.name == "nt":
        # A junction is a reparse point and needs no symlink privilege.
        subprocess.run(["cmd", "/c", "mklink", "/J", str(reports), str(outside)],
                       check=True, capture_output=True)
    else:
        reports.symlink_to(outside, target_is_directory=True)
    try:
        with pytest.raises(OSError):
            directory_binding(tmp_path, scope)
        with pytest.raises(OSError):
            publish(tmp_path, scope, b"sample", binding)
        assert list(outside.iterdir()) == []
    finally:
        if os.name == "nt": reports.rmdir()
        else: reports.unlink()


def test_exclusive_publish_race_and_failed_readback(tmp_path):
    (tmp_path/"reports").mkdir()
    scope = "reports/plan.md"
    binding = directory_binding(tmp_path, scope)
    p = tmp_path/scope
    from tools.scoped_report import _Directory
    orig = _Directory.link
    def competing_link(self, src, dst):
        p.write_bytes(b"competing bytes")
        return orig(self, src, dst)
    with patch.object(_Directory,"link", competing_link):
        with pytest.raises(FileExistsError):
            publish(tmp_path, scope, b"our bytes", binding)
    assert p.read_bytes() == b"competing bytes"
    assert list((tmp_path/"reports").iterdir()) == [p]
    p.unlink()
    # Simulate a readback failure after successful publication: no success
    # receipt, no removal of the published file and no unsafe retry.
    import tools.scoped_report as adapter
    original = adapter._read
    def missed(directory, filename, *, expected_identity=None):
        if expected_identity is not None:
            raise OSError("readback failed")
        return original(directory, filename)
    with patch.object(adapter, "_read", missed):
        with pytest.raises(OSError):
            publish(tmp_path, scope, b"our bytes", binding)
    assert p.read_bytes() == b"our bytes"
    assert list((tmp_path/"reports").iterdir()) == [p]


@pytest.mark.parametrize("mutation", [
    '«{confirm}»', '{confirm}؟', 'نه {confirm}', '{confirm}؛ کار دیگری هم انجام بده',
    '{confirm}\nسلام', '{confirm}\u200b', 'گفتم {confirm}', 'اگر {confirm}',
    ])
def test_nonrequests_never_create_report(tmp_path, mutation):
    r = opt_in(tmp_path, fixture(tmp_path))
    try:
        a = r.handle(PREVIEW+"reports/plan.md")
        confirm = CONFIRM+token(a)
        r.handle(mutation.format(confirm=confirm))
        assert not (tmp_path/"reports/plan.md").exists()
        assert KEY not in r.dialogue.state.references
        assert "پیش‌نمایش فعال" in r.handle(confirm)
    finally:r.close()


def test_academic_report_is_not_a_grade_receipt(tmp_path):
    from tests.test_document_academic_plan import ready
    from evaluation.academic_goal_demo import query
    from evaluation.academic_tracking_demo import PREVIEW as start, CONFIRM as confirm, token as academic_token
    (tmp_path/"reports").mkdir()
    r = opt_in(tmp_path, ready(tmp_path))
    try:
        assert "هر دو شرط محاسباتی شدنی‌اند" in r.handle(query(5,6))
        assert "برنامه مستند 7" in r.handle(confirm+academic_token(r.handle(start)))
        r.handle("تکمیل کار در برنامه ۷ کار مرور گیت")
        before = r.goals.list()
        gate = r.learning_gate.stats()
        xp = r.effect_learning.stats()["xp"]
        answer = r.handle("پیش‌نمایش گزارش برنامه ۷ در فایل reports/exam.md")
        out = r.handle(CONFIRM+token(answer))
        assert "فایل جدید ساخته و با بازخوانی تأیید شد" in out
        data = (tmp_path/"reports/exam.md").read_bytes()
        assert hashlib.sha256(data).hexdigest() in out
        receipt = r.cognitive_system.last_output["artifact_receipt"]
        assert receipt["goal_id"] == 7 and receipt["digest"] == hashlib.sha256(data).hexdigest()
        assert receipt["size"] == len(data) and receipt["scope"] == "reports/exam.md"
        assert receipt["status"] == "CREATED_VERIFIED"
        assert r.cognitive_system.last_output["inspection_goal"]["verification"] == "PASS"
        assert any(e["event"]=="verified_report_export" and e["data"].get("receipt")==receipt for e in r.events.recent(20))
        body = data.decode()
        assert all(text in body for text in ("1 از 3", "پایانترم: 17 از 20", "نمره را تغییر نمی‌دهند",
                    "پرونده نمره 5 و پرونده کارها 6", "این گزارش تأیید مستقل اجرای کار نیست"))
        assert r.goals.list() == before
        assert r.learning_gate.stats() == gate and r.effect_learning.stats()["xp"] == xp
    finally:r.close()


def test_novel_heldout_goal_report(tmp_path):
    import random
    from tests.test_compound_turn_grounding import make_runtime
    from tests.test_document_dossier import search
    rng = random.Random(217)
    labels = ("ثبت موجودی", "بررسی فهرست", "نوشتن نتیجه")
    for trial in range(4):
        root = tmp_path/str(trial)
        root.mkdir()
        (root/"reports").mkdir()
        a,b,c = [rng.randint(5,50) for _ in range(3)]
        (root/"first.txt").write_text(f"مدت کار {labels[0]}: {a} دقیقه\nپیشنیاز کار {labels[0]}: بدون پیشنیاز\n"
                                     f"مدت کار {labels[1]}: {b} دقیقه\nپیشنیاز کار {labels[1]}: {labels[0]}\n", encoding="utf-8")
        (root/"second.md").write_text(f"مدت کار {labels[2]}: {c} دقیقه\nپیشنیاز کار {labels[2]}: بدون پیشنیاز\n", encoding="utf-8")
        r = opt_in(root, make_runtime(root))
        try:
            search(r,"first.txt",1,"کار")
            search(r,"second.md",2,"کار")
            r.handle("ساخت پرونده مستند از هدف ۱ و ۲")
            q = f"شروع پیگیری برنامه کارها از پرونده ۳ کارهای {labels[0]}، {labels[1]}، {labels[2]} با ۱ نفر و مهلت {a+b+c} دقیقه"
            assert "برنامه مستند 4" in r.handle(q)
            r.handle(f"تکمیل کار در برنامه ۴ کار {labels[0]}")
            est=rng.randint(1,120)
            r.handle(f"زمان باقی مانده کار در برنامه ۴ کار {labels[1]} {est} دقیقه")
            name=f"reports/inventory-{trial}.md"
            answer=r.handle(PREVIEW+name)
            out=r.handle(CONFIRM+token(answer))
            assert "فایل جدید ساخته و با بازخوانی تأیید شد" in out
            data=(root/name).read_bytes()
            text=data.decode()
            assert hashlib.sha256(data).hexdigest() in out
            assert f"حداقل زمان {a+b+c} دقیقه" in text and "1 از 3" in text
            assert f"{labels[1]}: {est} دقیقه برآورد کاربر؛ مدت مستند اولیه {b} دقیقه" in text
            assert f"{labels[2]}: {c} دقیقه مدت مستند اولیه" in text and "تکمیل گزارش‌شده: ثبت موجودی" in text
        finally:r.close()
