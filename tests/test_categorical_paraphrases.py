"""Context-local class morphology and exact witnessed relation paraphrases."""
import itertools,random
import pytest
from core.premise_reasoning import deduce,parse_premise,solve_premises
from tests.test_compound_turn_grounding import make_runtime
from tests.test_approved_reasoning_transfer import queue,approve

@pytest.mark.parametrize("q,expected",[
 ("تمام گرگها سگ‌سان هستند. هیچ سگ‌سانی گیاه نیست. نوید گرگ است. آیا نوید گیاه است؟","REFUTED"),
 ("هر نوار یک نقش‌سان است. هر نقش‌سانی یک مهر است. کیمیا نوار است. آیا کیمیا مهر است؟","ENTAILED"),
 ("هیچ ابر‌سانی پرنده نیست. هر سورا یک ابر‌سان است. آیا هر سورا یک پرنده است؟","REFUTED"),
 ("همهٔ لامکها نارا هستند. فریدا لامک است. آیا فریدا نارا است؟","ENTAILED"),
 ("هر لامک یک نارا است. آیا هر لامک‌ها یک نارا است؟",None),
 ("هر لامک یک نارا است. آیا همهٔ لامکها یک نارا هستند؟","ENTAILED"),
 ("هر نوا یک سگ‌سان است. هیچ سگ‌سانی‌ای گیاه نیست. آوا نوا است. آیا آوا گیاه است؟","UNKNOWN"),
 ("هر نوا یک لامک است. تمام لامکها‌ها نارا هستند. آوا نوا است. آیا آوا نارا است؟","UNKNOWN"),
 ("هر نوا یک آبی است. هیچ آبی یک سبز نیست. آوا نوا است. آیا آوا سبز است؟","REFUTED"),
 ("هر نوا یک قاض است. هیچ قاضی یک سبز نیست. آوا نوا است. آیا آوا سبز است؟","UNKNOWN"),
 ("هر نوا یک چوب‌لباس است. هیچ چوب‌لباسی یک سبز نیست. آوا نوا است. آیا آوا سبز است؟","UNKNOWN"),
 ("هر نوا یک ماه‌سان است. هیچ ماه‌سانی یک سبز نیست. آوا نوا است. آیا آوا سبز است؟","REFUTED"),
 ("هر نوا یک ماه‌سان است. هیچ ماه‌سانی یک سبز نیست. آوا نوا است. راما ماه‌سانی است. آیا آوا سبز است؟","UNKNOWN"),
 ("هر نوا یک ماه‌سان است. هیچ ماه‌سانی یک سبز نیست. آوا نوا است. آیا آوا ماه‌سانی است؟","UNKNOWN"),
])
def test_scoped_resolution_and_distinct_labels(q,expected):
    r=deduce(q)
    assert (r.status if r else None)==expected
    if r: assert all(line in q for line in r.proof)

def test_contextual_morphology_not_approval_equivalence():
    premises=("هر نورا یک موج‌سان است","هیچ موج‌سانی فلز نیست","ندا نورا است")
    target=parse_premise("ندا یک فلز است")
    assert parse_premise(premises[1])==("rule","موج‌سانی","فلز",False)
    assert solve_premises(premises,target).status=="UNKNOWN"
    assert deduce(". ".join(premises)+". آیا ندا فلز است؟").status=="REFUTED"

def test_generated_inflected_rules_against_exhaustive_models():
    rng=random.Random(56189); labels=("نوا‌سان","لامک‌سان","ریتا‌سان","شابک‌سان"); outcomes=set()
    for _ in range(220):
        rules=[(a,b,rng.choice((True,False))) for a,b in rng.sample(list(itertools.permutations(labels,2)),rng.randint(1,6))]
        facts={a:rng.choice((True,False)) for a in rng.sample(labels,rng.randint(1,3))}
        t=rng.choice(labels);want=rng.choice((True,False))
        # Tautological rules independently attest each exact base without
        # constraining the truth assignments.
        lines=[f"هر {a} یک {a} است" for a in labels]
        for a,b,p in rules:
            if p:lines.append(rng.choice((f"هر {a}ی یک {b} است",f"تمام {a}ها {b} هستند")))
            else:lines.append(f"هیچ {a}ی {b} نیست")
        lines += [f"نیکا {a} {'است' if p else 'نیست'}" for a,p in facts.items()]
        rng.shuffle(lines)
        models=[]
        for bits in itertools.product((True,False),repeat=len(labels)):
            m=dict(zip(labels,bits))
            if all(m[a]==p for a,p in facts.items()) and all(not m[a] or m[b]==p for a,b,p in rules):
                models.append(m[t]==want)
        r=deduce(". ".join(lines)+f". آیا نیکا {t} {'است' if want else 'نیست'}؟")
        expected="CONFLICT" if not models else "ENTAILED" if all(models) else "REFUTED" if not any(models) else "UNKNOWN"
        assert r and r.status==expected,(lines,r,expected)
        assert set(r.proof)<=set(lines)
        outcomes.add(expected)
    assert outcomes=={"CONFLICT","ENTAILED","REFUTED","UNKNOWN"}

@pytest.mark.parametrize("q,expected", [
 ("مرکز سیاسی کشور فرانسه کدام شهر است؟","پاریس"),
 ("پایتخت ایران چه شهری است؟","تهران"),
 ("مرکز سیاسی کشور ایران کجا است؟","تهران"),
 ("پایتخت کشور فرانسه کدام شهر هست؟","پاریس"),
])
def test_grounded_capital_paraphrase(tmp_path,q,expected):
    r=make_runtime(tmp_path)
    try:
        ans=r.handle(q)
        assert expected in ans and "شواهد" in ans,ans
        assert r.dialogue.last_trace.reasoning_status=="VERIFIED_RELATION"
        assert "verified_local_seed" in r.dialogue.last_trace.evidence_sources
        assert r.dialogue.last_trace.verification_status=="PASS"
        assert "دانش پایهٔ محلی" in r.handle("منبعش چیه؟")
    finally:r.close()

def test_new_relation_subject_requires_approved_unique_evidence(tmp_path):
    r=make_runtime(tmp_path)
    q="مرکز سیاسی کشور آزمایشی نوارا کدام شهر است؟"
    try:
        proposal=queue(r,"کشور آزمایشی نوارا","پایتخت آزمایشی نوارا، لوران است.")
        assert r.handle(q).startswith("UNKNOWN:")
        approve(r,proposal)
        ans=r.handle(q)
        assert "لوران" in ans and "شواهد" in ans
        assert r.dialogue.last_trace.reasoning_status=="VERIFIED_RELATION"
        approve(r,queue(r,"کشور آزمایشی نوارا","پایتخت آزمایشی نوارا، هانا است."))
        assert r.handle(q).startswith("UNKNOWN:")
        with r.learning_gate.bypass():
            r.knowledge.add_fact("آذرستان","پایتخت","شهر جعلی",.99,"verified_local_seed")
        assert r.handle("مرکز سیاسی کشور آذرستان کدام شهر است؟").startswith("UNKNOWN:")
    finally:r.close()

def test_reductio_runtime_proof_and_unknown_control(tmp_path):
    r=make_runtime(tmp_path)
    try:
        rules="هر زورا یک لامک است. هیچ لامک یک زورا نیست. هر راما یک زورا است."
        ans=r.handle(rules+" نوید نوتا است. آیا نوید راما نیست؟")
        assert "بله" in ans and "عضویت ناممکن" in ans and "هر راما یک زورا است" in ans
        assert r.dialogue.last_trace.reasoning_status=="PREMISE_ENTAILED"
        assert "قاعده" in r.handle("منبعش چیه؟") or "فرض" in r.handle("منبعش چیه؟")
        assert r.handle("با همین فرض‌ها آیا نوید یک مورا است؟").startswith("UNKNOWN:")
        assert "متناقض" in r.handle(rules+" آیا هر راما یک مورا است؟")
    finally:r.close()
