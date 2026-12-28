"""Actual gated knowledge acquisition -> new inference via public runtime."""
import json
from pathlib import Path

from learning.trusted_knowledge import TrustedKnowledgeBootstrap
from runtime.app import IranRuntime
from tests.chatgpt_test_helper import mark_chatgpt_correct


def make_runtime(root):
    config = json.loads((Path(__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    config["language_engine"]["enabled"] = False
    (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return IranRuntime(root)


def bundle_for(topic, claim, other=None):
    sources = [
        {"url": "https://one.example.org/docs", "text": claim, "title": topic, "confidence": .98},
        {"url": "https://two.example.net/docs", "text": other or claim, "title": topic, "confidence": .98},
    ]
    return TrustedKnowledgeBootstrap().build(topic, sources)


def queue(runtime, topic, claim):
    bundle = bundle_for(topic, claim)
    assert bundle["status"] == "ready_for_review"
    return runtime.queue_learning_candidate("trusted_knowledge.bootstrap", bundle)["proposal_id"]


def approve(runtime, cid):
    mark_chatgpt_correct(runtime, cid, "fixture: independently corroborated")
    result = runtime.approve_learning(cid, human_confirmed=True, source="test_human")
    assert result["ok"], result
    return result["proposal"]["proposal_id"]


def ask(person, category="تارا"):
    return f"با دانش تأییدشده، اگر {person} یک نوا است، آیا {person} یک {category} است؟"


def test_categorical_sources_do_not_confuse_inverse_or_negated_claims():
    assert bundle_for("نوا", "هر نوا یک رانا است.")["status"] == "ready_for_review"
    inverse = bundle_for("نوا", "هر نوا یک رانا است.", "هر رانا یک نوا است.")
    assert inverse["status"] == "needs_review"
    assert not inverse["agreements"]
    negative = bundle_for("نوا", "هر نوا یک رانا است.", "هر نوا یک رانا نیست.")
    assert negative["status"] == "needs_review"
    assert not negative["agreements"]


def test_transfer_only_after_both_approvals_and_reuses_new_entities_offline(tmp_path):
    r = make_runtime(tmp_path)
    q = ask("آوا")
    try:
        baseline = r.handle(q)
        assert baseline.startswith("UNKNOWN:")
        first = queue(r, "نوا", "هر نوا یک رانا است.")
        second = queue(r, "رانا", "هر رانا یک تارا است.")
        assert r.handle(q).startswith("UNKNOWN:")
        mark_chatgpt_correct(r, first, "fixture accepted")
        mark_chatgpt_correct(r, second, "fixture accepted")
        # Reviewer alone is not approval.
        assert r.handle(q).startswith("UNKNOWN:")
        assert not r.approve_learning(first, human_confirmed=False)["ok"]
        a = r.approve_learning(first, human_confirmed=True, source="test_human")
        assert a["ok"]
        assert r.handle(q).startswith("UNKNOWN:")  # second implication unavailable
        b = r.approve_learning(second, human_confirmed=True, source="test_human")
        assert b["ok"]
        r.internet_access.disable()
        result = r.handle(q)
        assert r.handle("اگر نوید یک نوا است، آیا نوید یک تارا است؟").startswith("بله")
        assert result.startswith("بله") and "آوا یک تارا است" in result
        assert "هر نوا یک رانا است" in result and "هر رانا یک تارا است" in result
        assert r.dialogue.last_trace.reasoning_status == "LEARNED_PREMISE_ENTAILED"
        assert {x for x in r.dialogue.last_trace.sources if x.startswith("approved_rule:")} == {
            "approved_rule:" + a["proposal"]["proposal_id"], "approved_rule:" + b["proposal"]["proposal_id"]}
        # No false mastery XP merely for quoting a proof.
        assert r.effect_learning.stats()["xp"] == 0
        assert r.handle("با دانش تأییدشده، آیا آوا یک تارا است؟").startswith("UNKNOWN:")
    finally:
        r.close()
    r = IranRuntime(tmp_path)
    try:
        # New individuals were never in either source or approved lesson.
        for i in range(30):
            person = f"شخص{i}"
            answer = r.handle(ask(person))
            assert answer.startswith("بله") and f"{person} یک تارا است" in answer, answer
            assert r.dialogue.last_trace.reasoning_status == "LEARNED_PREMISE_ENTAILED"
        assert r.handle("با دانش تأییدشده، اگر نوید یک تارا است، آیا نوید یک نوا است؟").startswith("UNKNOWN:")
        assert r.handle("طبق دانش تاییدشده، اگر میلو یک نوا است، آیا میلو یک تارا نیست؟").startswith("خیر")
        assert r.effect_learning.stats()["xp"] == 0
    finally:
        r.close()


def test_approved_proof_conflict_and_not_user_history(tmp_path):
    r = make_runtime(tmp_path)
    try:
        approve(r, queue(r, "نوا", "هر نوا یک رانا است."))
        # Raw conversation does not become a trusted implication.
        r.handle("هر رانا یک تارا است.")
        assert r.handle(ask("آوا")).startswith("UNKNOWN:")
        approve(r, queue(r, "رانا", "هر رانا یک تارا است."))
        assert r.handle(ask("آوا")).startswith("بله")
        approve(r, queue(r, "رانا", "هیچ رانا یک تارا نیست."))
        assert "متناقض" in r.handle(ask("آوا"))
        assert r.dialogue.last_trace.reasoning_status == "LEARNED_PREMISE_CONFLICT"
        assert r.effect_learning.stats()["xp"] == 0
    finally:
        r.close()


def test_manipulated_bundle_claim_is_not_in_approved_gate_payload(tmp_path):
    r = make_runtime(tmp_path)
    try:
        approve(r, queue(r, "نوا", "هر نوا یک رانا است."))
        rows = json.loads(r.trusted_knowledge_path.read_text())
        rows[0]["agreements"].append({"claim": "هر رانا یک تارا است."})
        r.trusted_knowledge_path.write_text(json.dumps(rows, ensure_ascii=False))
        assert r.handle(ask("آوا")).startswith("UNKNOWN:")
    finally:
        r.close()



def test_legacy_overlap_approval_cannot_be_used_as_categorical_proof(tmp_path):
    r = make_runtime(tmp_path)
    try:
        # Simulate the old bootstrap's word-overlap agreement. Even if an
        # old reviewed bundle exists, inverse source claims cannot prove it.
        old = bundle_for("نوا", "هر نوا یک رانا است.")
        old["sources"][1]["claims"] = ["هر رانا یک نوا است."]
        old["sources"][1]["text"] = "هر رانا یک نوا است."
        cid = r.queue_learning_candidate("trusted_knowledge.bootstrap", old)["proposal_id"]
        approve(r, cid)
        assert r.handle(ask("آوا", "رانا")).startswith("UNKNOWN:")
    finally:
        r.close()


def test_gate_flag_without_reviewer_and_human_record_is_not_sufficient(tmp_path):
    r = make_runtime(tmp_path)
    try:
        # Fault injection in a private test runtime, not production data.
        old = bundle_for("نوا", "هر نوا یک رانا است.")
        proposal = r.learning_gate.request("trusted_knowledge.bootstrap", old)
        with r.learning_gate.bypass():
            r._apply_trusted_knowledge(proposal)
        r.learning_gate.decide(proposal["proposal_id"], "approved")
        assert r.handle(ask("آوا", "رانا")).startswith("UNKNOWN:")
    finally:
        r.close()
