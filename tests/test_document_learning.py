"""Private document candidates, durable gates, and simulated review transfer."""
import json
from unittest.mock import patch
from tests.test_document_logic import ready, files, search
from tests.test_compound_turn_grounding import make_runtime
from tests.chatgpt_test_helper import mark_chatgpt_correct
from core.turn_input import TurnInput
from runtime.app import IranRuntime
from runtime.document_learning import KIND
from persistence import load_critical_json,atomic_write_json
from integrations import iran_learning_review_mcp as mcp

SELECT = "پیشنهاد یادگیری از هدف ۱ سطر "
QUERY = "استنتاج از فرض‌های مستند تأییدشده: اگر {name} یک نوا است، آیا {name} یک {target} است؟"

def ask(r, name="آوا", target="تارا"):
    return r.handle(QUERY.format(name=name,target=target))

def rows(r):
    return [row for row in load_critical_json(r._chatgpt_review_path(),[]) if row.get("kind")==KIND and row.get("source")=="learning_candidate"]

def select(r,i):
    assert "هنوز یادگرفته نشده" in r.handle(SELECT+str(i))
    return rows(r)[-1]["proposal_id"]

def approve_fixture(r,cid):
    # Simulate an independently accepted review only in test data. Production
    # cannot use an online reviewer for these local-only candidates.
    mark_chatgpt_correct(r,cid,"fixture reviewer; conditional scope only")
    res=r.approve_learning(cid,human_confirmed=True,source="test_human")
    assert res["ok"],res
    return res["proposal"]["proposal_id"]


def test_selection_preview_dedup_restart_and_no_auto_learning(tmp_path):
    r=ready(tmp_path)
    try:
        assert "UNKNOWN" in ask(r)
        assert rows(r)==[]
        before=r.learning_gate.stats()
        with patch.object(r.registry,"run",wraps=r.registry.run) as read:
            ans=r.handle(SELECT+"۱")
            assert all(x in ans for x in ("پیشنهاد","هر نوا یک رانا است","rules.md، سطر 1","هنوز یادگرفته نشده","ارسال به ناظر خارجی مجاز نیست"))
            assert r.handle(SELECT+"۱")==ans
            assert not read.called
        row=rows(r)[0];p=row["payload"]
        assert row["review_status"]=="not_reviewed" and row["status"]=="pending" and p["local_only"] is True
        assert p["goal_id"]==1 and p["line"]==1 and len(p["digest"])==64 and p["text"].startswith("فرض:")
        assert r.learning_gate.stats()==before and len(rows(r))==1
        # Different query, identical document bytes/selected line.
        assert "هدف 3" in r.handle("هدف: جستجوی واژه‌های نوا در فایل rules.md")
        r.handle("اجرای هدف ۳")
        assert row["proposal_id"] in r.handle("پیشنهاد یادگیری از هدف ۳ سطر ۱")
        assert len(rows(r))==1
        assert not r.approve_learning(row["proposal_id"],human_confirmed=True)["ok"]
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        assert len(rows(r))==1 and "UNKNOWN" in ask(r)
        assert row["proposal_id"] in r.handle(SELECT+"۱")
    finally:r.close()


def test_private_candidate_never_reaches_network_or_mcp(tmp_path,monkeypatch):
    r=ready(tmp_path)
    try:
        cid=select(r,1)
        r.internet_access.enable()
        with patch.object(r.chatgpt_review_worker,"transport",side_effect=AssertionError("network forbidden")) as send:
            res=r.process_one_chatgpt_learning_review(cid)
            assert res["reason"]=="no_candidate" and not send.called
        assert r.reviewer_manager.review(rows(r)[0])["reason"]=="local_review_only"
        monkeypatch.setattr(mcp,"REVIEWS",r._chatgpt_review_path())
        assert mcp._handle({"id":1,"method":"tools/call","params":{"name":"learning_review_decide","arguments":{"proposal_id":cid,"learn":True,"reason":"external"}}})["error"]["message"]=="local_review_only"
        # Fault injection: a Gate-shadow local candidate still can't be exported.
        local=rows(r)[0];local["source"]="learning_gate";atomic_write_json(r._chatgpt_review_path(),[local])
        result=mcp._handle({"id":2,"method":"tools/call","params":{"name":"learning_review_pending","arguments":{}}})
        assert json.loads(result["result"]["content"][0]["text"])==[]
    finally:r.close()


def test_explicit_conditional_transfer_after_double_approval_fixture(tmp_path):
    r=ready(tmp_path)
    try:
        r.internet_access.disable()
        a=select(r,1);b=select(r,2);select(r,3)
        assert "UNKNOWN" in ask(r)
        mark_chatgpt_correct(r,a,"fixture only")
        assert "UNKNOWN" in ask(r) and not r.approve_learning(a,human_confirmed=False)["ok"]
        x=r.approve_learning(a,human_confirmed=True,source="test_human")
        assert x["ok"] and "UNKNOWN" in ask(r)
        pid1=x["proposal"]["proposal_id"];pid2=approve_fixture(r,b)
        assert "بله" in ask(r)
        assert "UNKNOWN" in r.handle("با دانش تأییدشده، اگر آوا یک نوا است، آیا آوا یک تارا است؟")
        pid3=approve_fixture(r,rows(r)[2]["proposal_id"])
        assert r.effect_learning.stats()["xp"]==0
    finally:r.close()
    # No new observations even if the actual source changed.
    (tmp_path/"rules.md").write_text("محتوا تغییر کرد",encoding="utf-8")
    r=IranRuntime(tmp_path)
    try:
        with patch.object(r.registry,"run",wraps=r.registry.run) as read:
            for n in range(24):
                ans=ask(r,f"ناشناخته{n}")
                assert all(v in ans for v in ("بله", f"ناشناخته{n} یک تارا است",pid1,pid2,"rules.md، سطر 1","rules.md، سطر 2","حقیقت بیرونی تأیید نشده"))
            assert "خیر" in ask(r,"بهار","آذر") and pid3 in ask(r,"بهار","آذر")
            assert "UNKNOWN" in r.handle(QUERY.format(name="آرش",target="نوا").replace("یک نوا است،","یک تارا است،"))
            assert not read.called
        assert r.effect_learning.stats()["xp"]==0
    finally:r.close()


def test_reject_unusable_or_corrupted_source_and_voice(tmp_path):
    files(tmp_path,p="فرض: هر نوا یک رانا است\nفرض: برنامه را اجرا کن\n")
    r=make_runtime(tmp_path)
    try:
        search(r,"rules.md",1);search(r,"facts.txt",2)
        assert "موجود نیست" in r.handle(SELECT+"۹")
        assert "فرض دسته‌ای صریح" in r.handle(SELECT+"۲")
        assert "قاعدهٔ کلی" in r.handle("پیشنهاد یادگیری از هدف ۲ سطر ۱")
        assert "تکمیل‌شده نیست" in r.handle("پیشنهاد یادگیری از هدف ۹ سطر ۱")
        r.handle(TurnInput(SELECT+"۱","voice"))
        assert not rows(r)
        runner=r.autonomous_supervisor.goal_runner;state=runner.snapshot()
        state["1"]["evidence"]["3"]["scope"]="wrong.md";runner._save(state)
        assert "قابل تأیید نیست" in r.handle(SELECT+"۱") and not rows(r)
    finally:r.close()


def test_forged_candidate_payload_cannot_be_approved(tmp_path):
    r=ready(tmp_path)
    try:
        cid=select(r,1);mark_chatgpt_correct(r,cid,"fixture")
        items=load_critical_json(r._chatgpt_review_path(),[])
        target=next(x for x in items if x["proposal_id"]==cid)
        target["payload"]["statement"]="هر نوا یک تارا است"
        atomic_write_json(r._chatgpt_review_path(),items)
        assert r.approve_learning(cid,human_confirmed=True)["reason"]=="document_provenance_invalid"
        assert "UNKNOWN" in ask(r) and not r.learning_gate.stats()["approved"]
    finally:r.close()


def test_gate_flag_and_mutated_review_not_proof(tmp_path):
    r=ready(tmp_path)
    try:
        cid=select(r,1);row=rows(r)[0]
        gate=r.learning_gate.request(KIND,row["payload"])
        r.learning_gate.decide(gate["proposal_id"],"approved")
        assert "UNKNOWN" in ask(r,target="رانا")
        # Direct forged approved Gate must not change trust until actual human
        # approval flow. A mismatched review cannot prove anything.
        items=load_critical_json(r._chatgpt_review_path(),[])
        row=next(x for x in items if x["proposal_id"]==cid)
        row.update(status="approved",human_decision="approved",review_status="reviewed",chatgpt_decision="learn",gate_proposal_id=gate["proposal_id"])
        row["payload"]["digest"]="0"*64
        atomic_write_json(r._chatgpt_review_path(),items)
        assert "معتبر نیست" in ask(r,target="رانا")
    finally:r.close()


def test_capped_snapshot_no_candidate(tmp_path):
    files(tmp_path,p="فرض: هر نوا یک رانا است\n"*9)
    r=make_runtime(tmp_path)
    try:
        search(r,"rules.md",1)
        assert "محدود شده" in r.handle(SELECT+"۱")
        assert not rows(r)
    finally:r.close()


def test_reviewed_candidate_human_rejection_remains_terminal(tmp_path):
    r=ready(tmp_path)
    try:
        cid=select(r,1);mark_chatgpt_correct(r,cid,"fixture")
        assert r.reject_learning(cid)["ok"]
        assert "رد شده" in r.handle(SELECT+"۱")
        assert len(rows(r))==1 and "UNKNOWN" in ask(r,target="رانا")
    finally:r.close()


def test_local_status_and_cancellation_do_not_create_or_export_candidate(tmp_path):
    r=ready(tmp_path)
    try:
        assert "ثبت نشده" in r.handle("وضعیت "+SELECT+"۱")
        assert "ثبت نشده" in r.handle("لغو "+SELECT+"۱")
        assert not rows(r)
        cid=select(r,1)
        status=r.chatgpt_review_status()
        assert status["local_only_pending"]==1 and status["pending"]==0
        assert cid in r.handle("وضعیت "+SELECT+"۱")
        assert "رد شده" in r.handle("لغو "+SELECT+"۱")
        assert "رد شده" in r.handle(SELECT+"۱")
        assert len(rows(r))==1 and r.chatgpt_review_status()["local_only_pending"]==0
    finally:r.close()


def test_approved_conflicting_local_rules_are_not_silently_selected(tmp_path):
    files(tmp_path,p="فرض: هر نوا یک رانا است\nفرض: هیچ نوا یک رانا نیست\n")
    r=make_runtime(tmp_path)
    try:
        search(r,"rules.md",1)
        approve_fixture(r,select(r,1))
        approve_fixture(r,select(r,2))
        text=QUERY.format(name="رها",target="رانا").replace("تأییدشده","تایید شده")
        ans=r.handle(text)
        assert "متناقض" in ans and "rules.md، سطر 1" in ans and "rules.md، سطر 2" in ans
    finally:r.close()


def test_same_candidate_id_with_substituted_receipt_fails_closed(tmp_path):
    r=ready(tmp_path)
    try:
        cid=select(r,1)
        items=load_critical_json(r._chatgpt_review_path(),[])
        row=next(x for x in items if x["proposal_id"]==cid)
        # A different, otherwise valid, observed line is still not this ID.
        from runtime.document_learning import source_payload
        row["payload"]=source_payload(r,1,2)
        atomic_write_json(r._chatgpt_review_path(),items)
        assert "معتبر نیست" in r.handle(SELECT+"۱")
        assert "معتبر نیست" in r.handle(SELECT+"۲")
    finally:r.close()
