"""A finite two-step consented plan chain with independent read receipts."""
from copy import deepcopy
from unittest.mock import patch

import pytest

from core.plan_chain import KEY
from core.plan_observation import KEY as SINGLE_KEY
from core.inspection_goal import InspectionIntent
from evaluation.plan_chain_demo import PREVIEW,CONFIRM,token,run
from evaluation.verified_task_completion_demo import fixture,FIRST,SECOND,SUFFIX,CALLS
from evaluation.plan_observation_demo import CONFIRM as SINGLE_CONFIRM,token as single_token
from evaluation.user_plan_demo import CONFIRM as PLAN_CONFIRM, token as plan_token
from runtime.app import IranRuntime
from runtime.document_progress import dispatch_document_progress
from runtime.verified_progress import effective,proof
from tests.test_compound_turn_grounding import make_runtime

SALES=[(c,"sales.txt","فروش") for c in CALLS]
COSTS=[(c,"costs.txt","هزینه") for c in CALLS]


def calls(spy):
    return [(c.args[0],c.kwargs.get("scope"),c.kwargs.get("query")) for c in spy.call_args_list]


def test_public_plan_chain_demo():
    result=run()
    assert result["passed"],[t for t in result["transcript"] if not t["passed"]]


def test_exact_two_reads_one_confirmation_restart_and_no_third(tmp_path):
    r=fixture(tmp_path)
    try:
        before=deepcopy(r.goals.list())
        gate=r.learning_gate.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            a=r.handle(PREVIEW)
            assert token(a)!="0"*32 and not spy.called and r.goals.list()==before
            scope=r.dialogue.state.references[KEY]
            assert len(scope["binding"]["steps"])==2
        r.close();r=IranRuntime(tmp_path);r.internet_access.disable()
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected computer action")):
            out=r.handle(CONFIRM+token(a))
            assert "هر دو قدم مجاز با رسید مستقل تکمیل شدند" in out
            assert calls(spy)==SALES+COSTS
            result=r.cognitive_system.last_output
            assert result["inspection_goal"]["verification"]=="PASS"
            rs=result["chain_receipts"]
            assert [receipt["task"] for receipt in rs]==["جستجوی فروش","جستجوی هزینه"]
            assert all(x["completion_active"] is True for x in rs)
            params=r.goals.list()[0]["parameters"]
            assert effective(params)==["جستجوی فروش","جستجوی هزینه"] and params["reported"]==[] and params["revision"]==2
            assert params["progress_proof"]==proof(params)
            assert params["receipt"]==before[0]["parameters"]["receipt"]
            assert len(r.goals.list())==3 and "نوشتن خلاصه" not in params["verified"]
            spy.reset_mock()
            assert "حداقل زمان 5 دقیقه" in r.handle("با یک نفر و پنج دقیقه باقی مونده چطور؟")
            assert "پیش‌نمایش فعال" in r.handle(CONFIRM+token(a))
            assert "هنوز تکمیل‌نشده" in r.handle(PREVIEW)
            assert not spy.called and len(r.goals.list())==3
        assert r.learning_gate.stats()==gate and r.effect_learning.stats()["xp"]==xp
    finally:r.close()


def test_second_changed_before_confirm_and_stale_progress_no_read(tmp_path):
    r=fixture(tmp_path)
    try:
        a=r.handle(PREVIEW);before=deepcopy(r.goals.list())
        (tmp_path/"costs.txt").write_text("هزینه تغییر یافته\n",encoding="utf-8")
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "هویت یکی از دو فایل تغییر کرده" in r.handle(CONFIRM+token(a))
            assert not spy.called and r.goals.list()==before
            a=r.handle(PREVIEW);pending=deepcopy(r.dialogue.state.references[KEY])
            r.handle("زمان باقی مانده کار در برنامه ۱ کار جستجوی فروش ۸ دقیقه")
            r.dialogue.state.references[KEY]=pending
            assert "برنامه، پیشرفت" in r.handle(CONFIRM+token(a))
            assert not spy.called and len(r.goals.list())==1
    finally:r.close()


def test_change_second_during_first_preserves_proof_and_resume(tmp_path):
    r=fixture(tmp_path)
    try:
        a=r.handle(PREVIEW);original=r.registry.run
        def changed(name,**kwargs):
            ret=original(name,**kwargs)
            if name=="scoped_text_lines" and kwargs["scope"]=="sales.txt":
                (tmp_path/"costs.txt").write_text("هزینه تازه\n",encoding="utf-8")
            return ret
        with patch.object(r.registry,"run",side_effect=changed) as spy:
            out=r.handle(CONFIRM+token(a))
            assert "زنجیره متوقف شد" in out and "1 رسید مستقل" in out and calls(spy)==SALES
            assert r.cognitive_system.last_output["inspection_goal"]["verification"]=="UNKNOWN"
            assert len(r.cognitive_system.last_output["chain_receipts"])==1
        assert effective(r.goals.list()[0]["parameters"])==["جستجوی فروش"]
        assert len(r.goals.list())==2
        r.close();r=IranRuntime(tmp_path);r.internet_access.disable()
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "پیش‌نمایش فعال" in r.handle(CONFIRM+token(a))
            assert not spy.called
            b=r.handle(SECOND+SUFFIX)
            assert "هنوز محتوای فایل خوانده نشده" in b and not spy.called
            assert "معیار صریح تکمیل همین کار" in r.handle(SINGLE_CONFIRM+single_token(b))
            assert calls(spy)==COSTS
        assert effective(r.goals.list()[0]["parameters"])==["جستجوی فروش","جستجوی هزینه"]
    finally:r.close()


@pytest.mark.parametrize("fail_scope",["sales.txt","costs.txt"])
def test_failed_stage_stops_and_single_resume(fail_scope,tmp_path):
    r=fixture(tmp_path)
    try:
        a=r.handle(PREVIEW);original=r.registry.run
        def wrong(name,**kwargs):
            ret=original(name,**kwargs)
            if name=="scoped_text_evidence" and kwargs["scope"]==fail_scope:
                ret["observation"]["digest"]="f"*64
            return ret
        with patch.object(r.registry,"run",side_effect=wrong) as spy:
            out=r.handle(CONFIRM+token(a))
            assert "زنجیره متوقف شد" in out and "تأیید نهایی نشد" in out
            count=0 if fail_scope=="sales.txt" else 1
            assert len(r.cognitive_system.last_output["chain_receipts"])==count
            assert calls(spy)==(SALES[:2] if count==0 else SALES+COSTS[:2])
        assert len(effective(r.goals.list()[0]["parameters"]))==count
        assert r.goals.list()[-1]["status"]=="interactive"
        if count:
            b=r.handle(SECOND+SUFFIX)
            assert "معیار صریح تکمیل همین کار" in r.handle(SINGLE_CONFIRM+single_token(b))
            assert effective(r.goals.list()[0]["parameters"])==["جستجوی فروش","جستجوی هزینه"]
    finally:r.close()


def test_unexpected_parent_delta_after_first_never_executes_second(tmp_path):
    r=fixture(tmp_path)
    try:
        from runtime import plan_chain
        a=r.handle(PREVIEW);real=plan_chain.execute_bound
        def altered(runtime,binding):
            outcome=real(runtime,binding)
            # Simulate a separate progress change between steps, even if a
            # future runtime ever allows it despite serialized turn ownership.
            if binding["task"]=="جستجوی فروش" and outcome[1]=="PASS":
                dispatch_document_progress(runtime,InspectionIntent("document_progress_estimate",goal_id=1,subject="نوشتن خلاصه",minutes=4))
            return outcome
        with patch.object(plan_chain,"execute_bound",side_effect=altered),patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            out=r.handle(CONFIRM+token(a))
            assert "تغییری غیر از تکمیل مجاز" in out or "زنجیره متوقف" in out
            assert calls(spy)==SALES
            assert r.cognitive_system.last_output["inspection_goal"]["verification"]=="UNKNOWN"
        assert effective(r.goals.list()[0]["parameters"])==["جستجوی فروش"]
        assert len(r.goals.list())==2
    finally:r.close()


@pytest.mark.parametrize("forgery",["no_commit","fake_count"])
def test_forged_executor_result_does_not_pass_or_launch_second(tmp_path,forgery):
    r=fixture(tmp_path)
    try:
        from runtime import plan_chain
        a=r.handle(PREVIEW);real=plan_chain.execute_bound
        def fake(runtime,binding):
            if forgery=="no_commit":
                return "جعل","PASS",{"completion_active":True,"completion_mode":"exact_search","task":binding["task"],
                    "plan_id":binding["plan_id"],"scope":binding["scope"],"query":binding["query"],
                    "plan_proof":binding["plan_proof"],"authorized_progress_proof":binding["progress_proof"],
                    "observation_id":99,"proof":"a"*64,"match_count":100},None
            answer,status,receipt,context=real(runtime,binding)
            return answer,status,{**receipt,"match_count":99},context
        with patch.object(plan_chain,"execute_bound",side_effect=fake),patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            out=r.handle(CONFIRM+token(a))
            assert "هیچ تکمیل موفقی برای این نوبت تأیید نمی‌کنم" in out and "99 سطر" not in out
            assert r.cognitive_system.last_output["chain_receipts"]==[]
            assert calls(spy)==([] if forgery=="no_commit" else SALES)
        assert len(r.goals.list())==(1 if forgery=="no_commit" else 2)
    finally:r.close()


@pytest.mark.parametrize("bad",["«{c}»","نه {c}","{c}؟","{c}\nسلام","{c}\u200b","{c}؛ ماشین حساب رو باز کن"])
def test_nonconsenting_chain_confirmation_expires(tmp_path,bad):
    r=fixture(tmp_path)
    try:
        c=CONFIRM+token(r.handle(PREVIEW))
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            r.handle(bad.format(c=c))
            assert KEY not in r.dialogue.state.references and len(r.goals.list())==1 and not spy.called
            assert "پیش‌نمایش فعال" in r.handle(c)
    finally:r.close()


def test_tampered_preview_and_single_consent_cannot_authorize_chain(tmp_path):
    r=fixture(tmp_path)
    try:
        a=r.handle(PREVIEW);pending=deepcopy(r.dialogue.state.references[KEY])
        r.dialogue.state.references[KEY]["binding"]["steps"][1]["query"]="موجودی"
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "تغییر کرده" in r.handle(CONFIRM+token(a))
            assert not spy.called
            b=r.handle(FIRST+SUFFIX)
            assert SINGLE_KEY in r.dialogue.state.references and KEY not in r.dialogue.state.references
            assert "پیش‌نمایش فعال" in r.handle(CONFIRM+single_token(b))
            a=r.handle(PREVIEW)
            assert "پیش‌نمایش فعال" in r.handle(SINGLE_CONFIRM+token(a))
            assert not spy.called and len(r.goals.list())==1
    finally:r.close()


def test_independent_tasks_same_file_explicit_order(tmp_path):
    (tmp_path/"same.txt").write_text("فروش کتاب\nهزینه دفتر\nفروش قلم\n",encoding="utf-8")
    r=make_runtime(tmp_path)
    try:
        q=("برنامه ریزی هدف گزارش روزانه با ۲ نفر و مهلت ۲۰ دقیقه: کار جستجوی فروش: ۱۰ دقیقه بدون پیشنیاز؛ "
           "کار جستجوی هزینه: ۸ دقیقه بدون پیشنیاز؛ کار نوشتن خلاصه: ۵ دقیقه بعد از جستجوی فروش، جستجوی هزینه")
        assert "برنامه کاربر 1" in r.handle(PLAN_CONFIRM+plan_token(r.handle(q)))
        parts=PREVIEW.replace("sales.txt","same.txt").replace("costs.txt","same.txt").split("؛")
        a=r.handle("؛".join([parts[0],parts[2],parts[1]]))
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            out=r.handle(CONFIRM+token(a))
            assert "هر دو قدم مجاز" in out
            assert calls(spy)==[(c,"same.txt","هزینه") for c in CALLS]+[(c,"same.txt","فروش") for c in CALLS]
        assert effective(r.goals.list()[0]["parameters"])==["جستجوی هزینه","جستجوی فروش"]
        assert len(r.goals.list())==3
    finally:r.close()


def test_generated_fresh_two_step_chains_and_independent_oracle(tmp_path):
    import random
    rng=random.Random(222)
    words=("کتاب","دفتر","قلم","موجودی","فروش")
    for i in range(6):
        root=tmp_path/str(i);root.mkdir()
        query1,query2=rng.sample(words,2)
        documents=[]
        for j,q in enumerate((query1,query2)):
            rows=[rng.sample(words,rng.randint(1,len(words))) for _ in range(rng.randint(1,15))]
            name=f"input-{j}.txt"
            (root/name).write_text("\n".join(" ".join(row) for row in rows)+"\n",encoding="utf-8")
            documents.append((name,q,sum(q in row for row in rows)))
        durations=[rng.randint(2,15) for _ in range(3)]
        r=make_runtime(root)
        try:
            plan=f"برنامه ریزی هدف تحلیل موجودی با ۱ نفر و مهلت {sum(durations)} دقیقه: کار استخراج شواهد: {durations[0]} دقیقه بدون پیشنیاز؛ کار بررسی شواهد: {durations[1]} دقیقه بعد از استخراج شواهد؛ کار ثبت جمع بندی: {durations[2]} دقیقه بعد از بررسی شواهد"
            assert "برنامه کاربر 1" in r.handle(PLAN_CONFIRM+plan_token(r.handle(plan)))
            q=(f"پیش نمایش زنجیره تکمیل برنامه ۱؛ کار استخراج شواهد: جستجوی واژه های {documents[0][1]} در فایل {documents[0][0]}؛ "
               f"کار بررسی شواهد: جستجوی واژه های {documents[1][1]} در فایل {documents[1][0]}")
            a=r.handle(q)
            assert "دقیقاً دو قدم" in a
            out=r.handle(CONFIRM+token(a))
            assert "هر دو قدم مجاز" in out
            rs=r.cognitive_system.last_output["chain_receipts"]
            assert [s["match_count"] for s in rs]==[d[2] for d in documents]
            assert [s["scope"] for s in rs]==[d[0] for d in documents]
            assert f"حداقل زمان {durations[2]} دقیقه" in r.handle(f"با یک نفر و {durations[2]} دقیقه باقی مونده چطور؟")
            assert len(r.goals.list())==3 and r.goals.list()[0]["parameters"]["reported"]==[]
        finally:r.close()


def test_reserve_both_receipt_slots_before_execution(tmp_path):
    r=fixture(tmp_path)
    try:
        for query in ("فروش","دفتر","کتاب","موجودی","کالا","آمار","قلم"):
            base=FIRST.replace("واژه های فروش","واژه های "+query)
            a=r.handle(base)
            assert "تطابق واژگانی تأییدشده" in r.handle(SINGLE_CONFIRM+single_token(a))
        assert len(r.goals.list())==8
        before=deepcopy(r.goals.list())
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            assert "ظرفیت کافی برای دو رسید تازه" in r.handle(PREVIEW)
            assert KEY not in r.dialogue.state.references and not spy.called and r.goals.list()==before
    finally:r.close()
