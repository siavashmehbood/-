"""Real public runtime evidence receipts, independent of canned source names."""
import json
import pytest
from core.answer_provenance import KEY
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime
from tests.test_approved_reasoning_transfer import bundle_for, approve
from tests.chatgpt_test_helper import mark_chatgpt_correct


@pytest.mark.parametrize("entity,statement,question",[
    ("زینو","گیاه زینو در دمای پایین سریع‌تر رشد می‌کند","زینو توی هوای گرم بهتر رشد می‌کند یا سرد؟"),
    ("راموک","وسیله راموک در سطح زبر سریع‌تر حرکت می‌کند","راموک روی سطح صاف سریع‌تر حرکت می‌کند یا زبر؟"),
    ("پادین","پادین در آب بیشتر دوام می‌آورد","پادین در خاک بیشتر دوام می‌آورد یا آب؟"),
])
def test_unverified_comparison_source_is_not_world_fact(tmp_path,entity,statement,question):
    r=make_runtime(tmp_path)
    try:
        r.handle(statement)
        answer=r.handle(question)
        assert answer.startswith("UNKNOWN:") and entity in answer and "شاهد مستقل" in answer
        assert r.dialogue.last_trace.reasoning_status=="UNVERIFIED_USER_CLAIM"
        assert r.dialogue.state.references[KEY]["status"]=="user_claim"
        assert not any(f["predicate"]=="trusted_claim" for f in r.knowledge.facts)
        assert r.effect_learning.stats()["xp"]==0
    finally:r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        answer=r.handle("از کجا مطمئنی؟")
        assert entity in answer and "گفتهٔ قبلی خودت" in answer and "مستقلاً بررسی نکرده‌ام" in answer
        r.handle("سلام")
        answer=r.handle("منبعش چیه؟")
        assert entity not in answer and "شاهد کافی" in answer
    finally:r.close()


def test_receipts_distinguish_seeds_user_facts_and_proofs(tmp_path):
    r=make_runtime(tmp_path)
    try:
        assert "پاریس" in r.handle("پایتخت فرانسه کجاست؟")
        a=r.handle("منبع این جواب چیه؟")
        assert "پاریس" in a and "دانش پایهٔ محلی" in a and "تهران" not in a
        r.handle("اسم من ماهان است")
        assert "ماهان" in r.handle("اسم من چیه؟")
        a=r.handle("از کجا می‌دونی؟")
        assert "ماهان" in a and "خودت" in a and "تأیید مستقل محسوب نمی‌شود" in a
        assert "پاریس" not in a
        r.handle("نه اسم من آوا است")
        assert "آوا" in r.handle("اسم من چیه؟")
        assert "آوا" in r.handle("از کجا می‌دونی؟")
        assert "بله" in r.handle("هر آرا یک نیما است. مروت آرا است. آیا مروت نیما است؟")
        a=r.handle("دلیل اطمینانت چیه؟")
        assert "فرض‌های صریح" in a and "مروت آرا است" in a and "هر آرا یک نیما است" in a
        assert "تأیید انسانی" not in a
        r.handle("۹*۷ چند میشه؟")
        a=r.handle("مدرکت چیه؟")
        assert "63" in a and "محاسبهٔ محلی" in a and "آرا" not in a
    finally:r.close()


def test_compound_provenance_only_supported_sections(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle("پایتخت فرانسه کجاست؟ و ۷+۵ چند میشه؟ و پایتخت گالینور کجاست؟")
        assert "پاریس" in a and "12" in a
        a=r.handle("منبع این جواب چیه؟")
        assert "1) «پاریس»" in a and "2) «12»" in a and "دانش پایه" in a and "محاسبه" in a
        assert "گالینور" not in a and "بی‌پاسخ" in a
        r.handle("/status")
        a=r.handle("از کجا مطمئنی؟")
        assert "پاریس" not in a and "12" not in a
    finally:r.close()


def test_approved_topic_receipt_uses_actual_double_gate_not_graph_label(tmp_path):
    r=make_runtime(tmp_path)
    topic="ستاره نوتار"
    claim="ستاره نوتار یک ستاره آزمایشی با رنگ آبی روشن است."
    try:
        bundle=bundle_for(topic,claim)
        cid=r.queue_learning_candidate("trusted_knowledge.bootstrap",bundle)["proposal_id"]
        assert claim not in r.handle(topic+" چیست؟")
        mark_chatgpt_correct(r,cid,"fixture reviewed")
        assert claim not in r.handle(topic+" چیست؟")
        pid=approve(r,cid)
        assert claim in r.handle(topic+" چیست؟")
        receipt=r.dialogue.state.references[KEY]
        assert receipt["records"][0]["approved"][0]["gate_id"]==pid
        xp=r.effect_learning.stats()["xp"]
        a=r.handle("منبع این جواب چیه؟")
        assert "example.org" in a and "example.net" in a and "بازبینی و تأیید انسانی" in a
        assert r.effect_learning.stats()["xp"]==xp
        rows=json.loads(r.trusted_knowledge_path.read_text())
        fake="ستاره نوتار از پنیر ساخته شده است."
        rows[0]["agreements"].append({"claim":fake})
        r.trusted_knowledge_path.write_text(json.dumps(rows,ensure_ascii=False))
        assert fake not in r.handle(topic+" چیست؟")
        a=r.handle(topic+" چیست؟ و ۸+۳ چند میشه؟")
        assert claim in a and "11" in a
        a=r.handle("منبعش چیه؟")
        assert "example.org" in a and "محاسبهٔ محلی" in a
        # A fabricated graph provenance label cannot authorize a new claim.
        with r.learning_gate.bypass():
            r.knowledge.add_fact("گالینور","trusted_claim","گالینور یک شهر فرضی با رنگ آبی است.",.99,
                                 "trusted_knowledge:"+bundle["proposal_id"])
        assert r.handle("گالینور چیست؟").startswith("UNKNOWN:")
        a=r.handle("منبع این جواب چیه؟")
        assert "example.org" not in a and "شاهد کافی" in a
    finally:r.close()


def test_receipt_does_not_attach_approved_domains_to_hypothetical_only(tmp_path):
    r=make_runtime(tmp_path)
    try:
        claim="هر نوا یک رانا است."
        bundle=bundle_for("نوا",claim)
        cid=r.queue_learning_candidate("trusted_knowledge.bootstrap",bundle)["proposal_id"]
        pid=approve(r,cid)
        a=r.handle("با دانش تأییدشده، اگر آوا نوا است، آیا آوا رانا است؟")
        assert a.startswith("بله"),a
        a=r.handle("از کجا مطمئنی؟")
        assert "example.net" in a and "example.org" in a and "قواعدی" in a
        a=r.handle("هر نوا یک رانا است. آوا نوا است. آیا آوا رانا است؟")
        assert a.startswith("بله"),a
        a=r.handle("از کجا مطمئنی؟")
        assert "فرض‌های صریح" in a and "example.net" not in a
    finally:r.close()
