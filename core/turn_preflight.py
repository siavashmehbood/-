"""A request-local snapshot of existing recognizers, not another decision owner.

CognitiveSystem constructs the packet; the canonical pipeline consumes the same
candidate and clause plan instead of running recognizers a second time.
No packet is persisted, no tools or memory writes run here.
"""
from dataclasses import dataclass
from copy import deepcopy
from typing import TYPE_CHECKING

from core.persian_text import normalize_prose
from core.compound_turn import CompoundPlan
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

SCOPE_KEYS = (STUDY_KEY, TUTOR_KEY, "quantity_context", "premise_context",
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

    @property
    def routes_to_conversation(self):
        return (self.support is not None or self.tutorial is not None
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
    compound = analyze_compound(raw, calculation=calculation)
    support = support_reply(normalized, refs[STUDY_KEY])
    tutorial = None if support is not None else tutor_reply(normalized, refs[TUTOR_KEY], state.turns)
    if support is not None or tutorial is not None or compound is not None:
        return TurnPreflight(*identity, compound, support, tutorial, action=action, request=request, question=question, read=read, calculation=calculation)
    quantity = pipeline.reasoning_planning.reason_quantities(normalized, refs["quantity_context"])
    if quantity is not None:
        return TurnPreflight(*identity, quantity=quantity, action=action, request=request, question=question, read=read, calculation=calculation)
    schedule = recognizes(normalized)
    user_model = pipeline.runtime.user_model
    # Preserve pipeline priority: owned property is checked before scheduling.
    owned = user_model.parse_owned_property(normalized, refs["active_owned_property_entity"] or "")
    from learning.intent import classify_learning
    learning = classify_learning(raw) if owned is None and not schedule else None
    return TurnPreflight(*identity,
                         owned_property=tuple(owned.items()) if owned is not None else None,
                         schedule=schedule, learning=learning, action=action, request=request, question=question, read=read, calculation=calculation)


def expire_scopes(state):
    """Commands and side routes are unrelated to the previous task scope."""
    changed = False
    for key in SCOPE_KEYS:
        if key in state.references:
            state.references.pop(key)
            changed = True
    return changed
