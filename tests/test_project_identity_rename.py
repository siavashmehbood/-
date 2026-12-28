"""Public runtime identity preservation with real durable state, not raw echoes."""
import pytest
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime


def test_audit_rename_retains_goal_and_history_across_restart(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("اسم من نوید است. اسم پروژه‌ام آذر است.")
        r.handle("هدف پروژه من مدیریت موجودی کتابخانه است")
        r.handle("هدف پروژه آذر را تغییر دادم: مدیریت کتابخانه دیجیتال")
        r.handle("هدف پروژه نیلوفر آموزش زبان است")
        r.handle("اسم پروژه و هدفش چی شد؟")
        ans=r.handle("نه اسم پروژه سپهره، هدفش تغییر نکرده")
        assert all(v in ans for v in ("آذر","سپهر","مدیریت کتابخانه دیجیتال")),ans
        assert "IRAN" not in ans and "نیلوفر" not in ans
        assert r.dialogue.last_trace.reasoning_status=="PROJECT_RENAME"
        assert r.dialogue.state.topic_goals=={"آذر":"مدیریت کتابخانه دیجیتال","نیلوفر":"آموزش زبان"}
        assert r.dialogue.state.goal_versions("آذر")==["مدیریت موجودی کتابخانه","مدیریت کتابخانه دیجیتال"]
        assert "سپهر" in r.handle("اسم پروژه من چیه؟")
        assert r.user_model.current_belief("owned_name:پروژه")[0]["object"]=="سپهر"
        assert any(f["predicate"]=="owned_name:پروژه" and f["object"]=="سپهر" for f in r.user_model.current_profile())
        assert "مدیریت کتابخانه دیجیتال" in r.handle("هدفش چی بود؟")
        q=r.handle("اسم پروژه و هدفش چی شد؟")
        assert "سپهر" in q and "مدیریت کتابخانه دیجیتال" in q
        assert "سپهر" in r.handle("هدف پروژه آذر چیست؟")
        assert "آموزش زبان" in r.handle("هدف پروژه نیلوفر چیست؟")
        assert len(r.user_model.project_rename_rows())==1
        projects=r.handle("یادت هست من چه پروژه‌هایی گفتم؟")
        assert "سپهر" in projects and "نیلوفر" in projects and "سپهره" not in projects and "آذر" not in projects
    finally:
        r.close()
    r=IranRuntime(tmp_path)
    r.internet_access.disable()
    try:
        assert "سپهر" in r.handle("نام پروژه‌ام چیه؟")
        assert "مدیریت کتابخانه دیجیتال" in r.handle("هدف پروژه سپهر چیست؟")
        assert "مدیریت موجودی کتابخانه" in r.handle("نسخه اول هدف پروژه سپهر چی بود؟")
        assert all(v in r.handle("نام قبلی پروژه من چی بود؟") for v in ("آذر","سپهر"))
        r.handle("هدف پروژه سپهر را تغییر دادم: فهرست کتاب صوتی")
        assert "فهرست کتاب صوتی" in r.handle("هدف پروژه آذر چیست؟")
        assert r.dialogue.state.goal_versions("آذر")==["مدیریت موجودی کتابخانه","مدیریت کتابخانه دیجیتال","فهرست کتاب صوتی"]
        assert "آموزش زبان" in r.handle("هدف پروژه نیلوفر چیست؟")
        rows=r.memory.conn.execute("SELECT subject,value FROM semantic_facts WHERE predicate='goal'").fetchall()
        assert ("project:آذر","فهرست کتاب صوتی") in rows
        assert not any(subject=="project:سپهر" for subject,_ in rows)
    finally:r.close()


@pytest.mark.parametrize("old,new,goal,other,other_goal",[
    ("ژرفا","پادینا","تبدیل صدا","ساحل","پژوهش"),
    ("کاویان","رستاک","ثبت محصولات","توسکا","فروش گیاه"),
    ("Atlas","Orchid","تحلیل داده","Cedar","مصورسازی"),
])
def test_explicit_rename_switch_collision_and_rename_back(tmp_path,old,new,goal,other,other_goal):
    r=make_runtime(tmp_path)
    try:
        assert old in r.handle(f"اسم پروژه من {old} است")
        r.handle(f"هدف پروژه من {goal} است")
        assert other in r.handle(f"اسم پروژه من {other} است")
        r.handle(f"هدف پروژه من {other_goal} است")
        # Explicitly rename a noncurrent project; no current selection changes.
        ans=r.handle(f"نام پروژه {old.lower()} را به {new} تغییر دادم")
        assert new in ans and goal in ans,ans
        assert other in r.handle("اسم پروژه من چیه؟")
        assert other_goal in r.handle("هدف پروژه من چیست؟")
        assert goal in r.handle(f"هدف پروژه {new} چیست؟")
        assert goal in r.handle(f"هدف پروژه {old} چیست؟")
        n=len(r.user_model.project_rename_rows())
        ans=r.handle(f"نام پروژه {other} را به {new} تغییر دادم")
        assert "تداخل" in ans and len(r.user_model.project_rename_rows())==n
        assert other_goal in r.handle(f"هدف پروژه {other} چیست؟")
        # Switch to a genuinely new named project; do not copy any goal.
        r.handle("اسم پروژه من مانوش است")
        assert r.handle("هدف پروژه من چیست؟").startswith("UNKNOWN:")
        assert r.handle("هدفش چی بود؟").startswith("UNKNOWN:")
        assert len(r.user_model.project_rename_rows())==n
        # Select original alias, then rename current project back.
        r.handle(f"اسم پروژه من {old} است")
        assert new in r.handle("اسم پروژه من چیه؟")
        ans=r.handle(f"نام پروژه من را به {old} تغییر دادم")
        assert old in ans and goal in ans,ans
        assert old in r.handle("اسم پروژه من چیه؟")
        assert goal in r.handle(f"هدف پروژه {new} چیست؟")
        assert r.dialogue.state.topic_goals=={old:goal,other:other_goal}
    finally:r.close()


def test_unknown_and_ambiguous_rename_do_not_mutate(tmp_path):
    r=make_runtime(tmp_path)
    try:
        r.handle("هدف پروژه تابان گزارش مالی است")
        r.handle("هدف پروژه نسیم طراحی وب است")
        ans=r.handle("نه اسم پروژه افرا است، هدفش تغییر نکرده")
        assert "کدام پروژه" in ans,ans
        ans=r.handle("نام پروژه گالینور را به یگانه تغییر دادم")
        assert "ثبت نکرده" in ans
        assert not r.user_model.project_rename_rows()
        assert r.dialogue.state.topic_goals=={"تابان":"گزارش مالی","نسیم":"طراحی وب"}
        r.handle("اسم پروژه من تابان است")
        ans=r.handle("نام پروژه من را به افرا تغییر دادم، هدفش عوض شد")
        assert "جدا" in ans and not r.user_model.project_rename_rows()
        assert "تابان" in r.handle("اسم پروژه من چیه؟")
        assert r.handle("هدف پروژه افرا چیست؟").startswith("UNKNOWN:")
    finally:r.close()
