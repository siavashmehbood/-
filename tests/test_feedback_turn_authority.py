from types import SimpleNamespace

import pytest

from core.cognitive_pipeline import CognitivePipeline
from core.cognitive_system import CognitiveSystem


@pytest.mark.parametrize("feedback,polarity,score", [
    ("اشتباه بود", "negative", .18),
    ("غلط بود", "negative", .18),
    ("درست بود", "positive", .92),
    ("عالی بود", "positive", .92),
    ("عالی بود ولی اشتباه بود", "negative", .18),
])
def test_feedback_cannot_verify_or_reward_previous_answer(feedback, polarity, score):
    effects, requests = [], []
    def evaluate(*args, **kwargs):
        effects.append((args, kwargs))
        return {"verified": args[4]["verified"], "xp_awarded": 0}
    def request(kind, payload, summary):
        requests.append((kind, payload))
        return {"proposal_id": "pending-test"}
    runtime = SimpleNamespace(
        effect_learning=SimpleNamespace(evaluate=evaluate),
        learning=object(),
        memory=SimpleNamespace(recent=lambda _: [
            ("user", "موضوع قبلی", "1"), ("assistant", "پاسخ قبلی", "2"),
            ("user", feedback, "3")]),
        learning_gate=SimpleNamespace(request=request),
        events=SimpleNamespace(emit=lambda *args: None),
    )
    trace = SimpleNamespace(answer_status="FEEDBACK", intent="general", cycle_id="current")
    result = CognitiveSystem._post_turn_learning(SimpleNamespace(runtime=runtime, pipeline=SimpleNamespace(last_feedback_target="موضوع قبلی")), feedback, "ack", trace)
    assert result["polarity"] == polarity
    assert len(effects) == len(requests) == 1
    assert effects[0][0][4] == {"verified": False, "score": 0.0, "effect_observed": False}
    assert effects[0][1]["allow_credit"] is False
    assert requests[0][0] == "learning.record_experience"
    assert requests[0][1]["goal"] == "موضوع قبلی"
    assert requests[0][1]["result"] == feedback
    assert requests[0][1]["score"] == score


def test_feedback_without_prior_turn_does_not_propose_learning():
    def forbidden(*args, **kwargs):
        raise AssertionError("no feedback target")
    runtime = SimpleNamespace(
        effect_learning=SimpleNamespace(evaluate=forbidden),
        learning=object(),
        memory=SimpleNamespace(recent=lambda _: [("user", "درست بود", "1")]),
        learning_gate=SimpleNamespace(request=forbidden),
        events=SimpleNamespace(emit=lambda *args: None),
    )
    trace = SimpleNamespace(answer_status="FEEDBACK", intent="general")
    result = CognitiveSystem._post_turn_learning(SimpleNamespace(runtime=runtime, pipeline=SimpleNamespace(last_feedback_target=None)), "درست بود", "ack", trace)
    assert result == {"action": "feedback_ignored", "reason": "no_previous_turn"}


def test_turn_ingress_clears_previous_semantic_and_cognitive_authority():
    engine = SimpleNamespace(last_semantic_trace={"old": True}, last_cognitive_trace={"old": True})
    pipeline = SimpleNamespace(
        engine=engine, runtime=SimpleNamespace(events=SimpleNamespace(begin_turn=lambda: None)),
        last_verification_evidence=[{"old": True}], last_semantic_turn=object(),
        last_cognitive_cycle=object(), last_feedback_target="old feedback")
    # Empty input short-circuits before NLU; it must not expose previous-turn authority.
    assert CognitivePipeline.run(pipeline, "").strip()
    assert pipeline.last_verification_evidence is None
    assert pipeline.last_semantic_turn is None
    assert pipeline.last_cognitive_cycle is None
    assert pipeline.last_feedback_target is None
    assert engine.last_semantic_trace == engine.last_cognitive_trace == {}


@pytest.mark.parametrize("feedback,expected_score", [("اشتباه بود", .18), ("درست بود", .92),
    ("این پاسخ درست بود.", .92), ("نه، این پاسخ اشتباه بود.", .18),
    ("عالی بود ولی اشتباه بود", .18),
])
def test_public_runtime_feedback_remains_pending_and_unverified(tmp_path, feedback, expected_score):
    import json
    from pathlib import Path
    from runtime.app import IranRuntime

    config = json.loads((Path(__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    config["language_engine"]["enabled"] = False
    (tmp_path / "config.json").write_text(json.dumps(config), encoding="utf-8")
    runtime = IranRuntime(tmp_path)
    try:
        runtime.internet_access.disable()
        runtime.handle("۲ + ۳")
        before = runtime.effect_learning.state["xp"]
        previous_topic = runtime.dialogue.state.current_topic
        answer = runtime.handle(feedback)
        assert "بازخورد" in answer, answer
        assert runtime.cognitive_system.last_trace.answer_status == "FEEDBACK"
        assert runtime.cognitive_system.pipeline.last_cognitive_cycle is None
        assert runtime.dialogue.state.current_topic == previous_topic
        rows = [r for r in runtime.learning_gate.history(1000)
                if r.get("kind") == "learning.record_experience"
                and r.get("payload", {}).get("action") == "explicit-feedback"]
        assert len(rows) == 1, rows
        assert rows[0]["status"] == "pending"
        assert rows[0]["payload"]["score"] == expected_score
        assert rows[0]["payload"]["goal"] == "۲ + ۳"
        assert runtime.effect_learning.state["xp"] == before
        # A second acknowledgement is not a new decision about the old answer.
        runtime.handle(feedback)
        after = [r for r in runtime.learning_gate.history(1000)
                 if r.get("kind") == "learning.record_experience"
                 and r.get("payload", {}).get("action") == "explicit-feedback"]
        assert len(after) == 1
    finally:
        runtime.close()


def test_feedback_acknowledgement_does_not_replace_topic_or_substantive_answer():
    from core.dialogue import ConversationState

    state = ConversationState()
    state.update("موضوع اصلی", "پاسخ اصلی", "DIRECT_FACT", {"intent": "question"}, .9)
    topic = state.current_topic
    last_answer = dict(state.references["last_non_style_answer"])
    state.update("اشتباه بود", "متوجه بازخوردت شدم", "FEEDBACK", {"intent": "question"}, .9)
    assert state.current_topic == topic
    assert state.references["last_non_style_answer"] == last_answer
    assert state.corrections == []
    assert state.last_answer_type == "FEEDBACK"
