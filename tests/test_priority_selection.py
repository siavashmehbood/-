"""Priority selection is a bounded, independently verified recommendation."""
from dataclasses import replace
from itertools import product
import random
from unittest.mock import patch
from core.inspection_goal import InspectionIntent
from core.progress_followup import KEY,classify_progress
from core.turn_input import TurnInput
from evaluation.priority_selection_demo import run,PROJECT_A,PROJECT_B,WEIGHTS
from runtime.priority_selection import checked_selection
from runtime.document_progress import dispatch_document_progress
from tests.test_document_dossier import search
from tests.test_compound_turn_grounding import make_runtime

def ready(root):
    (root/"a.txt").write_text(PROJECT_A,encoding="utf-8")
    (root/"b.md").write_text(PROJECT_B,encoding="utf-8")
    r=make_runtime(root);search(r,"a.txt",1,"کار");search(r,"b.md",2,"کار")
    assert "پرونده مستند 3" in r.handle("ساخت پرونده مستند از هدف ۱ و ۲")
    assert "برنامه مستند 4" in r.handle("شروع پیگیری برنامه کارها از پرونده ۳ کارهای خواندن سند، تحلیل نیاز، بررسی ریسک، نوشتن خلاصه با ۱ نفر و مهلت ۶۰ دقیقه")
    return r

def test_public_priority_demo():
    d=run();assert d["passed"],[t for t in d["transcript"] if not t["passed"]]

def test_explicit_priority_and_scope_are_read_only(tmp_path):
    r=ready(tmp_path)
    try:
        r.handle("اسم من رها است");r.handle("وضعیت برنامه مستند ۴")
        before=r.goals.list();gate=r.learning_gate.stats();facts=r.knowledge.stats();xp=r.effect_learning.stats()["xp"]
        prefix="با یک نفر و سی و پنج دقیقه باقی مونده بهترین کارها "
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected execution")):
            assert "اولویت را حدس نمی‌زنم" in r.handle(prefix+"چیه؟")
            assert "هم امتیاز لازم است" in r.handle(prefix+"با امتیازهای خواندن سند ۵ چیه؟")
            for invalid in ("خواندن سند ۵، خواندن سند ۶، تحلیل نیاز ۸، بررسی ریسک ۳",
                            "کار نامعلوم ۵، تحلیل نیاز ۸، بررسی ریسک ۳، نوشتن خلاصه ۲",
                            "خواندن سند ۰، تحلیل نیاز ۸، بررسی ریسک ۳، نوشتن خلاصه ۲",
                            "خواندن سند ۱۰۱، تحلیل نیاز ۸، بررسی ریسک ۳، نوشتن خلاصه ۲"):
                out=r.handle(prefix+"با امتیازهای "+invalid+" چیه؟")
                assert "نام هر کار باقی‌مانده" in out and "انتخاب پیشنهادی" not in out
            assert "اولویت را حدس نمی‌زنم" in r.handle(prefix+"با امتیازهای خواندن سند چقدری چیه؟")
            out=r.handle(TurnInput(prefix+"با امتیازهای "+WEIGHTS+" چیه؟","voice"))
            assert "مجموع امتیاز = 10" in out
            assert "تعداد انتخاب = 2" in out and "کارهای به تعویق افتاده" in out
            assert before==r.goals.list() and not spy.called
            # Quotes/compound/hidden and negative requests are not priority selections.
            for bad in ("«"+prefix+"با اولویت برابر چیه؟»",prefix+"با اولویت برابر چیه؟ و ماشین حساب رو باز کن",
                        prefix+"با امتیازهای خواندن سند ۲\u200b۰، تحلیل نیاز ۸ چیه؟",
                        "نگفتم "+prefix+"با اولویت برابر چیه؟"):
                r.handle("وضعیت برنامه مستند ۴")
                assert classify_progress(bad,active=True) is None
                out=r.handle(bad)
                assert "انتخاب پیشنهادی" not in out and r.goals.list()==before
            assert "برنامهٔ فعال مشخص نیست" in r.handle("در همین برنامه "+prefix+"با اولویت برابر چیه؟")
            assert "مجموع امتیاز = 2" in r.handle("انتخاب کارهای برنامه ۴ با ۱ نفر و ۳۵ دقیقه باقی مانده با اولویت برابر")
            assert not spy.called and before==r.goals.list()
        assert gate==r.learning_gate.stats() and facts==r.knowledge.stats() and xp==r.effect_learning.stats()["xp"]
        assert r.user_model.current_belief("name")[0]["object"]=="رها"
    finally:r.close()

def test_stale_scope_and_corrupt_source_no_recommendation(tmp_path):
    r=ready(tmp_path)
    try:
        prefix="با یک نفر و سی و پنج دقیقه باقی مونده بهترین کارها با اولویت برابر چیه؟"
        # A report in another ingress changes the exact progress context.
        dispatch_document_progress(r,InspectionIntent("document_progress_done",goal_id=4,subject="خواندن سند"))
        before=r.goals.list()
        out=r.handle(prefix)
        assert "زمینه یا گزارش برنامه تغییر کرده" in out and "انتخاب پیشنهادی" not in out and KEY not in r.dialogue.state.references
        assert r.goals.list()==before
        r.handle("وضعیت برنامه مستند ۴")
        out=r.handle("با یک نفر و سی و پنج دقیقه باقی مونده بهترین کارها با امتیازهای "+WEIGHTS+" چیه؟")
        assert "کار تکمیل‌شده" in out and "انتخاب پیشنهادی" not in out
        out=r.handle(prefix);assert "تعداد انتخاب = 2" in out
        rows=r.goals.list();next(x for x in rows if x["id"]==3)["parameters"]["proof"]="0"*64;r.goals._save(rows)
        out=r.handle(prefix)
        assert "قابل تأیید نیست" in out or "رسید" in out
        assert "انتخاب پیشنهادی" not in out and r.goals.list()==rows
    finally:r.close()

def brute_time(names,tasks,deps,workers):
    """Independent tiny integer-time oracle without worker order enumerations.

    For any integral start times, capacity is the overlap count. Such
    intervals can be assigned to workers whenever concurrency <= workers.
    """
    if not names:return 0
    horizon=sum(tasks[n] for n in names)
    selected=set(names);edges=[(a,b) for a,b in deps if b in selected]
    best=horizon
    for starts in product(*(range(horizon-tasks[n]+1) for n in names)):
        start=dict(zip(names,starts));end={n:start[n]+tasks[n] for n in names}
        makespan=max(end.values())
        if makespan>=best:continue
        if any(end[a]>start[b] for a,b in edges):continue
        if any(sum(start[n]<=t<end[n] for n in names)>workers for t in range(makespan)):continue
        best=makespan
    return best

def test_independent_random_dag_subsets():
    rng=random.Random(216)
    for _ in range(100):
        names=tuple("ابجد"[:rng.randint(1,4)])
        tasks={n:rng.randint(1,3) for n in names}
        deps=[(a,b) for i,a in enumerate(names) for b in names[i+1:] if rng.randrange(3)==0]
        w=rng.randint(1,4);limit=rng.randint(1,12)
        weights={n:rng.randint(1,5) for n in names} if rng.randrange(2) else {n:1 for n in names}
        p={"tasks":tasks,"dependencies":deps,"workers":w,"deadline":limit}
        # Enumerate each work inclusion vector independently.
        table={}
        for mask in product((False,True),repeat=len(names)):
            selected=tuple(sorted(n for n,yes in zip(names,mask) if yes))
            if any(b in selected and a not in selected for a,b in deps):continue
            table[selected]=(sum(weights[n] for n in selected),brute_time(selected,tasks,deps,w))
        feasible=[(names,v) for names,v in table.items() if v[1]<=limit]
        score=max(v[0] for _,v in feasible)
        ties=sorted((n for n,v in feasible if v[0]==score),key=lambda n:(table[n][1],n))
        result=checked_selection(p,weights)
        assert {c.names:(c.score,c.minutes) for c in result.candidates}==table
        assert result.chosen.names==ties[0] and tuple(c.names for c in result.alternatives)==tuple(ties)

def test_corrupted_optimizer_no_false_claim(tmp_path,monkeypatch):
    from runtime import priority_selection as module
    r=ready(tmp_path);original=r.goals.list();real=module.optimize
    q="انتخاب کارهای برنامه ۴ با ۱ نفر و ۳۵ دقیقه باقی مانده با اولویت برابر"
    try:
        for fn in (lambda result:replace(result,candidates=result.candidates[:-1]),
                   lambda result:replace(result,chosen=replace(result.chosen,score=999)),
                   lambda result:replace(result,alternatives=()),
                   lambda result:replace(result,candidates=tuple(replace(c,schedule=()) if c.names else c for c in result.candidates))):
            monkeypatch.setattr(module,"optimize",lambda p,w,f=fn:f(real(p,w)))
            out=r.handle(q)
            assert "قابل تأیید نیست" in out and "انتخاب پیشنهادی" not in out and KEY not in r.dialogue.state.references
            assert r.goals.list()==original
    finally:r.close()
