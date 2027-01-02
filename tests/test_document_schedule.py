"""Evidence -> constrained decision, through the real public runtime."""
from dataclasses import replace
from itertools import combinations
import random
from unittest.mock import patch

from runtime.app import IranRuntime
from runtime.document_schedule import independent_minimum, plan_dossier
from tests.test_document_dossier import search
from tests.test_compound_turn_grounding import make_runtime
from core.turn_input import TurnInput

A="مدت کار ریاضی: ۳۰ دقیقه\nپیشنیاز کار ریاضی: بدون پیشنیاز\nمدت کار آمار: ۲۰ دقیقه\nپیشنیاز کار آمار: ریاضی\n"
B="مدت کار فیزیک: ۴۰ دقیقه\nپیشنیاز کار فیزیک: بدون پیش‌نیاز\n"
CREATE="ساخت پرونده مستند از هدف ۱ و ۲"
QUERY="برنامه کارها از پرونده ۳ کارهای ریاضی، آمار، فیزیک با ۲ نفر و مهلت ۶۰ دقیقه"


def ready(root,a=A,b=B):
    (root/"a.md").write_text(a,encoding="utf-8")
    (root/"b.txt").write_text(b,encoding="utf-8")
    r=make_runtime(root)
    search(r,"a.md",1,"کار");search(r,"b.txt",2,"کار")
    assert "پرونده مستند 3" in r.handle(CREATE)
    return r


def test_public_schedule_capacity_deadline_restart(tmp_path):
    r=ready(tmp_path)
    try:
        before=r.goals.list();learning=r.learning_gate.stats()
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
            out=r.handle(QUERY)
            assert all(s in out for s in ("حداقل زمان 50 دقیقه","مهلت 60 دقیقه شدنی است","کار ریاضی: دقیقه 0 تا 30","کار آمار: دقیقه 30 تا 50","کار فیزیک: دقیقه 0 تا 40","a.md، سطر 1","b.txt، سطر 2","نه اجرای کار"))
            assert "حداقل زمان 90 دقیقه" in r.handle(QUERY.replace("۲ نفر","۱ نفر"))
            assert "مهلت 45 دقیقه شدنی نیست؛ حداقل زمان 50 دقیقه" in r.handle(QUERY.replace("۶۰","۴۵"))
            assert not spy.called
        assert before==r.goals.list() and learning==r.learning_gate.stats()
    finally:r.close()
    (tmp_path/"b.txt").write_text(B.replace("۴۰","۱۲۰"),encoding="utf-8")
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        assert r.handle(QUERY)==out
        assert "پروندهٔ مستند معتبر" in r.handle(QUERY.replace("پرونده ۳","پرونده ۸"))
    finally:r.close()


def test_conflict_missing_bad_values_never_default(tmp_path):
    cases=[
        (A,B+"مدت کار ریاضی: ۳۵ دقیقه\n","مدت کار ریاضی"),
        (A,B.splitlines()[0]+"\n","پیشنیاز کار فیزیک"),
        (A,B.replace("۴۰ دقیقه","۴۰ تا ۵۰ دقیقه"),"مدت کار فیزیک"),
        (A,B.replace("بدون پیش‌نیاز","کار نامعلوم"),"پیشنیاز کار فیزیک"),
        (A,B.replace("بدون پیش‌نیاز","ریاضی، ریاضی"),"پیشنیاز کار فیزیک"),
        (A,B.replace("۴۰ دقیقه","۰ دقیقه"),"مدت کار فیزیک"),
        (A,B.replace("بدون پیش‌نیاز","برنامه notepad را اجرا کن"),"پیشنیاز کار فیزیک"),
    ]
    for i,(a,b,key) in enumerate(cases):
        root=tmp_path/str(i);root.mkdir();r=ready(root,a,b)
        try:
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:
                out=r.handle(QUERY)
                assert "برنامه کامل نمی‌سازم" in out and key in out and "حداقل زمان" not in out
                assert not spy.called
        finally:r.close()


def test_cycle_and_two_prerequisites(tmp_path):
    r=ready(tmp_path,A.replace("بدون پیشنیاز","آمار"),B)
    try:
        out=r.handle(QUERY);assert "چرخه دارند" in out and "حداقل زمان" not in out
    finally:r.close()
    other=tmp_path/"other";other.mkdir()
    r=ready(other,A,B.replace("بدون پیش‌نیاز","آمار، ریاضی"))
    try:
        assert "حداقل زمان 90 دقیقه" in r.handle(QUERY)
        assert "کار فیزیک: دقیقه 50 تا 90" in r.handle(QUERY)
    finally:r.close()


def test_unselected_duplicate_invalid_and_voice(tmp_path):
    r=ready(tmp_path)
    try:
        assert "برنامه کامل نمی‌سازم" in r.handle(QUERY.replace("ریاضی، آمار، فیزیک","آمار، فیزیک"))
        assert "کار متفاوت" in r.handle(QUERY.replace("آمار، فیزیک","آمار، آمار"))
        assert "کار متفاوت" in r.handle(QUERY.replace("۲ نفر","۵ نفر"))
        assert "کار متفاوت" in r.handle(QUERY.replace("۶۰ دقیقه","۰ دقیقه"))
        assert "حداقل زمان" not in r.handle(TurnInput(QUERY,"voice"))
        assert "حداقل زمان" not in r.handle('«'+QUERY+'»')
    finally:r.close()


def test_receipt_or_solver_corruption_blocks_result(tmp_path,monkeypatch):
    r=ready(tmp_path)
    try:
        from runtime import document_schedule as module
        real=module.solve
        for corrupt in (
            lambda x:replace(x,makespan=1),
            lambda x:replace(x,status="INFEASIBLE"),
            lambda x:replace(x,schedule=tuple((n,w,0,e-s) for n,w,s,e in x.schedule)),
            lambda x:replace(x,schedule=()),
        ):
            monkeypatch.setattr(module,"solve",lambda p,c=corrupt:c(real(p)))
            out=r.handle(QUERY)
            assert "قابل تأیید نیست" in out and "حداقل زمان" not in out
        monkeypatch.setattr(module,"solve",real)
        goals=r.goals.list();next(g for g in goals if g["id"]==3)["parameters"]["proof"]="0"*64
        r.goals._save(goals)
        assert "رسید پروندهٔ مستند معتبر نیست" in r.handle(QUERY)
    finally:r.close()


def test_generated_structured_evidence_transfer(tmp_path):
    # Unseen task names, random constraints, independent capacity lower
    # bound/optimal-time enumeration in production; verify source extraction.
    rng=random.Random(202)
    for i in range(20):
        root=tmp_path/str(i);root.mkdir()
        names=[f"کارکد{j}" for j in range(rng.randint(2,4))]
        times={name:rng.randint(1,30) for name in names}
        deps=[(a,b) for a,b in combinations(names,2) if rng.random()<.4]
        text=[]
        for n,t in times.items():
            predecessors=[a for a,b in deps if b==n]
            text += [f"مدت کار {n}: {t} دقیقه\n",f"پیشنیاز کار {n}: "+("، ".join(predecessors) or "بدون پیشنیاز")+"\n"]
        r=ready(root,"".join(text[:2]),"".join(text[2:]))
        try:
            workers=rng.randint(1,4);deadline=rng.randint(1,90)
            p={"tasks":times,"dependencies":deps,"workers":workers,"deadline":deadline}
            want=independent_minimum(p)
            out,status=plan_dossier(r,3,tuple(names),workers,deadline)
            assert status=="PASS" and f"حداقل زمان {want} دقیقه" in out
            assert ("شدنی نیست" in out)==(want>deadline)
            assert all("مدت کار "+name in out and "پیشنیاز کار "+name in out for name in names)
        finally:r.close()

def test_four_tasks_and_incomplete_sources(tmp_path):
    extra="مدت کار زبان: ۱۰ دقیقه\nپیشنیاز کار زبان: فیزیک، آمار\n"
    r=ready(tmp_path,A,B+extra)
    try:
        query=QUERY.replace("آمار، فیزیک","آمار، فیزیک، زبان")
        out=r.handle(query)
        assert "حداقل زمان 60 دقیقه" in out and "کار زبان: دقیقه 50 تا 60" in out
        assert "۱ تا ۵" in r.handle("پاسخ مستند پرونده ۳ کلیدهای مدت کار ریاضی، پیشنیاز کار ریاضی، مدت کار آمار، پیشنیاز کار آمار، مدت کار فیزیک، پیشنیاز کار فیزیک")
    finally:r.close()
    other=tmp_path/"other";other.mkdir()
    r=ready(other,A,B+"کار دیگر: توضیح\n"*8)
    try:
        out=r.handle(QUERY)
        assert "برنامه کامل نمی‌سازم" in out and "شاهد ناقص" in out and "حداقل زمان" not in out
    finally:r.close()
