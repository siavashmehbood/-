"""Public-runtime incomplete plan collection, scope and independent payload checks."""
from copy import deepcopy
from pathlib import Path
import random
from unittest.mock import patch

import pytest

from core.user_plan import KEY as PREVIEW_KEY
from core.user_plan_draft import KEY, parse_partial, missing, complete, patch_reply, apply_patch, restore_draft, to_payload
from core.turn_input import TurnInput
from evaluation.user_plan_draft_demo import GOAL, OTHER, run
from evaluation.user_plan_demo import CONFIRM, token
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime


def test_public_draft_demo():
    outcome=run()
    assert outcome["passed"],[t for t in outcome["transcript"] if not t["passed"]]


def test_draft_exact_scope_no_mutation_or_learning(tmp_path):
    r=make_runtime(tmp_path)
    try:
        gate=r.learning_gate.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            r.handle(GOAL)
            assert r.goals.list()==[] and KEY in r.dialogue.state.references
            original=deepcopy(r.dialogue.state.references[KEY])
            r.handle("مدت کار بررسی داده: ۱۳ دقیقه")
            scope=r.dialogue.state.references[KEY]
            assert scope["asked"]==["workers",""] and scope["draft"]["tasks"][0]["duration"]==13
            assert "تعداد نفر چند نفر است" in r.handle("بعد از گردآوری داده")
            assert r.dialogue.state.references[KEY]==scope
            assert "نام کار یا فیلد" in r.handle("مدت کار کار نامعلوم: ۳ دقیقه")
            assert r.dialogue.state.references[KEY]==scope
            # Scope checksum and ordered asked field are independently reconstructed.
            for mutation in ("asked","digest","version","draft"):
                forged=deepcopy(original)
                if mutation=="asked":forged["asked"]=["deadline",""]
                elif mutation=="digest":forged["digest"]="0"*64
                elif mutation=="version":forged["version"]=True
                else:forged["draft"]["deadline"]=77
                r.dialogue.state.references[KEY]=forged
                result=r.handle("۲ نفر")
                assert any(s in result for s in ("قابل تأیید نیست","معتبر نیست")) and KEY not in r.dialogue.state.references
                assert r.goals.list()==[]
            # Even a complete proposal remains a preview, not a goal.
            r.handle(GOAL)
            for q in ("۲ نفر","۵۰ دقیقه","۱۳","بعد از بررسی داده"):a=r.handle(q)
            assert "پیش‌نمایش برنامه کاربر" in a and KEY not in r.dialogue.state.references and PREVIEW_KEY in r.dialogue.state.references
            assert r.goals.list()==[]
            p=deepcopy(r.dialogue.state.references[PREVIEW_KEY])
            r.dialogue.state.references[PREVIEW_KEY]["receipt_proof"]="0"*64
            assert "قابل تأیید نیست" in r.handle("مهلت: ۶۰ دقیقه")
            assert r.goals.list()==[] and PREVIEW_KEY not in r.dialogue.state.references
            r.dialogue.state.references[PREVIEW_KEY]=p
            b=r.handle("مهلت: ۶۰ دقیقه")
            assert token(b)!=token(a) and "مهلت 60 دقیقه" in b
            assert r.goals.list()==[]
            assert "برنامه کاربر 1" in r.handle(CONFIRM+token(b))
            assert len(r.goals.list())==1
            row=r.goals.list()[0]["parameters"]["receipt"]
            assert row["declared"]["deadline"]==60 and row["declared"]["workers"]==2
            assert row["tasks"]=={"گردآوری داده":20,"بررسی داده":13,"نوشتن گزارش":10}
            assert not spy.called
        assert r.learning_gate.stats()==gate and r.effect_learning.stats()["xp"]==xp
    finally:r.close()


@pytest.mark.parametrize("bad",[
    "«دو نفر»","دو نفر؟","دو نفر\nسلام","۲\u200b نفر","دو نفر؛ باز کردن ماشین حساب",
    "بعد از بررسی داده؛ ماشین حساب رو باز کن","اگر دو نفر","نه دو نفر","گفتم دو نفر","سلام",
    "۳+۴ چند میشه؟","پایتون چیه؟"
])
def test_unrelated_quote_mixed_or_hidden_expire_draft(tmp_path,bad):
    r=make_runtime(tmp_path)
    try:
        r.handle(GOAL)
        assert KEY in r.dialogue.state.references
        with patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            r.handle(bad)
        assert KEY not in r.dialogue.state.references and PREVIEW_KEY not in r.dialogue.state.references
        assert r.goals.list()==[]
        out=r.handle("دو نفر")
        assert "پیش‌نویس هدف" not in out and KEY not in r.dialogue.state.references
    finally:r.close()


@pytest.mark.parametrize("value",["۲۰ دقیقه","بعد از بررسی داده","۲۰","۲ نفر"])
def test_voice_never_advances_draft(tmp_path,value):
    r=make_runtime(tmp_path)
    try:
        r.handle(GOAL)
        out=r.handle(TurnInput(value,"voice"))
        assert "هنوز اجرا نشده" in out and KEY not in r.dialogue.state.references
        assert r.goals.list()==[]
    finally:r.close()


def test_new_plan_replaces_scope_and_restart_is_exact(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle(GOAL);r.handle("دو نفر")
        assert "مطالعه هندسه" in r.handle(OTHER)
        r.close();r=IranRuntime(tmp_path)
        a=r.handle("۲۵")
        assert "مطالعه هندسه" in a and "حداقل زمان 15 دقیقه" in a and "گردآوری داده" not in a
        assert "برنامه کاربر 1" in r.handle(CONFIRM+token(a))
        assert r.goals.list()[0]["parameters"]["receipt"]["declared"]["goal"]=="مطالعه هندسه"
    finally:r.close()


def test_generated_partial_inputs_fill_only_intended_fields():
    rng=random.Random(219)
    names=("مرور منابع","تنظیم جدول","بررسی نتیجه","نوشتن متن")
    for _ in range(100):
        n=rng.randint(2,4); workers=rng.randint(1,4);deadline=rng.randint(10,90)
        durations={name:rng.randint(1,20) for name in names[:n]}
        deps={name:tuple(names[j] for j in range(i) if rng.randrange(2)) for i,name in enumerate(names[:n])}
        show_w=rng.randrange(2);show_dead=rng.randrange(2)
        heading="پیش نویس برنامه هدف تحلیل داده"+(f" با {workers} نفر" if show_w else "")+(f" و مهلت {deadline} دقیقه" if show_w and show_dead else f" با مهلت {deadline} دقیقه" if show_dead else "")
        rows=[]
        for name in names[:n]:
            show_m=rng.randrange(2);show_p=rng.randrange(2)
            rows.append(f"کار {name}: "+(f"{durations[name]} دقیقه" if show_m else "")+(" "+("بعد از "+"، ".join(deps[name]) if deps[name] else "بدون پیشنیاز") if show_p else ""))
        rng.shuffle(rows)
        d=parse_partial(heading+": "+"؛ ".join(rows))
        d=restore_draft(to_payload(d))
        while missing(d):
            field,name=missing(d)[0]
            values={"workers":f"{workers} نفر","deadline":f"{deadline} دقیقه","duration":str(durations.get(name,1)),
                    "prerequisites":"بعد از "+"، ".join(deps.get(name,())) if deps.get(name) else "بدون پیشنیاز"}
            current=deepcopy(to_payload(d))
            p=patch_reply(values[field],active=True)
            d=apply_patch(d,p)
            new=to_payload(d)
            if field in {"workers","deadline"}:current[field]=new[field]
            else:
                for row in current["tasks"]:
                    if row["name"]==name:row[field]=next(t[field] for t in new["tasks"] if t["name"]==name)
            assert current==new
        plan=complete(d)
        assert plan.workers==workers and plan.deadline==deadline
        assert dict((n,m) for n,m,_ in plan.tasks)==durations
        assert {n:set(p) for n,_,p in plan.tasks}=={n:set(p) for n,p in deps.items()}


def test_complete_infeasible_direct_request_can_be_corrected(tmp_path):
    r=make_runtime(tmp_path)
    try:
        q="برنامه ریزی هدف آماده سازی جزوه با ۱ نفر و مهلت ۱۰ دقیقه: کار مطالعه: ۱۵ دقیقه بدون پیشنیاز؛ کار تمرین: ۱۰ دقیقه بعد از مطالعه"
        a=r.handle(q)
        assert "حداقل زمان 25 دقیقه" in a and KEY in r.dialogue.state.references and PREVIEW_KEY not in r.dialogue.state.references
        b=r.handle("مهلت رو ۳۰ دقیقه کن")
        assert "پیش‌نمایش برنامه کاربر" in b and "مهلت 30 دقیقه شدنی" in b
        assert r.goals.list()==[]
        assert "برنامه کاربر 1" in r.handle(CONFIRM+token(b))
    finally:r.close()
