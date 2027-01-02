"""Independent and runtime acceptance for historical grade-target decisions."""
from dataclasses import replace
from fractions import Fraction as F
from itertools import product
import random
from unittest.mock import patch

from runtime.app import IranRuntime
from core.turn_input import TurnInput
from runtime.document_grade_target import Component,Problem,checked_plan,fmt
from evaluation.grade_target_demo import COURSE,RUBRIC,MARKS,NAMES,query
from tests.test_document_dossier import search
from tests.test_compound_turn_grounding import make_runtime

def ready(root,rubric=RUBRIC,marks=MARKS,extra=None):
    files=[("rubric.txt",rubric),("marks.md",marks)]
    if extra is not None:files.append(("extra.txt",extra))
    for path,body in files:(root/path).write_text(body,encoding="utf-8")
    r=make_runtime(root);r.internet_access.disable()
    for i,(path,_) in enumerate(files,1):search(r,path,i,COURSE)
    gid=len(files)+1
    assert f"پرونده مستند {gid}" in r.handle("ساخت پرونده مستند از هدف "+" و ".join(map(str,range(1,gid))))
    return r,gid

def test_public_target_revision_no_mutation_restart(tmp_path):
    r,gid=ready(tmp_path);q=query(gid,17)
    try:
        goals=r.goals.list();states=r.autonomous_supervisor.goal_runner.snapshot()
        gate=r.learning_gate.stats();facts=r.knowledge.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            out=r.handle(q)
            assert all(x in out for x in ("میانگین لازم = 18.8","پایانترم: 19 از 20","نمره کل پیشنهادی = 17.1",
                "بازه نمره کل با رعایت حداقل‌ها و گام فرضی: 12.6 تا 17.6","rubric.txt، سطر 6","marks.md، سطر 3","هیچ نمره یا فایلی تغییر نکرد"))
            assert "هدف شدنی نیست" in r.handle(query(gid,18))
            assert "پایانترم: 10 از 20" in r.handle(query(gid,4))
            assert "پایانترم: 17 از 20" in r.handle(query(gid,"16","0.5"))
            assert "نمره کل = 16.6" in r.handle(query(gid,16,fixed=" با فرض نمره بخش پایانترم 18 از 20"))
            assert "فرض نمره فقط" in r.handle(query(gid,16,fixed=" با فرض نمره بخش تمرین 20 از 20"))
            assert "روی گام انتخابی" in r.handle(query(gid,16,fixed=" با فرض نمره بخش پایانترم 18.1 از 20"))
            assert not spy.called
        assert goals==r.goals.list() and states==r.autonomous_supervisor.goal_runner.snapshot()
        assert gate==r.learning_gate.stats() and facts==r.knowledge.stats() and xp==r.effect_learning.stats()["xp"]
    finally:r.close()
    (tmp_path/"marks.md").write_text(MARKS.replace("16 از 20","ثبت نشده"),encoding="utf-8")
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        assert r.handle(q)==out
        search(r,"marks.md",4,COURSE)
        assert "پرونده مستند 5" in r.handle("ساخت پرونده مستند از هدف ۱ و ۲ و ۴")
        conflict=r.handle(query(5,16))
        assert "ناسازگار" in conflict and "نمره کل پیشنهادی =" not in conflict
        assert "پرونده مستند 6" in r.handle("ساخت پرونده مستند از هدف ۱ و ۴")
        revised=r.handle(query(6,16))
        assert "تمرین: 16.5 از 20" in revised and "پایانترم: 16.5 از 20" in revised and "نمره کل پیشنهادی = 16" in revised
        assert "تمرین: 10.75" in revised and "پایانترم: 14.5" in revised and "برنامهٔ همزمان نیستند" in revised
        scenario=r.handle(query(6,16,fixed=" با فرض نمره بخش تمرین 12 از 20"))
        assert "پایانترم: 19.25 از 20" in scenario and "نمره کل پیشنهادی = 16.025" in scenario
        fail=r.handle(query(6,16,fixed=" با فرض نمره بخش پایانترم 9 از 20"))
        assert "شرط حداقل" in fail and "هدف شدنی نیست" in fail and "نمره کل پیشنهادی =" not in fail
    finally:r.close()

def test_missing_conflicting_invalid_evidence(tmp_path):
    cases=(
        (RUBRIC,"\n".join(MARKS.splitlines()[:-1])+"\n",None,"نمره بخش پایانترم آمار"),
        (RUBRIC.replace("0 تا 20","0 تا 100"),MARKS,None,"مقیاس نمره"),
        (RUBRIC.replace("50 درصد","45 درصد"),MARKS,None,"100 درصد"),
        (RUBRIC.replace("50 درصد","50 امتیاز"),MARKS,None,"وزن بخش پایانترم"),
        (RUBRIC.replace("10 از 20",""),MARKS,None,"حداقل بخش پایانترم"),
        (RUBRIC,MARKS.replace("ثبت نشده","0"),None,"نمره بخش پایانترم"),
        (RUBRIC,MARKS+"نمره بخش تمرین آمار: 17 از 20\n",None,"ناسازگار"),
        (RUBRIC.replace("حداقل بخش پایانترم آمار: 10 از 20\n",""),MARKS,"حداقل بخش پایانترم آمار: 10 از 20\n","یک رسید ضابطه"),
        (RUBRIC+"آمار توضیح: یادداشت\n"*3,MARKS,None,"شاهد ناقص"),
    )
    for i,(rubric,marks,extra,need) in enumerate(cases):
        root=tmp_path/str(i);root.mkdir();r,gid=ready(root,rubric,marks,extra)
        try:
            out=r.handle(query(gid,16))
            assert "داده قطعی کافی نیست" in out and need in out and "نمره کل پیشنهادی =" not in out,(i,out)
        finally:r.close()

def test_known_failed_minimum_and_all_completed(tmp_path):
    rub=RUBRIC.replace("حداقل بخش میانترم آمار: 0","حداقل بخش میانترم آمار: 15")
    r,gid=ready(tmp_path,rub,MARKS.replace("ثبت نشده","20 از 20"))
    try:
        out=r.handle(query(gid,12));assert "هدف شدنی نیست" in out and "بخش‌های زیر حداقل: میانترم" in out and "نمره کل پیشنهادی =" not in out
    finally:r.close()
    root=tmp_path/"complete";root.mkdir();r,gid=ready(root,RUBRIC,MARKS.replace("ثبت نشده","20 از 20"))
    try:
        assert "نمره کل = 17.6" in r.handle(query(gid,17))
        assert "هدف شدنی نیست" in r.handle(query(gid,18))
    finally:r.close()

def test_four_components_non_integer_weights_and_limits(tmp_path):
    rub=("مقیاس نمره آمار: 0 تا 20\nوزن بخش اول آمار: 12.5 درصد\nحداقل بخش اول آمار: 0 از 20\n"
         "وزن بخش دوم آمار: 12.5 درصد\nحداقل بخش دوم آمار: 0 از 20\n")
    extra=("وزن بخش سوم آمار: 25 درصد\nحداقل بخش سوم آمار: 0.2 از 20\n"
           "وزن بخش چهارم آمار: 50 درصد\nحداقل بخش چهارم آمار: 9.1 از 20\n")
    marks=("نمره بخش اول آمار: 10 از 20\nنمره بخش دوم آمار: 14 از 20\n"
           "نمره بخش سوم آمار: ثبت نشده\nنمره بخش چهارم آمار: ثبت نشده\n")
    names="اول، دوم، سوم، چهارم";r,gid=ready(tmp_path,rub,marks,extra)
    try:
        q=query(gid,15,step="0.5",names=names);out=r.handle(q)
        assert "سوم: 16 از 20" in out and "چهارم: 16 از 20" in out and "نمره کل پیشنهادی = 15" in out
        assert "بازه نمره کل با رعایت حداقل‌ها و گام فرضی: 7.875 تا 18" in out
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            for bad in (q+" و ماشین حساب رو باز کن","«"+q+"»",q.replace("15","1\u200b5"),
                q.replace(names,"اول، دوم"),q.replace(names,"اول، اول"),q.replace("پرونده 4","پرونده 9"),q.replace("هدف 15","هدف 21"),q.replace("گام 0.5","گام 0.3")):
                assert "نمره کل پیشنهادی =" not in r.handle(bad),bad
            assert not spy.called
        assert "نمره کل پیشنهادی =" not in r.handle(TurnInput(q,"voice"))
        assert "۱ تا ۵" in r.handle("پاسخ مستند پرونده ۴ کلیدهای مقیاس نمره آمار، وزن بخش اول آمار، حداقل بخش اول آمار، نمره بخش اول آمار، وزن بخش دوم آمار، حداقل بخش دوم آمار")
    finally:r.close()

def independent_product_oracle(p):
    # For a bounded held-out set, enumerate actual grade vectors (not cap
    # candidates or the production algebra). Record optimal max and conditional
    # component minima from all satisfying assignments.
    fixed=dict([p.fixed]) if p.fixed else {}
    grid=[i*p.step for i in range(int(20/p.step)+1)]
    choices=[];unknown=[]
    for c in p.components:
        if c.score is not None:choices.append([c.score])
        elif c.name in fixed:choices.append([fixed[c.name]])
        else:choices.append(grid);unknown.append(c.name)
    feasible=[]
    for row in product(*choices):
        score=dict(zip((c.name for c in p.components),row))
        if any(score[c.name]<c.minimum for c in p.components):continue
        total=sum(c.weight*score[c.name] for c in p.components)
        if total>=p.target:feasible.append(tuple(score[name] for name in unknown))
    if not feasible:return False,None,()
    if not unknown:return True,None,()
    return True,min(max(row) for row in feasible),tuple((name,min(row[i] for row in feasible)) for i,name in enumerate(unknown))

def test_generated_grade_plans_against_exact_vectors():
    rng=random.Random(211)
    for _ in range(180):
        n=rng.randint(2,4);cuts=sorted(rng.sample(range(1,20),n-1));weights=[b-a for a,b in zip([0]+cuts,cuts+[20])]
        # Limit actual Cartesian vectors to <=2 open components per case.
        open_set=set(rng.sample(range(n),rng.randint(0,min(2,n))))
        comps=tuple(Component(str(i),F(w,20),F(rng.randint(0,40),2),None if i in open_set else F(rng.randint(0,80),4)) for i,w in enumerate(weights))
        step=rng.choice([F(1),F(1,2),F(1,4)])
        fixed=None
        if open_set and rng.random()<0.3:
            i=rng.choice(sorted(open_set));fixed=(str(i),rng.randint(0,int(20/step))*step)
        p=Problem(comps,F(rng.randint(0,80),4),step,fixed)
        result=checked_plan(p);ok,cap,conditional=independent_product_oracle(p)
        assert (result.status=="FEASIBLE")==ok
        if ok:assert result.cap==cap and result.conditional_thresholds==conditional
    # All four unknown: independent grid-vector oracle at the coarser
    # explicit planning step, including non-integral required average.
    p=Problem(tuple(Component(str(i),F(w,20),F(0),None) for i,w in enumerate((1,3,6,10))),F(67,4),F(1))
    result=checked_plan(p);assert result.cap==17 and result.total==17

def test_receipt_and_solver_corruption(tmp_path,monkeypatch):
    from runtime import document_grade_target as module
    r,gid=ready(tmp_path);q=query(gid,17)
    try:
        real=module.optimize
        for corrupt in (lambda x:replace(x,total=F(20)),lambda x:replace(x,cap=F(20)),
                        lambda x:replace(x,raw_high=F(20)),lambda x:replace(x,scores=()),
                        lambda x:replace(x,conditional_thresholds=())):
            monkeypatch.setattr(module,"optimize",lambda p,c=corrupt:c(real(p)))
            out=r.handle(q);assert "قابل تأیید نیست" in out and "نمره کل پیشنهادی =" not in out
        monkeypatch.setattr(module,"optimize",real)
        rows=r.goals.list();next(g for g in rows if g["id"]==gid)["parameters"]["proof"]="0"*64
        r.goals._save(rows)
        assert "رسید پروندهٔ مستند معتبر نیست" in r.handle(q)
    finally:r.close()
