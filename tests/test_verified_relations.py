"""Held-out relational retrieval, exact authority, and typed path composition."""
import json
import pytest
from runtime.app import IranRuntime
from core.verified_relations import parse_claim
from tests.test_compound_turn_grounding import make_runtime
from tests.test_approved_reasoning_transfer import queue,approve,bundle_for
from tests.chatgpt_test_helper import mark_chatgpt_correct


def test_causal_and_material_queries_only_after_both_approvals(tmp_path):
    r=make_runtime(tmp_path)
    cause="قطع جریان الکتریکی باعث خاموش شدن دستگاه نوا می‌شود."
    material="حسگر دستگاه تارا از شیشه مقاوم ساخته شده است."
    q="چرا دستگاه نوا خاموش می‌شود؟"
    try:
        a=queue(r,"دستگاه نوا",cause);b=queue(r,"حسگر تارا",material)
        assert r.handle(q).startswith("UNKNOWN:")
        mark_chatgpt_correct(r,a,"fixture reviewed")
        assert r.handle(q).startswith("UNKNOWN:")
        assert not r.approve_learning(a,human_confirmed=False)["ok"]
        approve(r,a);approve(r,b)
        for question in (q,"علت خاموش شدن دستگاه نوا چیست؟","چه چیزی باعث خاموش شدن دستگاه نوا می‌شود؟"):
            answer=r.handle(question)
            assert "قطع جریان الکتریکی" in answer and "شواهد" in answer
            assert r.dialogue.last_trace.reasoning_status=="VERIFIED_RELATION"
            assert r.dialogue.last_trace.verification_status=="PASS"
        for question in ("جنس حسگر دستگاه تارا چیه؟","حسگر دستگاه تارا از چه چیزی ساخته شده است؟"):
            assert "شیشه مقاوم" in r.handle(question)
            assert r.dialogue.last_trace.reasoning_status=="VERIFIED_RELATION"
        assert "example.net" in r.handle("از کجا مطمئنی؟")
        assert r.effect_learning.stats()["xp"]==0
        assert r.handle("علت قطع جریان الکتریکی چیست؟").startswith("UNKNOWN:") # no reverse cause
        # Curated science now has its own source, not the synthetic device
        # cause. Preserve the unknown guard for genuinely unsupported events.
        out=r.handle("چرا آب تبخیر می‌شود؟")
        assert "مولکول" in out and "انرژی" in out and "قطع جریان" not in out
        assert "openstax.org" in out
        assert r.handle("چرا دستگاه گالینور خاموش می‌شود؟").startswith("UNKNOWN:")
    finally:r.close()


def test_three_hop_composition_local_seed_and_restart(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=queue(r,"آریا","آریا در شهر بندری نوتار متولد شده است.")
        b=queue(r,"شهر بندری نوتار","شهر بندری نوتار در کشور فرانسه قرار دارد.")
        q="پایتخت کشور محل تولد آریا کجاست؟"
        assert r.handle(q).startswith("UNKNOWN:")
        approve(r,a)
        assert r.handle(q).startswith("UNKNOWN:")
        approve(r,b)
        answer=r.handle(q)
        assert all(x in answer for x in ("پاریس","آریا در شهر بندری نوتار","شهر بندری نوتار در کشور فرانسه","پایتخت فرانسه"))
        assert r.dialogue.last_trace.reasoning_status=="VERIFIED_RELATION"
        assert len(r.dialogue.state.references["last_answer_provenance"]["records"])==3
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        a=r.handle("منبعش چیه؟")
        assert "example.org" in a and "example.net" in a and "دانش پایهٔ محلی" in a and "پاریس" in a
        assert "فرانسه" in r.handle("کشور محل تولد آریا کجاست؟")
        a=r.handle("پایتخت کشور محل تولد آریا کجاست؟ و ۷+۵ چند می‌شود؟")
        assert "پاریس" in a and "12" in a
        assert r.dialogue.last_trace.reasoning_status=="COMPOUND_SOLVED"
        assert r.handle("پایتخت کشور محل تولد نوتار کجاست؟").startswith("UNKNOWN:")
        assert r.handle("پایتخت کشور محل تولد شخص دیگری کجاست؟").startswith("UNKNOWN:")
    finally:r.close()


def test_conflicts_and_tamper_fail_closed(tmp_path):
    r=make_runtime(tmp_path)
    try:
        claim="حسگر دستگاه تارا از شیشه مقاوم ساخته شده است."
        b=bundle_for("حسگر تارا",claim)
        approve(r,r.queue_learning_candidate("trusted_knowledge.bootstrap",b)["proposal_id"])
        fake="حسگر دستگاه تارا از فلز نایاب ساخته شده است."
        rows=json.loads(r.trusted_knowledge_path.read_text())
        rows[0]["agreements"].append({"claim":fake})
        r.trusted_knowledge_path.write_text(json.dumps(rows,ensure_ascii=False))
        assert "فلز نایاب" not in r.handle("جنس حسگر دستگاه تارا چیه؟")
        neg="حسگر دستگاه تارا از شیشه مقاوم ساخته شده نیست."
        approve(r,queue(r,"حسگر تارا",neg))
        answer=r.handle("جنس حسگر دستگاه تارا چیست؟")
        assert answer.startswith("UNKNOWN:") and "سازگار" in answer
        assert "example.org" not in r.handle("از کجا مطمئنی؟")
    finally:r.close()


def test_exact_source_path_conflicting_and_ungated_seed(tmp_path):
    r=make_runtime(tmp_path)
    try:
        approve(r,queue(r,"ندا","ندا در شهر کوهستانی رزوا متولد شده است."))
        approve(r,queue(r,"شهر کوهستانی رزوا","شهر کوهستانی رزوا در کشور فرانسه قرار دارد."))
        assert "پاریس" in r.handle("پایتخت کشور محل تولد ندا کجاست؟")
        approve(r,queue(r,"شهر کوهستانی رزوا","شهر کوهستانی رزوا در کشور ایران قرار دارد."))
        assert "متعارض" in r.handle("پایتخت کشور محل تولد ندا کجاست؟")
        approve(r,queue(r,"سام","سام در شهر بندری گرون متولد شده است."))
        approve(r,queue(r,"شهر بندری گرون","شهر بندری گرون در کشور گالینور قرار دارد."))
        with r.learning_gate.bypass():
            r.knowledge.add_fact("گالینور","پایتخت","بازما",.99,"verified_local_seed")
        a=r.handle("پایتخت کشور محل تولد سام کجاست؟")
        assert a.startswith("UNKNOWN:") and "بازما" not in a
    finally:r.close()


def test_many_new_relation_combinations_and_direct_country_claim(tmp_path):
    r=make_runtime(tmp_path)
    try:
        for k in range(6):
            person=f"آرمان{k}";city=f"شهر آزمایشی نوا{k}"
            country="ایران" if k%2 else "فرانسه"
            expected="تهران" if k%2 else "پاریس"
            approve(r,queue(r,person,f"{person} در {city} متولد شده است."))
            approve(r,queue(r,city,f"{city} در کشور {country} قرار دارد."))
            a=r.handle(f"پایتخت کشور محل تولد {person} کجاست؟")
            assert expected in a and person in a and city in a
        approve(r,queue(r,"شخصیت","کشور محل تولد شخصیت سارا، ایران است."))
        assert "تهران" in r.handle("پایتخت کشور محل تولد شخصیت سارا کجاست؟")
    finally:r.close()


@pytest.mark.parametrize("claim",[
    "شاید دستگاه تارا از شیشه ساخته شده است.",
    "اگر دستگاه تارا از شیشه ساخته شده است.",
    "دستگاه تارا از شیشه یا فلز ساخته شده است.",
    "بعضی دستگاه‌ها از شیشه ساخته شده است.",
    "قطع جریان ممکن است باعث خاموشی نوا شود.",
])
def test_ambiguous_or_conditional_claim_not_parsed(claim):
    # Quantified generic 'بعضی' shouldn't be an entity.
    assert parse_claim(claim,"fixture") is None


def test_relation_witness_not_false_retrieval_credit(tmp_path):
    r=make_runtime(tmp_path)
    try:
        claim="لامپ دستگاه سها از شیشه مقاوم ساخته شده است."
        approve(r,queue(r,"دستگاه سها",claim))
        a=r.handle("جنس لامپ دستگاه سها چیست؟ و ۲+۳ چند می‌شود؟")
        assert "شیشه مقاوم" in a and "2+3 = 5" in a
        assert r.effect_learning.stats()["xp"]==0
        # A matching user-supplied string is not independently selected knowledge.
        r.handle("سلام")
        assert not r.observe_knowledge_use("آزمایش",claim)
    finally:r.close()


def test_cause_negation_direction_and_scope(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("گرمای محیط باعث توقف دستگاه ساینا می‌شود.")
        assert r.handle("علت توقف دستگاه ساینا چیست؟").startswith("UNKNOWN:")
        approve(r,queue(r,"دستگاه ساینا","گرمای محیط باعث توقف دستگاه ساینا می‌شود."))
        assert "گرمای محیط" in r.handle("چه چیزی باعث توقف دستگاه ساینا می‌شود؟")
        assert r.handle("علت توقف دستگاه سایان چیست؟").startswith("UNKNOWN:")
        # Separate corroborated negative evidence contradicts, not a reverse rule.
        approve(r,queue(r,"دستگاه ساینا","گرمای محیط باعث توقف دستگاه ساینا نمی‌شود."))
        a=r.handle("علت توقف دستگاه ساینا چیه؟")
        assert a.startswith("UNKNOWN:") and "متعارض" in a
    finally:r.close()


def test_topical_retrieval_credit_still_has_authorized_receipt(tmp_path):
    r=make_runtime(tmp_path)
    try:
        claim="دستگاه آزمون آزمایشی پادینا دارای نمایشگر رنگی است."
        approve(r,queue(r,"دستگاه آزمون آزمایشی پادینا",claim))
        q="دستگاه آزمون آزمایشی پادینا چیست؟"
        a=r.handle(q)
        assert claim in a
        receipt=r.dialogue.state.references["last_answer_provenance"]
        assert receipt["records"][0]["predicate"]=="trusted_claim"
        assert r.observe_knowledge_use(q,a)
    finally:r.close()
