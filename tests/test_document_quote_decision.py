"""Decision from verified quote evidence: public runtime and independent oracles."""
from dataclasses import replace
import random
from unittest.mock import patch
from runtime.app import IranRuntime
from runtime.document_quote_decision import Quote,checked_decision,plan_quotes
from core.turn_input import TurnInput
from tests.test_document_dossier import search
from tests.test_compound_turn_grounding import make_runtime
from evaluation.quote_decision_demo import quote,query

ITEM="کاغذ مدل آ"
A=quote("الف",ITEM,23,36,8,2)
B=quote("ب",ITEM,30,5,4,1)

def ready(root,a=A,b=B,c=None):
    files=[("alpha.txt",a),("beta.md",b)]
    if c is not None:files.append(("gamma.txt",c))
    for path,text in files:(root/path).write_text(text,encoding="utf-8")
    r=make_runtime(root);r.internet_access.disable()
    for gid,(path,_) in enumerate(files,1):search(r,path,gid,"پیشنهاد")
    ids=" و ".join(map(str,range(1,len(files)+1)))
    gid=len(files)+1
    assert f"پرونده مستند {gid}" in r.handle("ساخت پرونده مستند از هدف "+ids)
    return r,gid

def test_public_decision_revision_and_no_mutation(tmp_path):
    r,gid=ready(tmp_path);q=query(gid,"الف، ب",ITEM,3,140,2)
    try:
        before=r.goals.list();states=r.autonomous_supervisor.goal_runner.snapshot()
        learning=r.learning_gate.stats();facts=r.knowledge.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            out=r.handle(q)
            assert all(t in out for t in ("ب: 3 عدد","کمترین هزینه = 95 تومان","مانده بودجه = 45 تومان","alpha.txt، سطر 2","beta.md، سطر 5","هیچ خریدی انجام نشد"))
            assert r.handle(query(gid,"الف، ب",ITEM,10,400,2)).find("کمترین هزینه = 285 تومان")>=0
            assert "کمبود بودجه = 1 تومان" in r.handle(query(gid,"الف، ب",ITEM,3,94,2))
            assert "کمبود تعداد = 1 عدد" in r.handle(query(gid,"الف، ب",ITEM,5,400,1))
            assert "کمبود تعداد = 2 عدد" in r.handle(query(gid,"الف، ب",ITEM,10,400,2,"تک فروشنده"))
            assert not spy.called
        assert before==r.goals.list() and states==r.autonomous_supervisor.goal_runner.snapshot()
        assert learning==r.learning_gate.stats() and facts==r.knowledge.stats() and xp==r.effect_learning.stats()["xp"]
    finally:r.close()
    (tmp_path/"beta.md").write_text(B.replace("30 تومان","900 تومان"),encoding="utf-8")
    r=IranRuntime(tmp_path);r.internet_access.disable()
    try:
        assert r.handle(q)==out
        search(r,"beta.md",4,"پیشنهاد")
        assert "پرونده مستند 5" in r.handle("ساخت پرونده مستند از هدف ۱ و ۲ و ۴")
        conflict=r.handle(query(5,"الف، ب",ITEM,3,140,2))
        assert "ناسازگار" in conflict and "قیمت نهایی واحد پیشنهاد ب" in conflict and "کمترین هزینه =" not in conflict
        assert "پرونده مستند 6" in r.handle("ساخت پرونده مستند از هدف ۱ و ۴")
        assert "کمترین هزینه = 105 تومان" in r.handle(query(6,"الف، ب",ITEM,3,140,2))
    finally:r.close()

def test_missing_incoherent_conflicting_and_wrong_units(tmp_path):
    cases=[
        (A,"\n".join(B.splitlines()[:-1])+"\n",None,"زمان تحویل پیشنهاد ب"),
        (A,B.replace("30 تومان","30 ریال"),None,"قیمت نهایی واحد پیشنهاد ب"),
        (A,B.replace(ITEM,"کالای دیگر"),None,"کالای پیشنهاد ب"),
        (A,B+"قیمت نهایی واحد پیشنهاد ب: 50 تومان\n",None,"قیمت نهایی واحد پیشنهاد ب"),
        (A,"\n".join(B.splitlines()[:3])+"\n","\n".join(B.splitlines()[3:])+"\n","یک رسید واحد"),
        (A,B+"پیشنهاد نامرتبط: ۱\n"*5,None,"شاهد ناقص"),
    ]
    for i,(a,b,c,need) in enumerate(cases):
        root=tmp_path/str(i);root.mkdir();r,gid=ready(root,a,b,c)
        try:
            out=r.handle(query(gid,"الف، ب",ITEM,3,150,2))
            assert "داده قطعی کافی نیست" in out and need in out and "کمترین هزینه =" not in out,(i,out)
        finally:r.close()

def test_hidden_source_refused_before_decision(tmp_path):
    (tmp_path/"alpha.txt").write_text(A,encoding="utf-8")
    (tmp_path/"beta.md").write_text(B.replace("30 تومان","3\u200b0 تومان"),encoding="utf-8")
    r=make_runtime(tmp_path);r.internet_access.disable()
    try:
        search(r,"alpha.txt",1,"پیشنهاد")
        assert "هدف 2" in r.handle("هدف: جستجوی واژه‌های پیشنهاد در فایل beta.md")
        assert "مشاهده تأیید نشد" in r.handle("اجرای هدف ۲")
        assert "تکمیل‌شده نیست" in r.handle("ساخت پرونده مستند از هدف ۱ و ۲")
        assert "کمترین هزینه =" not in r.handle(query(3,"الف، ب",ITEM,3,150,2))
    finally:r.close()


def test_ties_limits_and_scope(tmp_path):
    a=quote("الف",ITEM,20,0,4,0);b=quote("ب",ITEM,20,0,4,0)
    r,gid=ready(tmp_path,a,b)
    try:
        q=query(gid,"الف، ب",ITEM,4,80,0)
        out=r.handle(q);assert "5 ترکیب هم‌هزینه" in out and "مانده بودجه = 0 تومان" in out
        assert "2 ترکیب هم‌هزینه" in r.handle(query(gid,"الف، ب",ITEM,4,80,0,"تک فروشنده"))
        before=r.goals.list()
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            for bad in (q+" و ماشین حساب رو باز کن","«"+q+"»",q.replace("80","8\u200b0"),q.replace("الف، ب","الف، الف"),q.replace("تعداد 4","تعداد 61"),q.replace("روز روش ترکیبی","روز"),q.replace("پرونده 3","پرونده 9")):
                assert "کمترین هزینه =" not in r.handle(bad),bad
            assert not spy.called
        assert before==r.goals.list()
        assert "کمترین هزینه =" not in r.handle(TurnInput(q,"voice"))
    finally:r.close()

def oracle(quotes,n,deadline,mode):
    # Independent small integer-partition oracle: enumerate exact compositions
    # of demand, not the runtime's bounded Cartesian products or DP.
    feasible=[]
    if len(quotes)==2:
        rows=((i,n-i) for i in range(n+1))
    else:
        rows=((i,j,n-i-j) for i in range(n+1) for j in range(n-i+1))
    for row in rows:
        if mode=="single" and sum(k>0 for k in row)!=1:continue
        if any(k and (k>q.stock or q.days>deadline) for k,q in zip(row,quotes)):continue
        feasible.append((sum(q.unit*k+(q.shipping if k else 0) for k,q in zip(row,quotes)),row))
    if not feasible:return None,None,0
    minimum=min(v for v,_ in feasible)
    ties=[row for v,row in feasible if v==minimum]
    return minimum,min(ties),len(ties)

def test_generated_cost_decisions():
    rng=random.Random(210)
    for _ in range(180):
        q=tuple(Quote(str(i),rng.randint(1,35),rng.randint(0,45),rng.randint(0,18),rng.randint(0,7)) for i in range(rng.randint(2,3)))
        quantity=rng.randint(1,20);deadline=rng.randint(0,7)
        for mode in ("single","split"):
            result=checked_decision(q,quantity,deadline,mode)
            assert (result.cost,result.allocation,result.ties)==oracle(q,quantity,deadline,mode)
            stock=[x.stock for x in q if x.days<=deadline]
            capacity=(max(stock,default=0) if mode=="single" else sum(stock))
            assert result.capacity==capacity

def test_solver_and_receipt_corruption_fail_closed(tmp_path,monkeypatch):
    from runtime import document_quote_decision as module
    r,gid=ready(tmp_path);q=query(gid,"الف، ب",ITEM,3,140,2)
    try:
        real=module.optimize
        for corrupt in (lambda d:replace(d,cost=1),lambda d:replace(d,ties=99),
                        lambda d:replace(d,allocation=(3,0)),lambda d:replace(d,capacity=1000)):
            monkeypatch.setattr(module,"optimize",lambda *args,c=corrupt:c(real(*args)))
            out=r.handle(q);assert "قابل تأیید نیست" in out and "کمترین هزینه =" not in out
        monkeypatch.setattr(module,"optimize",real)
        rows=r.goals.list();next(g for g in rows if g["id"]==gid)["parameters"]["proof"]="0"*64
        r.goals._save(rows)
        assert "رسید پروندهٔ مستند معتبر نیست" in r.handle(q)
    finally:r.close()
