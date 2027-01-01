"""Real end-to-end metadata goal, independent fixture oracle, failure/restart."""
import json
from pathlib import Path
from unittest.mock import patch
import pytest
from runtime.app import IranRuntime
from core.turn_input import TurnInput
from tests.test_compound_turn_grounding import make_runtime

def fixture(root,name="نمونه"):
    folder=root/name;folder.mkdir()
    (folder/"a.txt").write_bytes(b"abc")
    (folder/"b.py").write_bytes(b"x"*11)
    (folder/"sub").mkdir();(folder/"sub"/"c.txt").write_bytes(b"x"*4)
    (folder/".private").write_bytes(b"x"*900)
    (folder/"data").mkdir();(folder/"data"/"private.txt").write_bytes(b"x"*800)
    return folder

def test_actual_goal_preview_step_restart_and_report(tmp_path):
    folder=fixture(tmp_path);r=make_runtime(tmp_path)
    before={p.relative_to(folder).as_posix():p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as call:
            a=r.handle("هدف: گزارش فایل‌های پوشه نمونه")
            assert "هدف 1" in a and "هنوز اجرا نشده" in a and "معیار" in a
            assert not call.called
            assert r.goals.list(status="active")==[]
            assert "0 از ۳" in r.handle("وضعیت هدف ۱")
            assert not call.called
            assert "1 از ۳" in r.handle("ادامه هدف ۱")
            assert [c.args[0] for c in call.call_args_list]==["scoped_project_inventory"]
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        r.internet_access.disable()
        with patch.object(r.registry,"run",wraps=r.registry.run) as call:
            a=r.handle("اجرای هدف ۱")
            assert "تعداد فایل‌ها: 3 | حجم کل: 18 بایت" in a
            assert "b.py: 11" in a and "sub/c.txt: 4" in a and "a.txt: 3" in a
            assert ".private" not in a and "private.txt" not in a
            assert [c.args[0] for c in call.call_args_list]==["scoped_project_summary","scoped_project_summary"]
            assert r.goals.list()[0]["status"]=="completed"
            assert r.handle("وضعیت هدف ۱")==a
            assert r.handle("اجرای هدف ۱")==a
            assert call.call_count==2
        assert {p.relative_to(folder).as_posix():p.read_bytes() for p in folder.rglob("*") if p.is_file()}==before
    finally:r.close()

def test_detect_changed_metadata_replan_not_false_success(tmp_path):
    folder=fixture(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle("هدف: گزارش فایل‌های پوشه نمونه")
        r.handle("ادامه هدف ۱")
        (folder/"new.md").write_bytes(b"x"*7)
        a=r.handle("اجرای هدف ۱")
        assert "تغییر کرد" in a and "0 از ۳" in a
        assert r.goals.list()[0]["status"]=="interactive"
        a=r.handle("اجرای هدف ۱")
        assert "تعداد فایل‌ها: 4 | حجم کل: 25 بایت" in a
    finally:r.close()

def test_no_authority_from_voice_quote_negative_or_other_id(tmp_path):
    fixture(tmp_path);r=make_runtime(tmp_path)
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as call:
            for q in ('دوستم گفت هدف: گزارش فایل‌های پوشه نمونه','نه هدف: گزارش فایل‌های پوشه نمونه','«هدف: گزارش فایل‌های پوشه نمونه»'):
                r.handle(q)
            assert r.goals.list()==[]
            r.handle(TurnInput("هدف: گزارش فایل‌های پوشه نمونه","voice"))
            assert r.goals.list()==[]
            r.handle("هدف: گزارش فایل‌های پوشه نمونه")
            for q in ("اجرای هدف ۲","اجرای هدف ۱ و پوشه دیگری","نمیخوام اجرای هدف ۱"):
                r.handle(q)
            r.handle(TurnInput("اجرای هدف ۱","voice"))
            assert "0 از ۳" in r.handle("وضعیت هدف ۱")
            assert not call.called
            assert "لغو" in r.handle("لغو هدف ۱")
            assert "لغو" in r.handle("اجرای هدف ۱")
            assert not call.called
    finally:r.close()

@pytest.mark.parametrize("scope",["../بیرون","/tmp","data","logs","نمونه/../بیرون","C:\\Users","نمونه/.git"])
def test_invalid_scope_not_registered(tmp_path,scope):
    r=make_runtime(tmp_path)
    try:
        r.handle("هدف: گزارش فایل‌های پوشه "+scope)
        assert r.goals.list()==[]
    finally:r.close()

def test_symlink_and_denied_read_never_advance(tmp_path,monkeypatch):
    folder=fixture(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle("هدف: گزارش فایل‌های پوشه نمونه")
        monkeypatch.setattr(r.policy,"allows",lambda *a,**k:False)
        assert "مجوز" in r.handle("اجرای هدف ۱")
        monkeypatch.setattr(r.policy,"allows",lambda *a,**k:True)
        link=folder/"link"
        try:link.symlink_to(tmp_path/"config.json")
        except OSError:pytest.skip("symlinks not permitted")
        assert "0 از ۳" in r.handle("اجرای هدف ۱")
        assert r.goals.list()[0]["status"]=="interactive"
        link.unlink()
        assert "گزارش تأییدشده" in r.handle("اجرای هدف ۱")
    finally:r.close()

def test_structurally_false_summary_does_not_complete(tmp_path,monkeypatch):
    fixture(tmp_path);r=make_runtime(tmp_path)
    try:
        r.handle("هدف: گزارش فایل‌های پوشه نمونه")
        r.handle("ادامه هدف ۱")
        real=r.registry.run
        def fake(action,**kwargs):
            if action=="scoped_project_summary":return {"files":1,"bytes":1}
            return real(action,**kwargs)
        monkeypatch.setattr(r.registry,"run",fake)
        a=r.handle("اجرای هدف ۱")
        assert "1 از ۳" in a and "گزارش تأییدشده" not in a
        monkeypatch.setattr(r.registry,"run",real)
        assert "تعداد فایل‌ها: 3" in r.handle("اجرای هدف ۱")
    finally:r.close()

def test_generated_folders_and_two_separate_goal_ids(tmp_path):
    import random
    rng=random.Random(814)
    r=make_runtime(tmp_path)
    try:
        for i in range(4):
            name=f"نمونه{i}"
            folder=tmp_path/name;folder.mkdir()
            sizes=[rng.randrange(0,500) for _ in range(i+2)]
            for j,size in enumerate(sizes):(folder/f"file{j}.txt").write_bytes(bytes(size))
            assert f"هدف {i+1}" in r.handle("هدف: گزارش فایل‌های پوشه "+name)
            answer=r.handle(f"اجرای هدف {i+1}")
            assert f"تعداد فایل‌ها: {len(sizes)} | حجم کل: {sum(sizes)} بایت" in answer
            assert f": {max(sizes)} بایت" in answer
        assert all(g["status"]=="completed" for g in r.goals.list())
        assert "تعداد فایل‌ها: 2" in r.handle("وضعیت هدف ۱")
        assert r.learning_gate.stats()["pending"]==0
    finally:r.close()
