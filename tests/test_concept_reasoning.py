"""Grounded composition, transfer and independent assertion boundaries."""
from unittest.mock import patch
from runtime.app import IranRuntime
from core.concept_reasoning import Fact,select
from tests.test_compound_turn_grounding import make_runtime
from tests.test_approved_reasoning_transfer import queue,approve


def test_public_comparisons_cause_source_and_restart(tmp_path):
    r=make_runtime(tmp_path)
    try:
        knowledge=r.knowledge.stats();gate=r.learning_gate.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            out=r.handle("فرق پایتون و Django چیه؟")
            assert all(s in out for s in ("زبان برنامه","چارچوب وب","Django از پایتون","docs.python.org","djangoproject.com"))
            assert r.dialogue.last_trace.verification_status=="PASS"
            out=r.handle("فرق جنگو و فلسک چیه؟")
            assert "نوع: هر دو، چارچوب وب" in out and "زبان پایه: هر دو، پایتون" in out and "WSGI" in out
            out=r.handle("فرق تبخیر و میعان چیه؟")
            assert "مایع به گاز" in out and "گاز به مایع" in out
            out=r.handle("فرق تبخیر و جوشیدن چیه؟")
            assert "کمتر از نقطه جوش" in out and "فشار بخار تعادلی" in out
            out=r.handle("چرا آب تبخیر می‌شود؟")
            assert all(t in out for t in ("مولکول","انرژی","جاذبه","سطح","مایع به گاز","کمتر از نقطه جوش","openstax.org"))
            assert r.dialogue.last_trace.reasoning_status=="CONCEPT_EVIDENCE"
            assert not spy.called
        assert r.knowledge.stats()==knowledge and r.learning_gate.stats()==gate and r.effect_learning.stats()["xp"]==xp
    finally:r.close()
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        source=r.handle("از کجا می‌دونی؟");assert "openstax.org" in source
        assert "docs.python.org" not in source
        assert "فشار بخار" in r.handle("چرا آب می‌جوشد؟")
        assert "مولکول‌های بخار" in r.handle("سازوکار میعان چیست؟")
        assert r.handle("فرق پایتون و گالینور چیه؟").startswith("UNKNOWN:")
        assert r.handle("مقایسه مفهومی دستگاه نارد و دستگاه گالینور").startswith("UNKNOWN:")
    finally:r.close()


def test_curated_conflict_missing_and_fake_tag(tmp_path):
    r=make_runtime(tmp_path)
    try:
        with r.learning_gate.bypass():
            r.knowledge.add_fact("Django","concept:نوع","نوع جعلی",.99,"curated_concept_seed:django_intro")
            r.knowledge.add_fact("گالینور","concept:نوع","چارچوب وب",.99,"curated_concept_seed:django_intro")
        out=r.handle("فرق پایتون و Django چیه؟")
        assert "نوع: شواهد متعارض" in out and "نوع جعلی" not in out
        assert r.handle("فرق پایتون و گالینور چیه؟").startswith("UNKNOWN:")
        r.knowledge.facts=[f for f in r.knowledge.facts if not (f["subject"]=="تبخیر" and f["predicate"]=="concept:سازوکار ۲")]
        out=r.handle("چرا آب تبخیر می‌شود؟")
        assert out.startswith("UNKNOWN:") and "مولکول" not in out
        assert "openstax.org" not in r.handle("از کجا مطمئنی؟")
    finally:r.close()


def test_new_approved_concepts_composed_after_review(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=queue(r,"نوا","نوع نوا: ابزار اندازه گیری است.")
        b=queue(r,"تارا","نوع تارا: ابزار اندازه گیری است.")
        c=queue(r,"نوا","کاربرد نوا: اندازه گیری طول است.")
        d=queue(r,"تارا","کاربرد تارا: اندازه گیری جرم است.")
        q="مقایسه مفهومی نوا و تارا"
        assert r.handle(q).startswith("UNKNOWN:")
        for pid in (a,b,c,d):approve(r,pid)
        out=r.handle(q)
        assert "نوع: هر دو، ابزار اندازه گیری" in out and "اندازه گیری طول" in out and "اندازه گیری جرم" in out,out
        assert "example.org" in r.handle("از کجا مطمئنی؟")
        approve(r,queue(r,"نوا","نوع نوا: وسیله نقلیه است."))
        out=r.handle(q)
        assert "نوع: شواهد متعارض" in out and "اندازه گیری طول" in out
        # A normal user utterance cannot create this typed authority.
        r.handle("نوع گالینور: ابزار اندازه گیری است.")
        assert r.handle("مقایسه مفهومی نوا و گالینور").startswith("UNKNOWN:")
    finally:r.close()


def test_independent_selection_oracle():
    import random
    rng=random.Random(206)
    for _ in range(200):
        rows=[Fact("نوا","نوع",rng.choice(("A","B","C")),"fixture",rng.choice((True,False)),blocked=rng.random()<.1)
              for _ in range(rng.randrange(7))]
        yes={f.value for f in rows if f.positive};no={f.value for f in rows if not f.positive}
        expected="conflict" if any(f.blocked for f in rows) or len(yes)>1 or bool(yes&no) else "ok" if yes else "missing"
        status,f=select(rows,"نوا","نوع");assert status==expected
        if status=="ok":assert f.value==next(iter(yes))
        else:assert f is None

def test_compound_provenance_per_unit_and_missing_mechanism_step(tmp_path):
    r=make_runtime(tmp_path)
    try:
        out=r.handle("فرق پایتون و Django چیه؟ و پایتخت فرانسه کجاست؟")
        assert "چارچوب وب" in out and "پاریس" in out
        assert r.dialogue.last_trace.reasoning_status=="COMPOUND_SOLVED"
        source=r.handle("از کجا می‌دونی؟")
        assert "1) «چارچوب وب»" in source and "2) «پاریس»" in source
        assert "2) «پاریس»: دانش پایهٔ محلی" in source
        out=r.handle("چرا آب تبخیر می‌شود؟ و ۷+۵ چند می‌شود؟")
        assert "مولکول" in out and "7+5 = 12" in out
        r.knowledge.facts=[f for f in r.knowledge.facts if not (f["subject"]=="تبخیر" and f["predicate"]=="concept:سازوکار ۳")]
        assert r.handle("چرا آب تبخیر می‌شود؟").startswith("UNKNOWN:")
    finally:r.close()
