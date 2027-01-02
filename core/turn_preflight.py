"""A request-local snapshot of existing recognizers, not another decision owner.

CognitiveSystem constructs the packet; the canonical pipeline consumes the same
candidate and clause plan instead of running recognizers a second time.
No packet is persisted, no tools or memory writes run here.
"""
from dataclasses import dataclass, replace
from copy import deepcopy
from typing import TYPE_CHECKING

from core.persian_text import normalize_prose
from core.compound_turn import CompoundPlan, SocialPreamble, split_social_preamble
from core.turn_input import TurnInput
from core.question_form import QuestionForm, recognize_question
from core.read_intent import ReadIntent, classify_read
from core.calculation_intent import CalculationIntent, classify_calculation

if TYPE_CHECKING:
    from core.practical_support import Reply
    from core.sequence_tutoring import TutorReply
    from core.quantity_reasoning import QuantityResult
    from learning.intent import LearningIntent
    from core.tool_router import ActionIntent

from core.practical_support import KEY as STUDY_KEY
from core.sequence_tutoring import KEY as TUTOR_KEY
from core.statistics_reasoning import KEY as STATS_KEY
from core.algebra_reasoning import KEY as ALGEBRA_KEY
from core.probability_reasoning import KEY as PROBABILITY_KEY

from core.decision_revision import KEY as DECISION_KEY, ACADEMIC_PREVIEW_KEY
from core.progress_followup import KEY as PROGRESS_KEY

from core.report_export import KEY as EXPORT_KEY

from core.user_plan import KEY as USER_PLAN_KEY

from core.user_plan_draft import KEY as DRAFT_KEY

from core.plan_observation import KEY as OBSERVATION_KEY

from core.plan_chain import KEY as CHAIN_KEY

SCOPE_KEYS = (CHAIN_KEY, OBSERVATION_KEY, DRAFT_KEY, USER_PLAN_KEY, EXPORT_KEY, DECISION_KEY, ACADEMIC_PREVIEW_KEY, PROGRESS_KEY, STUDY_KEY, TUTOR_KEY, STATS_KEY, ALGEBRA_KEY, PROBABILITY_KEY, "quantity_context", "premise_context",
              "constraint_schedule", "active_owned_property_entity")


@dataclass(frozen=True)
class TurnPreflight:
    raw_text: str
    text: str
    turn: int
    state_id: int
    scope_stamp: tuple
    compound: CompoundPlan | None = None
    support: "Reply | None" = None
    tutorial: "TutorReply | None" = None
    quantity: "QuantityResult | None" = None
    owned_property: tuple | None = None
    schedule: bool = False
    learning: "LearningIntent | None" = None
    action: "ActionIntent | None" = None
    request: TurnInput | None = None
    question: QuestionForm | None = None
    read: ReadIntent | None = None
    calculation: CalculationIntent | None = None
    preamble: SocialPreamble | None = None
    inspection: object | None = None
    decision_patch: object | None = None
    progress_followup: object | None = None
    statistics: object | None = None
    algebra: object | None = None
    probability: object | None = None

    @property
    def routes_to_conversation(self):
        return (self.support is not None or self.tutorial is not None or self.statistics is not None or self.algebra is not None or self.probability is not None
                or self.compound is not None or self.quantity is not None
                or self.owned_property is not None or self.schedule
                or (self.read is not None and self.read.kind in {"request","clarify"})
                or (self.learning is not None and self.learning.kind in {"user_study", "mention"}))

    def matches(self, text, state):
        return (self.raw_text == TurnInput.coerce(text).text
                and (not isinstance(text, TurnInput) or self.request == text)
                and self.turn == state.turns
                and self.state_id == id(state) and self.scope_stamp == _scope_stamp(state))


def _scope_stamp(state):
    return tuple((key, repr(state.references.get(key))) for key in SCOPE_KEYS)


def prepare_turn(pipeline, text):
    """Evaluate each full-turn recognizer once, with one scope snapshot.

    Compound subquestion reasoning is intentionally separate: each independent
    clause may still need a local parse/solver. The selected full-turn results
    retain their existing answer/verification authority in the pipeline.
    """
    from core.compound_turn import analyze_compound
    from core.practical_support import respond as support_reply
    from core.sequence_tutoring import respond as tutor_reply
    from core.constraint_planning import recognizes
    state = pipeline.engine.state
    request = TurnInput.coerce(text)
    raw = request.text
    normalized = normalize_prose(raw)
    refs = {key: deepcopy(state.references.get(key)) for key in SCOPE_KEYS}
    identity = (raw, normalized, state.turns, id(state), _scope_stamp(state))
    # Compound splitting must see newlines and quote boundaries before clean()
    # collapses whitespace. The answer analyzer shares this exact plan.
    from core.tool_router import classify_action
    action = classify_action(raw)
    calculation = classify_calculation(raw)
    question = recognize_question(raw, calculation=calculation)
    read = classify_read(raw)
    from core.inspection_goal import classify_inspection
    inspection = classify_inspection(raw)
    if inspection is not None:
        return TurnPreflight(*identity, action=action, request=request, question=question, read=read, calculation=calculation, inspection=inspection)
    from core.user_plan_draft import patch_reply
    draft_patch=patch_reply(raw,active=refs[DRAFT_KEY] is not None or refs[USER_PLAN_KEY] is not None,
                            explicit_only=refs[DRAFT_KEY] is None)
    if draft_patch is not None:
        from core.inspection_goal import InspectionIntent
        return TurnPreflight(*identity,action=action,request=request,question=question,read=read,
                             calculation=calculation,inspection=InspectionIntent("user_plan_draft_patch",declared_plan=draft_patch))
    from core.progress_followup import classify_progress
    progress=classify_progress(raw,active=refs[PROGRESS_KEY] is not None)
    if progress is not None:
        return TurnPreflight(*identity,action=action,request=request,question=question,read=read,
                             calculation=calculation,progress_followup=progress)
    from core.decision_revision import classify_patch
    decision_scope=refs[DECISION_KEY]
    decision_patch=classify_patch(raw,active=decision_scope is not None,
                                 active_numeric=isinstance(decision_scope,dict) and decision_scope.get("version")==2)
    if decision_patch is not None:
        return TurnPreflight(*identity, action=action, request=request, question=question, read=read,
                             calculation=calculation, decision_patch=decision_patch)
    frame = split_social_preamble(raw)
    body = normalize_prose(frame.body) if frame is not None else normalized
    compound = analyze_compound(raw, calculation=calculation, preamble=frame)
    # An exact full-turn statistics grammar owns a numeric comma-separated
    # dataset, not the generic clause splitter's list fragments. It never
    # accepts a quoted or reported request.
    from core.statistics_reasoning import respond as statistics_reply
    stats=statistics_reply(frame.body if frame else raw,refs[STATS_KEY])
    if stats is not None:
        if frame is not None and frame.acknowledgement:
            stats=replace(stats,answer=frame.acknowledgement+stats.answer)
        return TurnPreflight(*identity,action=action,request=request,question=question,
                             read=read,calculation=calculation,preamble=frame,statistics=stats)

    from core.algebra_reasoning import respond as algebra_reply
    algebra=algebra_reply(frame.body if frame else raw,refs[ALGEBRA_KEY])
    if algebra is not None:
        if frame is not None and frame.acknowledgement:
            algebra=replace(algebra,answer=frame.acknowledgement+algebra.answer)
        return TurnPreflight(*identity,action=action,request=request,question=question,
                             read=read,calculation=calculation,preamble=frame,algebra=algebra)
    from core.probability_reasoning import respond as probability_reply
    probability=probability_reply(frame.body if frame else raw,refs[PROBABILITY_KEY])
    if probability is not None:
        if frame is not None and frame.acknowledgement:
            probability=replace(probability,answer=frame.acknowledgement+probability.answer)
        return TurnPreflight(*identity,action=action,request=request,question=question,
                             read=read,calculation=calculation,preamble=frame,probability=probability)
    if compound is not None and compound.question_scoped:
        # Scope is determined before any substantive resolver; no tutoring,
        # quantity, property or learning recognizer may consume a report.
        if any(unit.kind=="question" for unit in compound.units):
            question = replace(question, kind="question", scope="composed")
        elif any(unit.kind in {"reported","declined"} for unit in compound.units):
            question = replace(question,kind="statement",scope="composed_nonrequest")
        return TurnPreflight(*identity, compound=compound, action=action, request=request,
                             question=question, read=read, calculation=calculation, preamble=frame)
    support = support_reply(body, refs[STUDY_KEY])
    tutorial = None if support is not None else tutor_reply(body, refs[TUTOR_KEY], state.turns)
    if tutorial is not None:
        from core.persian_text import ambiguous_action_text, hidden_numeric_boundary
        if ambiguous_action_text(raw) or hidden_numeric_boundary(raw):
            from core.sequence_tutoring import TutorReply
            tutorial=TutorReply("ورودی درس یا عدد نشانهٔ نامرئی یا چندخطی دارد؛ عبارت را روشن و جداگانه بنویس.",None,"CLARIFY")


    def acknowledge(reply):
        if reply is not None and frame is not None and frame.acknowledgement:
            return replace(reply, answer=frame.acknowledgement + reply.answer)
        return reply

    common = dict(action=action, request=request, question=question, read=read,
                  calculation=calculation, preamble=frame)
    if support is not None or tutorial is not None:
        return TurnPreflight(*identity, compound, acknowledge(support), acknowledge(tutorial), **common)
    # A full independent study request may follow a greeting. Reuse the
    # existing user-study role, never a system-learning mutation inferred
    # from stripped text. If there are multiple substantive units keep
    # the compound plan instead.
    from learning.intent import classify_learning, LearningIntent
    single_body = (compound is None or (not compound.overflow and not compound.blocked_reason
                     and sum(unit.kind != "social" for unit in compound.units) == 1))
    if frame is not None and single_body:
        body_read = classify_read(frame.body)
        from core.persian_text import ambiguous_action_text
        if body_read.kind == "clarify" and not ambiguous_action_text(raw):
            return TurnPreflight(*identity, **{**common, "read": body_read})
        body_learning = classify_learning(frame.body)
        if body_learning.kind == "user_study":
            return TurnPreflight(*identity, learning=body_learning, **common)
    if compound is not None and not (frame is not None and single_body):
        return TurnPreflight(*identity, compound=compound, **common)
    quantity = (pipeline.reasoning_planning.reason_quantities(body, refs["quantity_context"])
                if compound is None or all(unit.kind in {"social","question"} for unit in compound.units)
                else None)
    if quantity is not None:
        return TurnPreflight(*identity, quantity=acknowledge(quantity), **common)
    if compound is not None:
        return TurnPreflight(*identity, compound=compound, **common)
    schedule = recognizes(normalized)
    user_model = pipeline.runtime.user_model
    # Preserve pipeline priority: owned property is checked before scheduling.
    owned = user_model.parse_owned_property(normalized, refs["active_owned_property_entity"] or "")
    learning = classify_learning(raw) if owned is None and not schedule else None
    if frame is not None and frame.kind != "polite" and learning is not None and learning.kind in {"mission", "control"}:
        learning = LearningIntent("mention", reason="mixed_social_turn")
    return TurnPreflight(*identity,
                         owned_property=tuple(owned.items()) if owned is not None else None,
                         schedule=schedule, learning=learning, **common)


def expire_scopes(state):
    """Commands and side routes are unrelated to the previous task scope."""
    changed = False
    for key in SCOPE_KEYS:
        if key in state.references:
            state.references.pop(key)
            changed = True
    return changed
