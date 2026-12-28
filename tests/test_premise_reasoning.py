"""New-entity generalization, proof and public-runtime tests (no model needed)."""
import itertools
import json
import random
from pathlib import Path

import pytest

from core.premise_reasoning import deduce
from runtime.app import IranRuntime


def question(premises, target):
    return ". ".join(premises) + ". آیا " + target + "؟"


def test_independent_runtime_fresh_premises(tmp_path):
    config = json.loads((Path(__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    config["language_engine"]["enabled"] = False
    (tmp_path / "config.json").write_text(json.dumps(config), encoding="utf-8")
    runtime = IranRuntime(tmp_path)
    try:
        original = runtime.knowledge.stats()["facts"]
        questions = [
            (["هر نوا یک رانا است", "هر رانا یک تارا است", "آوا یک نوا است"], "آوا یک تارا است", "بله", "ENTAILED"),
            (["هر رانا یک نوا است", "آوا یک نوا است"], "آوا یک رانا است", "UNKNOWN:", "UNKNOWN"),
            (["هر نوا یک رانا است", "هیچ رانا یک تارا نیست", "آوا یک نوا است"], "آوا یک تارا است", "خیر", "REFUTED"),
            (["هر نوا یک رانا است", "آوا یک نوا است", "آوا یک رانا نیست"], "آوا یک رانا است", "متناقض", "CONFLICT"),
        ]
        for premises, target, expected, status in questions:
            answer = runtime.handle(question(premises, target))
            assert expected in answer, answer
            assert runtime.dialogue.last_trace.reasoning_status == "PREMISE_" + status
            assert "تهران" not in answer
            assert runtime.knowledge.stats()["facts"] == original
    finally:
        runtime.close()


@pytest.mark.parametrize("q, verdict", [
    ("اگر هر الف یک ب است و هر ب یک ج است، آیا هر الف یک ج است؟", "ENTAILED"),
    ("هر آبی یک رنگ است. شیء یک رنگ است. آیا شیء یک آبی است؟", "UNKNOWN"),
    ("هر ماهی یک جانور است. پرتو یک جانور نیست. آیا پرتو یک ماهی است؟", "REFUTED"),
    ("هیچ گربه‌ای یک خزنده نیست. هر مار یک خزنده است. آیا هر مار یک گربه است؟", "REFUTED"),
    ("هر آبی یک رنگ است. هر رنگ یک دسته است. چیز یک آبی است. آیا چیز یک دسته نیست؟", "REFUTED"),
    ("هر آبی یک رنگ است. چیز یک آبی است. آیا چیز یک رنگ نیست؟", "REFUTED"),
    ("هر آبی یک رنگ است. چیز یک رنگ نیست. آیا چیز یک آبی نیست؟", "ENTAILED"),
    ("هر الف یک ب است. هر ب یک الف است. هر ب یک ج است. آیا هر الف یک ج است؟", "ENTAILED"),
])
def test_logic(q, verdict):
    result = deduce(q)
    assert result.status == verdict


def test_unrecognized_language_falls_back():
    for q in ("پایتون چیست؟", "هر گربه یک پستاندار است. بعضی گربه‌ها بزرگ هستند. آیا میلو یک پستاندار است؟",
              "هر الف یک ب است. هر ب یک ج است. درباره الف توضیح بده"):
        assert deduce(q) is None


def test_generated_queries_against_exhaustive_truth_assignments():
    """Independent oracle enumerates all truth valuations for one individual.

    Direction, cycles, distractor rules and inconsistent premises vary.
    Only definite answers are checked for soundness; an UNKNOWN is permitted
    for the incomplete proof language, but all these Horn cases should resolve.
    """
    rng = random.Random(7219)
    labels = ["نوعر", "نوعس", "نوعت", "نوعش"]
    outcomes = set()
    for _ in range(250):
        relations = [(a, b, rng.choice([True, False])) for a, b in
                     rng.sample(list(itertools.permutations(labels, 2)), rng.randint(1, 6))]
        asserted = {a: rng.choice([True, False]) for a in rng.sample(labels, rng.randint(1, 3))}
        target = rng.choice(labels)
        constraints = [f"هر {a} یک {b} {'است' if pos else 'نیست'}" for a, b, pos in relations]
        constraints += [f"شخصر یک {a} {'است' if pos else 'نیست'}" for a, pos in asserted.items()]
        rng.shuffle(constraints)
        models = []
        for bits in itertools.product([True, False], repeat=len(labels)):
            m = dict(zip(labels, bits))
            if all(m[a] == polarity for a, polarity in asserted.items()) and all(
                    not m[a] or m[b] == polarity for a, b, polarity in relations):
                models.append(m[target])
        result = deduce(question(constraints, f"شخصر یک {target} است"))
        assert result is not None
        if models:
            expected = "ENTAILED" if all(models) else "REFUTED" if not any(models) else "UNKNOWN"
            # The proof system is sound but does not infer by case splitting.
            assert result.status in {expected, "UNKNOWN"}, (constraints, result, expected)
        else:
            assert result.status in {"CONFLICT", "UNKNOWN"}, (constraints, result)
        assert all(p in constraints for p in result.proof)
        outcomes.add(result.status)
    assert outcomes == {"ENTAILED", "REFUTED", "UNKNOWN", "CONFLICT"}


def test_explicit_follow_up_keeps_only_active_premises_across_restart(tmp_path):
    config = json.loads((Path(__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    config["language_engine"]["enabled"] = False
    (tmp_path / "config.json").write_text(json.dumps(config), encoding="utf-8")
    runtime = IranRuntime(tmp_path)
    try:
        assert "بله" in runtime.handle("هر نوا یک رانا است. هر رانا یک تارا است. آوا یک نوا است. آیا آوا یک تارا است؟")
        assert "بله" in runtime.handle("با همین فرض‌ها آیا آوا یک رانا است؟")
    finally:
        runtime.close()
    runtime = IranRuntime(tmp_path)
    try:
        assert "خیر" in runtime.handle("طبق همین فرض‌ها، آیا آوا یک تارا نیست؟")
        runtime.handle("پایتون چیه؟")
        assert "premise_context" not in runtime.dialogue.state.references
        runtime.handle("با همین فرض‌ها آیا آوا یک رانا است؟")
        assert not runtime.dialogue.last_trace.reasoning_status.startswith("PREMISE_")
    finally:
        runtime.close()
