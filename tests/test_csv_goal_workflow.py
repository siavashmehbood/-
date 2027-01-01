"""Second real capability reuses verified resumable goal lifecycle."""
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import random
import pytest
from runtime.app import IranRuntime
from core.turn_input import TurnInput
from tests.test_compound_turn_grounding import make_runtime

def make_file(root,contents="group,amount\nA,10.5\nB,20\nA,-3\nB,0.5\n"):
    p=root/"جدول.csv";p.write_text(contents,encoding="utf-8");return p

def test_csv_end_to_end_restart_and_two_workflows(tmp_path):
    f=make_file(tmp_path);original=f.read_bytes()
    (tmp_path/"notes").mkdir();(tmp_path/"notes"/"a.txt").write_bytes(b"abc")
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as call:
            a=r.handle("هدف: تحلیل ستون amount از فایل جدول.csv بر اساس ستون group")
            assert "هدف 1" in a and "هنوز اجرا نشده" in a and not call.called
            assert "هدف 2" in r.handle("هدف: گزارش فایل‌های پوشه notes")
            assert "1 از ۳" in r.handle("ادامه هدف ۱")
            assert "0 از ۳" in r.handle("وضعیت هدف ۲")
            assert [c.args[0] for c in call.call_args_list]==["scoped_csv_rows"]
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as call:
            ans=r.handle("اجرای هدف ۱")
            assert "تعداد: 4 | جمع: 28 | میانگین: 7 | کمینه: -3 | بیشینه: 20" in ans
            assert "A: تعداد: 2 | جمع: 15/2" in ans and "B: تعداد: 2 | جمع: 41/2" in ans
            assert [c.args[0] for c in call.call_args_list]==["scoped_csv_summary","scoped_csv_summary"]
            assert r.handle("وضعیت هدف ۱")==ans and call.call_count==2
            assert "تعداد فایل‌ها: 1 | حجم کل: 3 بایت" in r.handle("اجرای هدف ۲")
        assert f.read_bytes()==original
        assert {g["status"] for g in r.goals.list()}=={"completed"}
        assert r.learning_gate.stats()["pending"]==0
    finally:r.close()

@pytest.mark.parametrize("raw",[
    "group,amount\nA,NaN\n","group,amount\nA,\n","group,amount\nA,=1+2\n",
    "group,amount\nA,2,3\n","group,amount,amount\nA,3,4\n","group,other\nA,3\n",
    "group,amount\n","group,amount\n,2\n",
])
def test_invalid_rows_headers_never_claim_success(tmp_path,raw):
    make_file(tmp_path,raw);r=make_runtime(tmp_path)
    try:
        r.handle("هدف: تحلیل ستون amount از فایل جدول.csv بر اساس ستون group")
        ans=r.handle("اجرای هدف ۱")
        assert "0 از ۳" in ans and "تحلیل تأییدشده" not in ans
        assert r.goals.list()[0]["status"]=="interactive"
    finally:r.close()

def test_changed_source_replans_and_new_result(tmp_path):
    f=make_file(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle("هدف: تحلیل ستون amount از فایل جدول.csv")
        assert "1 از ۳" in r.handle("ادامه هدف ۱")
        f.write_text("group,amount\nA,100\nB,20\n",encoding="utf-8")
        a=r.handle("اجرای هدف ۱")
        assert "تغییر کرد" in a and "0 از ۳" in a and "تحلیل تأییدشده" not in a
        assert "تعداد: 2 | جمع: 120 | میانگین: 60" in r.handle("اجرای هدف ۱")
    finally:r.close()

def test_refuse_quoted_voice_outside_and_cancel(tmp_path):
    make_file(tmp_path);r=make_runtime(tmp_path)
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as call:
            for q in ("هدف: تحلیل ستون amount از فایل ../جدول.csv","هدف: تحلیل ستون amount از فایل data/جدول.csv",
                      "هدف: تحلیل ستون amount از فایل جدول.exe","دوستم گفت هدف: تحلیل ستون amount از فایل جدول.csv",
                      "«هدف: تحلیل ستون amount از فایل جدول.csv»"):
                r.handle(q)
            assert not r.goals.list()
            r.handle(TurnInput("هدف: تحلیل ستون amount از فایل جدول.csv","voice"))
            assert not r.goals.list()
            r.handle("هدف: تحلیل ستون amount از فایل جدول.csv")
            r.handle(TurnInput("اجرای هدف ۱","voice"))
            assert not call.called
            r.handle("لغو هدف ۱")
            assert "لغو" in r.handle("اجرای هدف ۱") and not call.called
    finally:r.close()

def test_exact_generated_numeric_oracle(tmp_path):
    r=make_runtime(tmp_path);rng=random.Random(492)
    try:
        for i in range(6):
            name=f"data{i}.csv"
            vals=[rng.randrange(-1000,1000) for _ in range(7+i)]
            rows=["بخش,مقدار"]+[f"{'الف' if j%2 else 'ب'},{v/10:.1f}" for j,v in enumerate(vals)]
            (tmp_path/name).write_text("\n".join(rows),encoding="utf-8")
            r.handle(f"هدف: تحلیل ستون مقدار از فایل {name} بر اساس ستون بخش")
            ans=r.handle(f"اجرای هدف {i+1}")
            total=Fraction(sum(vals),10)
            assert f"تعداد: {len(vals)} | جمع: {total} | میانگین: {total/len(vals)}" in ans
            expected_a=Fraction(sum(vals[1::2]),10)
            assert f"الف: تعداد: {len(vals[1::2])} | جمع: {expected_a}" in ans
        assert all(g["status"]=="completed" for g in r.goals.list())
    finally:r.close()

def test_forged_summary_for_other_column_rejected(tmp_path,monkeypatch):
    make_file(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle("هدف: تحلیل ستون amount از فایل جدول.csv");r.handle("ادامه هدف ۱")
        real=r.registry.run
        def fake(action,**kw):
            result=real(action,**kw)
            if action=="scoped_csv_summary":result["column"]="other"
            return result
        monkeypatch.setattr(r.registry,"run",fake)
        assert "1 از ۳" in r.handle("اجرای هدف ۱") and r.goals.list()[0]["status"]=="interactive"
        monkeypatch.setattr(r.registry,"run",real)
        assert "جمع: 28" in r.handle("اجرای هدف ۱")
    finally:r.close()

def test_existing_inventory_receipt_identity_unchanged(tmp_path):
    # Same identity serialization as the first capability, so its accepted
    # ongoing goals are not forced to restart by a new workflow.
    import json,hashlib
    (tmp_path/"notes").mkdir();r=make_runtime(tmp_path)
    try:
        r.handle("هدف: گزارش فایل‌های پوشه notes");r.handle("ادامه هدف ۱")
        state=r.autonomous_supervisor.goal_runner.snapshot()["1"]
        plan=r.orchestrator.planner.build_scoped_inventory("notes")
        identity=hashlib.sha256(json.dumps(["notes",plan.strategy,[(x.id,x.title,x.depends_on) for x in plan.steps]],ensure_ascii=False).encode()).hexdigest()
        assert state["plan_identity"]==identity
    finally:r.close()

def test_csv_link_and_permission_denied(tmp_path,monkeypatch):
    file=make_file(tmp_path)
    link=tmp_path/"link.csv"
    try:link.symlink_to(file)
    except OSError:pytest.skip("symlink unavailable")
    r=make_runtime(tmp_path)
    try:
        r.handle("هدف: تحلیل ستون amount از فایل link.csv")
        assert "0 از ۳" in r.handle("اجرای هدف ۱")
        r.handle("هدف: تحلیل ستون amount از فایل جدول.csv")
        monkeypatch.setattr(r.policy,"allows",lambda *a,**k:False)
        assert "مجوز" in r.handle("اجرای هدف ۲")
        assert all(g["status"]=="interactive" for g in r.goals.list())
    finally:r.close()

def test_same_aggregate_but_changed_source_invalidates_receipt(tmp_path):
    f=make_file(tmp_path)
    r=make_runtime(tmp_path)
    try:
        r.handle("هدف: تحلیل ستون amount از فایل جدول.csv")
        r.handle("ادامه هدف ۱")
        # Same totals and extrema, different bytes/order.
        f.write_text("group,amount\nB,20\nA,10.5\nB,0.5\nA,-3\n",encoding="utf-8")
        a=r.handle("اجرای هدف ۱")
        assert "داده‌های فایل بین بررسی‌ها تغییر کرد" in a and "0 از ۳" in a
        assert "جمع: 28" in r.handle("اجرای هدف ۱")
    finally:r.close()
