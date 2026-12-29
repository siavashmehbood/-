"""New entities, exact personal attributes, safe context and corrections."""
import json
from pathlib import Path

import pytest
from runtime.app import IranRuntime


def make_runtime(root):
    config = json.loads((Path(__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    config["language_engine"]["enabled"] = False
    (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return IranRuntime(root)


def test_attribute_binding_correction_and_restart(tmp_path):
    r = make_runtime(tmp_path)
    try:
        r.handle("رنگ ماشینِ من آبی است")
        r.handle("رنگ دوچرخه‌ام قرمز است")
        r.handle("مدل ماشین من آریا است")
        assert "آبی" in r.handle("رنگ ماشینم چیه؟")
        assert "آریا" in r.handle("مدلش چیه؟")
        assert "قرمز" in r.handle("رنگ دوچرخه‌ام چیه؟")
        r.handle("نه، رنگش سبزه")
        assert "سبز" in r.handle("رنگش چی بود؟")
        assert r.user_model.owned_property("رنگ", "دوچرخه")["object"] == "سبز"
        assert r.user_model.owned_property("رنگ", "ماشین")["object"] == "آبی"
    finally:
        r.close()
    r = IranRuntime(tmp_path)
    try:
        assert "سبز" in r.handle("رنگش چیه؟")
        assert r.handle("مدلش چیه؟").startswith("UNKNOWN:")
        assert "آریا" in r.handle("مدل ماشین من چیست؟")
        r.handle("پایتون چیه؟")
        assert "کدام" in r.handle("رنگش چیه؟")
        assert "آبی" in r.handle("رنگ ماشینم چیه؟")
        assert r.handle("رنگ توپم چیه؟").startswith("UNKNOWN:")
    finally:
        r.close()


def test_questions_and_hypotheticals_do_not_corrupt_facts(tmp_path):
    r = make_runtime(tmp_path)
    try:
        r.handle("رنگ کیفم سفید است")
        for query in ("رنگ کیفم مشکی است؟", "اگر رنگ کیفم سبز است، چه می‌شود؟",
                      "رنگ کیفم شاید آبی است", "رنگ کیفم مشکی بود",
                      "رنگ کیفم سبز است و مدلش نورا است", "رنگ کیفم چیه؟"):
            r.handle(query)
            assert r.user_model.owned_property("رنگ", "کیف")["object"] == "سفید"
        r.handle("نه رنگ کیفم سفید نیست")
        assert r.handle("رنگ کیفم چیه؟").startswith("UNKNOWN:")
        r.handle("رنگ کیفم قهوه‌ایه")
        assert "قهوه" in r.handle("رنگش چیه؟")
        assert r.user_model.owned_property("رنگ", "کیف")["object"] == "قهوه ای"
        history = r.user_model.facts(predicate=r.user_model.owned_property_key("رنگ", "کیف"))
        assert {"سفید", "قهوه ای"} <= {x["object"] for x in history}
    finally:
        r.close()


def test_new_entities_and_independent_properties_no_cross_contamination(tmp_path):
    r = make_runtime(tmp_path)
    try:
        cases = [("ساز آذر", "جنس", "چوب"), ("لپ‌تاپ", "مدل", "نورا"),
                 ("کیف دوم", "رنگ", "زرد"), ("گلدان", "وزن", "دو کیلو")]
        for entity, attr, value in cases:
            r.handle(f"{attr} {entity} من {value} است")
        for entity, attr, value in reversed(cases):
            answer = r.handle(f"{attr} {entity} من چیست؟")
            assert value in answer, answer
        assert r.handle("مدل کیف دوم من چیه؟").startswith("UNKNOWN:")
    finally:
        r.close()


@pytest.mark.parametrize("state", ["خسته هستم", "خیلی ناراحت هستم", "امروز مشغول هستم",
                                   "بیمارم", "در تهران هستم", "گرسنه هستم", "خوبم"])
def test_personal_state_cannot_overwrite_explicit_identity(tmp_path, state):
    r = make_runtime(tmp_path)
    try:
        r.handle("اسم من سیامک است")
        r.handle("من " + state)
        answer = r.handle("اسم من چی بود؟")
        assert "سیامک" in answer
        assert r.user_model.current_belief("name")[0]["object"] == "سیامک"
    finally:
        r.close()



def test_explicit_name_not_rejected_just_because_it_is_also_an_adjective(tmp_path):
    r = make_runtime(tmp_path)
    try:
        r.handle("اسم من شاد است")
        r.handle("من خسته هستم")
        assert "شاد" in r.handle("اسم من چی بود؟")
    finally:
        r.close()



def test_lexical_suffix_does_not_invent_first_person_ownership(tmp_path):
    r = make_runtime(tmp_path)
    try:
        for line in ("رنگ بادام قهوه‌ای است", "رنگ گندم زرد است"):
            r.handle(line)
        facts = r.user_model.facts(limit=100)
        assert not any(row["predicate"].startswith("owned_property:") for row in facts)
        r.handle("رنگ ظرف آذر من قرمز است")
        assert "قرمز" in r.handle("رنگ ظرف آذر من چیه؟")
    finally:
        r.close()


def test_property_value_with_tool_verb_never_dispatches_tool(tmp_path, monkeypatch):
    r = make_runtime(tmp_path)
    try:
        def forbidden(*a, **k):
            raise AssertionError("personal property incorrectly routed to tool")
        monkeypatch.setattr(r.orchestrator.router, "choose", forbidden)
        monkeypatch.setattr(r.computer_use, "execute", forbidden)
        answer = r.handle("مدل ماشین من باز کن است")
        assert "باز کن" in answer
    finally:
        r.close()


def test_explicit_arbitrary_owned_entity_allows_attached_correction_after_restart(tmp_path):
    r=make_runtime(tmp_path)
    try:
        for noun,color in [("چمدان","سبز"),("گیره پرده","سفید"),("پایه چراغ","آبی")]:
            r.handle(f"رنگ {noun} من {color} است")
        r.handle("رنگ دوچرخه من زرد است")
        assert "قرمز" in r.handle("نه رنگ چمدانم قرمز است")
        assert "قرمز" in r.handle("رنگ چمدانم چیه؟")
        assert "صورتی" in r.handle("نه رنگ گیره پرده‌ام صورتی است")
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        a=r.handle("رنگ چمدانم چیه و رنگ دوچرخه‌ام چیه؟")
        assert "قرمز" in a and "زرد" in a and "سبز" not in a
        assert "صورتی" in r.handle("رنگ گیره پردهام چیه؟")
        assert "آبی" in r.handle("رنگ پایه چراغم چیه؟")
        assert r.user_model.owned_property("رنگ","چمدان")["source"]=="explicit_user_correction"
    finally:r.close()


def test_attached_unknown_and_literal_collision_never_write_ownership(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("رنگ باد من آبی است")
        r.handle("رنگ بادام قهوه‌ای است")
        assert r.user_model.owned_property("رنگ","باد")["object"]=="آبی"
        assert r.user_model.owned_property("رنگ","بادام") is None
        r.handle("رنگ گیره من سفید است")
        r.handle("رنگ گیرهم من سیاه است")
        a=r.handle("نه رنگ گیرهم قرمز است")
        assert "کدام" in a
        assert r.user_model.owned_property("رنگ","گیره")["object"]=="سفید"
        assert r.user_model.owned_property("رنگ","گیرهم")["object"]=="سیاه"
        r.handle("رنگ قطعم سبز است")
        assert r.user_model.owned_property("رنگ","قطع") is None
    finally:r.close()


def test_other_attribute_on_explicit_new_entity_uses_exact_owner(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("اسم سازه من مهر است")
        r.handle("جنس سازه‌ام چوب است")
        assert "چوب" in r.handle("جنس سازهام چیه؟")
        r.handle("مدل سازه من شهاب است")
        assert "شهاب" in r.handle("مدل سازه‌ام چیه؟")
    finally:r.close()
