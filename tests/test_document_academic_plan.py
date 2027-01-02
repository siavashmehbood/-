"""Independent joint decision criteria over two explicit historical roles."""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction as F
import random
from unittest.mock import patch
from core.inspection_goal import classify_inspection
from core.decision_revision import KEY, apply_patch, classify_patch
from core.turn_input import TurnInput
from evaluation.academic_goal_demo import COURSE,RUBRIC,MARKS,TASKS,EXTRA,query,run
from runtime.app import IranRuntime
from runtime.document_academic_plan import assess_academic
from tests.test_document_dossier import search
from tests.test_compound_turn_grounding import make_runtime

def ready(root,rubric=RUBRIC,marks=MARKS,tasks=TASKS,extra=EXTRA):
    for name,body in (("rubric.txt",rubric),("marks.md",marks),("tasks.txt",tasks),("extra.md",extra)):
        (root/name).write_text(body,encoding="utf-8")
    r=make_runtime(root);r.internet_access.disable()
    for gid,path,word in ((1,"rubric.txt",COURSE),(2,"marks.md",COURSE),(3,"tasks.txt","کار"),(4,"extra.md","کار")):
        search(r,path,gid,word)
    assert "پرونده مستند 5" in r.handle("ساخت پرونده مستند از هدف ۱ و ۲")
    assert "پرونده مستند 6" in r.handle("ساخت پرونده مستند از هدف ۳ و ۴")
    return r

def test_fresh_joint_demonstration():
    d=run()
    assert d["passed"],[t for t in d["transcript"] if not t["passed"]]

def test_joint_revision_roles_integrity_and_no_effects(tmp_path):
    r=ready(tmp_path)
    try:
        r.handle("اسم من ارش است")
        goals=r.goals.list();states=r.autonomous_supervisor.goal_runner.snapshot()
        gate=r.learning_gate.stats();facts=r.knowledge.stats();xp=r.effect_learning.stats()["xp"]
        files={p:p.read_bytes() for p in tmp_path.glob("*.txt")}
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            out=r.handle(query(5,6))
            assert "هر دو شرط محاسباتی شدنی‌اند" in out
            context=deepcopy(r.dialogue.state.references[KEY])
            assert "کمبود زمان = 10 دقیقه" in r.handle("مهلت رو ۷۰ دقیقه کن")
            assert "مانع در هر دو شرط" in r.handle("هدف نمره را ۱۹ کن")
            assert "سازگار نیست" in r.handle("بودجه را ۱۰۰ تومان کن")
            assert KEY not in r.dialogue.state.references
            r.handle(query(5,6))
            assert "تایپ" in r.handle(TurnInput("هدف نمره رو ۱۸ کن","voice"))
            assert KEY not in r.dialogue.state.references
            # Registered grades are not mutable hypotheticals.
            r.handle(query(5,6))
            assert "فرض نمره فقط" in r.handle("اگر نمره بخش میانترم ۲۰ از ۲۰ باشه چی؟")
            # Both role identities are pinned even if only one parameter changes.
            for corrupt in (dict(context,proof="0"*64),
                dict(context,query=context["query"].replace("پرونده کارها 6","پرونده کارها 5"))):
                r.dialogue.state.references[KEY]=corrupt
                assert "قابل تأیید نیست" in r.handle("مهلت را ۷۰ دقیقه کن")
            assert goals==r.goals.list()
            assert states==r.autonomous_supervisor.goal_runner.snapshot()
            assert gate==r.learning_gate.stats() and facts==r.knowledge.stats() and xp==r.effect_learning.stats()["xp"]
            assert r.user_model.current_belief("name")[0]["object"]=="ارش"
            assert all(p.read_bytes()==value for p,value in files.items())
            r.handle(query(5,6))
            rows=r.goals.list();next(g for g in rows if g["id"]==6)["parameters"]["proof"]="0"*64;r.goals._save(rows)
            out=r.handle("هدف نمره را ۱۸ کن")
            assert "قابل تأیید نیست" in out and "جمع‌بندی هدف" not in out
            assert not spy.called
    finally:r.close()

def test_bad_composite_never_executes(tmp_path):
    r=ready(tmp_path);q=query(5,6)
    try:
        for bad in (q+" و ماشین حساب رو باز کن",q.replace("پرونده کارها 6","پرونده کارها ۶\u200b۰"),
            "«"+q+"»",q+"\nاجرای هدف 3",q.replace("و از پرونده کارها 6","و از پرونده کارها 6 و 5"),
            q.replace("مهلت 80 دقیقه","مهلت 80 روز"),q.replace("گام 0.25","گام 0.2")):
            with patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
                out=r.handle(bad)
            assert "هر دو شرط محاسباتی شدنی‌اند" not in out and KEY not in r.dialogue.state.references
        assert "تایپ" in r.handle(TurnInput(q,"voice"))
        r.handle(q);assert KEY in r.dialogue.state.references
        r.handle("۷+۵ چند میشه؟")
        assert "تصمیم مستند قبلی مشخص نیست" in r.handle("هدف نمره رو ۱۸ کن")
    finally:r.close()

def test_independent_generated_joint_constraints(tmp_path):
    rng=random.Random(213)
    for trial in range(6):
        root=tmp_path/str(trial);root.mkdir()
        a,b,c=[rng.randint(5,85) for _ in range(3)]
        m1,m2=rng.randint(8,20),rng.randint(8,20)
        tasks=TASKS.replace("مرور گیت: 35 دقیقه",f"مرور گیت: {a} دقیقه").replace("حل مدار: 25 دقیقه",f"حل مدار: {b} دقیقه")
        extra=EXTRA.replace("20 دقیقه",f"{c} دقیقه")
        marks=MARKS.replace("میانترم منطق دیجیتال: 12 از 20",f"میانترم منطق دیجیتال: {m1} از 20").replace("تمرین منطق دیجیتال: 18 از 20",f"تمرین منطق دیجیتال: {m2} از 20")
        r=ready(root,marks=marks,tasks=tasks,extra=extra)
        try:
            for _ in range(20):
                workers=rng.randint(1,4);deadline=rng.randint(1,230);target=rng.randint(8,20)
                fixed=rng.choice([None,None,0,9,10,13,18,20])
                q=query(5,6,target,workers,deadline, "" if fixed is None else f" با فرض نمره بخش پایانترم {fixed} از 20")
                i=classify_inspection(q)
                result=assess_academic(r,i)
                # Independent closed form for exactly one two-node chain and one independent task.
                min_time=a+b+c if workers==1 else max(a+b,c)
                t_ok=min_time<=deadline
                possible=[F(m1+m2,4)+F(final,2) for final in ([fixed] if fixed is not None else [F(k,4) for k in range(40,81)]) if final>=10]
                g_ok=any(mark>=target for mark in possible)
                expected=("BOTH_FEASIBLE" if t_ok and g_ok else "TIME_BLOCKED" if not t_ok and g_ok else
                          "GRADE_BLOCKED" if t_ok and not g_ok else "BOTH_BLOCKED")
                assert result.joint_status==expected
                assert result.time.result.makespan==min_time
                assert result.extra_minutes==(None if t_ok else min_time-deadline)
                if result.grade_status=="TARGET_UNREACHABLE":
                    assert result.grade_gap==F(target)-max(possible)
                else:assert result.grade_gap is None
                j=apply_patch(i,classify_patch("مهلت رو ۲۰۰ دقیقه کن"))
                assert j==replace(i,deadline=200) and j.goal_id==5 and j.second_goal_id==6
        finally:r.close()

def test_shared_dossier_is_valid_only_when_covering_both_roles(tmp_path):
    # A shared course-key search covers every requested task and grade key;
    # the same verified membership can then safely support both constraints.
    tasks=TASKS.replace("مرور گیت","مرور منطق دیجیتال").replace("حل مدار","حل منطق دیجیتال")
    extra=EXTRA.replace("تمرین مکمل","مکمل منطق دیجیتال")
    for name,body in (("rubric.txt",RUBRIC),("marks.md",MARKS),("tasks.txt",tasks),("extra.md",extra)):
        (tmp_path/name).write_text(body,encoding="utf-8")
    r=make_runtime(tmp_path)
    try:
        for gid,path in enumerate(("rubric.txt","marks.md","tasks.txt","extra.md"),1):search(r,path,gid,COURSE)
        assert "پرونده مستند 5" in r.handle("ساخت پرونده مستند از هدف ۱ و ۲ و ۳ و ۴")
        q=query(5,5).replace("مرور گیت، حل مدار، تمرین مکمل","مرور منطق دیجیتال، حل منطق دیجیتال، مکمل منطق دیجیتال")
        out=r.handle(q)
        assert "هر دو شرط محاسباتی شدنی‌اند" in out
        assert "همان پرونده نمره 5 و پرونده کارها 5" in r.handle("مهلت رو ۷۰ دقیقه کن")
    finally:r.close()

def test_solver_corruption_and_cross_role_mismatch_fail_closed(tmp_path,monkeypatch):
    from runtime import document_grade_target as grade
    from runtime import document_schedule as schedule
    from runtime import document_academic_plan as joint
    r=ready(tmp_path)
    try:
        real_grade=grade.optimize
        monkeypatch.setattr(grade,"optimize",lambda p:replace(real_grade(p),raw_high=F(20)))
        out=r.handle(query(5,6))
        assert "قابل تأیید نیست" in out and "جمع‌بندی هدف" not in out and KEY not in r.dialogue.state.references
        monkeypatch.setattr(grade,"optimize",real_grade)
        real_schedule=schedule.solve
        monkeypatch.setattr(schedule,"solve",lambda p:replace(real_schedule(p),makespan=1))
        out=r.handle(query(5,6))
        assert "قابل تأیید نیست" in out and "جمع‌بندی هدف" not in out
        monkeypatch.setattr(schedule,"solve",real_schedule)
        real_assess=joint.assess_schedule
        def wrong_role(*args):
            s=real_assess(*args)
            return replace(s,report=replace(s.report,goal_id=5))
        monkeypatch.setattr(joint,"assess_schedule",wrong_role)
        assert "قابل تأیید نیست" in r.handle(query(5,6))
        monkeypatch.setattr(joint,"assess_schedule",real_assess)
        assert "هر دو شرط محاسباتی شدنی‌اند" in r.handle(query(5,6))
    finally:r.close()
