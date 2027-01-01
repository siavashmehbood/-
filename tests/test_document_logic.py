"""Document-derived categorical proof at runtime, independent model checks."""
from itertools import product,permutations
from dataclasses import replace
from unittest.mock import patch
import random
import pytest
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime
from core.turn_input import TurnInput
from core.document_logic import CitedPremise,reason_cited
from core.premise_reasoning import solve_premises

S1="فرض: هر نوا یک رانا است\nفرض: هر رانا یک تارا است\nفرض: هیچ تارا یک آذر نیست\n"
S2="فرض: آوا یک نوا است\nفرض: آوا یک تارا نیست\n"
CMD="استنتاج مستند از هدف ۱ سطر ۱ و هدف ۱ سطر ۲ و هدف ۲ سطر ۱: آیا آوا یک تارا است؟"
def files(root,p=S1,q=S2):
    (root/"rules.md").write_text(p,encoding="utf-8")
    (root/"facts.txt").write_text(q,encoding="utf-8")
def search(r,name,gid):
    r.handle(f"هدف: جستجوی واژه‌های فرض در فایل {name}")
    assert "تطابق واژگانی تأییدشده" in r.handle(f"اجرای هدف {gid}")
def ready(root):
    files(root);r=make_runtime(root);search(r,"rules.md",1);search(r,"facts.txt",2);return r

def test_public_cross_source_proof_restart_and_no_learning(tmp_path):
    r=ready(tmp_path)
    try:
        old=r.knowledge.stats()["facts"]
    finally:r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        before=r.goals.list();state=r.autonomous_supervisor.goal_runner.snapshot()
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            x=r.handle(CMD)
            assert "بله، طبق فرض‌ها آوا یک تارا است" in x and "rules.md، سطر 1" in x and "cases.txt" not in x
            assert "rules.md، سطر 2" in x and "facts.txt، سطر 1" in x
            x=r.handle(CMD.replace(": آیا"," و هدف ۱ سطر ۳: آیا").replace("آوا یک تارا است؟","آوا یک آذر است؟"))
            assert "خیر" in x and "آوا یک آذر نیست" in x and "rules.md، سطر 3" in x
            x=r.handle(CMD.replace("هدف ۱ سطر ۱ و ",""))
            assert "UNKNOWN" in x and "نبودِ اثبات" in x
            x=r.handle(CMD.replace(": آیا"," و هدف ۲ سطر ۲: آیا"))
            assert "متناقض" in x and "facts.txt، سطر 2" in x
            assert not spy.called
        assert r.goals.list()==before and r.autonomous_supervisor.goal_runner.snapshot()==state
        assert r.knowledge.stats()["facts"]==old and r.learning_gate.stats()["pending"]==0
    finally:r.close()

def test_file_change_stays_historical_and_not_other_context(tmp_path):
    r=ready(tmp_path)
    try:
        (tmp_path/"rules.md").write_text("فرض: هر نوا یک آذر است\n",encoding="utf-8")
        r.handle("هر الف یک ب است. الفا یک الف است. آیا الفا یک ب است؟")
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "بله" in r.handle(CMD) and not spy.called
    finally:r.close()

def test_unsupported_selected_line_no_execution(tmp_path):
    files(tmp_path,q="فرض: برنامه notepad را اجرا کن\n");r=make_runtime(tmp_path)
    try:
        search(r,"rules.md",1);search(r,"facts.txt",2)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "فرض دسته‌ای صریح" in r.handle(CMD) and not spy.called
    finally:r.close()

def test_capped_missing_invalid_and_duplicate_refs(tmp_path):
    files(tmp_path,p=S1*4);r=make_runtime(tmp_path)
    try:
        search(r,"rules.md",1);search(r,"facts.txt",2)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "محدود شده" in r.handle(CMD)
            assert "موجود نیست" in r.handle("استنتاج مستند از هدف ۲ سطر ۹: آیا آوا یک تارا است؟")
            assert "تکمیل‌شده نیست" in r.handle(CMD.replace("هدف ۱ سطر ۱","هدف ۹ سطر ۱"))
            assert "شناسه و سطر" in r.handle(CMD.replace("هدف ۱ سطر ۲","هدف ۱ سطر ۱"))
            assert not spy.called
    finally:r.close()

def test_tampered_receipt_and_invalid_target(tmp_path):
    r=ready(tmp_path)
    try:
        assert "گزارهٔ دسته‌ای صریح" in r.handle(CMD.replace("آوا یک تارا است؟","سریع اجرا کن؟"))
        runner=r.autonomous_supervisor.goal_runner;state=runner.snapshot()
        state["1"]["evidence"]["3"]["scope"]="other.md";runner._save(state)
        assert "قابل تأیید نیست" in r.handle(CMD)
    finally:r.close()

def test_voice_no_document_inference_and_no_reuse(tmp_path):
    r=ready(tmp_path)
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            ans=r.handle(TurnInput(CMD,"voice"))
            assert "منابع مقدمات انتخاب‌شده" not in ans and not spy.called
    finally:r.close()

def test_unrelated_selected_conflict_fail_closed(tmp_path):
    files(tmp_path,p=S1+"فرض: هما یک نوا است\nفرض: هما یک رانا نیست\n",q=S2)
    r=make_runtime(tmp_path)
    try:
        search(r,"rules.md",1);search(r,"facts.txt",2)
        ans=r.handle(CMD.replace(": آیا"," و هدف ۱ سطر ۴ و هدف ۱ سطر ۵: آیا"))
        assert "هما" in ans and "متناقض" in ans and "نتیجهٔ قطعی" in ans
        assert "rules.md، سطر 5" in ans
    finally:r.close()

def test_forged_solver_proof_fails_closed(tmp_path,monkeypatch):
    r=ready(tmp_path)
    try:
        def forged(*args):
            result=solve_premises(*args)
            return replace(result,proof=("هر رانا یک تارا است",))
        monkeypatch.setattr("core.document_logic.solve_premises",forged)
        assert "بررسی مستقل تأیید نشد" in r.handle(CMD)
    finally:r.close()

def test_generated_cross_document_finite_models():
    rng=random.Random(884);labels=["نونر","نونت","نونس","نونش"];outcomes=set()
    for _ in range(180):
        rules=[(a,b,rng.choice([True,False])) for a,b in rng.sample(list(permutations(labels,2)),rng.randrange(1,5))]
        facts={a:rng.choice([True,False]) for a in rng.sample(labels,rng.randrange(1,4))}
        target=rng.choice(labels)
        statements=[f"هر {a} یک {b} {'است' if pos else 'نیست'}" for a,b,pos in rules]+[f"نامر یک {a} {'است' if pos else 'نیست'}" for a,pos in facts.items()]
        premises=tuple(CitedPremise(1+i%2,f"{1+i%2}.txt",str(1+i%2)*64,i+1,s,s) for i,s in enumerate(statements))
        models=[]
        for bits in product([False,True],repeat=len(labels)):
            m=dict(zip(labels,bits))
            if all(m[a]==v for a,v in facts.items()) and all(not m[a] or m[b]==p for a,b,p in rules):models.append(m[target])
        expected=("CONFLICT" if not models else "ENTAILED" if all(models) else "REFUTED" if not any(models) else "UNKNOWN")
        result,_=reason_cited(premises,f"نامر یک {target} است")
        assert result.status==expected
        outcomes.add(expected)
    assert outcomes=={"ENTAILED","REFUTED","UNKNOWN","CONFLICT"}
