"""Bounded exact numerical criterion, independent oracle and failure handling."""
from copy import deepcopy
from fractions import Fraction
import hashlib,random,os
from unittest.mock import patch
import pytest
from evaluation.plan_csv_demo import fixture,PREVIEW,CSV,CALLS,run
from evaluation.plan_observation_demo import CONFIRM,token
from runtime.plan_observation import CSV_KIND
from core.plan_observation import KEY

def test_csv_public_demo():
    result=run()
    assert result["passed"],[x for x in result["transcript"] if not x["passed"]]

@pytest.mark.parametrize("seed",range(6))
def test_csv_fresh_fraction_oracle(tmp_path,seed):
    r=fixture(tmp_path)
    rng=random.Random(seed);values=[(rng.randint(-500,500),rng.choice("xyz")) for _ in range(5+seed)]
    raw="مبلغ,دسته\n"+"".join(f"{v/10:.1f},{g}\n" for v,g in values)
    f=tmp_path/"sales.csv";f.write_text(raw,encoding="utf-8")
    def metric(xs):
        z=[Fraction(v,10) for v in xs]
        return {"count":len(z),"total":str(sum(z)),"mean":str(sum(z)/len(z)),"min":str(min(z)),"max":str(max(z))}
    try:
        before=r.goals.list()[0];gate=r.learning_gate.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            preview=r.handle(PREVIEW)
            assert not spy.called and r.goals.list()==[before]
            r.handle(CONFIRM+token(preview))
            assert [x.args[0] for x in spy.call_args_list]==list(CALLS)
            assert all(x.kwargs=={"scope":"sales.csv","column":"مبلغ","group":"دسته","bind_scope":True} for x in spy.call_args_list)
        receipt=r.cognitive_system.last_output["observation_receipt"]
        assert receipt["overall"]==metric([v for v,g in values])
        assert receipt["groups"]=={g:metric([v for v,h in values if h==g]) for g in set(g for v,g in values)}
        assert receipt["file_digest"]==hashlib.sha256(f.read_bytes()).hexdigest()
        assert receipt["completion_active"] and receipt["completion_mode"]=="exact_csv"
        parent,child=r.goals.list()
        assert child["kind"]==CSV_KIND and child["status"]=="completed"
        assert parent["parameters"]["reported"]==[] and parent["parameters"]["completion_order"]==["جستجوی فروش"]
        assert r.learning_gate.stats()==gate and r.effect_learning.stats()["xp"]==xp
        assert f.read_text(encoding="utf-8")==raw
    finally:r.close()

@pytest.mark.parametrize("damage",["digest","scope","group","change","deny"])
def test_csv_failure_preserves_parent(tmp_path,damage):
    r=fixture(tmp_path);f=tmp_path/"sales.csv";f.write_text(CSV,encoding="utf-8")
    try:
        before=r.goals.list()[0];a=r.handle(PREVIEW);real=r.registry.run
        def corrupt(name,**kwargs):
            out=real(name,**kwargs)
            if name=="scoped_csv_summary":
                if damage=="digest":out["observation"]["digest"]="f"*64
                if damage=="scope":out["scope"]="other.csv"
                if damage=="group":out["observation"]["group"]=""
            if name=="scoped_csv_rows" and damage=="change":f.write_text(CSV+"1,دفتر\n",encoding="utf-8")
            return out
        with patch.object(r.registry,"run",side_effect=corrupt) as spy,patch.object(r.policy,"allows",return_value=damage!="deny"):
            r.handle(CONFIRM+token(a))
            assert not spy.called if damage=="deny" else spy.called
        assert "observation_receipt" not in r.cognitive_system.last_output
        assert r.goals.list()[0]==before and r.goals.list()[1]["status"]=="interactive"
    finally:r.close()

def test_csv_hardlink_and_tampered_binding_no_read(tmp_path):
    r=fixture(tmp_path);f=tmp_path/"sales.csv";f.write_text(CSV,encoding="utf-8")
    try:
        alias=tmp_path/"alias.csv";os.link(f,alias)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "هویت فایل قابل تأیید نیست" in r.handle(PREVIEW.replace("sales.csv","alias.csv"))
            alias.unlink()
            a=r.handle(PREVIEW);r.dialogue.state.references[KEY]["binding"]["group"]=""
            assert "تغییر کرده" in r.handle(CONFIRM+token(a))
            assert not spy.called and len(r.goals.list())==1
    finally:r.close()

def test_csv_corrupt_historical_receipt_fails_closed(tmp_path):
    r=fixture(tmp_path);(tmp_path/"sales.csv").write_text(CSV,encoding="utf-8")
    try:
        r.handle(CONFIRM+token(r.handle(PREVIEW)));saved=r.goals.list()
        bad=deepcopy(saved);bad[1]["parameters"]["completion"]["overall"]["total"]="99";r.goals._save(bad)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "قابل تأیید نیست" in r.handle("وضعیت مشاهده ۲")
            assert "قابل تأیید نیست" in r.handle("وضعیت برنامه ۱")
            assert not spy.called
        r.goals._save(saved)
        assert "جمع: 38" in r.handle("وضعیت مشاهده ۲")
    finally:r.close()

from evaluation.plan_mixed_chain_demo import PREVIEW as MIXED,CONFIRM as CHAIN,token as chain_token,run as mixed_run
from core.plan_chain import KEY as CHAIN_KEY

def test_mixed_chain_public_demo():
    result=mixed_run()
    assert result["passed"],[x for x in result["transcript"] if not x["passed"]]

@pytest.mark.parametrize("numeric_first",[True,False])
def test_mixed_chain_exact_receipts(tmp_path,numeric_first):
    r=fixture(tmp_path);f=tmp_path/"costs.csv";f.write_text(CSV,encoding="utf-8")
    mixed=MIXED if not numeric_first else MIXED.replace("جستجوی واژه های فروش در فایل sales.txt","تحلیل فایل costs.csv ستون مبلغ، بدون گروه بندی").replace("تحلیل فایل costs.csv ستون مبلغ، گروه بندی ستون دسته","جستجوی واژه های فروش در فایل sales.txt")
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            a=r.handle(mixed)
            assert not spy.called
            assert "هر دو قدم مجاز با رسید مستقل تکمیل شدند" in r.handle(CHAIN+chain_token(a))
        text=["scoped_text_lines","scoped_text_evidence","scoped_text_evidence"]
        calls=[x.args[0] for x in spy.call_args_list]
        assert calls==(list(CALLS)+text if numeric_first else text+list(CALLS))
        receipts=r.cognitive_system.last_output["chain_receipts"]
        num=receipts[0 if numeric_first else 1]
        assert num["overall"]=={"count":4,"total":"38","mean":"19/2","min":"-2","max":"20"}
        assert bool(num["groups"]) is not numeric_first
        assert r.goals.list()[0]["parameters"]["completion_order"]==["جستجوی فروش","جستجوی هزینه"]
    finally:r.close()

def test_mixed_chain_tamper_no_reads(tmp_path):
    r=fixture(tmp_path);(tmp_path/"costs.csv").write_text(CSV,encoding="utf-8")
    try:
        a=r.handle(MIXED);r.dialogue.state.references[CHAIN_KEY]["binding"]["steps"][1]["group"]=""
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "تغییر کرده" in r.handle(CHAIN+chain_token(a))
            assert not spy.called and len(r.goals.list())==1
    finally:r.close()

def test_mixed_chain_invalid_numeric_first_never_reads_second(tmp_path):
    r=fixture(tmp_path);(tmp_path/"costs.csv").write_text("مبلغ,دسته\nبد,کتاب\n",encoding="utf-8")
    mixed=MIXED.replace("جستجوی واژه های فروش در فایل sales.txt","تحلیل فایل costs.csv ستون مبلغ، بدون گروه بندی").replace("تحلیل فایل costs.csv ستون مبلغ، گروه بندی ستون دسته","جستجوی واژه های فروش در فایل sales.txt")
    try:
        before=r.goals.list()[0]
        a=r.handle(mixed)
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "زنجیره متوقف شد؛ 0 از ۲" in r.handle(CHAIN+chain_token(a))
            assert [x.args[0] for x in spy.call_args_list]==["scoped_csv_rows"]
        assert r.goals.list()[0]==before
        assert r.goals.list()[1]["status"]=="interactive"
    finally:r.close()
