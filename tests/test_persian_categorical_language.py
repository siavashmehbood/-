"""Held-out paraphrases, exact classes, logical scope and actual gated runtime."""
import itertools
import random

import pytest

from core.premise_reasoning import deduce, parse_premise
from tests.test_approved_reasoning_transfer import make_runtime, bundle_for, approve


@pytest.mark.parametrize("clause,expected", [
    ("تمام گنجشک‌ها پرنده‌اند", ("rule", "گنجشک", "پرنده", True)),
    ("همهٔ آلیاژ ها مواد هستند", ("rule", "آلیاژ", "مواد", True)),
    ("همه‌ی لاله‌ها گل هستند", ("rule", "لاله", "گل", True)),
    ("کلیهٔ قایق‌ها وسیله‌اند", ("rule", "قایق", "وسیله", True)),
    ("هیچ پرنده‌ای پستاندار نیست", ("rule", "پرنده", "پستاندار", False)),
    ("هیچ فلز ای یک گیاه نیست", ("rule", "فلز", "گیاه", False)),
    ("هر گربه‌ای یک پستاندار است", ("rule", "گربه", "پستاندار", True)),
    ("تمام پرنده‌های مهاجر یک جانور مهره‌دار هستند", ("rule", "پرنده مهاجر", "جانور مهره‌دار", True)),
    ("آوا یک پرنده مهاجر است", ("fact", "آوا", "پرنده مهاجر", True)),
    ("سنگ ماهان یک ماده معدنی است", ("fact", "سنگ ماهان", "ماده معدنی", True)),
    ("هر تهران یک شهر است", ("rule", "تهران", "شهر", True)),
    ("هر گیلان یک استان است", ("rule", "گیلان", "استان", True)),
])
def test_morphology(clause, expected):
    assert parse_premise(clause) == expected


@pytest.mark.parametrize("clause", [
    "بعضی پرنده‌ها پستاندار هستند",
    "برخی قایق‌ها وسیله‌اند",
    "همه پرنده‌ها پستاندار نیستند",  # not-all is ambiguous, not none
    "تمام خودروها برقی نیستند",
    "هیچ پرنده‌ای پستاندار است",
    "گنجشک‌ها پرنده‌اند",  # bare generic, no explicit quantifier
    "هر پرنده که پرواز می‌کند یک جانور است",
    "هر پرنده شاید یک جانور است",
    "هر پرنده مهاجر جانور مهره‌دار است",  # no unique term boundary
    "یک پرنده پستاندار است",  # existential not a named individual
    "هر حیوان یک پرنده یا ماهی است",
    "همه به جز آوا یک پرنده هستند",
])
def test_unsupported_or_ambiguous_constructs_are_not_proofs(clause):
    assert parse_premise(clause) is None


def test_runtime_natural_inference_verifies_scope(tmp_path):
    r = make_runtime(tmp_path)
    r.internet_access.disable()
    try:
        facts = r.knowledge.stats()["facts"]
        cases = [
            ("تمام گنجشک‌ها پرنده‌اند و هیچ پرنده‌ای پستاندار نیست. سهره یک گنجشک است. آیا سهره پستاندار است؟", "REFUTED", "سهره یک پستاندار نیست"),
            ("همهٔ قایق‌ها وسیله‌اند. هر وسیله یک دارایی است. قمر یک قایق است. آیا قمر دارایی است؟", "ENTAILED", "قمر یک دارایی است"),
            ("هر ماده معدنی یک ماده جامد است. سنگ ماهان یک ماده معدنی است. آیا سنگ ماهان یک ماده جامد است؟", "ENTAILED", "سنگ ماهان یک ماده جامد است"),
            ("همهٔ پرنده‌های مهاجر یک جانور هستند. آوا پرنده است. آیا آوا جانور است؟", "UNKNOWN", "UNKNOWN:"),
            ("تمام لاله‌ها گل هستند. نیلو گل است. آیا نیلو لاله است؟", "UNKNOWN", "UNKNOWN:"),
            ("هیچ فلز ای گیاه نیست. زینو فلز است. زینو گیاه است. آیا زینو گیاه است؟", "CONFLICT", "متناقض"),
            ("تمامی قایق‌ها وسیله‌اند. آیا هر قایق یک وسیله است؟", "ENTAILED", "هر قایق یک وسیله است"),
        ]
        for q, status, fragment in cases:
            answer = r.handle(q)
            assert fragment in answer, answer
            assert r.dialogue.last_trace.reasoning_status == "PREMISE_" + status, answer
            assert r.knowledge.stats()["facts"] == facts
        answer = r.handle("با همین فرض‌ها آیا هر وسیله یک قایق است؟")
        assert answer.startswith("UNKNOWN:")
        assert r.dialogue.last_trace.reasoning_status == "PREMISE_UNKNOWN"
    finally:
        r.close()


def test_generated_rule_paraphrases_against_independent_truth_table():
    rng = random.Random(8121)
    labels = ["رامک", "زاور", "نوتا", "کاشن"]
    outcomes = set()
    for _ in range(240):
        relations = [(a, b, rng.choice([True, False])) for a,b in
                     rng.sample(list(itertools.permutations(labels, 2)), rng.randint(1, 7))]
        facts = {a:rng.choice([True, False]) for a in rng.sample(labels, rng.randint(1,3))}
        target = rng.choice(labels)
        wants = rng.choice([True, False])
        def rule(a,b,pos):
            form = rng.randrange(4)
            if pos:
                return [f"هر {a} یک {b} است", f"تمام {a}‌ها {b}‌اند",
                        f"همهٔ {a} ها {b} هستند", f"کلیهٔ {a}‌ها یک {b} هستند"][form]
            return [f"هیچ {a}‌ای {b} نیست", f"هیچ {a} ای یک {b} نیست",
                    f"هر {a} یک {b} نیست", f"هیچ {a} {b} نیست"][form]
        clauses = [rule(a,b,p) for a,b,p in relations]
        clauses += [f"پریا {a} {'است' if p else 'نیست'}" for a,p in facts.items()]
        rng.shuffle(clauses)
        models = []
        for values in itertools.product([False, True], repeat=len(labels)):
            m = dict(zip(labels,values))
            if all(m[a] == p for a,p in facts.items()) and all(not m[a] or m[b] == p for a,b,p in relations):
                models.append(m[target] == wants)
        expected = ("CONFLICT" if not models else "ENTAILED" if all(models)
                    else "REFUTED" if not any(models) else "UNKNOWN")
        result = deduce(". ".join(clauses) + f". آیا پریا {target} {'است' if wants else 'نیست'}؟")
        assert result is not None
        assert result.status == expected, (clauses,result,expected)
        assert set(result.proof) <= set(clauses)
        outcomes.add(expected)
    assert outcomes == {"ENTAILED", "REFUTED", "UNKNOWN", "CONFLICT"}


def test_gated_natural_paraphrase_transfers_only_when_approved(tmp_path):
    r = make_runtime(tmp_path)
    r.internet_access.disable()
    try:
        bundle = bundle_for("رامک", "تمام رامک‌ها زاور‌اند.",
                            "هر رامک یک زاور است.")
        assert bundle["status"] == "ready_for_review", bundle
        assert bundle_for("رامک", "تمام رامک‌ها زاور‌اند.", "هر زاور یک رامک است.")["status"] == "needs_review"
        assert bundle_for("رامک", "تمام رامک‌ها زاور‌اند.", "هیچ رامک‌ای زاور نیست.")["status"] != "ready_for_review"
        cid = r.queue_learning_candidate("trusted_knowledge.bootstrap", bundle)["proposal_id"]
        q = "با دانش تأییدشده، اگر نیلو رامک است، آیا نیلو زاور است؟"
        assert r.handle(q).startswith("UNKNOWN:")
        pid = approve(r,cid)
        answer = r.handle(q)
        assert answer.startswith("بله"), answer
        assert "نیلو یک زاور است" in answer
        assert r.dialogue.last_trace.reasoning_status == "LEARNED_PREMISE_ENTAILED"
        assert "approved_rule:" + pid in r.dialogue.last_trace.sources
        assert r.handle("با دانش تأییدشده، آیا هر زاور یک رامک است؟").startswith("UNKNOWN:")
    finally:
        r.close()
